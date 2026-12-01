"""
Task 1 - Clean + aggregate (PySpark), San Francisco.

Input : data/raw/ (page_*.parquet)            (from t1_ingest.py)
Output: output/neighbourhood_month.parquet    
        output/t1_summary.txt                 (row counts after every step, etc.)
        output/category_mapping.csv           (full offence -> category table for the report)
        data/clean/incidents_clean.parquet    (row-level clean data, optional for teammates)

Usage:
    python t1_clean.py

Cleaning steps (row count logged after each):
  1a. exact duplicates                       (same row_id)
  1b. duplicate offence records              (same incident_number + incident_code;
                                              SFPD files supplemental reports as new rows,
                                              we keep the earliest report)
  2.  rows with no/unparseable date          (incident_datetime null) - also only 2022-2024
  3.  rows with no neighbourhood             (analysis_neighborhood null/blank)
  4.  rows with invalid coordinates          (null, non-numeric, 0, or outside +-90/+-180)
  5.  rows outside the city                  (outside San Francisco's boundary)
"""
import os
from pathlib import Path

import pandas as pd
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

from tasks.t1_categories import CATEGORY_MAP, DEFAULT_CATEGORY

RAW_DIR = "data/raw"   #read the folder
OUT_DIR = Path("output")
CLEAN_DIR = Path("data/clean")

START_DATE, END_DATE = "2022-01-01", "2024-12-31"

#San Francisco city/county land area incl. Treasure Island & Yerba Buena,
#excluding the Farallon Islands.
SF_LAT_MIN, SF_LAT_MAX = 37.70, 37.84
SF_LON_MIN, SF_LON_MAX = -122.52, -122.35

log_lines = []


def log(msg=""):
    print(msg)
    log_lines.append(msg)


def step(name, df, prev):
    """Cache, count, and log a cleaning step."""
    df = df.cache()
    n = df.count()
    removed = "" if prev is None else f"  (removed {prev - n:,})"
    log(f"{name:<52} {n:>10,}{removed}")
    return df, n


def load_raw(spark):
       """Load raw pages into Spark. On Windows without Hadoop's winutils, Spark can't
    read local files, so pandas loads them and Spark does all the processing."""
  
    if os.name != "nt" or os.environ.get("HADOOP_HOME"):
        return spark.read.parquet(RAW_DIR)
    spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "true")
    pdf = pd.concat([pd.read_parquet(p) for p in sorted(Path(RAW_DIR).glob("page_*.parquet"))],
                    ignore_index=True).astype(object).where(lambda d: d.notna(), None)
    return spark.createDataFrame(pdf)


