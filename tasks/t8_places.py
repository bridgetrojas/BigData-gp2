"""
Task 8 - Places to visit and best neighbourhoods (OpenStreetMap Overpass).
Owner: Akshay Arora (B)
Data (c) OpenStreetMap contributors (ODbL).

Run after Task 4:  python -m tasks.t8_places --month 7 --budget 200

Scoring rules (each part is between 0 and 1):
  Attraction    = 0.5 * has Wikipedia/Wikidata
                + 0.3 * low-incident rank of its neighbourhood that month
                + 0.2 * hotels within 1 km (capped at 10)
  Neighbourhood = 0.40 * attractions / most attractions in any neighbourhood
                + 0.35 * low-incident rank that month
                + 0.25 * hotels in budget / most in any neighbourhood
"""
import argparse
import calendar

import pandas as pd

from common.geo import haversine_km, neighbourhood_of
from tasks.b_common import OUTPUT_DIR, fetch_json, monthly_incidents

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
BBOX = "37.70,-122.52,37.84,-122.35"
QUERY = f"""
[out:json][timeout:60];
(
  nwr["tourism"~"^(museum|gallery|viewpoint|zoo|aquarium|theme_park|attraction)$"]["name"]({BBOX});
  nwr["leisure"="park"]["name"]({BBOX});
);
out center;
"""


def get_attractions():
    data, _ = fetch_json(OVERPASS_URL, {"data": QUERY})
    rows, seen = [], set()
    for e in data["elements"]:
        tags = e.get("tags", {})
        point = e if "lat" in e else e.get("center", {})
        if "name" not in tags or "lat" not in point:
            continue
        hood = neighbourhood_of(point["lat"], point["lon"])
        if hood is None or (tags["name"], hood) in seen:  # outside SF, or a duplicate
            continue
        seen.add((tags["name"], hood))
        rows.append({"name": tags["name"], "type": tags.get("tourism") or "park",
                     "lat": point["lat"], "lon": point["lon"], "neighbourhood": hood,
                     "has_wikipedia": "wikipedia" in tags or "wikidata" in tags})
    # Exhibits and viewpoints inside a zoo are part of the zoo, not separate places.
    zoos = [z for z in rows if z["type"] == "zoo"]
    rows = [r for r in rows if r["type"] not in ("attraction", "viewpoint")
            or all(haversine_km(r["lat"], r["lon"], z["lat"], z["lon"]) > 0.5 for z in zoos)]
    if len(rows) < 30:
        raise RuntimeError(f"Only {len(rows)} attractions found; at least 30 are required.")
    return pd.DataFrame(rows)


def low_incident_score(incidents):
    """1 for the neighbourhood with the fewest reported incidents, 0 for the most."""
    return 1 - (incidents.rank() - 1) / (len(incidents) - 1)


def score_attractions(places, hotels, incidents):
    low = low_incident_score(incidents)
    priced = hotels[hotels["cheapest_price"].notna()]
    out = []
    for _, a in places.iterrows():
        near = [h for _, h in hotels.iterrows()
                if haversine_km(a["lat"], a["lon"], h["lat"], h["lon"]) <= 1]
        keys = {h["hotel_key"] for h in near}
        cheap = priced[priced["hotel_key"].isin(keys)].sort_values("cheapest_price").head(1)
        out.append(dict(a,
                        avg_incidents=round(float(incidents[a["neighbourhood"]]), 1),
                        hotels_within_1km=len(near),
                        cheapest_hotel=None if cheap.empty else cheap.iloc[0]["name"],
                        cheapest_price=None if cheap.empty else cheap.iloc[0]["cheapest_price"],
                        score=round(0.5 * a["has_wikipedia"] + 0.3 * low[a["neighbourhood"]]
                                    + 0.2 * min(len(near), 10) / 10, 3)))
    return pd.DataFrame(out).sort_values(["score", "hotels_within_1km"], ascending=False)


