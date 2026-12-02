"""Adds lat/lng to every hospital in data.json (run once on your computer).

pip install geopy
python geocode.py

Uses OpenStreetMap's free Nominatim service: about 1 request per second, so
50 hospitals take a few minutes. Results are approximate. After it finishes,
open 8-10 of the printed map links and check the pin is on the right hospital.
Fix any failures by hand: in Google Maps, right-click the hospital and click
the coordinates to copy them, then paste lat and lng into data.json.
"""
import json
import time

from geopy.geocoders import Nominatim

PATH = "data.json"
TN = (8.0, 13.6, 76.2, 80.4)  # rough lat_min, lat_max, lng_min, lng_max of Tamil Nadu

geo = Nominatim(user_agent="medictn-student-project")


def in_tn(lat, lng):
    return TN[0] <= lat <= TN[1] and TN[2] <= lng <= TN[3]


def find(h):
    short = h["name"].split(",")[0].split("/")[0].split("(")[0].strip()
    parts = [p.strip() for p in h["address"].split(",")]
    area = ", ".join(parts[1:]) if len(parts) > 1 else h["address"]
    queries = [
        f"{h['name']}, {h['city']}, Tamil Nadu, India",
        f"{short}, {h['city']}, Tamil Nadu, India",
        f"{h['name']}, {h['address']}",
        f"{area}, Tamil Nadu, India",   # area only: approximate
    ]
    for i, q in enumerate(queries, 1):
        try:
            loc = geo.geocode(q, timeout=10, country_codes="in")
        except Exception as e:
            print("   error:", e)
            loc = None
        time.sleep(1.1)  # Nominatim allows at most 1 request per second
        if loc and in_tn(loc.latitude, loc.longitude):
            return round(loc.latitude, 6), round(loc.longitude, 6), i
    return None


data = json.load(open(PATH, encoding="utf-8"))
failed = []
for h in data:
    if h.get("lat") is not None and h.get("lng") is not None:
        continue  # already has coordinates
    found = find(h)
    if found:
        h["lat"], h["lng"], used = found
        note = "" if used <= 2 else ("  (AREA ONLY: approximate, check this one)" if used == 4 else "  (matched on the address: check this one)")
        print(f"{h['id']} {h['name']}: https://www.google.com/maps?q={h['lat']},{h['lng']}{note}")
    else:
        h["lat"], h["lng"] = None, None
        failed.append(h["id"])
        print(f"{h['id']} {h['name']}: NOT FOUND")
    json.dump(data, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

print("\nDone. Not found:", failed or "none")
