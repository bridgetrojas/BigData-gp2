# eval/

`test_requests.json`: at least 20 Task 7 requests (Appendix B adapted to San Francisco and future dates,
plus our own), each with the correct JSON fields written by hand **before** running them.
Keep the Miami request exactly as written; the assistant must decline it.

Format: each request has `messages` (one or more turns), the hand-labelled `expected` fields,
`expected_tasks`, `preferences_keywords` and `expected_kind` (`answer`, `ask` or `decline`).
`today` fixes the date used for relative dates ("next weekend"), so the labels stay correct
whatever day the evaluation runs. Run it with `python -m tasks.t7_evaluate`.
