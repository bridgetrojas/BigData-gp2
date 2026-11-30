"""
Task 4 - Hotel search, cheapest option, nearby alternatives.
Owner: Akshay Arora (B)

Xotelo location key for San Francisco: g60713 (SerpApi Google Hotels as backup).
Contract:
    search_hotels(check_in, nights, guests, max_price, month) -> (DataFrame, {source, retrieved_at})
    nearby(hotel_key, radius_km=2) -> DataFrame
Outputs: output/t4_hotels.csv, output/t4_nearby.csv
"""
