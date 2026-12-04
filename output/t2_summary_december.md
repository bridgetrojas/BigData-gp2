# Neighbourhood outlook for December (San Francisco)

**December’s SFPD reports (2022‑2024 average)** – These figures show how many incidents were logged, not how risky a neighbourhood feels for a visitor.  

- **Most reported incidents**  
  - **Tenderloin** – about **941** incidents, ≈ 11 % of the city’s total; drug offenses dominate.  
  - **Mission** – roughly **912** incidents, ≈ 11 % share; larceny theft is the leading offence.  
  - **South of Market** – around **803** incidents, ≈ 10 % share; larceny theft again tops the list.  

- **Largest seasonal rise** (December vs. neighbourhood average)  
  - **Presidio Heights** – seasonal ratio **1.29** (≈ 29 % higher), ≈ 82 incidents, mostly larceny theft.  
  - **Japantown** – ratio **1.03** (≈ 3 % higher), ≈ 74 incidents, larceny theft.  
  - **Inner Richmond** – ratio **1.02** (≈ 2 % higher), ≈ 112 incidents, larceny theft.  

- **Fewest reported incidents**  
  - **Presidio** – only **5.7** incidents, ≈ 0.1 % of city total; larceny theft.  
  - **Seacliff** – **8.7** incidents, ≈ 0.1 % share; larceny theft.  
  - **Lincoln Park** – **13.3** incidents, ≈ 0.2 % share; larceny theft.

## The data sent to the LLM

```
  list  rank                  neighbourhood  avg_incidents  share_pct  seasonal_ratio  avg_persons  persons_pct  avg_property  property_pct   top_offence
  most     1                     Tenderloin          940.7       11.1            0.91        129.3         13.7         255.3          27.1  Drug Offense
  most     2                        Mission          912.0       10.8            0.95        126.7         13.9         410.3          45.0 Larceny Theft
  most     3                South of Market          803.0        9.5            0.90         91.0         11.3         303.0          37.7 Larceny Theft
  most     4          Bayview Hunters Point          554.3        6.6            0.90         64.7         11.7         258.3          46.6 Larceny Theft
  most     5 Financial District/South Beach          534.3        6.3            0.96         47.3          8.9         311.0          58.2 Larceny Theft
  rise     1               Presidio Heights           81.7        1.0            1.29          4.3          5.3          58.3          71.4 Larceny Theft
  rise     2                      Japantown           74.3        0.9            1.03          4.3          5.8          56.7          76.2 Larceny Theft
  rise     3                 Inner Richmond          111.7        1.3            1.02          5.7          5.1          66.0          59.1 Larceny Theft
  rise     4                      Lakeshore          139.7        1.7            1.00         12.7          9.1          87.7          62.8 Larceny Theft
  rise     5                       Nob Hill          263.7        3.1            1.00         36.0         13.7         151.0          57.3 Larceny Theft
fewest     1                       Presidio            5.7        0.1            0.81          1.3         23.5           3.7          64.7 Larceny Theft
fewest     2                       Seacliff            8.7        0.1            0.70          0.0          0.0           6.3          73.1 Larceny Theft
fewest     3                   Lincoln Park           13.3        0.2            0.87          0.7          5.0          11.7          87.5 Larceny Theft
fewest     4                   McLaren Park           15.7        0.2            1.14          3.0         19.1           5.7          36.2 Larceny Theft
fewest     5                Treasure Island           27.7        0.3            0.81          5.0         18.1          12.0          43.4 Larceny Theft
```

## How this was produced

- Source: SFPD Incident Reports (data.sf.gov, wg3w-h783), 2022-2024, cleaned and summarised with Spark in Task 1.
- Summary model: openai/gpt-oss-120b on Groq, temperature 0.
- Number check: every number in the summary was compared with the rows above (common/numcheck.py).
- Attempt 1: number check passed.
