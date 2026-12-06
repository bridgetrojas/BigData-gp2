"""
Task 5 - Request parsing and answer generation for the assistant.
Owner: Zina Assali (D)

Contract:
    parse_request(message, state=None, today=None) -> dict
        The main LLM turns ONE message into JSON with the fields city, check_in, nights, guests,
        max_price_per_night, month, preferences (+ tasks, out_of_scope), validated in code.
        Fields the user did not state are None. Invalid values are dropped and listed in
        result["problems"].
    respond(message, state=None, today=None) -> dict
        One full turn of the conversation: parse, merge with the details collected so far,
        decline / ask a follow-up / answer. Returns
        {kind: "answer"|"ask"|"decline"|"error", text, tables: [(title, DataFrame)], sources: [str],
         request, state, missing, numcheck: True|False|None, llm_calls, live_calls, seconds}
        `state` must be passed back in on the next message (the app keeps it in st.session_state).
    answer(request) -> dict
        Runs t2/t4/t6/t8, sends only their results to the LLM as JSON text, applies
        common.numcheck before returning. Same keys as respond() minus the conversation fields.
    save_transcript(messages, title) -> appends one conversation to output/t5_transcripts.md

Run a quick command-line chat:  python -m tasks.t5_assistant
Output: output/t5_transcripts.md (at least 5 conversations; use the "Save transcript" button in the app)

Design decisions (explain these in the report):
  * The LLM only extracts what is in the current message; merging with earlier details, range
    checks, follow-up questions and declines are done in code, so they are deterministic.
  * No city named -> San Francisco is assumed (the app only covers SF). Any other city -> decline.
  * Follow-up questions are written by code, not the LLM, so they never contain made-up numbers.
"""
import calendar
import json
import os
import re
import time
from datetime import date, datetime, timedelta

import pandas as pd

from common import cache, config

# ----------------------------------------------------------------------------- constants

FIELDS = ("city", "check_in", "nights", "guests", "max_price_per_night", "month", "preferences")
TASKS = ("outlook", "hotels", "nearby", "compare_sites", "best_month", "places", "neighbourhoods")

# Which fields each kind of request needs before we can answer it.
REQUIRED = {
    "outlook": ["month"],
    "hotels": ["check_in", "nights", "guests", "max_price_per_night"],
    "nearby": ["check_in", "nights", "guests", "max_price_per_night"],
    "compare_sites": ["check_in", "nights", "guests"],
    "best_month": [],
    "places": ["month"],
    "neighbourhoods": ["month"],
}
QUESTIONS = {
    "check_in": "your check-in date",
    "nights": "how many nights you will stay",
    "guests": "how many guests",
    "max_price_per_night": "your budget per night in US dollars",
    "month": "which month you are asking about",
}
SF_NAMES = {"san francisco", "sf", "san fran", "san francisco, ca", "san francisco ca", "frisco",
            "san francisco, california", "the city"}
MAX_DAYS_AHEAD = 330          # Xotelo only prices dates that can still be booked (~11 months)
MAX_ROWS_TO_LLM = 15
HOTEL_COUNT = int(os.environ.get("SAFESTAY_HOTEL_COUNT", "30"))

SOURCE_INCIDENTS = ("Reported incidents: SFPD Incident Reports (data.sf.gov, dataset wg3w-h783), "
                    "2022-2024, cleaned and summarised with Spark (Tasks 1 and 2).")
SOURCE_TEMPS = "Temperatures: city_temperature.csv (Homework 2/4), monthly means 2020-2024 (Task 6)."
SOURCE_OSM = ("Attractions: © OpenStreetMap contributors (Overpass API, ODbL); "
              "neighbourhoods from SF Analysis Neighborhoods (j2bu-swwd) (Task 8).")

CALLS = {"llm": 0}


# ----------------------------------------------------------------------------- LLM access

