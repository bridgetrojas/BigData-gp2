"""
Task 5 - Request parsing and answer generation for the assistant.
Owner: Zina Assali (D)

Contract:
    parse_request(message, state) -> dict  fields: city, check_in, nights, guests,
                                           max_price_per_night, month, preferences
    answer(request) -> (text, sources)     runs t2/t4/t6/t8, sends only their results to the LLM,
                                           applies common.numcheck before returning
Output: output/t5_transcripts.md (at least 5 conversations)
"""
