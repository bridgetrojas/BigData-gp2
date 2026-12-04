"""
Task 3 - Crime levels from LLMs vs the real data.
Owner: Andrew Cross (C)

Both models, with and without data: Spearman, top-5 overlap, median % error, skipped/invented.
Outputs: output/t3_llm_answers.json, output/t3_comparison.csv, output/t3_metrics.txt

Run:  python -m tasks.t3_llm_check                    (second model: Gemini)
      python -m tasks.t3_llm_check --second ollama    (second model: local Ollama instead)

The four runs
-------------
                     no data attached              Task 1 averages attached as CSV
  main model         groq / openai/gpt-oss-120b    groq / openai/gpt-oss-120b
  second model       gemini (or ollama)            gemini (or ollama)

Each run gives the model San Francisco's 41 neighbourhoods and asks, as JSON, for a rating from
1 (fewest reported incidents) to 5 (most) and an estimate of reported incidents per month. The
JSON is validated in code; a reply that fails validation is retried once with the error message.

The real figure for each neighbourhood is its average monthly incidents over 2022-2024 (36
months) from the Task 1 table. Metrics per run:
  spearman            Spearman rank correlation between the LLM rating and the real average
                      (only neighbourhoods the LLM answered for; ties get average ranks)
  top5_overlap        how many of the real top 5 the LLM also put in its top 5. The LLM's top 5
                      is ordered by rating, then by its own incident estimate (ratings tie a lot)
  median_pct_error    median of |estimate - real| / real * 100 over the matched neighbourhoods
  skipped             neighbourhoods from our list the LLM did not answer for
  invented            names in the reply that are not in our list
"""
import argparse
import json
import re
import statistics
from datetime import datetime, timezone

import pandas as pd

from common import config, llm

TABLE = config.OUTPUT_DIR / "neighbourhood_month.parquet"
OUT_ANSWERS = config.OUTPUT_DIR / "t3_llm_answers.json"
OUT_COMPARISON = config.OUTPUT_DIR / "t3_comparison.csv"
OUT_METRICS = config.OUTPUT_DIR / "t3_metrics.txt"

SYSTEM_PROMPT = """You are helping evaluate what language models know about reported police incidents in San Francisco.
Answer with JSON only: no explanation, no Markdown fences.
The JSON must be an object with one key, "neighbourhoods", holding a list with exactly one entry for
each neighbourhood you are given, using the names exactly as written. Each entry has:
  "name": the neighbourhood name, copied exactly
  "rating": an integer from 1 (fewest reported incidents) to 5 (most reported incidents)
  "incidents_per_month": your estimate of the average number of police incident reports per month
                         in 2022-2024, as a number"""

ASK_NO_DATA = """Here are San Francisco's {n} Analysis Neighborhoods, the areas the San Francisco Police Department
uses when it publishes incident reports:
{names}

From what you know, rate each neighbourhood from 1 (fewest reported incidents) to 5 (most), and
estimate its average number of reported incidents per month in 2022-2024. No data is attached.
Return the JSON object described in your instructions."""

ASK_WITH_DATA = """Here are San Francisco's {n} Analysis Neighborhoods with their average number of reported police
incidents per month in 2022-2024, from the SFPD Incident Reports dataset (CSV):
{csv}
Using this data, rate each neighbourhood from 1 (fewest reported incidents) to 5 (most), and give
its average number of reported incidents per month. Return the JSON object described in your
instructions."""


# ---------------------------------------------------------------------------- real figures

def real_averages(table):
    """Average reported incidents per month for every neighbourhood, 2022-2024 (36 months)."""
    n_months = table[["year", "month"]].drop_duplicates().shape[0]
    avg = (table.groupby("neighbourhood")["total_incidents"].sum() / n_months).round(1)
    out = avg.rename("real_avg_per_month").reset_index()
    out["real_rank"] = out["real_avg_per_month"].rank(ascending=False, method="min").astype(int)
    return out.sort_values("real_rank").reset_index(drop=True)


# ---------------------------------------------------------------------------- validation

def _norm(name):
    """Compare names loosely: case, spaces, punctuation and '&' vs 'and' do not matter."""
    text = str(name).lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]+", "", text)


