"""
Task 7 - Evaluate the assistant on eval/test_requests.json.
Owner: Zina Assali (D)

Measures, per request:
  * field accuracy   - extracted city, check_in, nights, guests, max_price_per_night, month vs the
                       hand labels (single-turn: what the LLM extracted from the message;
                       multi-turn: the details collected after the last message)
  * tasks / preferences - did it recognise what was asked (scored separately, not in field accuracy)
  * behaviour        - answered / asked a follow-up / declined, compared with the expected behaviour
  * number check     - did the written answer pass common.numcheck (answers only)
  * cost             - wall time, LLM calls, live HTTP calls (hotel API etc.)

Run:   python -m tasks.t7_evaluate                 full run (about 2-4 Groq calls per request)
       python -m tasks.t7_evaluate --parse-only    only the extraction step (1 call per message)
       python -m tasks.t7_evaluate --ids 1,5,6     a few requests while debugging
Groq's free tier is about 30 requests a minute and 1,000 a day: do the full run once, at the end.

Outputs: output/t7_evaluation.csv (one row per request)
         output/t7_results.md      (results table + list of failures, for the report)
"""
import argparse
import json
import time
from datetime import date

import pandas as pd

from common import cache, config
from tasks import t5_assistant as t5

SCORED = ("city", "check_in", "nights", "guests", "max_price_per_night", "month")
SF = {"san francisco", "sf", "san fran", "san francisco, ca"}


def _norm(field, v):
    if v is None or v == "":
        return None
    if field == "city":
        v = str(v).strip().lower()
        return "san francisco" if v in SF else v
    if field in ("nights", "guests", "month"):
        return int(v)
    if field == "max_price_per_night":
        return round(float(v), 2)
    return str(v)[:10]


def run_one(item, today, parse_only):
    msgs = item["messages"]
    state = t5.empty_state()
    t0 = time.time()
    llm_calls = live_calls = 0
    out = None
    cache.reset_stats()
    for i, msg in enumerate(msgs):
        if parse_only:
            t5.CALLS["llm"] = 0
            parsed = t5.parse_request(msg, state, today)
            llm_calls += t5.CALLS["llm"]
            # mimic the merge so multi-turn items can still be scored
            out = {"kind": None, "parsed": parsed, "request": parsed, "numcheck": None, "text": ""}
            for f in t5.FIELDS:
                if parsed.get(f) not in (None, []):
                    state["request"][f] = parsed[f]
            state["request"]["city"] = config.CITY
            out["request"] = dict(state["request"])
        else:
            out = t5.respond(msg, state, today)
            state = out["state"]
            llm_calls += out["llm_calls"]
        if i < len(msgs) - 1:
            time.sleep(1)
    live_calls = cache.STATS["live_calls"]

    got = out.get("parsed") or {} if len(msgs) == 1 else out.get("request") or {}
    ignore = set(item.get("ignore_fields", []))
    errors, correct, scored = [], 0, 0
    for f in SCORED:
        if f in ignore:
            continue
        scored += 1
        e, g = _norm(f, item["expected"].get(f)), _norm(f, got.get(f))
        if e == g:
            correct += 1
        else:
            errors.append(f"{f}: got {g} expected {e}")

    parsed = out.get("parsed") or {}
    got_tasks = sorted(parsed.get("tasks") or (out.get("request") or {}).get("tasks") or [])
    tasks_ok = got_tasks == sorted(item["expected_tasks"])
    prefs = " ".join(parsed.get("preferences") or (out.get("request") or {}).get("preferences") or []).lower()
    prefs_ok = all(k in prefs for k in item.get("preferences_keywords", []))

    kind = out.get("kind")
    return {
        "id": item["id"], "source": item.get("source", ""), "request": " || ".join(msgs),
        "expected_kind": item["expected_kind"], "kind": kind,
        "behaviour_ok": None if parse_only else kind == item["expected_kind"],
        "fields_correct": correct, "fields_scored": scored, "all_fields_ok": correct == scored,
        "field_errors": "; ".join(errors),
        "expected_tasks": ",".join(sorted(item["expected_tasks"])), "got_tasks": ",".join(got_tasks),
        "tasks_ok": tasks_ok, "preferences_ok": prefs_ok,
        "numcheck_passed": out.get("numcheck"),
        "llm_calls": llm_calls, "live_http_calls": live_calls,
        "api_calls": llm_calls + live_calls if parse_only else llm_calls + live_calls,
        "seconds": round(time.time() - t0, 2),
        "reply": (out.get("text") or "").replace("\n", " ")[:300],
    }