def _fallback_chat(provider, model, system, user):
    """Used only while common/llm.py has no chat(). One HTTPS POST to Groq, temperature 0, cached."""
    key = config.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set (see .env.example)")
    body = {"model": model, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    data, _ = cache.cached_post("https://api.groq.com/openai/v1/chat/completions", json_body=body,
                                headers={"Authorization": f"Bearer {key}"}, service="groq")
    return data["choices"][0]["message"]["content"]


def _llm(system, user):
    CALLS["llm"] += 1
    try:
        from common import llm
        chat = llm.chat
    except (ImportError, AttributeError):
        chat = _fallback_chat
    return chat(config.MAIN_PROVIDER, config.MAIN_MODEL, system, user)


def _check_numbers(text, rows):
    """Use Andrew's common.numcheck; fall back to a strict local check until it exists."""
    try:
        from common.numcheck import check_numbers
    except (ImportError, AttributeError):
        check_numbers = _basic_numcheck
    return check_numbers(text, rows)


def _basic_numcheck(text, rows):
    allowed = set()
    for n in re.findall(r"-?\d[\d,]*\.?\d*", json.dumps(rows, default=str)):
        try:
            v = float(n.replace(",", ""))
        except ValueError:
            continue
        allowed |= {round(v, 2), round(v, 1), round(v), round(v * 100, 1), round(v * 100)}
    bad = []
    for n in re.findall(r"-?\d[\d,]*\.?\d*", text):
        try:
            v = float(n.replace(",", "").rstrip("."))
        except ValueError:
            continue
        if not ({round(v, 2), round(v, 1), round(v)} & allowed):
            bad.append(n)
    return (not bad), bad


def _extract_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object in the model's reply")
        return json.loads(text[start:end + 1])


# ----------------------------------------------------------------------------- parsing

def _parse_system(today):
    return f"""You extract trip-planning details from ONE message sent to SafeStay, a trip planner that covers only {config.CITY}.
Today's date is {today.isoformat()} ({today.strftime('%A')}).
Return ONLY a JSON object, with no other text, with exactly these keys:
  "city": the city the user names, as written, or null if they name no city,
  "check_in": check-in date as YYYY-MM-DD, or null. Resolve relative dates ("next weekend" = the coming Saturday, "12 March") from today's date, always choosing the next future date. If the user gives only a month, leave check_in null,
  "nights": integer or null (compute it if check-in and check-out dates are both given),
  "guests": integer number of people or null ("two adults" = 2, "me and my partner" = 2, "just me" = 1),
  "max_price_per_night": nightly budget in US dollars as a number, or null,
  "month": the month the user asks about as a number 1-12, or null,
  "preferences": list of short strings with anything else they want (e.g. "museums", "near Union Square", "cheaper hotels nearby", "Booking.com vs Agoda", "three cheapest"), or [],
  "tasks": list of what they want, chosen from:
      "outlook" = which areas had more or fewer reported incidents (or crime) in a month, or where incidents rose,
      "hotels" = find, book, or price hotels,
      "nearby" = other hotels near a hotel or a place,
      "compare_sites" = compare prices between booking sites,
      "best_month" = the best month or time to visit,
      "places" = places, sights or attractions to visit,
      "neighbourhoods" = which neighbourhood/area is best to stay in or explore,
  "out_of_scope": true if the message asks for anything else (flights, restaurants, weather forecasts, safety ratings of people, general questions, writing tasks), otherwise false.
Rules:
- Fill a field only if THIS message states it. Never guess and never fill in defaults; use null.
- If the message just answers the assistant's previous question (shown below), fill the field it answers and leave "tasks" as [].
- Greetings or thanks alone: all fields null, tasks [], out_of_scope false."""


def _to_int(v, lo, hi):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(str(v).replace(",", "").replace("$", "").strip())
    except ValueError:
        return None
    return int(f) if f == int(f) and lo <= f <= hi else None


def _to_month(v):
    if v is None:
        return None
    if isinstance(v, str) and not v.strip().isdigit():
        names = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
        names.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
        return names.get(v.strip().lower().rstrip("."))
    return _to_int(v, 1, 12)


def parse_request(message, state=None, today=None):
    """LLM extraction of one message, then strict validation in code."""
    today = today or date.today()
    last_q = (state or {}).get("last_question")
    user = f"Assistant's previous question: {last_q or 'none'}\nUser message: {message}"
    raw = _extract_json(_llm(_parse_system(today), user))
    if not isinstance(raw, dict):
        raise ValueError("model did not return a JSON object")

    out, problems = {}, []
    city = raw.get("city")
    out["city"] = city.strip() if isinstance(city, str) and city.strip() else None

    ci = raw.get("check_in")
    out["check_in"] = None
    if ci:
        try:
            d = datetime.strptime(str(ci)[:10], "%Y-%m-%d").date()
            if d <= today:
                problems.append(f"the check-in date {_readable(d)} is not in the future")
            elif d > today + timedelta(days=MAX_DAYS_AHEAD):
                problems.append(f"the check-in date {_readable(d)} is too far ahead for hotel prices "
                                f"(they exist only for the next 11 months)")
            else:
                out["check_in"] = d.isoformat()
        except ValueError:
            problems.append("I could not read the check-in date")

    out["nights"] = _to_int(raw.get("nights"), 1, 30)
    out["guests"] = _to_int(raw.get("guests"), 1, 8)
    price = raw.get("max_price_per_night")
    try:
        price = float(str(price).replace("$", "").replace(",", "")) if price is not None else None
    except ValueError:
        price = None
    out["max_price_per_night"] = price if price and 20 <= price <= 5000 else None
    if raw.get("nights") is not None and out["nights"] is None:
        problems.append("the number of nights should be between 1 and 30")
    if raw.get("guests") is not None and out["guests"] is None:
        problems.append("the number of guests should be between 1 and 8")
    if price is not None and out["max_price_per_night"] is None:
        problems.append("the nightly budget should be between $20 and $5,000")

    out["month"] = _to_month(raw.get("month"))
    if out["month"] is None and out["check_in"]:
        out["month"] = int(out["check_in"][5:7])

    prefs = raw.get("preferences") or []
    out["preferences"] = [str(p) for p in prefs] if isinstance(prefs, list) else [str(prefs)]
    tasks = raw.get("tasks") or []
    out["tasks"] = [t for t in tasks if t in TASKS] if isinstance(tasks, list) else []
    out["out_of_scope"] = bool(raw.get("out_of_scope"))
    out["problems"] = problems
    return out


def _readable(d):
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return f"{d.day} {calendar.month_name[d.month]} {d.year}"


def _is_sf(city):
    return city is None or city.strip().lower() in SF_NAMES


def empty_state():
    return {"request": {f: None for f in FIELDS} | {"preferences": [], "tasks": []},
            "last_question": None}


# ----------------------------------------------------------------------------- conversation turn

def respond(message, state=None, today=None):
    t0 = time.time()
    CALLS["llm"] = 0
    live0 = cache.STATS["live_calls"]
    state = json.loads(json.dumps(state)) if state else empty_state()
    req = state["request"]

    def done(kind, text, **extra):
        state["last_question"] = text if kind == "ask" else None
        out = {"kind": kind, "text": text, "tables": [], "sources": [], "missing": [],
               "numcheck": None, "request": dict(req), "state": state}
        out.update(extra)
        out.update(llm_calls=CALLS["llm"], live_calls=cache.STATS["live_calls"] - live0,
                   seconds=round(time.time() - t0, 2))
        return out

    try:
        new = parse_request(message, state, today)
    except Exception as exc:  # LLM down or unreadable reply
        return done("error", "Sorry, I could not process that message right now "
                             f"({type(exc).__name__}). Please try again or rephrase it.")

    # --- scope checks (done in code) ---
    if not _is_sf(new["city"]):
        return done("decline", f"Sorry, SafeStay only covers {config.CITY}, so I can't help with "
                               f"{new['city']}. I can show {config.CITY} hotels and prices, reported-"
                               "incident levels by neighbourhood, the best month to visit, and places "
                               "to visit.", parsed=new)
    if new["out_of_scope"] and not new["tasks"]:
        return done("decline", "Sorry, that is outside what SafeStay covers. I can help with "
                               f"{config.CITY} hotels and prices, reported incidents by neighbourhood and "
                               "month, the best month to visit, and places and neighbourhoods to visit.",
                    parsed=new)

    # --- merge with the details collected so far ---
    for f in FIELDS:
        if f == "preferences":
            req["preferences"] = list(dict.fromkeys((req.get("preferences") or []) + new["preferences"]))
        elif new[f] is not None:
            req[f] = new[f]
    if new["check_in"] and new["month"] is None:
        req["month"] = int(new["check_in"][5:7])
    req["city"] = config.CITY
    if new["tasks"]:
        req["tasks"] = new["tasks"]

    if not req.get("tasks"):
        if new["problems"]:
            return done("ask", "Sorry, " + "; ".join(new["problems"]) + ". Could you check that?",
                        parsed=new)
        return done("ask", "What would you like help with? I can find hotels and compare their "
                           "prices, show which areas had more or fewer reported incidents in a month, "
                           "suggest the best month to visit, and recommend places and neighbourhoods.",
                    parsed=new)

    missing = list(dict.fromkeys(f for t in req["tasks"] for f in REQUIRED[t] if req.get(f) is None))
    if new["problems"] or missing:
        parts = []
        if new["problems"]:
            parts.append("Sorry, " + "; ".join(new["problems"]) + ".")
        if missing:
            need = [QUESTIONS[f] for f in missing]
            listed = need[0] if len(need) == 1 else ", ".join(need[:-1]) + " and " + need[-1]
            parts.append(f"To answer that I still need {listed}. Could you tell me?")
        return done("ask", " ".join(parts), missing=missing, parsed=new)

    result = answer(req)
    if new["out_of_scope"]:
        result["text"] += ("\n\n(Part of your message is outside what SafeStay covers, "
                           "so I answered only the trip-planning part.)")
    return done("answer", result.pop("text"), parsed=new, **result)


# ----------------------------------------------------------------------------- data gathering

def _rows(df, n=MAX_ROWS_TO_LLM, drop=()):
    """DataFrame -> list of plain dicts for the LLM (rounded, no coordinates or keys)."""
    if df is None or len(df) == 0:
        return []
    keep = [c for c in df.columns if c not in drop and c not in LLM_HIDDEN and not re.search(
        r"(^|_)(lat|lon|lng|latitude|longitude|key|url|id|geometry|color|colour|size)$", str(c).lower())]
    out = df[keep].head(n).round(2).rename(columns=LLM_RENAMED)
    return json.loads(out.to_json(orient="records", date_format="iso"))


# Columns the LLM does not need (the request and the retrieval time are sent once, in words),
# and columns renamed so the model cannot misread them.
LLM_HIDDEN = {"source", "retrieved_at", "check_in", "nights", "guests"}
LLM_RENAMED = {"in_top5_incident_area": "in_one_of_the_5_busiest_areas_this_month"}


def _retrieved_words(meta):
    """'cached, retrieved 6 December 2026 at 03:00 UTC (5.1 hours old)' - digits, no ISO date."""
    label = cache.describe(meta)
    try:
        when = datetime.fromisoformat(str(meta["retrieved_at"]))
        iso = when.strftime("%Y-%m-%d %H:%M UTC")
        return label.replace(iso, f"{when.day} {calendar.month_name[when.month]} {when.year} "
                                  f"at {when.strftime('%H:%M')} UTC")
    except (KeyError, TypeError, ValueError):
        return label


def _col(df, *names):
    cols = {str(c).lower(): c for c in df.columns}
    for n in names:
        if n in cols:
            return cols[n]
    return None


def _month_variants(m):
    name = calendar.month_name[m]
    return [name.lower(), name, f"{m:02d}", str(m), name[:3].lower()]


def _call_with_month(fn, month, *args):
    """Teammates' functions take the month as a number; try a name if that fails."""
    try:
        return fn(month, *args)
    except (TypeError, ValueError, KeyError):
        return fn(calendar.month_name[month], *args)


def busiest_neighbourhoods(month, n=5):
    """Task 2 top-5 by average incidents in `month`, straight from the Task 1 table."""
    agg = pd.read_parquet(config.OUTPUT_DIR / "neighbourhood_month.parquet")
    nb = _col(agg, "analysis_neighborhood", "neighbourhood", "neighborhood")
    sel = agg[agg["month"] == month]
    avg = sel.groupby(nb)["total_incidents"].mean().sort_values(ascending=False)
    return list(avg.head(n).index)


def get_outlook(month):
    for v in _month_variants(month):
        p = config.OUTPUT_DIR / f"t2_outlook_{v}.csv"
        if p.exists():
            return pd.read_csv(p)
    from tasks import t2_outlook
    res = _call_with_month(t2_outlook.outlook, month)
    return res[0] if isinstance(res, tuple) else res


def get_best_months():
    return pd.read_csv(config.OUTPUT_DIR / "t6_best_months.csv")


def get_hotels(req):
    from tasks import t4_hotels
    # The assistant prices HOTEL_COUNT hotels (Task 4's own output uses 80). Each new date costs
    # one Xotelo call per hotel, 1 s apart, so fewer hotels keeps a first search near half a minute.
    df, meta = t4_hotels.search_hotels(req["check_in"], req["nights"], req["guests"],
                                       req.get("max_price_per_night") or 10_000, req["month"],
                                       count=HOTEL_COUNT)
    return df, meta


def get_places(month, budget):
    from tasks import t8_places
    res = _call_with_month(t8_places.recommend, month, budget)
    return res if isinstance(res, tuple) else (res, None, None)


def _price_col(df):
    return _col(df, "cheapest_price", "min_price", "cheapest_nightly_price", "price_per_night",
                "cheapest", "price")


# ----------------------------------------------------------------------------- answering

SYSTEM_ANSWER = f"""You are SafeStay, a trip-planning assistant for {config.CITY}.
Answer the traveler's request using ONLY the facts in the JSON you are given.
Rules:
- Every number you write must appear in the facts. Copy numbers as given (rounding to fewer decimals is fine). Do not calculate new numbers: no sums, differences or percentages that are not in the facts.
- Avoid numerals that are not in the facts, including list sizes: write "the busiest areas", not "the top 5".
- Copy dates exactly as the facts write them (e.g. "12 March 2027"). Never spell a number as a word ("six", "twenty"): always use digits, so every number can be checked.
- in_one_of_the_5_busiest_areas_this_month = false means the hotel is outside that month's 5 busiest areas, NOT that its area has no reported incidents. Every area has some reported incidents.
- Say "reported incidents". Never call an area or hotel safe, unsafe, dangerous, rough or sketchy, and say nothing about the people who live there. Fewer reported incidents is not a guarantee of safety.
- Hotel prices are nightly prices in US dollars from the booking sites named in the facts; mention when they were retrieved.
- Do not comment on details the traveler did not give (dates, guests, budget); answer what was asked.
- If the request has no max_price_per_night, hotels_in_budget counts every hotel with a price: call them "hotels with prices", not "budget hotels".
- If a part of the request has no facts (listed under "unavailable"), say briefly that it is unavailable right now.
- At most 180 words. Plain text or a short bullet list. Do not add a sources section; the app shows sources."""


def answer(req):
    tasks = req["tasks"]
    month = req.get("month")
    budget = req.get("max_price_per_night")
    facts = {"request": {
        "city": config.CITY,
        "month": calendar.month_name[month] if month else None,
        "check_in": _readable(req["check_in"]) if req.get("check_in") else None,
        "check_out": (_readable(date.fromisoformat(req["check_in"]) + timedelta(days=req["nights"]))
                      if req.get("check_in") and req.get("nights") else None),
        "nights": req.get("nights"), "guests": req.get("guests"),
        "max_price_per_night": budget, "preferences": req.get("preferences") or [],
    }}
    # Leave out details the user never gave, so the model does not list them as "missing".
    facts["request"] = {k: v for k, v in facts["request"].items() if v not in (None, [])}
    tables, sources, unavailable = [], [], []

    def attempt(label, fn):
        try:
            return fn()
        except Exception as exc:
            unavailable.append(label)
            sources.append(f"{label}: unavailable ({type(exc).__name__}: {str(exc)[:120]})")
            return None

    # Task 2 - outlook
    if "outlook" in tasks:
        df = attempt("Neighbourhood outlook", lambda: get_outlook(month))
        if df is not None:
            facts["neighbourhood_outlook"] = _rows(df)
            tables.append((f"Reported incidents by neighbourhood, {calendar.month_name[month]} "
                           "(2022-2024 average)", df))
            sources.append(SOURCE_INCIDENTS)

    # Task 6 - best month
    if "best_month" in tasks:
        df = attempt("Best month", get_best_months)
        if df is not None:
            cols = [c for c in ["rank", "month_name", "avg_temp_f", "temp_dist_from_70",
                                "avg_monthly_incidents", "score", "recommended"] if c in df.columns]
            show = df[cols].copy()
            for c in ("avg_temp_f", "temp_dist_from_70", "avg_monthly_incidents"):
                if c in show:
                    show[c] = show[c].round(1)
            facts["months_ranked"] = _rows(show, n=12)
            facts["scoring_rule"] = ("score = 0.6 x normalised distance from 70 F + 0.4 x normalised "
                                     "incidents per day; lower is better")
            tables.append(("Best months to visit (lower score is better)", show))
            sources += [SOURCE_TEMPS, SOURCE_INCIDENTS]

    # Task 4 - hotels, nearby, booking sites
    if {"hotels", "nearby", "compare_sites"} & set(tasks):
        res = attempt("Hotel search", lambda: get_hotels(req))
        if res is not None:
            hotels, meta = res
            label = cache.describe(meta)
            facts["prices_retrieved"] = _retrieved_words(meta)
            sources.append(f"Hotel prices: Xotelo, {label}. Prices are per night in USD.")
            price = _price_col(hotels)
            name = _col(hotels, "hotel", "name", "hotel_name")
            nb = _col(hotels, "neighbourhood", "neighborhood", "analysis_neighborhood")
            if price is not None:
                hotels = hotels.sort_values(price)
                in_budget = hotels[hotels[price] <= budget] if budget else hotels
                facts["hotels_in_budget"] = _rows(in_budget, n=10)
                facts["hotels_in_budget_count"] = int(len(in_budget))
                if len(in_budget):
                    facts["cheapest_in_budget"] = _rows(in_budget, n=1)[0]
                    if nb is not None:
                        try:
                            busy = busiest_neighbourhoods(month)
                            calm = in_budget[~in_budget[nb].isin(busy)]
                            facts["busiest_neighbourhoods_this_month"] = busy
                            if len(calm):
                                facts["cheapest_in_budget_outside_busiest_areas"] = _rows(calm, n=1)[0]
                        except Exception:
                            pass
                tables.append((f"Hotels within ${budget:,.0f} per night" if budget else "Hotels",
                               in_budget.head(20)))
                if "compare_sites" in tasks:
                    n = 3 if any("three" in p.lower() or "3" in p for p in req["preferences"]) else 5
                    facts["prices_by_site_cheapest_hotels"] = _rows(hotels, n=n, drop=())
                if "nearby" in tasks and name is not None:
                    near = attempt("Nearby hotels", lambda: _nearby(hotels, in_budget, name, req))
                    if near is not None:
                        anchor, ndf = near
                        facts["nearby_anchor"] = anchor
                        facts["hotels_within_2_km"] = _rows(ndf, n=10)
                        tables.append((f"Hotels within 2 km of {anchor}", ndf))
            else:
                facts["hotels"] = _rows(hotels, n=10)
                tables.append(("Hotels", hotels))

    # Task 8 - places and neighbourhoods
    if {"places", "neighbourhoods"} & set(tasks):
        res = attempt("Places and neighbourhoods", lambda: get_places(month, budget))
        if res is not None:
            attractions, hoods = res[0], res[1]
            if "places" in tasks:
                facts["top_places"] = _rows(attractions, n=10)
                tables.append((f"Top places to visit, {calendar.month_name[month]}", attractions.head(10)))
            if hoods is not None:
                facts["top_neighbourhoods"] = _rows(hoods, n=5)
                tables.append((f"Top neighbourhoods, {calendar.month_name[month]}", hoods.head(5)))
            sources += [SOURCE_OSM, SOURCE_INCIDENTS]

    if unavailable:
        facts["unavailable"] = unavailable
    sources = list(dict.fromkeys(sources))

    # --- LLM writes the answer from these facts only, then the number check ---
    has_data = any(k not in ("request", "unavailable") for k in facts)
    if not has_data:
        return {"text": "Sorry, the data for this request is unavailable right now: "
                        + ", ".join(unavailable) + ".",
                "tables": tables, "sources": sources, "numcheck": None, "facts": facts}

    user = "Traveler's request and the facts to use (JSON):\n" + json.dumps(facts, indent=1, default=str)
    check_rows = _flatten(facts)
    text, passed, bad = None, None, []
    try:
        for attempt_no in range(2):
            draft = _llm(SYSTEM_ANSWER, user if attempt_no == 0 else
                         user + "\n\nYour previous answer used numbers that are not in the facts: "
                         + ", ".join(bad) + ". Rewrite it using only numbers from the facts.")
            passed, bad = _check_numbers(draft, check_rows)
            if passed:
                text = draft
                break
    except Exception as exc:
        sources.append(f"Written summary unavailable (LLM error: {type(exc).__name__}).")
        passed = None

    if text is None:
        text = ("I couldn't produce a written summary that passed the number check, "
                "so here are the results as tables.") if passed is False else \
               "The written summary is unavailable right now; here are the results as tables."
    else:
        sources.append(f"Answer written by {config.MAIN_MODEL} (Groq) from the tables shown; "
                       "every number was checked against them.")
    return {"text": text, "tables": tables, "sources": sources, "numcheck": passed, "facts": facts}


def _flatten(facts):
    """facts dict -> flat list of dict rows, the shape common.numcheck expects."""
    rows = []
    for k, v in facts.items():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            rows.extend(v)
        elif isinstance(v, dict):
            rows.append(v)
        else:
            rows.append({k: v})
    return rows


def _nearby(hotels, in_budget, name_col, req):
    """Pick the anchor (a hotel or attraction named in the preferences, else the cheapest hotel
    in budget) and list the other hotels within 2 km, cheapest first."""
    prefs = " ".join(req.get("preferences") or []).lower()
    price = _price_col(hotels)
    # 1) a hotel the user named
    for _, row in hotels.iterrows():
        if str(row[name_col]).lower() in prefs:
            return _nearby_from_hotel(row, hotels, name_col, price)
    # 2) a place the user named (matched against Task 8 attractions)
    lat, lon = _col(hotels, "lat", "latitude"), _col(hotels, "lon", "lng", "longitude")
    for p in sorted(config.OUTPUT_DIR.glob("t8_attractions_*.csv")):
        att = pd.read_csv(p)
        an = _col(att, "name", "attraction")
        alat, alon = _col(att, "lat", "latitude"), _col(att, "lon", "lng", "longitude")
        if None in (an, alat, alon, lat, lon):
            continue
        for _, a in att.iterrows():
            if len(str(a[an])) > 3 and str(a[an]).lower() in prefs:
                from common.geo import haversine_km
                d = hotels.apply(lambda h: haversine_km(a[alat], a[alon], h[lat], h[lon]), axis=1)
                out = hotels.assign(distance_km=d.round(2))
                out = out[out["distance_km"] <= 2].sort_values(price)
                return str(a[an]), out
        break
    # 3) the cheapest hotel in budget
    if len(in_budget) == 0:
        raise ValueError("no hotel within budget to search around")
    return _nearby_from_hotel(in_budget.iloc[0], hotels, name_col, price)


def _nearby_from_hotel(row, hotels, name_col, price):
    from tasks import t4_hotels
    key = _col(hotels, "hotel_key", "key")
    # pass this search's prices, otherwise nearby() reads the saved Task 4 run (other dates)
    near = t4_hotels.nearby(row[key] if key else row[name_col], radius_km=2, df=hotels)
    pc = _price_col(near)
    return str(row[name_col]), (near.sort_values(pc) if pc else near)


# ----------------------------------------------------------------------------- transcripts

def save_transcript(messages, title=None, path=None):
    """Append one conversation (list of {role, content, sources?}) to output/t5_transcripts.md."""
    path = path or config.OUTPUT_DIR / "t5_transcripts.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists()
    n = 1 if new_file else path.read_text(encoding="utf-8").count("\n## Conversation ") + 1
    lines = []
    if new_file:
        lines.append("# Task 5 - Assistant transcripts (SafeStay, San Francisco)\n")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines.append(f"\n## Conversation {n}{': ' + title if title else ''}\n\n_Recorded {stamp}_\n")
    for m in messages:
        who = "**User:**" if m["role"] == "user" else "**SafeStay:**"
        lines.append(f"{who} {m['content']}\n")
        for t_title, rows in m.get("table_previews", []):
            lines.append(f"\n_{t_title}_\n\n{rows}\n")
        if m.get("sources"):
            lines.append("\n_Sources:_ " + " | ".join(m["sources"]) + "\n")
    with path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return path


def table_preview(df, n=5):
    """Small markdown table for transcripts (no extra dependencies)."""
    df = df.head(n)
    # Readable columns first (name, area, price, site, total); keys, coordinates and per-site
    # prices are left out so a preview never shows a site price above the budget by accident.
    preferred = ["list", "rank", "name", "hotel", "near_hotel", "neighbourhood", "month_name",
                 "avg_incidents", "share_pct", "seasonal_ratio", "persons_pct", "property_pct",
                 "cheapest_price", "cheapest_site", "total", "distance_km", "avg_temp_f",
                 "score", "attractions", "hotels_within_1km", "hotels_in_budget", "median_price"]
    cols = [c for c in preferred if c in df.columns][:8]
    if not cols:
        cols = [c for c in df.columns if not re.search(
            r"(^|_)(lat|lon|key|retrieved_at|source)$", str(c).lower())][:8]
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df[cols].iterrows():
        out.append("| " + " | ".join(str(round(v, 2) if isinstance(v, float) else v)
                                     for v in r.values) + " |")
    return "\n".join(out)


# ----------------------------------------------------------------------------- CLI

def main():
    state = empty_state()
    print(f"SafeStay ({config.CITY}). Type 'quit' to exit, 'new' for a new conversation.")
    while True:
        msg = input("\nYou: ").strip()
        if msg.lower() in ("quit", "exit"):
            break
        if msg.lower() == "new":
            state = empty_state()
            continue
        out = respond(msg, state)
        state = out["state"]
        print(f"\nSafeStay [{out['kind']}]: {out['text']}")
        for title, df in out["tables"]:
            print(f"\n{title}\n{df.head(10).to_string(index=False)}")
        for s in out["sources"]:
            print(f"  source: {s}")


if __name__ == "__main__":
    main()
