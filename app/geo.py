import math

from app.config import settings

# Default user coordinates per city = centroid of that city's restaurants in the
# dataset (computed from data/twiggy_genie_v1/restaurants.json). Eval profiles and
# signups without explicit lat/lng use these so travel times stay realistic.
CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9680, 77.5871),
    "Mumbai": (19.0590, 72.8782),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Pune": (18.5116, 73.8745),
    "Chennai": (13.0689, 80.2747),
}

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, a)))


def travel_minutes(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    distance_km = haversine_km(lat1, lng1, lat2, lng2)
    return max(1, math.ceil(distance_km / settings.travel_speed_kmh * 60))


def delivery_eta_minutes(prep_minutes: int, r_lat: float, r_lng: float, u_lat: float, u_lng: float) -> int:
    """ETA = prep time + distance-based travel time (dataset README formula)."""
    return int(prep_minutes) + travel_minutes(r_lat, r_lng, u_lat, u_lng)


def city_center(city: str) -> tuple[float, float] | None:
    if not city:
        return None
    for name, coords in CITY_CENTERS.items():
        if name.lower() == city.strip().lower():
            return coords
    return None


def user_location(user) -> tuple[float, float]:
    """Explicit lat/lng if set, otherwise the user's city centroid, else 0,0."""
    if user.lat is not None and user.lng is not None:
        return float(user.lat), float(user.lng)
    center = city_center(user.city)
    if center:
        return center
    return 0.0, 0.0