def summarise(df, parse_only):
    n = len(df)
    lines = ["| Measure | Result |", "|---|---|"]
    fc, fs = df["fields_correct"].sum(), df["fields_scored"].sum()
    lines.append(f"| Field accuracy (fields correct / fields scored) | {fc}/{fs} = {fc / fs:.1%} |")
    lines.append(f"| Requests with every field correct | {df['all_fields_ok'].sum()}/{n} |")
    lines.append(f"| Tasks recognised correctly | {df['tasks_ok'].sum()}/{n} |")
    if not parse_only:
        lines.append(f"| Correct behaviour (answer / ask / decline) | {df['behaviour_ok'].sum()}/{n} |")
        for k in ("ask", "decline", "answer"):
            sub = df[df["expected_kind"] == k]
            if len(sub):
                lines.append(f"| ... expected {k} | {sub['behaviour_ok'].sum()}/{len(sub)} |")
        ans = df[df["kind"] == "answer"]
        if len(ans):
            passed = (ans["numcheck_passed"] == True).sum()  # noqa: E712
            lines.append(f"| Answers passing the number check | {passed}/{len(ans)} |")
    lines.append(f"| Mean time per request | {df['seconds'].mean():.1f} s (max {df['seconds'].max():.1f} s) |")
    lines.append(f"| Mean LLM calls per request | {df['llm_calls'].mean():.2f} |")
    lines.append(f"| Mean live HTTP calls per request | {df['live_http_calls'].mean():.2f} |")

    fails = df[~df["all_fields_ok"] | ~df["tasks_ok"] |
               ((df["behaviour_ok"] == False) if not parse_only else False) |  # noqa: E712
               (df["numcheck_passed"] == False)]  # noqa: E712
    out = ["## Task 7 results", "", *lines, "", "## Failures (for the failure analysis)", ""]
    if fails.empty:
        out.append("None.")
    for _, r in fails.iterrows():
        bits = []
        if not parse_only and r["behaviour_ok"] == False:  # noqa: E712
            bits.append(f"behaviour {r['kind']} (expected {r['expected_kind']})")
        if r["field_errors"]:
            bits.append(r["field_errors"])
        if not r["tasks_ok"]:
            bits.append(f"tasks {r['got_tasks'] or '-'} (expected {r['expected_tasks'] or '-'})")
        if r["numcheck_passed"] == False:  # noqa: E712
            bits.append("answer failed the number check")
        out.append(f"- **#{r['id']}** \"{r['request']}\": " + "; ".join(bits))
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--ids", help="comma-separated request ids")
    ap.add_argument("--sleep", type=float, default=2.5, help="seconds between requests (Groq limit)")
    args = ap.parse_args()

    spec = json.loads((config.EVAL_DIR / "test_requests.json").read_text(encoding="utf-8"))
    today = date.fromisoformat(spec["today"])
    items = spec["requests"]
    if args.ids:
        keep = {int(i) for i in args.ids.split(",")}
        items = [it for it in items if it["id"] in keep]

    rows = []
    for item in items:
        try:
            row = run_one(item, today, args.parse_only)
        except Exception as exc:
            row = {"id": item["id"], "request": " || ".join(item["messages"]),
                   "expected_kind": item["expected_kind"], "kind": "crash", "behaviour_ok": False,
                   "fields_correct": 0, "fields_scored": len(SCORED), "all_fields_ok": False,
                   "field_errors": f"{type(exc).__name__}: {exc}", "tasks_ok": False,
                   "preferences_ok": False, "numcheck_passed": None, "llm_calls": 0,
                   "live_http_calls": 0, "api_calls": 0, "seconds": 0, "reply": "",
                   "expected_tasks": ",".join(item["expected_tasks"]), "got_tasks": ""}
        rows.append(row)
        print(f"#{row['id']:>2} {str(row['kind']):8} fields {row['fields_correct']}/{row['fields_scored']}"
              f"  {row['seconds']:5.1f}s  {row['field_errors']}")
        time.sleep(args.sleep)

    df = pd.DataFrame(rows)
    suffix = "_parse_only" if args.parse_only else ""
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    df.to_csv(config.OUTPUT_DIR / f"t7_evaluation{suffix}.csv", index=False)
    report = summarise(df, args.parse_only)
    (config.OUTPUT_DIR / f"t7_results{suffix}.md").write_text(report, encoding="utf-8")
    print("\n" + report)


if __name__ == "__main__":
    main()
