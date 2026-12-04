-- ThaliWise relational schema (SQLite for the MVP; same DDL runs on PostgreSQL/Supabase
-- with INTEGER PRIMARY KEY -> SERIAL/IDENTITY and TEXT JSON -> JSONB).

CREATE TABLE IF NOT EXISTS region (
    id          TEXT PRIMARY KEY,           -- delhi, lucknow, patna
    label_en    TEXT NOT NULL,
    label_hi    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS food (
    id          TEXT PRIMARY KEY,           -- e.g. masoor_dal
    name_en     TEXT NOT NULL,
    name_hi     TEXT NOT NULL,
    food_group  TEXT NOT NULL,              -- cereal, millet, pulse, glv, veg, root, fruit, dairy, egg, flesh, nut_seed, fat, sugar
    diet        TEXT NOT NULL CHECK (diet IN ('veg','egg','nonveg')),
    jain_ok     INTEGER NOT NULL DEFAULT 1,
    max_g_ae_day REAL NOT NULL,             -- habit upper bound
    pds_eligible INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS food_nutrient (   -- per 100 g edible portion (IFCT 2017)
    food_id     TEXT NOT NULL REFERENCES food(id),
    nutrient    TEXT NOT NULL,              -- energy, protein, fat, carbs, fibre, calcium, iron, vit_a, folate, vit_c, zinc
    amount      REAL NOT NULL,
    PRIMARY KEY (food_id, nutrient)
);

CREATE TABLE IF NOT EXISTS price (
    food_id     TEXT NOT NULL REFERENCES food(id),
    region_id   TEXT NOT NULL REFERENCES region(id),
    inr_per_kg  REAL NOT NULL,
    source      TEXT NOT NULL DEFAULT 'DoCA-derived',
    updated_on  TEXT NOT NULL,
    PRIMARY KEY (food_id, region_id)
);

CREATE TABLE IF NOT EXISTS app_user (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    phone_hash  TEXT UNIQUE,                -- SHA-256 of phone; NULL for guest
    role        TEXT NOT NULL DEFAULT 'household' CHECK (role IN ('household','counsellor')),
    language    TEXT NOT NULL DEFAULT 'hi',
    consent_at  TEXT,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS household (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id    INTEGER REFERENCES app_user(id) ON DELETE CASCADE,
    label       TEXT NOT NULL,              -- e.g. "Sunita's family" (no address stored)
    region_id   TEXT NOT NULL REFERENCES region(id),
    diet        TEXT NOT NULL CHECK (diet IN ('veg','egg','nonveg','jain')),
    weekly_budget REAL NOT NULL,
    pds_kg_rice REAL NOT NULL DEFAULT 0,
    pds_kg_wheat REAL NOT NULL DEFAULT 0,
    excluded_foods TEXT NOT NULL DEFAULT '[]',   -- JSON array of food ids
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS member (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id INTEGER NOT NULL REFERENCES household(id) ON DELETE CASCADE,
    age         INTEGER NOT NULL CHECK (age BETWEEN 1 AND 110),
    sex         TEXT NOT NULL CHECK (sex IN ('M','F')),
    activity    TEXT NOT NULL DEFAULT 'moderate',
    physiological TEXT NOT NULL DEFAULT 'none' CHECK (physiological IN ('none','pregnant','lactating'))
);

CREATE TABLE IF NOT EXISTS meal_plan (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id INTEGER REFERENCES household(id) ON DELETE CASCADE,
    status      TEXT NOT NULL,              -- optimal | guidelines_relaxed | budget_limited | infeasible
    generator   TEXT NOT NULL,              -- llm:gemini | template
    language    TEXT NOT NULL,
    cost        REAL NOT NULL,
    min_cost_adequate REAL,
    validation_passed INTEGER NOT NULL,
    llm_attempts INTEGER NOT NULL DEFAULT 0,
    days_json   TEXT NOT NULL,              -- 7-day plan (JSON)
    adequacy_json TEXT NOT NULL,            -- % of each nutrient target
    request_json TEXT NOT NULL,             -- inputs (no personal identifiers)
    timings_json TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS basket_item (
    plan_id     INTEGER NOT NULL REFERENCES meal_plan(id) ON DELETE CASCADE,
    food_id     TEXT NOT NULL REFERENCES food(id),
    grams_week  REAL NOT NULL,
    grams_pds   REAL NOT NULL DEFAULT 0,
    cost        REAL NOT NULL,
    PRIMARY KEY (plan_id, food_id)
);

CREATE INDEX IF NOT EXISTS idx_plan_household ON meal_plan(household_id);
CREATE INDEX IF NOT EXISTS idx_household_owner ON household(owner_id);
