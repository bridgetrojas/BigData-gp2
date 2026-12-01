"""
Task 6 - Best month to visit San Francisco.

Inputs : data/city_temperature.csv
         output/neighbourhood_month.parquet   (Task 1)
Outputs: output/t6_best_months.csv            (all 12 months ranked)
         output/t6_sensitivity.csv            (top 3 under other weights)

Scoring rule (lower = better)
-----------------------------
  temp_dist = | mean temperature of the month (2020-2024) - 70 F |
  inc_rate  = mean incidents per day for that month (2022-2024),
              per day so February isn't favoured for being shorter

  Both min-max normalised to [0, 1]:  x_norm = (x - min) / (max - min)

  score = 0.6 * temp_norm + 0.4 * inc_norm

Why 0.6/0.4: visitors plan mainly around weather, and SF's daily incident
rate varies only ~8% across months, so min-max scaling already exaggerates
it. The sensitivity table shows the top 3 for weights 0.3 to 0.8.
"""
import calendar
from pathlib import Path

import pandas as pd

TEMP_CSV = Path("data/city_temperature.csv")
AGG_PARQUET = Path("output/neighbourhood_month.parquet")
OUT_DIR = Path("output")

CITY = "San Francisco"
TARGET_F = 70.0
W_TEMP, W_INC = 0.6, 0.4


def minmax(s: pd.Series) -> pd.Series:
    rng = s.max() - s.min()
    return (s - s.min()) / rng if rng else s * 0.0


def score(df: pd.DataFrame, w_temp: float) -> pd.Series:
    return w_temp * df["temp_norm"] + (1 - w_temp) * df["incident_norm"]


def main():
    # ---- temperature: 2020-2024 monthly mean ----
    t = pd.read_csv(TEMP_CSV)
    t = t[(t["City"] == CITY) & t["Year"].between(2020, 2024)]
    t = t[t["AvgTemperature"] > -50]          #dataset uses -99 for missing readings
    temp = (t.groupby("Month")["AvgTemperature"].mean()
              .rename("avg_temp_f").reset_index().rename(columns={"Month": "month"}))
    temp["temp_dist_from_70"] = (temp["avg_temp_f"] - TARGET_F).abs()

    # ---- incidents: city total per month, 2022-2024 ----
    agg = pd.read_parquet(AGG_PARQUET)
    city = (agg[agg["year"].between(2022, 2024)]
              .groupby(["year", "month"], as_index=False)["total_incidents"].sum())
    city["days"] = [calendar.monthrange(y, m)[1] for y, m in zip(city["year"], city["month"])]
    city["per_day"] = city["total_incidents"] / city["days"]
    inc = (city.groupby("month")
               .agg(avg_monthly_incidents=("total_incidents", "mean"),
                    avg_daily_incidents=("per_day", "mean"),
                    years_used=("year", "nunique"))
               .reset_index())

    # ---- join + score ----
    df = temp.merge(inc, on="month", how="inner")
    assert len(df) == 12, f"expected 12 months, got {len(df)}"
    df["temp_norm"] = minmax(df["temp_dist_from_70"])
    df["incident_norm"] = minmax(df["avg_daily_incidents"])
    df["score"] = score(df, W_TEMP)
    df = df.sort_values("score").reset_index(drop=True)
    df["rank"] = df.index + 1
    df["recommended"] = df["rank"] <= 3
    df.insert(1, "month_name", df["month"].map(lambda m: calendar.month_name[m]))

    cols = ["rank", "month", "month_name", "avg_temp_f", "temp_dist_from_70",
            "avg_monthly_incidents", "avg_daily_incidents",
            "temp_norm", "incident_norm", "score", "recommended"]
    OUT_DIR.mkdir(exist_ok=True)
    df[cols].round(4).to_csv(OUT_DIR / "t6_best_months.csv", index=False)

    # ---- sensitivity ----
    rows = []
    for w in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        top = df.assign(s=score(df, w)).nsmallest(3, "s")["month_name"].tolist()
        rows.append({"w_temp": w, "w_incidents": round(1 - w, 1),
                     "top1": top[0], "top2": top[1], "top3": top[2]})
    sens = pd.DataFrame(rows)
    sens.to_csv(OUT_DIR / "t6_sensitivity.csv", index=False)

    pd.set_option("display.width", 160)
    print(df[cols].round(3).to_string(index=False))
    print(f"\nRecommended (W_TEMP={W_TEMP}, W_INC={W_INC}): "
          + ", ".join(df.head(3)["month_name"]))
    print("\nSensitivity:\n" + sens.to_string(index=False))


if __name__ == "__main__":
    main()
