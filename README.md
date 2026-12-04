# ThaliWise – budget meal planner (CSET400C Capstone, Group G401)

Budget-constrained, ICMR-NIN-based meal planner for low-income Indian households.
"The optimiser decides, the LLM explains, the validator checks."

## Run
```bash
cd backend
python -m venv .venv && .venv/Scripts/activate      # Windows (source .venv/bin/activate on Linux/macOS)
pip install -r requirements.txt
cd ../frontend && npm install && npm run build && cd ../backend
uvicorn app.main:app --port 8000                     # app: http://127.0.0.1:8000   API docs: /docs
```
Optional LLM: copy `backend/.env.example` to `backend/.env` and set `GROQ_API_KEY` (default model
`openai/gpt-oss-120b`; `GEMINI_API_KEY` also works). In the default `LLM_MODE=assign` the LLM only picks dishes
and which basket foods go into each meal; code computes the grams. Without a key, or once the Groq free-tier
daily quota (200k tokens) is used up, plans fall back to the template writer in about 2 s and are still validated.

## Test and evaluate
```bash
cd backend && pytest --cov=app          # 35 backend tests (always offline), 90% coverage
cd frontend && npm test                 # 6 frontend tests
cd backend && python -m eval.evaluate   # 720-scenario evaluation (+ live LLM evaluation if a key is set)
python eval/charts.py <out_dir>         # report charts
python ../scripts/screenshots.py <out>  # demo screenshots (server must be running)
```

## Layout
- `backend/app/` – targets (ICMR-NIN RDA), foods (IFCT data, regional prices), optimiser (PuLP/HiGHS, 4-stage),
  planner (template plans), llm (Groq/Gemini adapter), validator, service (pipeline), db + schema.sql, main (FastAPI)
- `backend/tests/` – pytest suite (TC01–TC32)
- `backend/eval/` – evaluation harness and results
- `frontend/src/` – React PWA (Hindi/English)

Data note: nutrient values are rounded IFCT 2017 figures; prices are approximations derived from DoCA ranges.

## Dataset
`backend/app/data/foods.csv` – 44 foods × 11 nutrients per 100 g (rounded IFCT 2017 values) with Delhi-NCR base prices;
Lucknow and Patna prices use food-group multipliers in `foods.py`. RDA tables (ICMR-NIN 2020) are in `targets.py`.
Evaluation outputs (720-scenario matrix, live LLM evaluation) are in `backend/eval/results/`.

Runs locally only. Not medical advice.
