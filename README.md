# SafeStay: LLM-Assisted Trip Planner (San Francisco)

CS4371 Group Project 2 &middot; **Group 44** &middot; City: **San Francisco** &middot; Due **Dec 5, 2026, 11:59 pm**

SafeStay helps a traveler plan a stay in San Francisco. It combines SFPD incident reports (processed with Spark),
live hotel prices (Xotelo), temperatures from Homework 2/4, OpenStreetMap attractions, and an LLM
(`openai/gpt-oss-120b` on Groq) behind a Streamlit web app.

## Team and ownership

| Member | Name | Owns | Files |
|---|---|---|---|
| A | Bridget Rojas | Task 1 Spark pipeline, Task 6 best month, Responsible Use | `tasks/t1_*.py`, `tasks/t6_best_month.py` |
| B | Akshay Arora | Task 4 hotels, Task 8 places, geometry | `tasks/t4_hotels.py`, `tasks/t8_places.py`, `common/geo.py` |
| C | Andrew Cross | Task 2 outlook, Task 3 LLM vs data, LLM client | `tasks/t2_outlook.py`, `tasks/t3_llm_check.py`, `common/llm.py`, `common/numcheck.py` |
| D | Zina Assali | Task 5 web app, Task 7 evaluation, cache/config, report assembly, demo | `app.py`, `tasks/t5_assistant.py`, `tasks/t7_evaluate.py`, `common/config.py`, `common/cache.py` |

Everyone must understand **all** of the code: the TAs question each member about every part.

## Repository layout

```
app.py              Streamlit web app (streamlit run app.py)
common/             shared helpers: config, cache, llm, numcheck, geo
tasks/              one module per task (t1 ... t8)
data/               city_temperature.csv, SF boundary GeoJSON; raw/ and clean/ are gitignored
cache/              saved API responses (committed, shared)
output/             every deliverable file from Tasks 1-8
eval/               Task 7 test requests with hand labels
report/             final report PDF and figures
ai_transcripts/     full AI chat transcripts as PDFs
```

## How we work in git

1. Clone once: `git clone https://github.com/bridgetrojas/BigData-gp2.git`
2. Make a branch for your work: `git switch -c <yourname>/<task>` (e.g. `akshay/t4-hotels`)
3. Commit often, then push: `git push -u origin <yourname>/<task>`
4. Open a Pull Request into `main` on GitHub. Someone else glances at it, then merge.
5. Before starting new work: `git switch main` then `git pull`.

Never commit `.env` or an API key. Only edit files you own unless you agree with the owner first;
shared files (`README.md`, `requirements.txt`) are fine to add to.

## Setup

