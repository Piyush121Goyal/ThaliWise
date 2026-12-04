"""Template meal planner (deterministic fallback for the LLM).

Turns the optimiser's weekly basket into a 7-day plan of familiar North-Indian dishes.
Quantities are distributed exactly (the plan's ingredient totals equal the basket), so a
template plan always passes the validator.
"""
from __future__ import annotations

from collections import defaultdict

from .foods import Food

MEALS = ["breakfast", "lunch", "snack", "dinner"]
MEAL_LABEL = {"breakfast": ("Breakfast", "नाश्ता"), "lunch": ("Lunch", "दोपहर का खाना"),
              "snack": ("Evening snack", "शाम का नाश्ता"), "dinner": ("Dinner", "रात का खाना")}

# Which meal(s) each food goes to, with shares
MEAL_SPLIT: dict[str, dict[str, float]] = {
    "rice": {"lunch": 1.0},
    "atta": {"breakfast": 0.3, "dinner": 0.7},
    "dalia": {"breakfast": 1.0}, "poha": {"breakfast": 1.0}, "ragi": {"breakfast": 1.0},
    "bajra": {"dinner": 1.0}, "jowar": {"dinner": 1.0}, "maize": {"dinner": 1.0},
    "milk": {"breakfast": 0.7, "snack": 0.3}, "curd": {"lunch": 1.0},
    "egg": {"breakfast": 1.0}, "chicken": {"dinner": 1.0}, "fish": {"lunch": 1.0},
    "peanut": {"snack": 1.0}, "til": {"snack": 1.0},
    "kala_chana": {"snack": 0.4, "lunch": 0.6}, "soya": {"lunch": 1.0},
    "onion": {"lunch": 0.5, "dinner": 0.5}, "tomato": {"lunch": 0.5, "dinner": 0.5},
    "mustard_oil": {"breakfast": 0.15, "lunch": 0.45, "dinner": 0.4},
    "sugar": {"breakfast": 0.6, "snack": 0.4}, "jaggery": {"snack": 1.0},
    "amla": {"breakfast": 1.0}, "sweet_potato": {"snack": 1.0},
}
GROUP_SPLIT = {
    "pulse": {"lunch": 0.6, "dinner": 0.4},
    "glv": {"dinner": 1.0},
    "veg": {"lunch": 1.0},
    "root": {"lunch": 1.0},
    "fruit": {"snack": 1.0},
}
# Groups whose foods rotate across the week (instead of every food every day)
ROTATING = {"pulse", "glv", "veg", "fruit", "millet"}

DISH = {  # food_id -> (English dish, Hindi dish)
    "rice": ("Steamed rice", "चावल"), "atta": ("Roti", "रोटी"), "dalia": ("Vegetable dalia", "सब्ज़ी दलिया"),
    "poha": ("Poha", "पोहा"), "ragi": ("Ragi porridge", "रागी दलिया"), "bajra": ("Bajra roti", "बाजरे की रोटी"),
    "jowar": ("Jowar roti", "ज्वार की रोटी"), "maize": ("Makki roti", "मक्के की रोटी"),
    "chana_dal": ("Chana dal", "चना दाल"), "moong_dal": ("Moong dal", "मूँग दाल"),
    "masoor_dal": ("Masoor dal", "मसूर दाल"), "toor_dal": ("Arhar dal", "अरहर दाल"),
    "rajma": ("Rajma", "राजमा"), "kala_chana": ("Kala chana curry", "काले चने"),
    "soya": ("Soya chunk curry", "सोया बड़ी की सब्ज़ी"), "peanut": ("Roasted peanuts", "भुनी मूँगफली"),
    "til": ("Til-gur laddoo", "तिल-गुड़ के लड्डू"), "milk": ("Milk", "दूध"), "curd": ("Curd", "दही"),
    "egg": ("Boiled egg", "उबला अंडा"), "chicken": ("Chicken curry", "चिकन करी"), "fish": ("Fish curry", "मछली करी"),
    "potato": ("Aloo", "आलू"), "sweet_potato": ("Roasted shakarkandi", "भुनी शकरकंद"),
    "palak": ("Palak saag", "पालक साग"), "chaulai": ("Chaulai saag", "चौलाई साग"), "methi": ("Methi saag", "मेथी साग"),
    "cabbage": ("Patta gobhi", "पत्ता गोभी"), "cauliflower": ("Phool gobhi", "फूल गोभी"), "carrot": ("Gajar", "गाजर"),
    "pumpkin": ("Kaddu", "कद्दू"), "brinjal": ("Baingan", "बैंगन"), "lauki": ("Lauki", "लौकी"),
    "bhindi": ("Bhindi", "भिंडी"), "peas": ("Matar", "मटर"),
    "banana": ("Banana", "केला"), "guava": ("Guava", "अमरूद"), "papaya": ("Papaya", "पपीता"),
    "amla": ("Amla chutney", "आँवला चटनी"),
}
SILENT = {"mustard_oil", "sugar", "onion", "tomato", "jaggery"}  # ingredients, not dishes

