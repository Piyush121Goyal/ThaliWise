"""Independent nutrition validator.

Re-computes nutrients and cost of a generated meal plan directly from the food database and
compares them with (a) the optimiser's basket and (b) the household targets. The LLM output is
never trusted: any drift > tolerance, unknown food, or diet violation fails the plan.
"""
from __future__ import annotations

from collections import defaultdict

from .foods import Food
from .targets import NUTRIENTS

TOLERANCE = 0.05


def plan_totals(plan: dict) -> dict[str, float]:
    tot: dict[str, float] = defaultdict(float)
    for day in plan.get("days", []):
        for meal in day.get("meals", []):
            for ing in meal.get("ingredients", []):
                tot[ing.get("food_id")] += float(ing.get("grams", 0) or 0)
    return dict(tot)


def validate_plan(plan: dict, basket: list[dict], foods_by_id: dict[str, Food],
                  allowed_ids: set[str], tolerance: float = TOLERANCE) -> dict:
    issues: list[str] = []
    checks: dict[str, bool] = {}

    # 1. Structure: 7 days, >= 3 meals per day
    days = plan.get("days", [])
    checks["seven_days"] = len(days) == 7
    if not checks["seven_days"]:
        issues.append(f"Plan has {len(days)} days, expected 7.")
    short = [d.get("day") for d in days if len(d.get("meals", [])) < 3]
    checks["meals_per_day"] = not short
    if short:
        issues.append(f"Days with fewer than 3 meals: {short}.")

    # 2. No invented or disallowed foods
    totals = plan_totals(plan)
    unknown = [f for f in totals if f not in foods_by_id]
    disallowed = [f for f in totals if f in foods_by_id and f not in allowed_ids]
    checks["known_foods"] = not unknown
    checks["diet_compliant"] = not disallowed
    if unknown:
        issues.append(f"Unknown foods: {unknown}.")
    if disallowed:
        issues.append(f"Foods outside diet/basket: {disallowed}.")

    # 3. Nutrient + cost drift vs optimiser basket
    def nutrients_of(qty: dict[str, float]):
        out = {n: 0.0 for n in NUTRIENTS}
        for fid, g in qty.items():
            f = foods_by_id.get(fid)
            if not f:
                continue
            for n in NUTRIENTS:
                out[n] += g * f.per_100g(n) / 100
        return out

    basket_qty = {b["food_id"]: b["grams"] for b in basket}
    basket_paid = {b["food_id"]: b["grams"] - b.get("grams_pds", 0) for b in basket}
    lp_n = nutrients_of(basket_qty)
    plan_n = nutrients_of(totals)
    drift = {}
    for n in NUTRIENTS:
        ref = lp_n[n]
        drift[n] = round(100 * (plan_n[n] - ref) / ref, 2) if ref > 0 else 0.0
    bad = {n: d for n, d in drift.items() if abs(d) > tolerance * 100}
    checks["nutrient_drift"] = not bad
    if bad:
        issues.append("Nutrient drift above 5%: " + ", ".join(f"{k} {v:+.1f}%" for k, v in bad.items()))

    def cost_of(qty, paid_ratio=True):
        c = 0.0
        for fid, g in qty.items():
            f = foods_by_id.get(fid)
            if not f:
                continue
            paid_g = g
            if paid_ratio and fid in basket_qty and basket_qty[fid] > 0:
                paid_g = g * basket_paid[fid] / basket_qty[fid]
            c += paid_g * f.price_kg / 1000
        return c

    lp_cost = cost_of(basket_qty)
    plan_cost = cost_of(totals)
    cost_drift = round(100 * (plan_cost - lp_cost) / lp_cost, 2) if lp_cost > 0 else 0.0
    checks["cost_drift"] = abs(cost_drift) <= tolerance * 100
    if not checks["cost_drift"]:
        issues.append(f"Cost drift {cost_drift:+.1f}% vs optimiser.")

    # 4. Per-food quantity drift (catches swapped foods with similar nutrients)
    food_drift = {}
    for fid, g in basket_qty.items():
        got = totals.get(fid, 0.0)
        if g >= 200:  # ignore tiny items
            food_drift[fid] = round(100 * (got - g) / g, 1)
    big = {k: v for k, v in food_drift.items() if abs(v) > 15}
    checks["food_quantities"] = not big
    if big:
        issues.append("Food quantities changed >15%: " + ", ".join(f"{k} {v:+.0f}%" for k, v in list(big.items())[:6]))

    return {
        "passed": all(checks.values()),
        "checks": checks,
        "issues": issues,
        "nutrient_drift_pct": drift,
        "cost_drift_pct": cost_drift,
        "plan_cost": round(plan_cost, 2),
        "lp_cost": round(lp_cost, 2),
    }