PySpark does not support Python 3.14 yet. Use Python 3.12 or 3.13, and Java 17 or 21 for Spark.

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # then fill in your own keys in .env
```

Copy `city_temperature.csv` from the course dataset zip into `data/`.

### Environment variables (`.env`)

| Variable | Used by | Get it from |
|---|---|---|
| `SOCRATA_APP_TOKEN` | Task 1 | data.sf.gov, Developer Settings |
| `GROQ_API_KEY` | Tasks 2, 3, 5, 8 | console.groq.com |
| `GEMINI_API_KEY` | Task 3 (second model) | Google AI Studio |
| `GEMINI_MODEL`, `OLLAMA_MODEL` | optional: Task 3 second model name (defaults `gemini-3.5-flash`, `llama3.2`) | - |
| `OPENROUTER_MODEL` | optional: free backup model used when Groq fails (default `nvidia/nemotron-3-ultra-550b-a55b:free`) | - |
| `OPENROUTER_API_KEY` | backup only | openrouter.ai |
| `SERPAPI_KEY` | Task 4 backup | serpapi.com |

## How to run

Run everything from the repo root. Each owner fills in their rows.

| Step | Command | Produces |
|---|---|---|
| Task 1 ingest | `python -m tasks.t1_ingest` | `data/raw/*.parquet` (not submitted) |
| Task 1 clean | `python -m tasks.t1_clean` | `output/neighbourhood_month.parquet`, `output/t1_summary.txt` |
| Task 6 | `python -m tasks.t6_best_month` | `output/t6_best_months.csv` |
| Task 2 | `python -m tasks.t2_outlook` (July and December; `--months 3 7` for others) | `output/t2_outlook_<month>.csv`, `output/t2_summary_<month>.md` |
| Task 3 | `python -m tasks.t3_llm_check` (second model Gemini; `--second ollama` for a local model) | `output/t3_llm_answers.json`, `output/t3_comparison.csv`, `output/t3_metrics.txt` |
| Task 4 | `python -m tasks.t4_hotels` | _TODO (Akshay)_ |
| Task 8 | `python -m tasks.t8_places` | _TODO (Akshay)_ |
| Task 5 (command line) | `python -m tasks.t5_assistant` | chat in the terminal (optional; the web app is the demo) |
| Task 7 | `python -m tasks.t7_evaluate` | `output/t7_evaluation.csv`, `output/t7_results.md` |
| Task 7 (cheap check) | `python -m tasks.t7_evaluate --parse-only` | extraction only, 1 LLM call per message |
| Web app | `streamlit run app.py` | opens http://localhost:8501 |

### Web app (Task 5)

`streamlit run app.py` opens two pages:

- **Chat**: type a request. The assistant asks a follow-up question when a detail it needs is missing
  (check-in date, nights, guests, nightly budget, or month), and declines other cities and topics.
  The sidebar shows the details collected so far. **New conversation** clears them.
  **Save transcript** appends the current conversation to `output/t5_transcripts.md`.
- **Map**: pick a month and a nightly budget. Blue dots are Task 4 hotels within budget and red dots
  are Task 8 attractions. The top 10 places and top 5 neighbourhoods are listed below the map.

Every answer lists its sources, and hotel prices show whether they are live or cached, and how old.

Sidebar switches for the demo:
- **Live hotel prices** on: calls Xotelo now. Off (default): reuses cached prices.
- **Offline (cache only)**: uses only saved API responses, in case the Wi-Fi or a service is down.
  The same switch works from the shell: `SAFESTAY_OFFLINE=1 streamlit run app.py`.

How the pieces connect: `app.py` only draws pages. `tasks/t5_assistant.py` parses each message
with the LLM, validates and merges the fields in code, then calls `t2_outlook`, `t4_hotels`,
`t6` output and `t8_places`. It sends only their results to the LLM and runs `common/numcheck`
on the reply. Every HTTP call goes through `common/cache.py`, which saves each response under
`cache/<service>/` with its retrieval time and waits 1 second between calls to the same host.

### Demo checklist (D)

1. Clone `main` into a fresh folder, copy in `cache/` and `.env`, `pip install -r requirements.txt`.
2. `streamlit run app.py`, then walk the scripted order: Task 2 outlook for a month, then a hotel
   search (live, then the same request from cache), nearby hotels, Task 6 and a Task 3 comparison,
   then the Task 8 map.
3. Try a request with a missing field ("Book me something nice in San Francisco") and Miami.

## Data sources

| Source | Used for | Notes |
|---|---|---|
| SFPD Incident Reports, Socrata `wg3w-h783` | Task 1 | neighbourhood field `analysis_neighborhood` |
| SF Analysis Neighborhoods, Socrata `j2bu-swwd` | Tasks 4, 8 | GeoJSON boundaries |
| Xotelo (location key `g60713`) | Task 4 | primary hotel prices; SerpApi as backup |
| OpenStreetMap Overpass API | Task 8 | &copy; OpenStreetMap contributors (ODbL) |
| `city_temperature.csv` | Task 6 | from Homework 2 / 4 |

## Submission

One ZIP named `Group44-SanFrancisco-GP2.zip`: source and README, `cache/` (if under 200 MB), everything in
`output/`, the report PDF with the AI use appendix, and `ai_transcripts/`. No API keys, no raw incident data.
