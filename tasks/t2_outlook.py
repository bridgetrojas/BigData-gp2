"""
Task 2 - Monthly neighbourhood outlook.
Owner: Andrew Cross (C)

Contract: outlook(month) -> (DataFrame of 15 rows, summary_md | None)
Outputs (at least 2 months): output/t2_outlook_<month>.csv, output/t2_summary_<month>.md

Run:  python -m tasks.t2_outlook                  (July and December)
      python -m tasks.t2_outlook --months 3 7 12  (any months, as numbers or names)

What it computes, for the chosen month, from the Task 1 table (one row per neighbourhood,
year and month, 2022-2024):
  avg_incidents     average incidents in that month over the three years
  share_pct         that average as a percentage of the whole city's average for the month
  seasonal_ratio    avg_incidents / the neighbourhood's average over all 36 months
                    (above 1: incidents rise in this month; below 1: they fall)
  avg_persons, avg_property and their percentages: the persons/property split
  top_offence       the most common offence type in that month over the three years
Then three lists of 5 neighbourhoods (15 rows; a neighbourhood can appear in two lists):
  most        the 5 with the most incidents in the month
  rise        the 5 with the largest seasonal increase (highest seasonal_ratio), among
              neighbourhoods averaging at least MIN_AVG_FOR_RISE incidents a month
  fewest      the 5 with the fewest incidents in the month

Grounded explanation: the 15 rows go to the main LLM as CSV text in the user message, with the
instruction to use only those numbers. common.numcheck then checks every number in the reply
against the rows. If the check fails we retry, telling the model which numbers were not in the
data; after the last failed try no summary is shown, only the table.
"""
import argparse
import calendar
import io

import pandas as pd

from common import config, llm
from common.numcheck import check_numbers

TABLE = config.OUTPUT_DIR / "neighbourhood_month.parquet"
DATA_YEARS = (2022, 2023, 2024)
LIST_SIZE = 5
# The "rise" list only considers neighbourhoods averaging at least this many incidents a month
# over all 36 months. Below that, a change of a few incidents gives a big ratio that is noise
# (e.g. 14 -> 19 incidents reads as a 41% rise).
MIN_AVG_FOR_RISE = 50
MAX_TRIES = 3            # first try + 2 retries with feedback

# Columns sent to the LLM (and saved to the CSV), in this order.
COLUMNS = ["list", "rank", "neighbourhood", "avg_incidents", "share_pct", "seasonal_ratio",
           "avg_persons", "persons_pct", "avg_property", "property_pct", "top_offence"]

SYSTEM_PROMPT = """You write short, traveler-friendly summaries of police incident data for San Francisco.
Rules:
- Use ONLY numbers that appear in the CSV rows you are given. Do not add, subtract, average or
  otherwise calculate new numbers, and do not use numbers from your own knowledge.
- You may round a number from the rows, or write a ratio such as 1.25 as "25% higher".
- Talk about "reported incidents", never about "dangerous", "unsafe" or "safe" neighbourhoods.
  Reported incidents are not the same as risk to a visitor; say this once, briefly.
- Do not describe the people who live in any neighbourhood.
- Write 120 to 180 words of Markdown: one short paragraph, then three short bullet groups
  (most reported incidents, largest seasonal rise, fewest reported incidents). No tables."""


# ---------------------------------------------------------------------------- helpers

def month_number(month):
    """Accept 7, "7", "07", "July" or "jul" and return 7."""
    text = str(month).strip().lower()
    if text.isdigit() and 1 <= int(text) <= 12:
        return int(text)
    for n in range(1, 13):
        if text in (calendar.month_name[n].lower(), calendar.month_abbr[n].lower()):
            return n
    raise ValueError(f"not a month: {month!r}")


def load_table(path=TABLE):
    """The Task 1 table: neighbourhood, year, month, total_incidents, persons_count, ..."""
    return pd.read_parquet(path)


def _top_offence(df):
    """Most common offence type over the rows given, from Task 1's top-3 columns per month."""
    counts = {}
    for i in (1, 2, 3):
        pairs = df[[f"top{i}_offence", f"top{i}_count"]].dropna()
        for offence, n in zip(pairs[f"top{i}_offence"], pairs[f"top{i}_count"]):
            counts[offence] = counts.get(offence, 0) + int(n)
    return max(counts, key=counts.get) if counts else ""


