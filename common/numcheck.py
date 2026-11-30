"""
Number check for grounded LLM summaries (Tasks 2, 5, 8).
Owner: Andrew Cross (C)

Contract:
    check_numbers(summary_text, rows) -> (passed: bool, bad_numbers: list)
        Every number in summary_text must appear in the rows that were sent to the LLM
        (allow for rounding, percentages and ratios).
"""
