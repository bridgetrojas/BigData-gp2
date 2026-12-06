"""
Task 4 - Hotel search, cheapest option, nearby alternatives.
Owner: Akshay Arora (B)

Run:  python -m tasks.t4_hotels --check-in 2027-07-10 --nights 3 --guests 2 --max-price 200
Outputs: output/t4_hotels.csv, output/t4_nearby.csv
"""
import argparse
from datetime import date, timedelta

import pandas as pd
import requests

from common.geo import haversine_km, neighbourhood_of
from tasks.b_common import OUTPUT_DIR, age, fetch_json, monthly_incidents

LOCATION_KEY = "g60713"
LIST_URL = "https://data.xotelo.com/api/list"
RATES_URL = "https://data.xotelo.com/api/rates"


def get_hotels(count=80, refresh=False):
    """At least `count` listings with coordinates."""
    hotels, offset = [], 0
    while len(hotels) < count:
        data, _ = fetch_json(LIST_URL, {"location_key": LOCATION_KEY, "limit": 100, "offset": offset}, refresh)
        page = data["result"]["list"]
        if not page:
            break
        for h in page:
            geo = h.get("geo") or {}
            if geo.get("latitude") and geo.get("longitude"):
                hotels.append({"hotel_key": h["key"], "name": h["name"],
                               "lat": float(geo["latitude"]), "lon": float(geo["longitude"])})
        offset += len(page)
    return hotels[:count]


def search_hotels(check_in, nights, guests, max_price, month=None, count=80, refresh=False):
    """Return (DataFrame of hotels with prices, {source, retrieved_at})."""
    start = date.fromisoformat(check_in)
    if not date.today() < start <= date.today() + timedelta(days=335):
        raise ValueError("Check-in must be in the future and within about 11 months.")
    check_out = (start + timedelta(days=nights)).isoformat()
    month = month or start.month

    rows, metas, failures = [], [], 0
    for hotel in get_hotels(count, refresh):
        row = dict(hotel, neighbourhood=neighbourhood_of(hotel["lat"], hotel["lon"]))
        params = {"hotel_key": hotel["hotel_key"], "chk_in": check_in, "chk_out": check_out,
                  "adults": guests, "rooms": 1, "currency": "USD"}
        rates = []
        # After 3 failed live calls in a row the service is treated as down: only the cache is
        # read for the remaining hotels, so a dead service costs seconds, not minutes.
        try:
            data, meta = fetch_json(RATES_URL, params, refresh, cache_only=failures >= 3)
            rates = data["result"].get("rates") or []
            metas.append(meta)
            row["retrieved_at"] = meta["retrieved_at"]
            row["source"] = meta["source"]
            failures = failures + 1 if meta.get("fallback") else 0
        except (requests.RequestException, ValueError, RuntimeError, KeyError) as err:
            failures += 1
            print(f"No price for {hotel['name']}: {err}")
        # Nightly price per booking site, tax included.
        prices = {r["name"]: round(r["rate"] + (r.get("tax") or 0), 2) for r in rates if r.get("rate")}
        row.update({f"price_{site}": p for site, p in prices.items()})
        if prices:
            row["cheapest_site"] = min(prices, key=prices.get)
            row["cheapest_price"] = prices[row["cheapest_site"]]
            row["total"] = round(row["cheapest_price"] * nights, 2)
        rows.append(row)

    if not metas:
        raise RuntimeError("The hotel price service is not answering and there are no cached prices for this search.")
    df = pd.DataFrame(rows)
    for column in ("cheapest_site", "cheapest_price", "total", "retrieved_at", "source"):
        if column not in df:
            df[column] = None
    df = df.sort_values("cheapest_price", na_position="last").reset_index(drop=True)
    df["check_in"], df["nights"], df["guests"] = check_in, nights, guests
    df["within_budget"] = df["cheapest_price"] <= max_price
    top5 = set(monthly_incidents(month).nlargest(5).index)
    df["in_top5_incident_area"] = df["neighbourhood"].isin(top5)

    source = "live" if all(m["source"] == "live" for m in metas) else "cache"
    return df, {"source": source, "retrieved_at": min(m["retrieved_at"] for m in metas)}


def cheapest_options(df):
    """(cheapest within budget, cheapest within budget outside the top-5 areas); either may be None."""
    ok = df[df["within_budget"]].sort_values("cheapest_price")
    calmer = ok[~ok["in_top5_incident_area"] & ok["neighbourhood"].notna()]
    return (None if ok.empty else ok.iloc[0]), (None if calmer.empty else calmer.iloc[0])


def nearby(hotel_key, radius_km=2, df=None):
    """Every other hotel within radius_km of the chosen one, cheapest first."""
    if df is None:
        df = pd.read_csv(OUTPUT_DIR / "t4_hotels.csv")
    chosen = df[df["hotel_key"] == hotel_key].iloc[0]
    others = df[df["hotel_key"] != hotel_key].copy()
    others["distance_km"] = [round(haversine_km(chosen["lat"], chosen["lon"], a, b), 3)
                             for a, b in zip(others["lat"], others["lon"])]
    others = others[others["distance_km"] <= radius_km]
    others["near_hotel"] = chosen["name"]
    columns = ["near_hotel", "name", "cheapest_price", "cheapest_site", "distance_km", "neighbourhood", "retrieved_at"]
    return others.sort_values("cheapest_price", na_position="last")[columns]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--check-in", required=True)
    p.add_argument("--nights", type=int, default=3)
    p.add_argument("--guests", type=int, default=2)
    p.add_argument("--max-price", type=float, default=200)
    p.add_argument("--count", type=int, default=80, help="use 20 for the live demo")
    p.add_argument("--refresh", action="store_true", help="force live API calls")
    a = p.parse_args()

    df, meta = search_hotels(a.check_in, a.nights, a.guests, a.max_price, count=a.count, refresh=a.refresh)
    OUTPUT_DIR.mkdir(exist_ok=True)
    df.to_csv(OUTPUT_DIR / "t4_hotels.csv", index=False)
    print(f"{len(df)} hotels, {df['cheapest_price'].notna().sum()} with prices. "
          f"Source: {meta['source']}, retrieved {meta['retrieved_at']} ({age(meta['retrieved_at'])} ago)")
    for label, hotel in zip(("Cheapest in budget", "Cheapest in budget outside top-5 incident areas"),
                            cheapest_options(df)):
        print(f"{label}: " + ("none" if hotel is None else
              f"{hotel['name']} ${hotel['cheapest_price']} ({hotel['cheapest_site']}, {hotel['neighbourhood']})"))

    # Nearby lists for the two cheapest priced hotels.
    chosen = df[df["cheapest_price"].notna()]["hotel_key"].head(2)
    if len(chosen):
        pd.concat([nearby(k, df=df) for k in chosen]).to_csv(OUTPUT_DIR / "t4_nearby.csv", index=False)


if __name__ == "__main__":
    main()
