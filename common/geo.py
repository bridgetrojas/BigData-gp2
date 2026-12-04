"""
Geometry helpers, written by hand (no shapely / geopy).
Owner: Akshay Arora (B)
"""
import json
import math
from functools import lru_cache
from pathlib import Path

import requests

BOUNDARY_FILE = Path(__file__).resolve().parents[1] / "data" / "boundaries" / "sf_analysis_neighborhoods.geojson"
BOUNDARY_URL = "https://data.sf.gov/resource/j2bu-swwd.geojson?$limit=100"
EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1, lon1, lat2, lon2):
    """Straight-line distance over the Earth's surface between two points, in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = p2 - p1
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def _in_ring(lon, lat, ring):
    """Ray casting: shoot a ray east from the point and flip 'inside' at every edge it crosses."""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat):  # the edge spans the point's latitude
            x_cross = xi + (lat - yi) * (xj - xi) / (yj - yi)
            if lon < x_cross:         # the crossing is east of the point
                inside = not inside
        j = i
    return inside


def point_in_polygon(lon, lat, polygon):
    """polygon is a GeoJSON Polygon: [outer ring, hole ring, ...]."""
    if not _in_ring(lon, lat, polygon[0]):
        return False
    return not any(_in_ring(lon, lat, hole) for hole in polygon[1:])


@lru_cache(maxsize=1)
def _boundaries():
    """Load the neighbourhood outlines, downloading them once if the file is missing."""
    if not BOUNDARY_FILE.exists():
        reply = requests.get(BOUNDARY_URL, timeout=60, headers={"User-Agent": "SafeStay-CS4371-Group44"})
        reply.raise_for_status()
        BOUNDARY_FILE.parent.mkdir(parents=True, exist_ok=True)
        BOUNDARY_FILE.write_text(reply.text, encoding="utf-8")
    shapes = []
    for feature in json.loads(BOUNDARY_FILE.read_text(encoding="utf-8"))["features"]:
        geometry = feature["geometry"]
        # A MultiPolygon is several separate pieces (for example islands).
        polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        shapes.append((feature["properties"]["nhood"], polygons))
    return shapes


def neighbourhood_of(lat, lon):
    """Name of the neighbourhood containing the point, or None if it is outside all of them."""
    for name, polygons in _boundaries():
        if any(point_in_polygon(lon, lat, p) for p in polygons):
            return name
    return None