def score_neighbourhoods(places, hotels, incidents, budget):
    names = incidents.index
    # No budget given (e.g. "best places in March"): count every priced hotel, not none.
    priced = hotels[hotels["cheapest_price"].notna()]
    in_budget = priced[priced["cheapest_price"] <= budget] if budget else priced
    df = pd.DataFrame(index=names)
    df["attractions"] = places["neighbourhood"].value_counts().reindex(names, fill_value=0)
    df["avg_incidents"] = incidents.round(1)
    df["hotels_in_budget"] = in_budget["neighbourhood"].value_counts().reindex(names, fill_value=0)
    df["median_price"] = in_budget.groupby("neighbourhood")["cheapest_price"].median().reindex(names)
    df["score"] = (0.40 * df["attractions"] / max(df["attractions"].max(), 1)
                   + 0.35 * low_incident_score(incidents)
                   + 0.25 * df["hotels_in_budget"] / max(df["hotels_in_budget"].max(), 1)).round(3)
    return df.rename_axis("neighbourhood").reset_index().assign(has_hotel=lambda d: d["hotels_in_budget"] > 0).sort_values(["has_hotel", "score"], ascending=False)


def summarise(month, top_places, top_hoods):
    """Grounded LLM summary; None until llm.py / numcheck.py exist, or if the number check fails."""
    try:
        from common.llm import chat
        from common.numcheck import check_numbers
    except ImportError:
        print("Summary skipped: common/llm.py and common/numcheck.py are not written yet.")
        return None
    top_hoods = top_hoods.assign(first_year=2022, last_year=2024)
    system = ("Write a short traveler-friendly summary using only the numbers in the data. "
              "Talk about 'reported incidents'; never call an area dangerous or safe. Cover all 5 neighbourhoods. Do not mention scores. Do not give overall ranges. Prices are US dollars. avg_incidents is for the whole neighbourhood that month, not for one attraction. Always call it the average reported incidents for that month over 2022-2024, never a total. Name at least 3 of the top places to visit.")
    user = (f"Month: {calendar.month_name[month]}\nTop places (CSV):\n{top_places.to_csv(index=False)}"
            f"\nTop neighbourhoods (CSV):\n{top_hoods.to_csv(index=False)}")
    rows = top_places.to_dict("records") + top_hoods.to_dict("records")
    for attempt in range(2):
        text = chat("groq", "openai/gpt-oss-120b", system, user)
        passed, bad = check_numbers(text, rows)
        if passed:
            return text
        print(f"Number check failed: {bad}")
        user += f"\nDo not use these numbers, they are not in the data: {bad}"
    return None


def recommend(month, budget):
    """Return (attractions_df, neighbourhoods_df, summary_md | None)."""
    hotels = pd.read_csv(OUTPUT_DIR / "t4_hotels.csv")
    incidents = monthly_incidents(month)
    places = get_attractions()
    attractions = score_attractions(places, hotels, incidents)
    hoods = score_neighbourhoods(places, hotels, incidents, budget)
    return attractions, hoods, summarise(month, attractions.head(10), hoods.head(5))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--month", type=int, required=True, choices=range(1, 13))
    p.add_argument("--budget", type=float, default=200)
    a = p.parse_args()
    attractions, hoods, summary = recommend(a.month, a.budget)
    name = calendar.month_name[a.month].lower()
    attractions.to_csv(OUTPUT_DIR / f"t8_attractions_{name}.csv", index=False)
    hoods.to_csv(OUTPUT_DIR / f"t8_neighbourhoods_{name}.csv", index=False)
    if summary:
        (OUTPUT_DIR / f"t8_summary_{name}.md").write_text(summary, encoding="utf-8")
    print(attractions.head(10)[["name", "neighbourhood", "score"]].to_string(index=False))
    print(hoods.head(5).to_string(index=False))


if __name__ == "__main__":
    main()
