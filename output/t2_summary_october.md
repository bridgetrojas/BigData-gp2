# Neighbourhood outlook for October (San Francisco)

October’s average police reports (2022‑2024) show where incidents tend to cluster, but remember **reported incidents are not the same as risk to a visitor**.  

- **Most reported incidents** – Tenderloin (≈1,016 reports, 10.9 % of city total), Mission (≈1,004, 10.8 %), South of Market (≈917, 9.9 %), Bayview‑Hunters Point (≈625, 6.7 %), Financial District/South Beach (≈606, 6.5 %). Larceny theft is the top offence; property‑related crimes account for roughly 28‑60 % of each neighbourhood’s reports.  

- **Largest seasonal rise** – Portola (seasonal ratio 1.14, about 14 % higher than its monthly norm), Japantown (1.12), Noe Valley (1.11), Financial District/South Beach (1.09), Lone Mountain/USF (1.09). These areas see a modest October bump, still dominated by larceny theft.  

- **Fewest reported incidents** – Presidio (≈5 reports, 0.1 % share, ratio 0.76), Lincoln Park (≈8, 0.1 %, ratio 0.52), Seacliff (≈13, 0.1 %, ratio 1.03, burglary most common), McLaren Park (≈13, 0.1 %, ratio 0.95), Twin Peaks (≈33, 0.4 %, ratio 0.72). Most of these low‑count neighbourhoods are driven by property offences.

## The data sent to the LLM

```
  list  rank                  neighbourhood  avg_incidents  share_pct  seasonal_ratio  avg_persons  persons_pct  avg_property  property_pct   top_offence
  most     1                     Tenderloin         1016.0       10.9            0.98        134.7         13.3         280.3          27.6 Larceny Theft
  most     2                        Mission         1004.3       10.8            1.04        157.0         15.6         438.3          43.6 Larceny Theft
  most     3                South of Market          917.0        9.9            1.03        123.7         13.5         330.3          36.0 Larceny Theft
  most     4          Bayview Hunters Point          625.3        6.7            1.01         80.3         12.8         270.3          43.2 Larceny Theft
  most     5 Financial District/South Beach          605.7        6.5            1.09         61.0         10.1         359.0          59.3 Larceny Theft
  rise     1                        Portola          129.7        1.4            1.14         17.0         13.1          77.0          59.4 Larceny Theft
  rise     2                      Japantown           80.7        0.9            1.12          5.0          6.2          59.7          74.0 Larceny Theft
  rise     3                     Noe Valley          132.3        1.4            1.11          8.0          6.0          88.0          66.5 Larceny Theft
  rise     4 Financial District/South Beach          605.7        6.5            1.09         61.0         10.1         359.0          59.3 Larceny Theft
  rise     5              Lone Mountain/USF          124.3        1.3            1.09         18.0         14.5          66.7          53.6 Larceny Theft
fewest     1                       Presidio            5.3        0.1            0.76          0.3          6.2           3.3          62.5 Larceny Theft
fewest     2                   Lincoln Park            8.0        0.1            0.52          0.0          0.0           6.3          79.2 Larceny Theft
fewest     3                       Seacliff           12.7        0.1            1.03          0.7          5.3           8.7          68.4      Burglary
fewest     4                   McLaren Park           13.0        0.1            0.95          1.0          7.7           5.7          43.6 Larceny Theft
fewest     5                     Twin Peaks           32.7        0.4            0.72          1.7          5.1          24.0          73.5 Larceny Theft
```

## How this was produced

- Source: SFPD Incident Reports (data.sf.gov, wg3w-h783), 2022-2024, cleaned and summarised with Spark in Task 1.
- Summary model: openai/gpt-oss-120b on Groq, temperature 0.
- Number check: every number in the summary was compared with the rows above (common/numcheck.py).
- Attempt 1: number check passed.
