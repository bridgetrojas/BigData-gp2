# Neighbourhood outlook for July (San Francisco)

July’s average incident counts (2022‑2024) show where reports cluster across the city; remember reported incidents are not the same as visitor risk.  

**Most reported incidents**  
- **Tenderloin** – 1,192 incidents (11.9 % city share), seasonal ratio 1.15, top offence: Drug Offense.  
- **Mission** – 1,006 incidents (10.1 % share), seasonal ratio 1.04, top offence: Larceny Theft.  
- **South of Market** – 945 incidents (9.4 % share), seasonal ratio 1.06, top offence: Larceny Theft.  

**Largest seasonal rise**  
- **Haight Ashbury** – 153 incidents (1.5 % share), seasonal ratio 1.19, top offence: Larceny Theft.  
- **Marina** – 300 incidents (3.0 % share), seasonal ratio 1.19, top offence: Larceny Theft.  
- **Hayes Valley** – 300 incidents (3.0 % share), seasonal ratio 1.18, top offence: Larceny Theft.  

**Fewest reported incidents**  
- **Presidio** – 7 incidents (0.1 % share), seasonal ratio 1.0, top offence: Larceny Theft.  
- **Lincoln Park** – 14 incidents (0.1 % share), seasonal ratio 0.89, top offence: Larceny Theft.  
- **Seacliff** – 14 incidents (0.1 % share), seasonal ratio 1.16, top offence: Larceny Theft.

## The data sent to the LLM

```
  list  rank                  neighbourhood  avg_incidents  share_pct  seasonal_ratio  avg_persons  persons_pct  avg_property  property_pct         top_offence
  most     1                     Tenderloin         1192.0       11.9            1.15        160.7         13.5         307.7          25.8        Drug Offense
  most     2                        Mission         1005.7       10.1            1.04        143.0         14.2         471.7          46.9       Larceny Theft
  most     3                South of Market          945.0        9.4            1.06        110.3         11.7         348.7          36.9       Larceny Theft
  most     4          Bayview Hunters Point          683.7        6.8            1.11         82.0         12.0         308.7          45.1 Motor Vehicle Theft
  most     5 Financial District/South Beach          610.3        6.1            1.10         67.0         11.0         376.0          61.6       Larceny Theft
  rise     1                 Haight Ashbury          153.0        1.5            1.19         11.7          7.6         103.7          67.8       Larceny Theft
  rise     2                         Marina          300.3        3.0            1.19         17.3          5.8         209.3          69.7       Larceny Theft
  rise     3                   Hayes Valley          299.7        3.0            1.18         26.3          8.8         204.0          68.1       Larceny Theft
  rise     4                     Noe Valley          139.3        1.4            1.17          6.0          4.3         104.3          74.9       Larceny Theft
  rise     5               Presidio Heights           73.7        0.7            1.16          2.7          3.6          53.3          72.4       Larceny Theft
fewest     1                       Presidio            7.0        0.1            1.00          0.0          0.0           5.7          81.0       Larceny Theft
fewest     2                   Lincoln Park           13.7        0.1            0.89          0.0          0.0          12.0          87.8       Larceny Theft
fewest     3                       Seacliff           14.3        0.1            1.16          0.7          4.7           9.0          62.8       Larceny Theft
fewest     4                   McLaren Park           19.3        0.2            1.41          2.0         10.3           7.7          39.7 Motor Vehicle Theft
fewest     5                Treasure Island           39.0        0.4            1.15          7.7         19.7          16.0          41.0             Assault
```

## How this was produced

- Source: SFPD Incident Reports (data.sf.gov, wg3w-h783), 2022-2024, cleaned and summarised with Spark in Task 1.
- Summary model: openai/gpt-oss-120b on Groq, temperature 0.
- Number check: every number in the summary was compared with the rows above (common/numcheck.py).
- Attempt 1: number check failed (160).
- Attempt 2: number check passed.
