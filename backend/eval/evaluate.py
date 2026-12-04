"""ThaliWise Milestone-2 evaluation harness.

Usage:  python -m eval.evaluate [--llm N]
Writes eval/results/*.json|csv. The LLM section runs only if GEMINI_API_KEY / GROQ_API_KEY is set.
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import statistics as st
import time
from pathlib import Path

from app import llm
from app.foods import REGIONS, filter_by_diet, load_foods
from app.optimiser import compute_intake, adequacy, optimise, BasketItem
from app.service import generate
from app.targets import NUTRIENTS, Member, adult_equivalents, household_weekly_targets
from app.validator import validate_plan

OUT = Path(__file__).parent / "results"
OUT.mkdir(exist_ok=True)

HOUSEHOLDS = {
    "H1 rural family of 5": [Member(35, "M"), Member(32, "F"), Member(14, "F"), Member(8, "M"), Member(62, "F")],
    "H2 family of 4": [Member(30, "M"), Member(28, "F"), Member(7, "M"), Member(4, "F")],
    "H3 pregnant mother": [Member(26, "F", physiological="pregnant"), Member(28, "M", "heavy"), Member(3, "F")],
    "H4 elderly couple": [Member(66, "M", "sedentary"), Member(63, "F", "sedentary")],
    "H5 migrant worker": [Member(25, "M", "heavy")],
    "H6 lactating mother": [Member(24, "F", physiological="lactating"), Member(27, "M"), Member(55, "F")],
}
DIETS = ["veg", "egg", "nonveg", "jain"]
PPD = [20, 25, 30, 40, 50]  # budget, INR per person per day
PAUSE_S = 30   # spacing between LLM calls to respect free-tier tokens-per-minute limits


def pct(values, p):
    v = sorted(values)
    k = (len(v) - 1) * p / 100
    f, c = int(k), min(int(k) + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def pds_for(members):
    wk = 5 * len(members) * 12 / 52
    return {"rice": round(wk / 2, 1), "atta": round(wk / 2, 1)}


def scenario_matrix():
    rows = []
    for (hname, mem), diet, region, ppd, pds_on in itertools.product(
            HOUSEHOLDS.items(), DIETS, REGIONS, PPD, [False, True]):
        foods = filter_by_diet(load_foods(region), diet)
        t = household_weekly_targets(mem)
        ae = adult_equivalents(mem)
        budget = ppd * len(mem) * 7
        r = optimise(foods, t, ae, budget, pds_for(mem) if pds_on else None)
        rows.append({
            "household": hname, "diet": diet, "region": region, "ppd": ppd, "pds": pds_on,
            "budget": budget, "status": r.status, "cost": r.cost, "min_cost": r.min_cost_adequate,
            "solve_ms": r.solve_ms, "n_foods": len(r.items), "members": len(mem),
            **{f"adq_{n}": r.adequacy.get(n, 0) for n in NUTRIENTS},
        })
    return rows


def summarise_matrix(rows):
    s = {"n_runs": len(rows)}
    s["status_counts"] = {k: sum(1 for r in rows if r["status"] == k)
                          for k in ("optimal", "guidelines_relaxed", "budget_limited", "infeasible")}
    adequate = [r for r in rows if r["status"] in ("optimal", "guidelines_relaxed")]
    pairs = [(r, n) for r in adequate for n in NUTRIENTS]
    s["adequate_runs"] = len(adequate)
    s["pct_targets_met_95_in_adequate"] = round(100 * sum(1 for r, n in pairs if r[f"adq_{n}"] >= 95) / len(pairs), 2)
    s["min_adequacy_in_adequate"] = min(r[f"adq_{n}"] for r, n in pairs)
    s["cost_within_budget_pct"] = round(100 * sum(1 for r in rows if r["cost"] <= r["budget"] * 1.01) / len(rows), 2)
    lim = [r for r in rows if r["status"] == "budget_limited"]
    s["budget_limited_mean_adequacy"] = {n: round(st.mean(r[f"adq_{n}"] for r in lim), 1) for n in NUTRIENTS} if lim else {}
    ms = [r["solve_ms"] for r in rows]
    s["solve_ms"] = {"mean": round(st.mean(ms), 1), "p50": round(pct(ms, 50), 1), "p95": round(pct(ms, 95), 1), "max": round(max(ms), 1)}
    # status by budget level
    s["status_by_ppd"] = {}
    for ppd in PPD:
        sub = [r for r in rows if r["ppd"] == ppd]
        s["status_by_ppd"][ppd] = {k: sum(1 for r in sub if r["status"] == k) for k in ("optimal", "guidelines_relaxed", "budget_limited")}
    # status by PDS at the two lowest budget levels
    s["adequate_share_lowbudget"] = {}
    for pds in (False, True):
        sub = [r for r in rows if r["ppd"] in (20, 25) and r["pds"] == pds]
        s["adequate_share_lowbudget"]["with_pds" if pds else "no_pds"] = round(100 * sum(1 for r in sub if r["status"] in ("optimal", "guidelines_relaxed")) / len(sub), 1)
    # minimum cost of adequate diet (INR / person / day), H1 & H2, by region x diet, no PDS
    s["min_cost_ppd"] = {}
    for h in ("H1 rural family of 5", "H2 family of 4"):
        for region in REGIONS:
            for diet in DIETS:
                r = next(x for x in rows if x["household"] == h and x["region"] == region and x["diet"] == diet and not x["pds"])
                s["min_cost_ppd"][f"{h}|{region}|{diet}"] = round(r["min_cost"] / 7 / r["members"], 1) if r["min_cost"] else None
    # PDS saving on min cost
    sav = []
    for r in rows:
        if r["pds"] and r["ppd"] == 20:
            base = next(x for x in rows if x["household"] == r["household"] and x["diet"] == r["diet"]
                        and x["region"] == r["region"] and x["ppd"] == 20 and not x["pds"])
            if r["min_cost"] and base["min_cost"]:
                sav.append(100 * (base["min_cost"] - r["min_cost"]) / base["min_cost"])
    s["pds_min_cost_saving_pct"] = {"mean": round(st.mean(sav), 1), "min": round(min(sav), 1), "max": round(max(sav), 1)}
    return s


def solver_benchmark():
    out = {}
    mem = HOUSEHOLDS["H1 rural family of 5"]
    t, ae = household_weekly_targets(mem), adult_equivalents(mem)
    foods = filter_by_diet(load_foods("delhi"), "veg")
    for solver in ("HiGHS", "PULP_CBC_CMD"):
        res = {}
        for budget in (900, 1300, 2500):
            ms, costs = [], []
            for _ in range(15):
                r = optimise(foods, t, ae, budget, solver=solver)
                ms.append(r.solve_ms)
                costs.append(r.cost)
            res[budget] = {"status": r.status, "cost": costs[-1], "ms_median": round(st.median(ms), 1), "ms_max": round(max(ms), 1)}
        out[solver] = res
    out["same_cost_both_solvers"] = all(abs(out["HiGHS"][b]["cost"] - out["PULP_CBC_CMD"][b]["cost"]) < 15 for b in (900, 1300, 2500))
    return out


def pipeline_latency(n=60):
    lat, passed = [], 0
    hh = list(HOUSEHOLDS.values())
    for i in range(n):
        mem = hh[i % len(hh)]
        req = {"members": [m.__dict__ for m in mem], "budget": 35 * len(mem) * 7, "region": list(REGIONS)[i % 3],
               "diet": DIETS[i % 4], "use_llm": False}
        t0 = time.perf_counter()
        d = generate(req)
        lat.append((time.perf_counter() - t0) * 1000)
        passed += d["validation"]["passed"]
    return {"n": n, "p50_ms": round(pct(lat, 50), 1), "p95_ms": round(pct(lat, 95), 1), "max_ms": round(max(lat), 1),
            "template_validation_pass_pct": round(100 * passed / n, 1)}


# Typical low-income basket (g per adult-equivalent per day), shaped on HCES 2023-24 consumption
HABITUAL = {"rice": 200, "atta": 180, "masoor_dal": 15, "toor_dal": 15, "potato": 100, "onion": 30, "tomato": 25,
            "cabbage": 30, "brinjal": 30, "milk": 100, "mustard_oil": 22, "sugar": 25}


def habitual_comparison():
    out = {}
    for hname in ("H1 rural family of 5", "H2 family of 4", "H3 pregnant mother"):
        mem = HOUSEHOLDS[hname]
        t, ae = household_weekly_targets(mem), adult_equivalents(mem)
        foods = filter_by_diet(load_foods("delhi"), "veg")
        by_id = {f.id: f for f in foods}
        items = [BasketItem(fid, g * 7 * ae, 0, g * 7 * ae * by_id[fid].price_kg / 1000) for fid, g in HABITUAL.items()]
        h_cost = sum(i.cost for i in items)
        h_adq = adequacy(compute_intake(items, by_id), t)
        same = optimise(foods, t, ae, h_cost)
        full = optimise(foods, t, ae, 99999)
        out[hname] = {
            "habitual_cost": round(h_cost, 1), "habitual_adequacy": h_adq,
            "habitual_targets_met": sum(1 for v in h_adq.values() if v >= 95),
            "thaliwise_same_budget_status": same.status, "thaliwise_same_budget_cost": same.cost,
            "thaliwise_same_budget_adequacy": same.adequacy,
            "thaliwise_same_budget_targets_met": sum(1 for v in same.adequacy.values() if v >= 95),
            "thaliwise_full_cost": full.cost, "relaxed_cost": None,
        }
        # cheapest plan that meets all nutrients (food-group guidance relaxed)
        rel = optimise(foods, t, ae, full.min_cost_adequate - 1)
        if rel.status == "guidelines_relaxed":
            out[hname]["relaxed_cost"] = rel.cost
    return out


def published_case():
    """Ayoob et al. (2025): DOT tool, Bihar, vegetarian family of four ~ INR 204/day."""
    mem = HOUSEHOLDS["H2 family of 4"]
    t, ae = household_weekly_targets(mem), adult_equivalents(mem)
    foods = filter_by_diet(load_foods("patna"), "veg")
    r = optimise(foods, t, ae, 99999)
    rel = optimise(foods, t, ae, r.min_cost_adequate - 1)
    return {"reference_inr_per_day": 204, "thaliwise_full_guidelines_inr_per_day": round(r.cost / 7, 1),
            "thaliwise_nutrients_only_inr_per_day": round(rel.cost / 7, 1) if rel.status == "guidelines_relaxed" else None,
            "difference_pct_full": round(100 * (r.cost / 7 - 204) / 204, 1)}


def _cases(n):
    hh = list(HOUSEHOLDS.items())
    for i in range(n):
        hname, mem = hh[i % len(hh)]
        yield hname, mem, ["veg", "egg", "nonveg"][i % 3], 40 * len(mem) * 7


def _pipeline_arm(n, mode):
    runs = []
    for hname, mem, diet, budget in _cases(n):
        req = {"members": [m.__dict__ for m in mem], "budget": budget, "region": "delhi", "diet": diet,
               "use_llm": True, "llm_mode": mode, "language": "hi"}
        time.sleep(PAUSE_S)
        t0 = time.perf_counter()
        d = generate(req)
        runs.append({"household": hname, "diet": diet, "generator": d["generator"], "attempts": d["llm_attempts"],
                     "first_pass": bool(d["llm_log"]) and d["llm_log"][0]["passed"],
                     "final_valid": d["validation"]["passed"], "log": d["llm_log"],
                     "total_ms": round((time.perf_counter() - t0) * 1000)})
        print(f"  [{mode}] {hname} {diet}: {d['generator']} after {d['llm_attempts']} attempt(s)", flush=True)
    lat = [l["latency_ms"] for r in runs for l in r["log"] if "latency_ms" in l]
    api_err = sum(1 for r in runs for l in r["log"] if any("HTTP" in i or "cut off" in i for i in l["issues"]))
    accepted = [r for r in runs if r["generator"].startswith("llm")]
    placed = [l.get("foods_placed_by_llm_pct") for r in accepted for l in r["log"] if l["passed"] and "foods_placed_by_llm_pct" in l]
    return {
        "n": n,
        "first_pass_pct": round(100 * sum(r["first_pass"] for r in runs) / n, 1),
        "llm_accepted_pct": round(100 * len(accepted) / n, 1),
        "final_valid_pct": round(100 * sum(r["final_valid"] for r in runs) / n, 1),
        "mean_attempts": round(st.mean(r["attempts"] for r in runs), 2),
        "accepted_by_attempt": {str(k): sum(1 for r in accepted if r["attempts"] == k) for k in (1, 2, 3)},
        "llm_latency_ms_median": round(st.median(lat)) if lat else None,
        "total_ms_median": round(st.median(r["total_ms"] for r in runs)),
        "api_errors": api_err,
        "foods_placed_by_llm_pct_mean": round(st.mean(placed), 1) if placed else None,
        "runs": runs,
    }


def _baseline_arm(n):
    base = []
    for hname, mem, diet, budget in _cases(n):
        foods = filter_by_diet(load_foods("delhi"), diet)
        by_id = {f.id: f for f in foods}
        t = household_weekly_targets(mem)
        fam = ", ".join(f"{m.sex} age {m.age}{' (' + m.physiological + ')' if m.physiological != 'none' else ''}" for m in mem)
        prompt = (f"Create a 7-day nutritionally adequate Indian meal plan for this household: {fam}. "
                  f"Weekly food budget INR {budget}. Diet: {diet}. It must meet ICMR-NIN RDAs for energy, protein, "
                  f"fibre, calcium, iron, vitamin A, folate, vitamin C and zinc for the whole household. Use ONLY these "
                  f"food_ids (price INR/kg): " + ", ".join(f"{f.id} ({f.price_kg:.0f})" for f in foods) +
                  ". List household-total grams per ingredient per meal. Dish names in English and Hindi; "
                  "recipe = at most 2 short English steps.\nOutput JSON only:\n" + llm.PLAN_SCHEMA_HINT)
        rec = {"household": hname, "diet": diet, "budget": budget}
        try:
            time.sleep(PAUSE_S)
            cand, _, ms = llm.complete_json(prompt)
            rec["raw_excerpt"] = json.dumps(cand, ensure_ascii=False)[:600]
            from app.validator import plan_totals
            items, ok_ids = [], True
            for fid, g in plan_totals(cand).items():
                if fid not in by_id:
                    ok_ids = False
                    continue
                items.append(BasketItem(fid, g, 0, g * by_id[fid].price_kg / 1000))
            adq = adequacy(compute_intake(items, by_id), t)
            cost = sum(i.cost for i in items)
            rec.update({"latency_ms": round(ms), "valid_ids": ok_ids, "cost": round(cost, 1),
                        "within_budget": cost <= budget * 1.05, "adequacy": adq,
                        "targets_met": sum(1 for v in adq.values() if v >= 95),
                        "days": len(cand.get("days", [])),
                        "passes": ok_ids and cost <= budget * 1.05 and all(v >= 95 for v in adq.values())})
        except llm.LLMError as e:
            rec.update({"error": str(e)[:200], "passes": False})
        print(f"  [llm-only] {hname} {diet}: targets met {rec.get('targets_met')}, error={rec.get('error', '')[:60]}", flush=True)
        base.append(rec)
    scored = [b for b in base if "adequacy" in b]
    return {
        "n": n, "scored": len(scored), "api_errors": n - len(scored),
        "pass_pct": round(100 * sum(b["passes"] for b in base) / n, 1),
        "mean_targets_met": round(st.mean(b["targets_met"] for b in scored), 2) if scored else None,
        "within_budget_pct": round(100 * sum(b["within_budget"] for b in scored) / len(scored), 1) if scored else None,
        "valid_ids_pct": round(100 * sum(b["valid_ids"] for b in scored) / len(scored), 1) if scored else None,
        "mean_adequacy": {k: round(st.mean(b["adequacy"][k] for b in scored), 1) for k in NUTRIENTS} if scored else {},
        "mean_cost_vs_budget_pct": round(st.mean(100 * b["cost"] / b["budget"] for b in scored), 1) if scored else None,
        "runs": base,
    }


def llm_eval(n: int):
    if not llm.available_provider():
        return {"skipped": "no LLM API key set"}
    import os
    out = {"provider": llm.available_provider(),
           "model": os.getenv("GROQ_MODEL") if llm.available_provider() == "groq" else os.getenv("GEMINI_MODEL"),
           "date": time.strftime("%Y-%m-%d")}
    partial = OUT / "llm_eval_partial.json"
    for key, fn in (("assign", lambda: _pipeline_arm(n, "assign")), ("grams", lambda: _pipeline_arm(n, "grams")),
                    ("llm_only", lambda: _baseline_arm(n))):
        out[key] = fn()
        partial.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")  # checkpoint
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", type=int, default=12)
    ap.add_argument("--llm-only", action="store_true", help="run only the live LLM evaluation")
    a = ap.parse_args()
    if a.llm_only:
        lr = llm_eval(a.llm)
        (OUT / "llm_eval.json").write_text(json.dumps(lr, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: ({kk: vv for kk, vv in v.items() if kk != "runs"} if isinstance(v, dict) else v)
                          for k, v in lr.items()}, indent=1, ensure_ascii=False))
        return
    rows = scenario_matrix()
    with open(OUT / "scenario_matrix.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    res = {"matrix": summarise_matrix(rows), "solvers": solver_benchmark(), "pipeline": pipeline_latency(),
           "habitual": habitual_comparison(), "published_case": published_case()}
    (OUT / "summary.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False))
    lr = llm_eval(a.llm)
    (OUT / "llm_eval.json").write_text(json.dumps(lr, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in lr.items() if not k.endswith("_runs")}, indent=1))


if __name__ == "__main__":
    main()
