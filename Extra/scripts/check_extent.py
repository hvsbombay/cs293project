import json

with open('Testcases/graph.json', 'r') as f:
    data = json.load(f)

lats = [n['lat'] for n in data['nodes']]
lons = [n['lon'] for n in data['nodes']]

min_lat, max_lat = min(lats), max(lats)
min_lon, max_lon = min(lons), max(lons)

print(f"Lat range: {min_lat} to {max_lat} (diff: {max_lat-min_lat})")
print(f"Lon range: {min_lon} to {max_lon} (diff: {max_lon-min_lon})")

if (max_lat - min_lat) > 0.1 or (max_lon - min_lon) > 0.1:
    print("Code would use Haversine")
else:
    print("Code would use Euclidean (Flat Earth)")