def main():
    spark = (SparkSession.builder
             .appName("t1_clean_sf")
             .config("spark.sql.session.timeZone", "UTC")   # avoid DST gaps nulling local timestamps
             .config("spark.driver.memory", "4g")
             .config("spark.ui.showConsoleProgress", "false")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    raw = load_raw(spark)

    log("=== Task 1 cleaning log - San Francisco (SFPD Incident Reports, wg3w-h783) ===")
    log(f"Requested window: {START_DATE} to {END_DATE}\n")
    log(f"{'Step':<52} {'Rows':>10}")
    df, n = step("0.  raw rows ingested", raw, None)

    # ---- 1a. exact duplicates ----
    df, n = step("1a. drop exact duplicates (row_id)", df.dropDuplicates(["row_id"]), n)

    # ---- 1b. supplemental-report duplicates ----
    df = df.withColumn("report_ts", F.to_timestamp("report_datetime"))
    w = Window.partitionBy("incident_number", "incident_code").orderBy(
        F.col("report_ts").asc_nulls_last(), F.col("row_id"))
    df = df.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")
    df, n = step("1b. drop duplicate offences (incident_no + code)", df, n)

    # ---- 2. no date ----
    df = df.withColumn("incident_ts", F.to_timestamp("incident_datetime"))
    df = df.filter(F.col("incident_ts").isNotNull()
                   & (F.to_date("incident_ts") >= F.lit(START_DATE))
                   & (F.to_date("incident_ts") <= F.lit(END_DATE)))
    df, n = step("2.  drop rows with no date (or outside 2022-2024)", df, n)

    # ---- 3. no neighbourhood ----
    df = df.withColumn("neighbourhood", F.trim("analysis_neighborhood"))
    df = df.filter(F.col("neighbourhood").isNotNull() & (F.col("neighbourhood") != ""))
    df, n = step("3.  drop rows with no neighbourhood", df, n)

    # ---- 4. invalid coordinates ----
    df = (df.withColumn("lat", F.col("latitude").cast("double"))
            .withColumn("lon", F.col("longitude").cast("double")))
    df = df.filter(F.col("lat").isNotNull() & F.col("lon").isNotNull()
                   & (F.col("lat") != 0) & (F.col("lon") != 0)
                   & F.col("lat").between(-90, 90) & F.col("lon").between(-180, 180))
    df, n = step("4.  drop rows with invalid coordinates", df, n)

    # ---- 5. outside the city ----
    df = df.filter(F.col("lat").between(SF_LAT_MIN, SF_LAT_MAX)
                   & F.col("lon").between(SF_LON_MIN, SF_LON_MAX))
    df, n = step("5.  drop rows outside San Francisco", df, n)
    final_rows = n

    # ---- category column ----
    mapping = spark.createDataFrame(list(CATEGORY_MAP.items()),
                                    ["incident_category", "crime_category"])
    df = (df.withColumn("incident_category",
                        F.coalesce(F.trim("incident_category"), F.lit("Unknown")))
            .join(F.broadcast(mapping), "incident_category", "left")
            .withColumn("crime_category",
                        F.coalesce("crime_category", F.lit(DEFAULT_CATEGORY)))
            .withColumn("year", F.year("incident_ts"))
            .withColumn("month", F.month("incident_ts")))

    clean = df.select("row_id", "incident_id", "incident_number", "incident_code",
                      "incident_ts", "year", "month", "neighbourhood", "police_district",
                      "lat", "lon", "incident_category", "incident_subcategory",
                      "incident_description", "crime_category", "resolution").cache()

    # ---- aggregation: neighbourhood x year x month ----
    keys = ["neighbourhood", "year", "month"]
    totals = clean.groupBy(keys).agg(
        F.count("*").alias("total_incidents"),
        F.sum((F.col("crime_category") == "Persons").cast("int")).alias("persons_count"),
        F.sum((F.col("crime_category") == "Property").cast("int")).alias("property_count"),
        F.sum((F.col("crime_category") == "Other").cast("int")).alias("other_count"),
    )

    per_offence = clean.groupBy(keys + ["incident_category"]).agg(F.count("*").alias("n"))
    rank_w = Window.partitionBy(keys).orderBy(F.desc("n"), F.asc("incident_category"))
    top3 = (per_offence.withColumn("rk", F.row_number().over(rank_w))
            .filter("rk <= 3")
            .groupBy(keys)
            .pivot("rk", [1, 2, 3])
            .agg(F.first("incident_category").alias("offence"), F.first("n").alias("n")))
    for i in (1, 2, 3):
        top3 = (top3.withColumnRenamed(f"{i}_offence", f"top{i}_offence")
                    .withColumnRenamed(f"{i}_n", f"top{i}_count"))

    agg = (totals.join(top3, keys, "left")
                 .orderBy(keys)
                 .withColumn("year", F.col("year").cast("int"))
                 .withColumn("month", F.col("month").cast("int")))

    # ---- write outputs ----
    #Small results are written through pandas as a single .parquet file: easier for
    #teammates to read (pd.read_parquet/spark.read.parquet both work) and avoids
    #the winutils.exe requirement Spark has for writing files on Windows.
    OUT_DIR.mkdir(exist_ok=True)
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    agg_pd = agg.toPandas()
    for c in ("top1_count", "top2_count", "top3_count"):   #null when < 3 offence types that month
        agg_pd[c] = agg_pd[c].astype("Int64")
    agg_pd.to_parquet(OUT_DIR / "neighbourhood_month.parquet", index=False)
    (clean.withColumn("incident_ts", F.date_format("incident_ts", "yyyy-MM-dd HH:mm:ss"))
          .toPandas().to_parquet(CLEAN_DIR / "incidents_clean.parquet", index=False))

    cat_table = (clean.groupBy("incident_category", "crime_category").count()
                      .orderBy("crime_category", F.desc("count")).toPandas())
    cat_table.to_csv(OUT_DIR / "category_mapping.csv", index=False)

    # ---- summary ----
    #format inside Spark (session tz = UTC = SF wall-clock) so the driver's local tz can't shift it
    rng = clean.agg(F.date_format(F.min("incident_ts"), "yyyy-MM-dd HH:mm").alias("lo"),
                    F.date_format(F.max("incident_ts"), "yyyy-MM-dd HH:mm").alias("hi")).first()
    n_hoods = clean.select("neighbourhood").distinct().count()
    cat_counts = clean.groupBy("crime_category").count().orderBy("crime_category").collect()

    log("")
    log(f"Rows kept: {final_rows:,} of {raw.count():,} "
        f"({final_rows / max(raw.count(), 1):.1%})")
    log(f"Number of neighbourhoods: {n_hoods}")
    log(f"Date range of clean data: {rng['lo']} to {rng['hi']}")
    log(f"neighbourhood_month rows: {len(agg_pd):,} "
        f"({n_hoods} neighbourhoods x {agg_pd[['year', 'month']].drop_duplicates().shape[0]} months)")
    log("\nIncidents by crime category:")
    for r in cat_counts:
        log(f"  {r['crime_category']:<10} {r['count']:>9,}")
    log("\nDemographic fields: none ingested (SF publishes none; explicit column list used).")
    log(f"City boundary used: lat {SF_LAT_MIN}..{SF_LAT_MAX}, lon {SF_LON_MIN}..{SF_LON_MAX}")

    (OUT_DIR / "t1_summary.txt").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    print(f"\nWrote {OUT_DIR / 'neighbourhood_month.parquet'}, {OUT_DIR / 't1_summary.txt'}, "
          f"{OUT_DIR / 'category_mapping.csv'}")
    spark.stop()


if __name__ == "__main__":
    main()
