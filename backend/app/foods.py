"""Food composition + regional price data access."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
NUMERIC = ["energy", "protein", "fat", "carbs", "fibre", "calcium", "iron", "vit_a",
           "folate", "vit_c", "zinc"]

# Regional price multipliers relative to Delhi-NCR, by food group.
# Derived from relative DoCA retail price levels; replace with live DoCA data in production.
REGIONS = {
    "delhi": {"label_en": "Delhi-NCR", "label_hi": "दिल्ली-एनसीआर", "mult": {}},
    "lucknow": {"label_en": "Lucknow (UP)", "label_hi": "लखनऊ (उ.प्र.)",
                "mult": {"cereal": 0.95, "millet": 0.95, "pulse": 0.97, "veg": 0.85, "glv": 0.8,
                         "root": 0.85, "fruit": 0.9, "dairy": 0.95, "flesh": 0.95, "egg": 0.95}},
    "patna": {"label_en": "Patna (Bihar)", "label_hi": "पटना (बिहार)",
              "mult": {"cereal": 0.93, "millet": 0.95, "pulse": 0.98, "veg": 0.8, "glv": 0.75,
                       "root": 0.8, "fruit": 0.9, "dairy": 0.92, "flesh": 0.9, "egg": 0.95}},
}

DIET_ALLOWED = {
    "veg": {"veg"},
    "jain": {"veg"},
    "egg": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


@dataclass
class Food:
    id: str
    name_en: str
    name_hi: str
    group: str
    diet: str
    jain_ok: bool
    nutrients: dict[str, float]
    price_kg: float        # INR per kg (or per litre for milk)
    max_g: float           # habit upper bound, grams per adult-equivalent per day
    pds: bool
    extra: dict = field(default_factory=dict)

    def per_100g(self, n: str) -> float:
        return self.nutrients.get(n, 0.0)


@lru_cache(maxsize=1)
def _raw_rows() -> tuple[dict, ...]:
    with open(DATA_DIR / "foods.csv", encoding="utf-8") as f:
        return tuple(csv.DictReader(f))


def load_foods(region: str = "delhi", overrides: dict[str, float] | None = None) -> list[Food]:
    if region not in REGIONS:
        raise ValueError(f"Unknown region '{region}'. Choose one of {list(REGIONS)}")
    mult = REGIONS[region]["mult"]
    overrides = overrides or {}
    foods = []
    for r in _raw_rows():
        price = float(r["price_delhi"]) * mult.get(r["group"], 1.0)
        if r["id"] in overrides and overrides[r["id"]] > 0:
            price = float(overrides[r["id"]])
        foods.append(Food(
            id=r["id"], name_en=r["name_en"], name_hi=r["name_hi"], group=r["group"],
            diet=r["diet"], jain_ok=r["jain_ok"] == "1",
            nutrients={k: float(r[k]) for k in NUMERIC},
            price_kg=round(price, 2), max_g=float(r["max_g"]), pds=r["pds"] == "1"))
    return foods


def filter_by_diet(foods: list[Food], diet: str, exclude: list[str] | None = None) -> list[Food]:
    allowed = DIET_ALLOWED.get(diet, {"veg"})
    exclude = set(exclude or [])
    out = []
    for f in foods:
        if f.diet not in allowed or f.id in exclude:
            continue
        if diet == "jain" and not f.jain_ok:
            continue
        out.append(f)
    return out


def food_index(region: str = "delhi") -> dict[str, Food]:
    return {f.id: f for f in load_foods(region)}
