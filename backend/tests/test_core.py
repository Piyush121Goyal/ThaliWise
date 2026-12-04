"""Unit + integration tests for ThaliWise (pytest). Test IDs match the Milestone-2 report."""
import copy
import os

os.environ.setdefault("THALIWISE_DB", ":memory:")
# Tests never call a real LLM: blank keys win over backend/.env (the loader uses setdefault).
os.environ["GROQ_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app import llm
from app.foods import filter_by_diet, load_foods
from app.main import app
from app.optimiser import optimise
from app.planner import template_plan
from app.service import generate, swap_meal
from app.targets import Member, household_weekly_targets, member_daily_targets
from app.validator import validate_plan

FAMILY5 = [{"age": 35, "sex": "M"}, {"age": 32, "sex": "F"}, {"age": 14, "sex": "F"},
           {"age": 8, "sex": "M"}, {"age": 62, "sex": "F"}]


def req(**kw):
    base = {"members": FAMILY5, "budget": 2500, "region": "delhi", "diet": "veg", "use_llm": False}
    base.update(kw)
    return base


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


# ---------- Profile engine (FR3)
def test_tc01_adult_woman_rda():
    t = member_daily_targets(Member(30, "F", "moderate"))
    assert t["energy"] == 2130 and t["iron"] == 29 and t["protein"] == pytest.approx(45.7)


def test_tc02_pregnancy_adds_needs():
    base = member_daily_targets(Member(26, "F", "moderate"))
    preg = member_daily_targets(Member(26, "F", "moderate", "pregnant"))
    assert preg["energy"] == base["energy"] + 350
    assert preg["folate"] == 570 and preg["protein"] > base["protein"]


def test_tc03_child_and_household_aggregation():
    t = household_weekly_targets([Member(2, "M"), Member(30, "F")])
    assert t["energy"] == (1110 + 2130) * 7


def test_tc04_infant_rejected():
    with pytest.raises(ValueError):
        member_daily_targets(Member(0, "F"))


# ---------- Optimiser (FR5, FR6, FR15)
def _opt(budget, diet="veg", pds=None):
    members = [Member(**m) for m in FAMILY5]
    from app.targets import adult_equivalents
    foods = filter_by_diet(load_foods("delhi"), diet)
    return optimise(foods, household_weekly_targets(members), adult_equivalents(members), budget, pds)


def test_tc05_optimal_meets_all_targets():
    r = _opt(2500)
    assert r.status == "optimal"
    assert all(v >= 99.0 for v in r.adequacy.values()), r.adequacy   # rounding to 10 g allowed
    assert r.cost <= 2500


def test_tc06_least_cost_is_minimal():
    """Adding budget beyond the optimum must not change the cost (LP is cost-minimising)."""
    assert abs(_opt(2500).cost - _opt(5000).cost) < 1.0


def test_tc07_relaxed_mode_keeps_nutrients():
    r = _opt(1300)
    assert r.status == "guidelines_relaxed"
    assert min(r.adequacy.values()) >= 99.0 and r.cost <= 1300


def test_tc08_budget_limited_goal_mode():
    r = _opt(900)
    assert r.status == "budget_limited"
    assert r.cost <= 905 and r.shortfall > 0
    assert r.adequacy["energy"] < 100


def test_tc09_pds_reduces_cost():
    full = _opt(5000).min_cost_adequate
    with_pds = _opt(5000, pds={"rice": 3.0, "atta": 2.8}).min_cost_adequate
    assert with_pds < full * 0.95


def test_tc10_safety_caps_respected():
    r = _opt(2500)
    assert 9 * r.intake["fat"] <= 0.30 * r.intake["energy"] * 1.02
    sugar_kcal = sum(i.grams * 3.98 for i in r.items if i.food_id == "sugar") + \
        sum(i.grams * 3.83 for i in r.items if i.food_id == "jaggery")
    assert sugar_kcal <= 0.05 * r.intake["energy"] * 1.02


@pytest.mark.parametrize("diet,forbidden", [("veg", {"egg", "chicken", "fish"}),
                                            ("egg", {"chicken", "fish"}),
                                            ("jain", {"egg", "chicken", "fish", "potato", "onion", "carrot", "sweet_potato"})])
def test_tc11_diet_type_hard_constraint(diet, forbidden):
    ids = {i.food_id for i in _opt(2500, diet).items}
    assert not ids & forbidden


def test_tc12_solver_speed_under_2s():
    r = _opt(900)
    assert r.solve_ms < 2000


# ---------- Template planner + validator (FR7, FR8)
def _plan_and_basket():
    d = generate(req())
    by_id = {f.id: f for f in load_foods("delhi")}
    return d, by_id


def test_tc13_template_plan_passes_validator():
    d, _ = _plan_and_basket()
    assert d["validation"]["passed"], d["validation"]["issues"]
    assert len(d["plan"]["days"]) == 7
    assert all(len(day["meals"]) >= 3 for day in d["plan"]["days"])


def test_tc14_validator_rejects_quantity_drift():
    d, by_id = _plan_and_basket()
    bad = copy.deepcopy(d["plan"])
    for day in bad["days"]:
        for m in day["meals"]:
            for ing in m["ingredients"]:
                if ing["food_id"] in ("atta", "bajra"):
                    ing["grams"] *= 0.7
    v = validate_plan(bad, d["basket"], by_id, {b["food_id"] for b in d["basket"]})
    assert not v["passed"] and not v["checks"]["nutrient_drift"]


def test_tc15_validator_rejects_invented_food():
    d, by_id = _plan_and_basket()
    bad = copy.deepcopy(d["plan"])
    bad["days"][0]["meals"][0]["ingredients"].append({"food_id": "paneer", "grams": 200})
    v = validate_plan(bad, d["basket"], by_id, {b["food_id"] for b in d["basket"]})
    assert not v["checks"]["known_foods"]


def test_tc16_validator_rejects_diet_violation():
    d, by_id = _plan_and_basket()
    bad = copy.deepcopy(d["plan"])
    bad["days"][0]["meals"][0]["ingredients"].append({"food_id": "chicken", "grams": 100})
    v = validate_plan(bad, d["basket"], by_id, {b["food_id"] for b in d["basket"]})
    assert not v["checks"]["diet_compliant"]


def test_tc17_validator_rejects_missing_day():
    d, by_id = _plan_and_basket()
    bad = copy.deepcopy(d["plan"])
    bad["days"] = bad["days"][:6]
    v = validate_plan(bad, d["basket"], by_id, {b["food_id"] for b in d["basket"]})
    assert not v["checks"]["seven_days"]


def test_tc18_llm_failure_falls_back_to_template(monkeypatch):
    monkeypatch.setattr(llm, "available_provider", lambda: "gemini")
    def boom(prompt):
        raise llm.LLMError("Gemini HTTP 503: unavailable")
    monkeypatch.setattr(llm, "complete_json", lambda p: boom(p))
    d = generate(req(use_llm=True))
    assert d["generator"] == "template" and d["validation"]["passed"]
    assert d["llm_attempts"] == 3


def test_tc19_llm_bad_plan_is_regenerated_then_fallback(monkeypatch):
    monkeypatch.setattr(llm, "available_provider", lambda: "gemini")
    calls = {"n": 0}
    def fake(prompt):
        calls["n"] += 1
        return {"days": [{"day": 1, "meals": [{"meal": "lunch", "ingredients": [{"food_id": "rice", "grams": 100}]}]}]}, "gemini", 10.0
    monkeypatch.setattr(llm, "complete_json", fake)
    d = generate(req(use_llm=True))
    assert calls["n"] == 3 and d["generator"] == "template"
    assert "PREVIOUS ATTEMPT FAILED" not in llm.build_plan_prompt(["rice: 1 g"], "Delhi", "veg")


def test_tc20_llm_valid_plan_accepted(monkeypatch):
    base = generate(req())
    monkeypatch.setattr(llm, "available_provider", lambda: "gemini")
    monkeypatch.setattr(llm, "complete_json", lambda p: (copy.deepcopy(base["plan"]), "gemini", 5.0))
    d = generate(req(use_llm=True))
    assert d["generator"] == "llm:gemini" and d["llm_attempts"] == 1


def test_tc21_dish_swap_preserves_totals():
    d, by_id = _plan_and_basket()
    days = swap_meal(copy.deepcopy(d["plan"]["days"]), 1, "dinner")
    v = validate_plan({"days": days}, d["basket"], by_id, {b["food_id"] for b in d["basket"]})
    assert v["passed"]


def test_tc22_shopping_list_cost_matches():
    d = generate(req(pds_rice_kg=3, pds_wheat_kg=2.8))
    assert abs(sum(r["cost"] for r in d["shopping_list"]) - d["cost"]) < 0.5
    assert any(r["pds_kg"] > 0 for r in d["shopping_list"])


# ---------- API (FR1-FR12, NFR5)
def test_tc23_api_plan_roundtrip(client):
    r = client.post("/api/plan", json=req(language="en"))
    assert r.status_code == 200
    body = r.json()
    assert body["plan_id"] and "not medical advice" in body["disclaimer"]
    r2 = client.get(f"/api/plan/{body['plan_id']}")
    assert r2.status_code == 200 and len(r2.json()["plan"]["days"]) == 7


def test_tc24_api_input_validation(client):
    assert client.post("/api/plan", json=req(budget=-5)).status_code == 422
    assert client.post("/api/plan", json=req(region="mars")).status_code == 422
    assert client.post("/api/plan", json=req(members=[{"age": 200, "sex": "F"}])).status_code == 422


def test_tc25_counsellor_mode_and_erasure(client):
    h = client.post("/api/households", json={"label": "Family A", "members": FAMILY5, "budget": 1200}).json()
    assert any(x["id"] == h["id"] for x in client.get("/api/households").json())
    assert client.delete(f"/api/households/{h['id']}").status_code == 200
    assert client.get(f"/api/households/{h['id']}").status_code == 404


def test_tc26_no_personal_data_in_llm_prompt(monkeypatch):
    """The prompt actually sent to the LLM must not contain ages, sex, pregnancy or budget."""
    sent = []
    monkeypatch.setattr(llm, "available_provider", lambda: "gemini")
    def capture(p):
        sent.append(p)
        raise llm.LLMError("Gemini HTTP 503")
    monkeypatch.setattr(llm, "complete_json", capture)
    generate(req(use_llm=True, budget=2347, label="Sunita",
                 members=[{"age": 27, "sex": "F", "physiological": "pregnant"}, {"age": 31, "sex": "M"}]))
    assert sent
    for p in sent:
        low = p.lower()
        assert "pregnan" not in low and "sunita" not in low and "2347" not in p
        assert " 27 " not in p and " 31 " not in p


def test_tc27_regional_prices_differ():
    d = {f.id: f.price_kg for f in load_foods("delhi")}
    p = {f.id: f.price_kg for f in load_foods("patna")}
    assert p["palak"] < d["palak"]


def test_tc28_price_override_used():
    foods = {f.id: f for f in load_foods("delhi", {"atta": 30})}
    assert foods["atta"].price_kg == 30


def test_tc29_extreme_low_budget_still_returns_plan():
    """A single heavy worker on INR 20/day cannot afford habit minimums: best-effort plan, never empty."""
    from app.targets import adult_equivalents
    mem = [Member(25, "M", "heavy")]
    foods = filter_by_diet(load_foods("delhi"), "veg")
    r = optimise(foods, household_weekly_targets(mem), adult_equivalents(mem), 140)
    assert r.status == "budget_limited" and r.items and r.cost <= 142
    assert "habit_minimums" in r.guidelines_relaxed


def test_tc30_assignment_allocation_is_exact_and_safe():
    """LLM assigns foods to meals (no grams); code splits grams exactly; foreign foods are dropped."""
    from app.planner import allocate_assignment
    d, by_id = _plan_and_basket()
    allowed = {b["food_id"] for b in d["basket"]}
    ids = sorted(allowed)
    assign = {"days": [{"day": k + 1, "meals": [
        {"meal": "breakfast", "dish_en": "A", "dish_hi": "अ", "foods": ids[: len(ids) // 2] + ["chicken", "salt"]},
        {"meal": "lunch", "dish_en": "B", "dish_hi": "ब", "foods": ids[len(ids) // 2:]},
        {"meal": "dinner", "dish_en": "C", "dish_hi": "स", "foods": ids[:3]}]} for k in range(7)]}
    plan, stats = allocate_assignment(assign, d["basket"], by_id, allowed)
    v = validate_plan(plan, d["basket"], by_id, allowed)
    assert v["passed"], v["issues"]
    assert stats["foods_placed_by_llm_pct"] == 100.0 and set(stats["dropped"]) == {"chicken", "salt"}


def test_tc31_forgotten_foods_are_auto_placed():
    from app.planner import allocate_assignment
    d, by_id = _plan_and_basket()
    allowed = {b["food_id"] for b in d["basket"]}
    first = d["basket"][0]["food_id"]
    assign = {"days": [{"day": k + 1, "meals": [{"meal": m, "dish_en": m, "dish_hi": m, "foods": [first]}
                                                for m in ("breakfast", "lunch", "snack", "dinner")]} for k in range(7)]}
    plan, stats = allocate_assignment(assign, d["basket"], by_id, allowed)
    assert validate_plan(plan, d["basket"], by_id, allowed)["passed"]
    assert stats["foods_placed_by_llm_pct"] < 100 and len(stats["auto_placed"]) == len(d["basket"]) - 1


def test_tc32_daily_quota_falls_back_fast(monkeypatch):
    """Groq daily token quota used up -> no minutes of retry-waiting; one call, then template plan."""
    import time as _time
    calls = []

    class Resp:
        status_code = 429
        headers = {"retry-after": "9"}
        text = '{"error":{"message":"Rate limit reached ... on tokens per day (TPD): Limit 200000, Used 199927"}}'

    def fake_post(*a, **kw):
        calls.append(1)
        return Resp()

    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(llm.httpx, "post", fake_post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: pytest.fail("must not sleep on a daily-quota 429"))
    t0 = _time.perf_counter()
    out = generate(req(use_llm=True))
    assert _time.perf_counter() - t0 < 5
    assert len(calls) == 1 and out["llm_attempts"] == 1
    assert out["generator"] == "template" and out["validation"]["passed"]
    assert llm.QUOTA_MSG in out["llm_log"][0]["issues"][0]


def test_tc33_nonveg_diet_gets_eggs_and_meat_veg_gets_none():
    """Least-cost LP alone never buys eggs/meat (pulses are cheaper per nutrient), so an egg or
    non-veg household used to get an all-veg plan. Habit minimums now put them in the basket."""
    def flesh_egg(diet):
        out = generate(req(diet=diet, budget=1600), use_llm=False)
        assert out["validation"]["passed"]
        groups = {out["foods"][b["food_id"]]["group"] for b in out["basket"]}
        dishes = [i["food_id"] for d in out["plan"]["days"] for m in d["meals"] for i in m["ingredients"]]
        return groups & {"egg", "flesh"}, dishes
    g, dishes = flesh_egg("nonveg")
    assert g == {"egg", "flesh"} and any(f in dishes for f in ("chicken", "fish"))
    assert flesh_egg("egg")[0] == {"egg"}
    assert flesh_egg("veg")[0] == set()
