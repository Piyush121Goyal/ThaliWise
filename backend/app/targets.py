"""Profile engine: per-member daily nutrient targets from ICMR-NIN (2020) RDA/EAR tables,
aggregated to a weekly household requirement.

Values are taken from ICMR-NIN "Nutrient Requirements for Indians" (2020), rounded.
Energy uses the Estimated Energy Requirement for the stated activity level.
Vitamin A is expressed in micrograms of retinol-activity equivalents.
"""
from __future__ import annotations

from dataclasses import dataclass

NUTRIENTS = ["energy", "protein", "fibre", "calcium", "iron", "vit_a", "folate", "vit_c", "zinc"]
UNITS = {
    "energy": "kcal", "protein": "g", "fat": "g", "carbs": "g", "fibre": "g",
    "calcium": "mg", "iron": "mg", "vit_a": "µg", "folate": "µg", "vit_c": "mg", "zinc": "mg",
}

# (energy_sedentary, energy_moderate, energy_heavy, protein, calcium, iron, vit_a, folate, vit_c, zinc)
_ADULT_MAN = (2110, 2710, 3470, 54.0, 1000, 19, 1000, 300, 80, 17.0)
_ADULT_WOMAN = (1660, 2130, 2720, 45.7, 1000, 29, 840, 220, 65, 13.2)

# Children / adolescents: (energy, protein, calcium, iron, vit_a, folate, vit_c, zinc)
_CHILD = {
    (1, 3): (1110, 12.5, 500, 8, 390, 120, 30, 3.3),
    (4, 6): (1360, 16.0, 550, 11, 510, 135, 35, 4.5),
    (7, 9): (1700, 23.0, 650, 15, 630, 170, 45, 5.9),
}
_ADOLESCENT = {
    "M": {(10, 12): (2220, 32.0, 850, 16, 770, 220, 55, 8.5),
          (13, 15): (2860, 45.0, 1000, 22, 930, 285, 70, 14.3),
          (16, 18): (3320, 55.0, 1050, 26, 1000, 340, 85, 17.6)},
    "F": {(10, 12): (2060, 33.0, 850, 28, 790, 225, 50, 8.5),
          (13, 15): (2400, 43.0, 1000, 30, 890, 245, 65, 12.8),
          (16, 18): (2500, 46.0, 1050, 32, 860, 270, 70, 14.2)},
}
# Additional needs: pregnancy (2nd/3rd trimester average) and lactation (0-6 months)
_PREGNANCY = {"energy": 350, "protein": 17.0, "iron": 27, "vit_a": 900, "folate": 570, "vit_c": 80, "zinc": 14.5}
_LACTATION = {"energy": 600, "protein": 17.0, "iron": 23, "vit_a": 950, "folate": 330, "vit_c": 115, "zinc": 14.1}

ACTIVITY_INDEX = {"sedentary": 0, "moderate": 1, "heavy": 2}


@dataclass
class Member:
    age: int
    sex: str = "F"               # "M" or "F"
    activity: str = "moderate"   # sedentary | moderate | heavy (adults only)
    physiological: str = "none"  # none | pregnant | lactating
    name: str | None = None


def member_daily_targets(m: Member) -> dict[str, float]:
    """Daily RDA for one member."""
    if m.age < 1:
        raise ValueError("Infants under 1 year are breast-fed; not supported by the planner.")
    sex = "M" if str(m.sex).upper().startswith("M") else "F"
    if m.age <= 9:
        key = next(k for k in _CHILD if k[0] <= m.age <= k[1])
        e, p, ca, fe, va, fol, vc, zn = _CHILD[key]
    elif m.age <= 18:
        key = next(k for k in _ADOLESCENT[sex] if k[0] <= m.age <= k[1])
        e, p, ca, fe, va, fol, vc, zn = _ADOLESCENT[sex][key]
    else:
        base = _ADULT_MAN if sex == "M" else _ADULT_WOMAN
        act = ACTIVITY_INDEX.get(m.activity, 1)
        if m.age >= 60:  # elderly: one activity step lower
            act = max(0, act - 1)
        e = base[act]
        p, ca, fe, va, fol, vc, zn = base[3:]
    t = {"energy": e, "protein": p, "calcium": ca, "iron": fe, "vit_a": va,
         "folate": fol, "vit_c": vc, "zinc": zn}
    if sex == "F" and 18 <= m.age <= 50 and m.physiological in ("pregnant", "lactating"):
        extra = _PREGNANCY if m.physiological == "pregnant" else _LACTATION
        t["energy"] += extra["energy"]
        t["protein"] += extra["protein"]
        for k in ("iron", "vit_a", "folate", "vit_c", "zinc"):
            t[k] = extra[k]  # these are absolute RDAs for the state
    # Dietary fibre: ICMR-NIN suggests ~15 g per 1000 kcal; we target 12 g/1000 kcal as the floor
    t["fibre"] = round(12 * t["energy"] / 1000, 1)
    return {k: float(v) for k, v in t.items()}


def household_weekly_targets(members: list[Member]) -> dict[str, float]:
    total = {n: 0.0 for n in NUTRIENTS}
    for m in members:
        for k, v in member_daily_targets(m).items():
            total[k] += v
    return {k: round(v * 7, 2) for k, v in total.items()}


def adult_equivalents(members: list[Member]) -> float:
    """Consumption units used to scale habit bounds (2000 kcal = 1 unit)."""
    return sum(member_daily_targets(m)["energy"] for m in members) / 2000.0