RECIPE = {
    "pulse": (["Wash and soak the dal for 30 minutes.", "Pressure-cook with water, turmeric and salt (3 whistles).",
               "Temper with a little oil, onion, tomato and cumin; add to the dal."],
              ["दाल को धोकर 30 मिनट भिगोएँ।", "पानी, हल्दी और नमक के साथ कुकर में 3 सीटी तक पकाएँ।",
               "थोड़े तेल में प्याज़, टमाटर और जीरे का तड़का लगाकर दाल में मिलाएँ।"]),
    "glv": (["Wash the leaves well and chop.", "Cook in a little oil with garlic/onion until soft.",
             "Add salt; squeeze lemon or amla before eating to absorb more iron."],
            ["पत्तों को अच्छी तरह धोकर काटें।", "थोड़े तेल में लहसुन/प्याज़ के साथ नरम होने तक पकाएँ।",
             "नमक डालें; खाने से पहले नींबू या आँवला निचोड़ें ताकि आयरन ज़्यादा मिले।"]),
    "veg": (["Chop the vegetables.", "Cook in oil with onion, tomato, turmeric and salt until tender."],
            ["सब्ज़ियाँ काटें।", "तेल में प्याज़, टमाटर, हल्दी और नमक डालकर नरम होने तक पकाएँ।"]),
    "cereal": (["Knead flour with water; roll and cook rotis on a tawa." ,
                "For rice: wash and cook in 2 parts water until soft."],
               ["आटे को पानी से गूँधें; रोटी बेलकर तवे पर सेकें।", "चावल: धोकर दोगुने पानी में नरम होने तक पकाएँ।"]),
    "snack": (["Dry-roast peanuts/chana on a pan.", "Serve with fruit; mix til with melted gur to make laddoos."],
              ["मूँगफली/चने को कढ़ाई में सूखा भूनें।", "फल के साथ परोसें; तिल को पिघले गुड़ में मिलाकर लड्डू बनाएँ।"]),
}


def _distribute(total: float, n: int, step: int = 5) -> list[float]:
    """Split total grams into n parts rounded to `step`, exact sum preserved."""
    base = [round(total / n / step) * step for _ in range(n)]
    base[-1] = round(total - sum(base[:-1]), 1)
    if base[-1] < 0:  # rounding overshoot for tiny totals
        base = [round(total / n, 1)] * (n - 1) + [round(total - round(total / n, 1) * (n - 1), 1)]
    return base


def _rotate(group_items: list[tuple[str, float]], days: int = 7) -> list[dict[str, float]]:
    """Pour each food's weekly grams into days so each day gets an equal share of the group,
    giving 1-2 foods of the group per day and variety across the week."""
    total = sum(g for _, g in group_items)
    cap = total / days
    alloc = [defaultdict(float) for _ in range(days)]
    d, room = 0, cap
    for fid, grams in sorted(group_items, key=lambda x: -x[1]):
        left = grams
        while left > 1e-6 and d < days:
            take = min(left, room)
            alloc[d][fid] += take
            left -= take
            room -= take
            if room <= 1e-6:
                d += 1
                room = cap
        if left > 1e-6:
            alloc[days - 1][fid] += left
    return alloc


SNACK_DISH = {"kala_chana": ("Chana chaat", "चना चाट"), "milk": ("Milk", "दूध"),
              "sugar": ("", "")}


def _dish_name(fids: list[str], meal: str, lang: str) -> str:
    idx = 0 if lang == "en" else 1
    table = {**DISH, **SNACK_DISH} if meal == "snack" else DISH
    names = [table[f][idx] for f in fids if f in table and f not in SILENT and table[f][idx]]
    if not names:
        return MEAL_LABEL[meal][idx]
    return " + ".join(dict.fromkeys(names))


def template_plan(basket: list[dict], foods_by_id: dict[str, Food]) -> dict:
    """basket: [{food_id, grams}] weekly totals. Returns plan dict."""
    days: list[dict[str, dict[str, float]]] = [{m: defaultdict(float) for m in MEALS} for _ in range(7)]
    groups: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for it in basket:
        f = foods_by_id[it["food_id"]]
        if f.group in ROTATING and f.id not in MEAL_SPLIT:
            groups[f.group].append((f.id, it["grams"]))
        else:
            per_day = _distribute(it["grams"], 7)
            split = MEAL_SPLIT.get(f.id) or GROUP_SPLIT.get(f.group, {"lunch": 1.0})
            for d in range(7):
                _pour(days[d], f.id, per_day[d], split)
    for grp, items in groups.items():
        alloc = _rotate(items)
        for d in range(7):
            for fid, g in alloc[d].items():
                f = foods_by_id[fid]
                split = MEAL_SPLIT.get(fid) or GROUP_SPLIT.get(f.group, {"lunch": 1.0})
                _pour(days[d], fid, g, split)

    out_days = []
    for d in range(7):
        meals = []
        for m in MEALS:
            ing = {k: round(v, 1) for k, v in days[d][m].items() if v > 0.05}
            if not ing:
                continue
            fids = sorted(ing, key=lambda k: -ing[k])
            meals.append({
                "meal": m,
                "dish_en": _dish_name(fids, m, "en"),
                "dish_hi": _dish_name(fids, m, "hi"),
                "ingredients": [{"food_id": k, "grams": ing[k]} for k in fids],
                "recipe_en": _recipe(fids, foods_by_id, 0),
                "recipe_hi": _recipe(fids, foods_by_id, 1),
            })
        out_days.append({"day": d + 1, "meals": meals})
    return {"generator": "template", "days": out_days}


