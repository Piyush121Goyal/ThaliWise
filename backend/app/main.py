"""ThaliWise API (FastAPI)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import db, llm
from .foods import REGIONS, load_foods
from .service import generate, swap_meal
from .targets import Member, member_daily_targets

app = FastAPI(title="ThaliWise API", version="0.2.0",
              description="Budget-constrained, ICMR-NIN-based household meal planner.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

con = db.connect()
db.init_db(con)

DISCLAIMER = ("ThaliWise gives general nutrition guidance based on ICMR-NIN guidelines. It is not medical "
              "advice. People with diabetes, kidney disease or other conditions should consult a doctor.")


class MemberIn(BaseModel):
    age: int = Field(ge=1, le=110)
    sex: Literal["M", "F"]
    activity: Literal["sedentary", "moderate", "heavy"] = "moderate"
    physiological: Literal["none", "pregnant", "lactating"] = "none"


class PlanRequest(BaseModel):
    members: list[MemberIn] = Field(min_length=1, max_length=15)
    budget: float = Field(gt=0, le=50000, description="Weekly food budget in INR")
    region: str = "delhi"
    diet: Literal["veg", "egg", "nonveg", "jain"] = "veg"
    language: Literal["hi", "en"] = "hi"
    exclude: list[str] = []
    pds_rice_kg: float = Field(0, ge=0, le=50, description="Free PDS rice per week (kg)")
    pds_wheat_kg: float = Field(0, ge=0, le=50, description="Free PDS wheat per week (kg)")
    price_overrides: dict[str, float] = {}
    use_llm: bool = True
    household_id: int | None = None
    save: bool = True

    @field_validator("region")
    @classmethod
    def _region(cls, v):
        if v not in REGIONS:
            raise ValueError(f"region must be one of {list(REGIONS)}")
        return v


class HouseholdIn(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    members: list[MemberIn] = Field(min_length=1, max_length=15)
    budget: float = Field(gt=0, le=50000)
    region: str = "delhi"
    diet: Literal["veg", "egg", "nonveg", "jain"] = "veg"
    exclude: list[str] = []
    pds_rice_kg: float = 0
    pds_wheat_kg: float = 0


class SwapIn(BaseModel):
    day: int = Field(ge=1, le=7)
    meal: Literal["breakfast", "lunch", "snack", "dinner"]


@app.get("/api/health")
def health():
    return {"status": "ok", "llm_provider": llm.available_provider(), "version": app.version}


@app.get("/api/regions")
def regions():
    return [{"id": k, "label_en": v["label_en"], "label_hi": v["label_hi"]} for k, v in REGIONS.items()]


@app.get("/api/foods")
def foods(region: str = "delhi"):
    if region not in REGIONS:
        raise HTTPException(400, "Unknown region")
    return [{"id": f.id, "name_en": f.name_en, "name_hi": f.name_hi, "group": f.group, "diet": f.diet,
             "price_per_kg": f.price_kg, "per_100g": f.nutrients} for f in load_foods(region)]


@app.post("/api/targets")
def targets(members: list[MemberIn]):
    out = []
    for m in members:
        out.append({"member": m.model_dump(), "daily": member_daily_targets(Member(**m.model_dump()))})
    return out


@app.post("/api/plan")
def create_plan(req: PlanRequest):
    data = req.model_dump()
    result = generate(data)
    if "error" in result:
        raise HTTPException(422, result)
    result["disclaimer"] = DISCLAIMER
    if req.save:
        anon = {k: v for k, v in data.items() if k not in ("save",)}
        result["plan_id"] = db.save_plan(con, req.household_id, result, anon)
    return result


@app.get("/api/plan/{plan_id}")
def get_plan(plan_id: int):
    row = db.get_plan_row(con, plan_id)
    if not row:
        raise HTTPException(404, "Plan not found")
    req = json.loads(row["request_json"])
    result = generate({**req, "use_llm": False})
    result["plan"]["days"] = json.loads(row["days_json"])
    result["generator"] = row["generator"]
    result["plan_id"] = plan_id
    result["disclaimer"] = DISCLAIMER
    return result


@app.post("/api/plan/{plan_id}/swap")
def swap(plan_id: int, body: SwapIn):
    row = db.get_plan_row(con, plan_id)
    if not row:
        raise HTTPException(404, "Plan not found")
    days = json.loads(row["days_json"])
    try:
        days = swap_meal(days, body.day, body.meal)
    except ValueError as e:
        raise HTTPException(409, str(e))
    con.execute("UPDATE meal_plan SET days_json=? WHERE id=?", (json.dumps(days, ensure_ascii=False), plan_id))
    con.commit()
    return {"plan_id": plan_id, "days": days}


@app.post("/api/households")
def add_household(h: HouseholdIn):
    hid = db.save_household(con, h.model_dump())
    return {"id": hid}


@app.get("/api/households")
def households():
    return db.list_households(con)


@app.get("/api/households/{hid}")
def household(hid: int):
    h = db.get_household(con, hid)
    if not h:
        raise HTTPException(404, "Household not found")
    return h


@app.delete("/api/households/{hid}")
def remove_household(hid: int):
    """Right to erasure (DPDP Act 2023): deletes household, members and plans."""
    if not db.delete_household(con, hid):
        raise HTTPException(404, "Household not found")
    return {"deleted": hid}


# Serve the built PWA (frontend/dist) from the same origin when present
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
