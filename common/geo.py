"""
Geometry helpers, written by hand (no shapely / geopy).
Owner: Akshay Arora (B)

Contract:
    point_in_polygon(lon, lat, polygon) -> bool      ray-casting method
    haversine_km(lat1, lon1, lat2, lon2) -> float
    neighbourhood_of(lat, lon) -> str | None         uses data/boundaries/sf_analysis_neighborhoods.geojson
                                                      (dataset j2bu-swwd), handles MultiPolygons
Neighbourhood names must match analysis_neighborhood in the Task 1 output.
"""