def _pour(day, fid, grams, split):
    for meal, share in split.items():
        day[meal][fid] += grams * share


def _recipe(fids, foods_by_id, idx):
    groups = {foods_by_id[f].group for f in fids}
    steps: list[str] = []
    if groups & {"pulse"}:
        steps += RECIPE["pulse"][idx]
    if groups & {"glv"}:
        steps += RECIPE["glv"][idx]
    if groups & {"veg", "root"} and not groups & {"glv"}:
        steps += RECIPE["veg"][idx]
    if groups & {"cereal", "millet"}:
        steps += RECIPE["cereal"][idx][:1] if "rice" not in fids else RECIPE["cereal"][idx][1:]
    if groups & {"nut_seed"}:
        steps += RECIPE["snack"][idx]
    return steps[:5]



def allocate_assignment(assign: dict, basket: list[dict], foods_by_id: dict[str, Food],
                        allowed: set[str]) -> tuple[dict, dict]:
    """Turn an LLM *assignment* (which basket foods go into which meal, no grams) into a plan
    with exact quantities. Each food's weekly grams are split evenly over the meals the LLM put it
    in; foods the LLM forgot are placed with the template rules. Returns (plan, stats)."""
    days = []
    dropped: list[str] = []
    for d in sorted(assign.get("days", []), key=lambda x: x.get("day", 0))[:7]:
        meals = []
        for m in d.get("meals", []):
            if m.get("meal") not in MEALS:
                continue
            fids = []
            for f in m.get("foods", []):
                fid = f.get("food_id") if isinstance(f, dict) else f
                if fid in allowed:
                    fids.append(fid)
                elif fid:
                    dropped.append(fid)      # unknown or outside diet/basket: never served
            meals.append({"meal": m["meal"], "dish_en": m.get("dish_en", ""), "dish_hi": m.get("dish_hi", ""),
                          "foods": list(dict.fromkeys(fids)), "recipe": m.get("recipe", [])})
        meals.sort(key=lambda x: MEALS.index(x["meal"]))
        days.append({"day": len(days) + 1, "meals": meals})

    slots: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for di, d in enumerate(days):
        for mi, m in enumerate(d["meals"]):
            for fid in m["foods"]:
                slots[fid].append((di, mi))

    grams: dict[tuple[int, int], dict[str, float]] = defaultdict(dict)
    auto_placed = []
    for b in basket:
        fid = b["food_id"]
        if slots.get(fid):
            parts = _distribute(b["grams"], len(slots[fid]))
            for (di, mi), g in zip(slots[fid], parts):
                grams[(di, mi)][fid] = grams[(di, mi)].get(fid, 0) + g
        elif days:
            auto_placed.append(fid)
            f = foods_by_id[fid]
            split = MEAL_SPLIT.get(fid) or GROUP_SPLIT.get(f.group, {"lunch": 1.0})
            per_day = _distribute(b["grams"], len(days))
            for di, d in enumerate(days):
                for meal, share in split.items():
                    mi = next((i for i, m in enumerate(d["meals"]) if m["meal"] == meal), 0 if d["meals"] else None)
                    if mi is not None:
                        grams[(di, mi)][fid] = grams[(di, mi)].get(fid, 0) + per_day[di] * share

    out_days = []
    for di, d in enumerate(days):
        meals = []
        for mi, m in enumerate(d["meals"]):
            ing = grams.get((di, mi), {})
            meals.append({"meal": m["meal"], "dish_en": m["dish_en"], "dish_hi": m["dish_hi"],
                          "ingredients": [{"food_id": k, "grams": round(v, 1)} for k, v in sorted(ing.items(), key=lambda x: -x[1])],
                          "recipe": m["recipe"]})
        out_days.append({"day": d["day"], "meals": meals})
    n_items = len(basket)
    stats = {"foods_placed_by_llm_pct": round(100 * (n_items - len(auto_placed)) / n_items, 1) if n_items else 0,
             "auto_placed": auto_placed, "dropped": sorted(set(dropped))}
    return {"generator": "llm", "days": out_days}, stats