def validate_answer(value):
    """Check the model's JSON. Returns the list of entries; raises ValueError if it is wrong."""
    if isinstance(value, dict):
        value = value.get("neighbourhoods", value.get("neighborhoods"))
    if not isinstance(value, list) or not value:
        raise ValueError('expected {"neighbourhoods": [ ... ]} with at least one entry')
    entries = []
    for i, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"entry {i} is not an object")
        name = item.get("name")
        rating = item.get("rating")
        estimate = item.get("incidents_per_month")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"entry {i} has no name")
        try:
            rating_ok = float(rating) == int(float(rating)) and 1 <= int(float(rating)) <= 5
        except (TypeError, ValueError):
            rating_ok = False
        if not rating_ok:
            raise ValueError(f"entry {i} ({name}): rating must be an integer from 1 to 5")
        try:
            estimate = float(estimate)
        except (TypeError, ValueError):
            raise ValueError(f"entry {i} ({name}): incidents_per_month must be a number") from None
        if estimate < 0:
            raise ValueError(f"entry {i} ({name}): incidents_per_month must not be negative")
        entries.append({"name": name.strip(), "rating": int(float(rating)),
                        "incidents_per_month": estimate})
    return entries


def ask(provider, model, user_message):
    """One run: ask, validate, and retry once with the validation error. Returns a record."""
    record = {"provider": provider, "model": model, "attempts": []}
    message = user_message
    for attempt in (1, 2):
        try:
            text = llm.chat(provider, model, SYSTEM_PROMPT, message)
        except llm.LLMError as exc:
            record["attempts"].append({"attempt": attempt, "error": str(exc)})
            break
        entry = {"attempt": attempt, "raw_reply": text,
                 "answered_by": dict(llm.LAST_CALL)}
        try:
            record["answer"] = validate_answer(llm.parse_json(text))
            entry["valid"] = True
            record["attempts"].append(entry)
            break
        except ValueError as exc:
            entry.update({"valid": False, "validation_error": str(exc)})
            record["attempts"].append(entry)
            message = (f"{user_message}\n\nYour previous reply was not valid: {exc}. "
                       "Reply again with only the JSON object.")
    return record


# ---------------------------------------------------------------------------- metrics

