## Task 7 results

| Measure | Result |
|---|---|
| Field accuracy (fields correct / fields scored) | 143/143 = 100.0% |
| Requests with every field correct | 24/24 |
| Tasks recognised correctly | 22/24 |
| Correct behaviour (answer / ask / decline) | 23/24 |
| ... expected ask | 6/6 |
| ... expected decline | 4/4 |
| ... expected answer | 13/14 |
| Answers passing the number check | 13/13 |
| Mean time per request | 25.9 s (max 142.2 s) |
| Mean LLM calls per request | 1.71 |
| Mean live HTTP calls per request | 2.00 |

## Failures (for the failure analysis)

- **#7** "Compare Booking.com and Agoda prices for the cheapest three hotels in my city next month.": tasks compare_sites (expected compare_sites,hotels)
- **#19** "Show me the persons versus property split for the busiest areas in March.": behaviour decline (expected answer); tasks - (expected outlook)