# ---------------------------------------------------------------------------- the table

def neighbourhood_stats(table, month):
    """One row per neighbourhood with the Task 2 figures for `month` (all 41 neighbourhoods)."""
    years = sorted(table["year"].unique())
    n_years, n_months = len(years), table[["year", "month"]].drop_duplicates().shape[0]

    # Sum over the years, then divide by the number of years, so a year with no reported
    # incidents in a neighbourhood (no row) still counts as a zero in the average.
    in_month = table[table["month"] == month]
    sums = in_month.groupby("neighbourhood")[["total_incidents", "persons_count",
                                               "property_count"]].sum()
    stats = pd.DataFrame({
        "avg_incidents": sums["total_incidents"] / n_years,
        "avg_persons": sums["persons_count"] / n_years,
        "avg_property": sums["property_count"] / n_years,
    })

    # Average over all months, the baseline for the seasonal ratio.
    overall = table.groupby("neighbourhood")["total_incidents"].sum() / n_months
    stats = stats.reindex(overall.index, fill_value=0)
    stats["overall_avg"] = overall

    city_total = stats["avg_incidents"].sum()
    stats["share_pct"] = stats["avg_incidents"] / city_total * 100
    stats["seasonal_ratio"] = stats["avg_incidents"] / stats["overall_avg"]
    stats["persons_pct"] = stats["avg_persons"] / stats["avg_incidents"] * 100
    stats["property_pct"] = stats["avg_property"] / stats["avg_incidents"] * 100
    stats["top_offence"] = [_top_offence(in_month[in_month["neighbourhood"] == nb])
                            for nb in stats.index]

    # Round once, here, so the CSV, the app and the LLM all see exactly the same numbers
    # (the number check compares the summary with these rounded values).
    stats = stats.fillna(0).round({"avg_incidents": 1, "avg_persons": 1, "avg_property": 1,
                                   "overall_avg": 1, "share_pct": 1, "seasonal_ratio": 2,
                                   "persons_pct": 1, "property_pct": 1})
    return stats.reset_index().rename(columns={"index": "neighbourhood"})


def outlook_table(table, month):
    """The 15 rows: 5 most incidents, 5 largest seasonal rise, 5 fewest incidents."""
    stats = neighbourhood_stats(table, month)
    parts = []
    for name, sort_col, ascending in (("most", "avg_incidents", False),
                                      ("rise", "seasonal_ratio", False),
                                      ("fewest", "avg_incidents", True)):
        pool = stats[stats["overall_avg"] >= MIN_AVG_FOR_RISE] if name == "rise" else stats
        top = (pool.sort_values([sort_col, "neighbourhood"], ascending=[ascending, True])
                    .head(LIST_SIZE).copy())
        top.insert(0, "rank", range(1, LIST_SIZE + 1))
        top.insert(0, "list", name)
        parts.append(top)
    return pd.concat(parts, ignore_index=True)[COLUMNS]


# ---------------------------------------------------------------------------- the summary

def _user_message(month_name, rows_csv, feedback=None):
    text = (f"Month: {month_name}. Data: SFPD incident reports, {DATA_YEARS[0]}-{DATA_YEARS[-1]}, "
            "averaged over the three years.\n\n"
            "Columns: list = which list the row belongs to (most, rise, fewest); "
            "avg_incidents = average reported incidents in this month; "
            "share_pct = percent of the city's reported incidents this month; "
            "seasonal_ratio = this month's average divided by the neighbourhood's average month "
            "(above 1 means more incidents than usual); avg_persons / persons_pct and "
            "avg_property / property_pct = crimes against persons and against property; "
            "top_offence = most common offence type.\n\n"
            f"Rows (CSV):\n{rows_csv}\n"
            "Write the summary now.")
    if feedback:
        text += (f"\n\nYour previous summary used numbers that are not in the rows: {feedback}. "
                 "Rewrite it using only numbers copied from the rows.")
    return text