def _ranks(values):
    """Ranks starting at 1 for the largest value; tied values share the average of their ranks."""
    order = sorted(range(len(values)), key=lambda i: -values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(xs, ys):
    """Spearman's rank correlation: the Pearson correlation of the two lists' ranks."""
    if len(xs) < 3:
        return None
    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None        # all ratings equal: the correlation is undefined
    return sxy / (sxx * syy) ** 0.5


def compare(real, entries):
    """Match the model's answer to the real figures and compute the Task 3 metrics."""
    by_norm = {_norm(e["name"]): e for e in (entries or [])}
    real_names = {_norm(n): n for n in real["neighbourhood"]}

    matched = real.copy()
    matched["llm_rating"] = [by_norm.get(_norm(n), {}).get("rating") for n in real["neighbourhood"]]
    matched["llm_estimate"] = [by_norm.get(_norm(n), {}).get("incidents_per_month")
                               for n in real["neighbourhood"]]
    have = matched.dropna(subset=["llm_rating"])

    skipped = sorted(real.loc[matched["llm_rating"].isna(), "neighbourhood"])
    invented = sorted(e["name"] for e in (entries or []) if _norm(e["name"]) not in real_names)

    llm_top5 = list(have.sort_values(["llm_rating", "llm_estimate"], ascending=False)
                        .head(5)["neighbourhood"])
    real_top5 = list(real.sort_values("real_avg_per_month", ascending=False)
                         .head(5)["neighbourhood"])

    errors = [abs(est - r) / r * 100 for est, r in
              zip(have["llm_estimate"], have["real_avg_per_month"]) if r > 0]
    rho = spearman(list(have["llm_rating"]), list(have["real_avg_per_month"]))

    metrics = {
        "answered": len(have),
        "spearman": None if rho is None else round(rho, 3),
        "top5_overlap": len(set(llm_top5) & set(real_top5)),
        "llm_top5": llm_top5,
        "real_top5": real_top5,
        "median_pct_error": round(statistics.median(errors), 1) if errors else None,
        "skipped": skipped,
        "invented": invented,
    }
    return metrics, matched


# ---------------------------------------------------------------------------- outputs

def _metrics_text(runs, real, retrieved):
    lines = ["=== Task 3: LLM crime levels vs SFPD data (San Francisco) ===",
             f"Run at {retrieved}. Real figures: average reported incidents per month, 2022-2024 "
             f"(Task 1 table), {len(real)} neighbourhoods.",
             f"Real top 5: {', '.join(real.head(5)['neighbourhood'])}", ""]
    header = f"{'run':<42}{'answered':>9}{'spearman':>10}{'top-5':>7}{'median % err':>14}"
    lines += [header, "-" * len(header)]
    for name, run in runs.items():
        m = run.get("metrics")
        if not m:
            lines.append(f"{name:<42}  no valid answer ({run['record']['attempts'][-1].get('error') or run['record']['attempts'][-1].get('validation_error')})")
            continue
        rho = "n/a" if m["spearman"] is None else f"{m['spearman']:.3f}"
        err = "n/a" if m["median_pct_error"] is None else f"{m['median_pct_error']:.1f}"
        lines.append(f"{name:<42}{m['answered']:>9}{rho:>10}{m['top5_overlap']:>5}/5{err:>14}")
    lines.append("")
    for name, run in runs.items():
        m = run.get("metrics")
        if not m:
            continue
        lines += [f"{name}:",
                  f"  LLM top 5: {', '.join(m['llm_top5'])}",
                  f"  skipped ({len(m['skipped'])}): {', '.join(m['skipped']) or 'none'}",
                  f"  invented ({len(m['invented'])}): {', '.join(m['invented']) or 'none'}"]
        if run["record"].get("backup_used"):
            lines.append("  note: Groq was unavailable; answered by the OpenRouter backup")
        if run["record"].get("long_answer_retry"):
            lines.append("  note: first reply was cut off while reasoning; asked again with a "
                         "larger length limit and low reasoning effort")
    return "\n".join(lines) + "\n"


def run_all(second="gemini", table=None, write=True):
    table = pd.read_parquet(TABLE) if table is None else table
    real = real_averages(table)
    names = sorted(real["neighbourhood"])
    no_data = ASK_NO_DATA.format(n=len(names), names="\n".join(f"- {n}" for n in names))
    with_data = ASK_WITH_DATA.format(
        n=len(names),
        csv=real.sort_values("neighbourhood")[["neighbourhood", "real_avg_per_month"]]
                .rename(columns={"real_avg_per_month": "avg_incidents_per_month"})
                .to_csv(index=False))

    models = {"main": (config.MAIN_PROVIDER, config.MAIN_MODEL),
              "second": (second, llm.GEMINI_MODEL if second == "gemini" else llm.OLLAMA_MODEL)}
    runs = {}
    for who, (provider, model) in models.items():
        for mode, message in (("no_data", no_data), ("with_data", with_data)):
            name = f"{who} {provider}/{model.split('/')[-1]} {mode}"
            print(f"asking {name} ...", flush=True)
            record = ask(provider, model, message)
            record["mode"] = mode
            record["backup_used"] = any(a.get("answered_by", {}).get("backup_used")
                                        for a in record["attempts"])
            record["long_answer_retry"] = any(a.get("answered_by", {}).get("long_answer_retry")
                                              for a in record["attempts"])
            run = {"record": record}
            if "answer" in record:
                run["metrics"], run["matched"] = compare(real, record["answer"])
                record["metrics"] = run["metrics"]
            runs[name] = run

    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if write:
        config.OUTPUT_DIR.mkdir(exist_ok=True)
        OUT_ANSWERS.write_text(json.dumps(
            {"run_at": retrieved, "system_prompt": SYSTEM_PROMPT,
             "prompts": {"no_data": no_data, "with_data": with_data},
             "runs": {k: v["record"] for k, v in runs.items()}}, indent=2), encoding="utf-8")

        comparison = real.copy()
        for name, run in runs.items():
            short = name.replace(" ", "_").replace("/", "_").replace(".", "-")
            if "matched" not in run:
                continue
            m = run["matched"]
            comparison[f"{short}_rating"] = m["llm_rating"].astype("Int64")
            comparison[f"{short}_estimate"] = m["llm_estimate"].round(1)
            comparison[f"{short}_pct_error"] = ((m["llm_estimate"] - m["real_avg_per_month"]).abs()
                                                / m["real_avg_per_month"] * 100).round(1)
        comparison.to_csv(OUT_COMPARISON, index=False)
        OUT_METRICS.write_text(_metrics_text(runs, real, retrieved), encoding="utf-8")
    return runs, real


def main():
    parser = argparse.ArgumentParser(description="Task 3: LLM crime levels vs the real data")
    parser.add_argument("--second", choices=["gemini", "ollama"], default="gemini",
                        help="the second model (default: gemini)")
    args = parser.parse_args()
    run_all(second=args.second)
    print(OUT_METRICS.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
