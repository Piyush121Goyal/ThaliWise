"""SQLite persistence (MVP). Same schema targets PostgreSQL/Supabase in production."""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from pathlib import Path

from .foods import NUMERIC, REGIONS, load_foods

DB_PATH = Path(os.getenv("THALIWISE_DB", Path(__file__).parent.parent / "thaliwise.db"))
SCHEMA = Path(__file__).parent / "schema.sql"


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(str(path or DB_PATH), check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    today = dt.date.today().isoformat()
    for rid, r in REGIONS.items():
        con.execute("INSERT OR REPLACE INTO region VALUES (?,?,?)", (rid, r["label_en"], r["label_hi"]))
    for f in load_foods("delhi"):
        con.execute("INSERT OR REPLACE INTO food VALUES (?,?,?,?,?,?,?,?)",
                    (f.id, f.name_en, f.name_hi, f.group, f.diet, int(f.jain_ok), f.max_g, int(f.pds)))
        for n in NUMERIC:
            con.execute("INSERT OR REPLACE INTO food_nutrient VALUES (?,?,?)", (f.id, n, f.nutrients[n]))
    for rid in REGIONS:
        for f in load_foods(rid):
            con.execute("INSERT OR REPLACE INTO price VALUES (?,?,?,?,?)",
                        (f.id, rid, f.price_kg, "DoCA-derived", today))
    con.commit()


def save_household(con, data: dict) -> int:
    cur = con.execute(
        "INSERT INTO household (label, region_id, diet, weekly_budget, pds_kg_rice, pds_kg_wheat, excluded_foods)"
        " VALUES (?,?,?,?,?,?,?)",
        (data.get("label") or "Household", data["region"], data["diet"], data["budget"],
         data.get("pds_rice_kg", 0), data.get("pds_wheat_kg", 0), json.dumps(data.get("exclude", []))))
    hid = cur.lastrowid
    for m in data["members"]:
        con.execute("INSERT INTO member (household_id, age, sex, activity, physiological) VALUES (?,?,?,?,?)",
                    (hid, m["age"], m["sex"], m.get("activity", "moderate"), m.get("physiological", "none")))
    con.commit()
    return hid


def list_households(con) -> list[dict]:
    rows = con.execute("SELECT h.*, (SELECT COUNT(*) FROM member m WHERE m.household_id=h.id) AS n_members,"
                       " (SELECT MAX(id) FROM meal_plan p WHERE p.household_id=h.id) AS last_plan_id"
                       " FROM household h ORDER BY h.id DESC").fetchall()
    return [dict(r) for r in rows]


def get_household(con, hid: int) -> dict | None:
    h = con.execute("SELECT * FROM household WHERE id=?", (hid,)).fetchone()
    if not h:
        return None
    d = dict(h)
    d["members"] = [dict(r) for r in con.execute("SELECT age, sex, activity, physiological FROM member WHERE household_id=?", (hid,))]
    d["exclude"] = json.loads(d.pop("excluded_foods"))
    return d


def delete_household(con, hid: int) -> bool:
    cur = con.execute("DELETE FROM household WHERE id=?", (hid,))
    con.commit()
    return cur.rowcount > 0


def save_plan(con, household_id: int | None, result: dict, request: dict) -> int:
    cur = con.execute(
        "INSERT INTO meal_plan (household_id, status, generator, language, cost, min_cost_adequate,"
        " validation_passed, llm_attempts, days_json, adequacy_json, request_json, timings_json)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (household_id, result["status"], result["generator"], result["language"], result["cost"],
         result["min_cost_adequate"], int(result["validation"]["passed"]), result["llm_attempts"],
         json.dumps(result["plan"]["days"], ensure_ascii=False), json.dumps(result["adequacy"]),
         json.dumps(request, ensure_ascii=False), json.dumps(result["timings_ms"])))
    pid = cur.lastrowid
    for b in result["basket"]:
        con.execute("INSERT INTO basket_item VALUES (?,?,?,?,?)",
                    (pid, b["food_id"], b["grams"], b["grams_pds"], b["cost"]))
    con.commit()
    return pid


def get_plan_row(con, pid: int) -> dict | None:
    r = con.execute("SELECT * FROM meal_plan WHERE id=?", (pid,)).fetchone()
    return dict(r) if r else None