def grounded_summary(rows, month_name):
    """Ask the main LLM for a summary of the rows; keep it only if it passes the number check.

    Returns (summary_text or None, log) where log records every attempt for the report.
    """
    rows_csv = rows.to_csv(index=False)
    records = rows.to_dict(orient="records")
    feedback, log = None, []
    for attempt in range(1, MAX_TRIES + 1):
        try:
            text = llm.chat(config.MAIN_PROVIDER, config.MAIN_MODEL, SYSTEM_PROMPT,
                            _user_message(month_name, rows_csv, feedback))
        except llm.LLMError as exc:
            log.append({"attempt": attempt, "error": str(exc)})
            return None, log                   # the LLM is unreachable: show the table alone
        # The years describe the data window given in the message, not a fact from the rows.
        passed, bad = check_numbers(text, records, extra_allowed=DATA_YEARS)
        log.append({"attempt": attempt, "passed": passed, "bad_numbers": bad,
                    "provider": llm.LAST_CALL.get("provider"),
                    "backup_used": llm.LAST_CALL.get("backup_used"),
                    "source": llm.LAST_CALL.get("source")})
        if passed:
            return text, log
        feedback = ", ".join(bad)
    return None, log


def _summary_markdown(month_name, rows, summary, log):
    lines = [f"# Neighbourhood outlook for {month_name} (San Francisco)", ""]
    if summary:
        lines += [summary.strip(), ""]
    else:
        lines += ["*No summary is shown: the LLM's summary did not pass the number check "
                  "(or the LLM could not be reached), so only the table is given.*", ""]
    lines += ["## The data sent to the LLM", "", rows.to_markdown(index=False)
              if _has_tabulate() else "```\n" + rows.to_string(index=False) + "\n```", "",
              "## How this was produced", "",
              f"- Source: SFPD Incident Reports (data.sf.gov, wg3w-h783), {DATA_YEARS[0]}-"
              f"{DATA_YEARS[-1]}, cleaned and summarised with Spark in Task 1.",
              f"- Summary model: {config.MAIN_MODEL} on Groq, temperature 0.",
              "- Number check: every number in the summary was compared with the rows above "
              "(common/numcheck.py)."]
    for entry in log:
        if "error" in entry:
            lines.append(f"- Attempt {entry['attempt']}: LLM unavailable ({entry['error'][:120]}).")
        else:
            result = "passed" if entry["passed"] else f"failed ({', '.join(entry['bad_numbers'])})"
            note = " - backup model used" if entry.get("backup_used") else ""
            lines.append(f"- Attempt {entry['attempt']}: number check {result}{note}.")
    return "\n".join(lines) + "\n"


def _has_tabulate():
    try:
        import tabulate  # noqa: F401  (pandas needs it for to_markdown)
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------------------- public API

def outlook(month, table=None, write=True, with_summary=True):
    """Task 2 for one month: returns (15-row DataFrame, summary text or None).

    With write=True also saves output/t2_outlook_<month>.csv and output/t2_summary_<month>.md.
    """
    m = month_number(month)
    month_name = calendar.month_name[m]
    rows = outlook_table(load_table() if table is None else table, m)

    summary, log = (grounded_summary(rows, month_name) if with_summary else (None, []))

    if write:
        config.OUTPUT_DIR.mkdir(exist_ok=True)
        slug = month_name.lower()
        rows.to_csv(config.OUTPUT_DIR / f"t2_outlook_{slug}.csv", index=False)
        if with_summary:
            (config.OUTPUT_DIR / f"t2_summary_{slug}.md").write_text(
                _summary_markdown(month_name, rows, summary, log), encoding="utf-8")
    return rows, summary


def main():
    parser = argparse.ArgumentParser(description="Task 2: monthly neighbourhood outlook")
    parser.add_argument("--months", nargs="+", default=["7", "12"],
                        help="months as numbers or names (default: July and December)")
    parser.add_argument("--no-summary", action="store_true",
                        help="only write the tables (no LLM call)")
    args = parser.parse_args()

    table = load_table()
    for month in args.months:
        rows, summary = outlook(month, table=table, with_summary=not args.no_summary)
        name = calendar.month_name[month_number(month)]
        print(f"\n=== {name} ===")
        print(rows.to_string(index=False))
        if args.no_summary:
            continue
        print("\nSummary:" if summary else "\nNo summary (number check failed or LLM unavailable).")
        if summary:
            print(summary)


if __name__ == "__main__":
    main()
