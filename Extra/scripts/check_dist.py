import math

def dist_sq(lat1, lon1, lat2, lon2):
    return (lat1 - lat2)**2 + (lon1 - lon2)**2

q_lat = 19.12192979548611
q_lon = 72.92344020022196

n599_lat = 19.1289157
n599_lon = 72.9202398

n432_lat = 19.1261885
n432_lon = 72.9168847

d599 = dist_sq(q_lat, q_lon, n599_lat, n599_lon)
d432 = dist_sq(q_lat, q_lon, n432_lat, n432_lon)

print(f"Node 599 dist sq: {d599:.10f}")
print(f"Node 432 dist sq: {d432:.10f}")

if d599 < d432:
    print("Node 599 is closer")
else:
    print("Node 432 is closer")
