"""End-to-end pipeline: profile -> targets -> optimise -> generate (LLM | template) -> validate."""
from __future__ import annotations

import os
import time

from . import llm
from .foods import REGIONS, filter_by_diet, load_foods
from .optimiser import optimise
from .planner import allocate_assignment, template_plan
from .targets import Member, NUTRIENTS, UNITS, adult_equivalents, household_weekly_targets
from .validator import validate_plan

MAX_LLM_ATTEMPTS = 3   # first try + 2 regenerations, then template fallback


def _members(req: dict) -> list[Member]:
    return [Member(age=int(m["age"]), sex=m.get("sex", "F"), activity=m.get("activity", "moderate"),
                   physiological=m.get("physiological", "none")) for m in req["members"]]


def shopping_list(basket: list[dict], by_id: dict) -> list[dict]:
    out = []
    for b in basket:
        f = by_id[b["food_id"]]
        buy_g = b["grams"] - b["grams_pds"]
        unit = "L" if f.id == "milk" else "kg"
        qty = round(buy_g / 1000, 2)
        if f.id == "egg":
            unit, qty = "eggs", int(round(buy_g / 50))
        out.append({"food_id": f.id, "name_en": f.name_en, "name_hi": f.name_hi, "group": f.group,
                    "quantity": qty, "unit": unit, "price_per_kg": f.price_kg, "cost": b["cost"],
                    "pds_kg": round(b["grams_pds"] / 1000, 2)})
    order = ["cereal", "millet", "pulse", "dairy", "egg", "flesh", "glv", "veg", "root", "fruit",
             "nut_seed", "fat", "sugar"]
    return sorted(out, key=lambda r: (order.index(r["group"]) if r["group"] in order else 99, -r["cost"]))


def generate(req: dict, use_llm: bool | None = None, solver: str | None = None) -> dict:
    timings: dict[str, float] = {}
    t_all = time.perf_counter()
    region = req.get("region", "delhi")
    diet = req.get("diet", "veg")
    lang = req.get("language", "hi")
    members = _members(req)

    t = time.perf_counter()
    targets = household_weekly_targets(members)
    ae = adult_equivalents(members)
    timings["targets"] = round((time.perf_counter() - t) * 1000, 2)

    foods = filter_by_diet(load_foods(region, req.get("price_overrides")), diet, req.get("exclude"))
    by_id = {f.id: f for f in foods}
    pds = {}
    if req.get("pds_rice_kg"):
        pds["rice"] = float(req["pds_rice_kg"])
    if req.get("pds_wheat_kg"):
        pds["atta"] = float(req["pds_wheat_kg"])

    res = optimise(foods, targets, ae, float(req["budget"]), pds, solver=solver)
    timings["optimise"] = res.solve_ms
    basket = [{"food_id": i.food_id, "grams": i.grams, "grams_pds": i.grams_pds, "cost": i.cost}
              for i in res.items]
    allowed = {b["food_id"] for b in basket}

    if not basket:
        timings["total"] = round((time.perf_counter() - t_all) * 1000, 1)
        return {"status": res.status, "error": "No feasible plan for these inputs.", "timings_ms": timings,
                "targets": targets, "budget": res.budget, "min_cost_adequate": res.min_cost_adequate}

    # --- generate meal plan
    plan, generator, attempts, llm_log = None, "template", 0, []
    want_llm = (use_llm if use_llm is not None else req.get("use_llm", True)) and llm.available_provider()
    t = time.perf_counter()
    mode = req.get("llm_mode") or os.getenv("LLM_MODE", "assign")   # assign (default) | grams
    if want_llm:
        if mode == "assign":
            lines = [f"{b['food_id']}: about {b['grams'] / 7:.0f} g/day - {by_id[b['food_id']].name_en}" for b in basket]
        else:
            lines = [f"{b['food_id']}: {b['grams']:.0f} g/week, about {b['grams'] / 7:.0f} g/day - {by_id[b['food_id']].name_en}"
                     for b in basket]
        feedback = None
        for attempt in range(1, MAX_LLM_ATTEMPTS + 1):
            attempts = attempt
            try:
                if mode == "assign":
                    raw, provider, ms = llm.complete_json(
                        llm.build_assign_prompt(lines, REGIONS[region]["label_en"], diet, feedback, lang))
                    cand, stats = allocate_assignment(raw, basket, by_id, allowed)
                else:
                    cand, provider, ms = llm.complete_json(
                        llm.build_plan_prompt(lines, REGIONS[region]["label_en"], diet, feedback, lang))
                    stats = {}
                v = validate_plan(cand, basket, by_id, allowed)
                llm_log.append({"attempt": attempt, "mode": mode, "latency_ms": round(ms), "passed": v["passed"],
                                "issues": v["issues"][:4], **stats})
                if v["passed"]:
                    for day in cand.get("days", []):   # recipe is written in the user's language
                        for meal in day.get("meals", []):
                            steps = meal.pop("recipe", None)
                            if steps:
                                meal[f"recipe_{lang}"] = steps
                    plan, generator = cand, f"llm:{provider}"
                    break
                feedback = "\n".join(v["issues"])
            except llm.LLMError as e:
                llm_log.append({"attempt": attempt, "passed": False, "issues": [str(e)[:200]]})
                if ("HTTP 4" in str(e) and "429" not in str(e)) or llm.QUOTA_MSG in str(e):
                    break  # auth/config error or quota used up: no point retrying
    if plan is None:
        plan = template_plan(basket, by_id)
    timings["generate"] = round((time.perf_counter() - t) * 1000, 1)

    t = time.perf_counter()
    validation = validate_plan(plan, basket, by_id, allowed)
    timings["validate"] = round((time.perf_counter() - t) * 1000, 2)
    timings["total"] = round((time.perf_counter() - t_all) * 1000, 1)

    return {
        "status": res.status,
        "budget": res.budget,
        "cost": res.cost,
        "min_cost_adequate": res.min_cost_adequate,
        "shortfall": res.shortfall,
        "guidelines_relaxed": res.guidelines_relaxed,
        "solver": res.solver,
        "adult_equivalents": round(ae, 2),
        "targets": targets,
        "intake": res.intake,
        "adequacy": res.adequacy,
        "units": UNITS,
        "nutrients": NUTRIENTS,
        "basket": basket,
        "shopping_list": shopping_list(basket, by_id),
        "plan": plan,
        "generator": generator,
        "llm_attempts": attempts,
        "llm_log": llm_log,
        "validation": validation,
        "language": lang,
        "timings_ms": timings,
        "foods": {fid: {"name_en": f.name_en, "name_hi": f.name_hi, "group": f.group} for fid, f in by_id.items()},
    }


def swap_meal(days: list[dict], day: int, meal: str) -> list[dict]:
    """Dish swap that preserves weekly totals: exchange this meal with the same meal slot on the
    nearest other day that has a different dish. Validation stays valid by construction."""
    idx = day - 1
    def find(d):
        return next((i for i, m in enumerate(days[d]["meals"]) if m["meal"] == meal), None)
    a = find(idx)
    if a is None:
        raise ValueError("Meal not found")
    for off in range(1, 7):
        j = (idx + off) % 7
        b = find(j)
        if b is not None and days[j]["meals"][b]["dish_en"] != days[idx]["meals"][a]["dish_en"]:
            days[idx]["meals"][a], days[j]["meals"][b] = days[j]["meals"][b], days[idx]["meals"][a]
            return days
    raise ValueError("No alternative dish available for this meal")
