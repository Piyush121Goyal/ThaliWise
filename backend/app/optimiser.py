"""Least-cost nutrition optimiser (linear programming).

Mode 1 (optimal):     minimise weekly cost subject to every nutrient target, ICMR-NIN 2024
                      food-group guidance, safety caps and habit bounds.
Mode 2 (goal / budget-limited): if the least-cost adequate diet costs more than the budget,
                      maximise weighted nutrient adequacy  sum_j w_j * min(1, intake_j / R_j)
                      subject to the budget, safety caps and habit bounds, and report the shortfall.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import pulp

from .foods import Food
from .targets import NUTRIENTS

SOLVER_ORDER = ("HiGHS", "PULP_CBC_CMD")
GOAL_WEIGHTS = {"energy": 3.0, "protein": 2.0, "iron": 2.0, "calcium": 1.0, "vit_a": 1.0,
                "folate": 1.0, "vit_c": 1.0, "zinc": 1.0, "fibre": 0.5}
ROUND_G = 10          # round weekly quantities to the nearest 10 g
MIN_ITEM_G = 30       # drop items below 30 g per week after rounding


@dataclass
class Guidelines:
    energy_upper: float = 1.10          # intake <= 110% of requirement
    fat_energy_max: float = 0.30        # fat <= 30% of energy
    sugar_energy_max: float = 0.05      # added sugar < 5% of energy
    cereal_energy_max: float = 0.45     # cereals + millets <= 45% of energy (ICMR-NIN 2024)
    protein_food_energy_min: float = 0.10  # pulses/eggs/flesh/nuts >= 10% of energy
    veg_g_min: float = 200              # g per adult-equivalent per day (all vegetables)
    glv_g_min: float = 30               # green leafy vegetables
    fruit_g_min: float = 50
    oil_g_min: float = 10
    oil_g_max: float = 30
    staple_g_min: float = 150           # rice/atta/dalia/poha, g per adult-equivalent per day


STAPLES = {"rice", "atta", "dalia", "poha"}
HABIT_MIN = {"onion": 15, "tomato": 15}   # g per adult-equivalent per day
# group habit minimums kept in every mode, so even a budget plan is a recognisable Indian diet
HABIT_GROUP_MIN = {"pulses": ({"pulse"}, 25), "vegetables": ({"veg", "glv", "root"}, 100),
                   # Only active when the diet allows these foods (filter_by_diet removes them otherwise).
                   # Least-cost LP never picks them on price alone, so an egg / non-veg household
                   # would otherwise get an all-veg plan. ~2 eggs and ~1-2 meat/fish servings per adult a week.
                   "eggs": ({"egg"}, 15), "meat_fish": ({"flesh"}, 20)}
GROUP_GUIDELINES = ["cereal_cap", "protein_foods", "veg_min", "glv_min", "fruit_min"]


@dataclass
class BasketItem:
    food_id: str
    grams: float        # total weekly grams (bought + PDS)
    grams_pds: float    # of which free PDS ration
    cost: float


@dataclass
class OptimiseResult:
    status: str                       # optimal | budget_limited | infeasible
    items: list[BasketItem]
    cost: float
    min_cost_adequate: float | None   # cost of fully adequate diet (None if impossible)
    budget: float
    intake: dict[str, float]
    targets: dict[str, float]
    adequacy: dict[str, float]        # % of target met
    solver: str
    solve_ms: float
    guidelines_relaxed: list[str] = field(default_factory=list)

    @property
    def shortfall(self) -> float:
        if self.min_cost_adequate is None:
            return 0.0
        return round(max(0.0, self.min_cost_adequate - self.budget), 2)


def _solver(prefer: str | None = None):
    available = set(pulp.listSolvers(onlyAvailable=True))
    order = ((prefer,) if prefer else ()) + SOLVER_ORDER
    for name in order:
        if name in available:
            return name, pulp.getSolver(name, msg=False)
    raise RuntimeError("No LP solver available (install highspy or CBC).")


def _build(foods, targets, ae, g: Guidelines, pds_g: dict[str, float], mode: str,
           budget: float | None, habits: bool = True):
    prob = pulp.LpProblem("thaliwise", pulp.LpMaximize if mode == "goal" else pulp.LpMinimize)
    buy = {f.id: pulp.LpVariable(f"buy_{f.id}", lowBound=0) for f in foods}
    free = {f.id: pulp.LpVariable(f"pds_{f.id}", lowBound=0, upBound=pds_g.get(f.id, 0))
            for f in foods if f.pds and pds_g.get(f.id, 0) > 0}
    qty = {f.id: buy[f.id] + free.get(f.id, 0) for f in foods}
    week = 7 * ae

    def intake(n):
        return pulp.lpSum(qty[f.id] * f.per_100g(n) / 100 for f in foods)

    def group_g(groups):
        return pulp.lpSum(qty[f.id] for f in foods if f.group in groups)

    def group_energy(groups):
        return pulp.lpSum(qty[f.id] * f.per_100g("energy") / 100 for f in foods if f.group in groups)

    cost = pulp.lpSum(buy[f.id] * f.price_kg / 1000 for f in foods)
    energy = intake("energy")

    # habit bounds
    for f in foods:
        prob += qty[f.id] <= f.max_g * week, f"habit_{f.id}"
    # safety caps (always hard)
    prob += energy <= g.energy_upper * targets["energy"], "energy_upper"
    prob += 9 * intake("fat") <= g.fat_energy_max * energy, "fat_cap"
    prob += group_energy({"sugar"}) <= g.sugar_energy_max * energy, "sugar_cap"
    if any(f.group == "fat" for f in foods):
        if habits:
            prob += group_g({"fat"}) >= g.oil_g_min * week, "oil_min"
        prob += group_g({"fat"}) <= g.oil_g_max * week, "oil_max"
    # habit minimums: a familiar staple base and cooking basics (dropped only as a last resort)
    if habits:
        staples = [f.id for f in foods if f.id in STAPLES]
        if staples:
            prob += pulp.lpSum(qty[i] for i in staples) >= g.staple_g_min * week, "staple_min"
        for fid, gmin in HABIT_MIN.items():
            if fid in qty:
                prob += qty[fid] >= gmin * week, f"habitmin_{fid}"
        for name, (groups, gmin) in HABIT_GROUP_MIN.items():
            if any(f.group in groups for f in foods):
                prob += group_g(groups) >= gmin * week, f"habitmin_{name}"

    if mode in ("optimal", "relaxed"):
        for n in NUTRIENTS:
            prob += intake(n) >= targets[n], f"need_{n}"
        if mode == "optimal":
            prob += group_energy({"cereal", "millet"}) <= g.cereal_energy_max * energy, "cereal_cap"
            prob += group_energy({"pulse", "egg", "flesh", "nut_seed"}) >= g.protein_food_energy_min * energy, "protein_foods"
            prob += group_g({"veg", "glv", "root"}) >= g.veg_g_min * week, "veg_min"
            prob += group_g({"glv"}) >= g.glv_g_min * week, "glv_min"
            prob += group_g({"fruit"}) >= g.fruit_g_min * week, "fruit_min"
        prob += cost
    else:
        y = {n: pulp.LpVariable(f"adeq_{n}", lowBound=0, upBound=1) for n in NUTRIENTS}
        for n in NUTRIENTS:
            prob += y[n] * targets[n] <= intake(n), f"adeq_link_{n}"
        if budget is not None:
            prob += cost <= budget, "budget"
        # tiny cost penalty breaks ties toward the cheaper basket
        prob += pulp.lpSum(GOAL_WEIGHTS[n] * y[n] for n in NUTRIENTS) - 1e-5 * cost
    return prob, buy, free


def _extract(foods, buy, free):
    items = []
    for f in foods:
        b = buy[f.id].value() or 0.0
        p = free[f.id].value() if f.id in free else 0.0
        p = p or 0.0
        b_r = round(b / ROUND_G) * ROUND_G
        p_r = round(p / ROUND_G) * ROUND_G
        if b_r + p_r < MIN_ITEM_G:
            continue
        items.append(BasketItem(f.id, b_r + p_r, p_r, round(b_r * f.price_kg / 1000, 2)))
    return items


def compute_intake(items: list[BasketItem], foods_by_id: dict[str, Food]) -> dict[str, float]:
    keys = NUTRIENTS + ["fat", "carbs"]
    tot = {k: 0.0 for k in keys}
    for it in items:
        f = foods_by_id[it.food_id]
        for k in keys:
            tot[k] += it.grams * f.per_100g(k) / 100
    return {k: round(v, 2) for k, v in tot.items()}


def adequacy(intake: dict[str, float], targets: dict[str, float]) -> dict[str, float]:
    return {n: round(100 * intake[n] / targets[n], 1) if targets[n] else 100.0 for n in NUTRIENTS}


def optimise(foods: list[Food], targets: dict[str, float], ae: float, budget: float,
             pds_kg_week: dict[str, float] | None = None,
             guidelines: Guidelines | None = None, solver: str | None = None) -> OptimiseResult:
    g = guidelines or Guidelines()
    pds_g = {k: v * 1000 for k, v in (pds_kg_week or {}).items()}
    solver_name, solver = _solver(solver)
    by_id = {f.id: f for f in foods}
    t0 = time.perf_counter()

    # Step 1: least-cost fully adequate diet (no budget constraint)
    prob, buy, free = _build(foods, targets, ae, g, pds_g, "optimal", None)
    prob.solve(solver)
    adequate_ok = pulp.LpStatus[prob.status] == "Optimal"
    relaxed: list[str] = []
    min_cost = round(pulp.value(prob.objective), 2) if adequate_ok else None

    if adequate_ok and min_cost <= budget + 1e-6:
        status = "optimal"
        items = _extract(foods, buy, free)
    else:
        # Step 2: keep every nutrient target, relax only food-group balance guidance
        relaxed = list(GROUP_GUIDELINES)
        prob_r, buy_r, free_r = _build(foods, targets, ae, g, pds_g, "relaxed", None)
        prob_r.solve(solver)
        relaxed_ok = pulp.LpStatus[prob_r.status] == "Optimal"
        if relaxed_ok and pulp.value(prob_r.objective) <= budget + 1e-6:
            status = "guidelines_relaxed"
            items = _extract(foods, buy_r, free_r)
        else:
            # Step 3: goal programming - maximise nutrient adequacy within the budget
            prob2, buy2, free2 = _build(foods, targets, ae, g, pds_g, "goal", budget)
            prob2.solve(solver)
            if pulp.LpStatus[prob2.status] != "Optimal":
                # Step 4: budget cannot even cover habit minimums -> drop them, keep safety caps
                relaxed.append("habit_minimums")
                prob2, buy2, free2 = _build(foods, targets, ae, g, pds_g, "goal", budget, habits=False)
                prob2.solve(solver)
            if pulp.LpStatus[prob2.status] != "Optimal":
                ms = (time.perf_counter() - t0) * 1000
                return OptimiseResult("infeasible", [], 0.0, min_cost, budget, {}, targets, {},
                                      solver_name, round(ms, 1), relaxed)
            status = "budget_limited"
            items = _extract(foods, buy2, free2)

    ms = (time.perf_counter() - t0) * 1000
    intake = compute_intake(items, by_id)
    cost = round(sum(i.cost for i in items), 2)
    return OptimiseResult(status, items, cost, min_cost, budget, intake, targets,
                          adequacy(intake, targets), solver_name, round(ms, 1), relaxed)
