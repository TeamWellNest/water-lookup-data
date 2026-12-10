"""Build the US map file: one projected, simplified SVG path per community
water system (same order as us/data/systems.csv, which is also the order of
`systems` in us-water.v1.json), plus the state outlines.

Projection and view: the Risk Map's projection (RiskMapData/pipeline/04_geometry.py):
Albers equal-area conic, spherical, parallels 30 and 60 N, centre 45 N 100 W,
with Hawaii in its own small Albers (parallels 8 and 18 N, centre 13 N 157 W)
as an inset at the bottom left, and Alaska's Aleutian parts past 180 degrees
(positive longitude) dropped from the drawing, both as the Risk Map does.
One change from the Risk Map: the Risk Map draws Alaska in place because
Canada fills the space between; on a US-only map that leaves most of the view
empty, so Alaska is drawn in the same projection but shrunk (AK_SCALE) into a
second inset at the bottom left, the usual US map layout. The view is fitted
to the lower 48 states and DC. Puerto Rico and the other territories are not
drawn (as on the Risk Map); their systems stay in the look-up.

Size: a system whose shape covers less than AMIN square viewBox units after
projection (in the inset for Alaska and Hawaii) is not drawn (its entry is
""); it stays in the look-up. The script prints the file size the map would
have at several thresholds so the choice can be checked, and the size of one
unit on the ground.

Simplification: after projection, per shape, topology-safe, tolerance grows
with the size of the shape (the Canada 04_map.py approach), then islets and
small holes pruned.

Encoding (same as the Canada map): whole viewBox units; each ring starts with
an absolute M, then relative l steps, closed with z. Only digits, space,
minus, M, l, z appear.

Reads:  us/data/systems.csv, raw/us/epa/page-*.geojson,
        ../RiskMapData/raw/census/cb_2021_us_state_20m.zip
Writes: us/data/us-map.v1.json  {meta, vb, st:"state outlines", ak_box, hi_box:[x,y,w,h], p:["path or empty", ...]}

Run (from WaterLookupData/, after 02):  ../RiskMapData/.venv/bin/python -I us/pipeline/04_map.py [AMIN]
"""
import csv, datetime, json, math, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shapely.geometry import shape, Polygon, MultiPolygon
from shapely.ops import unary_union
from common import epa_features, read_shapefile, STATE_ZIP

OUT = "us/data/us-map.v1.json"
W = 10000.0
AMIN = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0      # square viewBox units
TOL_K, TOL_MIN, TOL_MAX = 0.02, 0.8, 8.0                     # tolerance = clamp(K * sqrt(area), MIN, MAX)
PART_MIN, PART_SHARE, HOLE_MIN, HOLE_SHARE = 3.0, 0.01, 8.0, 0.01
ST_TOL, ST_PART_MIN = 2.0, 20.0
TERRITORIES = {"PR", "GU", "VI", "AS", "MP"}
t0 = time.time()

# ---------- projections (copied from the Risk Map) ----------
PHI1, PHI2, PHI0, LAM0 = map(math.radians, (30, 60, 45, -100))
n = (math.sin(PHI1) + math.sin(PHI2)) / 2
C = math.cos(PHI1) ** 2 + 2 * n * math.sin(PHI1)
rho0 = math.sqrt(C - 2 * n * math.sin(PHI0)) / n


def proj(lon, lat, lam0=LAM0, n=n, C=C, rho0=rho0):
    lam, phi = math.radians(lon), math.radians(lat)
    rho = math.sqrt(max(C - 2 * n * math.sin(phi), 0)) / n
    th = n * (lam - lam0)
    return rho * math.sin(th), rho0 - rho * math.cos(th)


HP1, HP2, HP0, HL0 = map(math.radians, (8, 18, 13, -157))
hn = (math.sin(HP1) + math.sin(HP2)) / 2
hC = math.cos(HP1) ** 2 + 2 * hn * math.sin(HP1)
hrho0 = math.sqrt(hC - 2 * hn * math.sin(HP0)) / hn


def proj_hi(lon, lat):
    return proj(lon, lat, HL0, hn, hC, hrho0)


def polys(g):
    if g is None or g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    if g.geom_type in ("MultiPolygon", "GeometryCollection"):
        out = []
        for x in g.geoms:
            out += polys(x)
        return out
    return []


def project(g, fn, drop_east=False):
    out = []
    for p in polys(g):
        if drop_east and p.bounds[0] > 0:
            continue  # Aleutian parts past 180 degrees
        out.append(Polygon([fn(x, y) for x, y in p.exterior.coords],
                           [[fn(x, y) for x, y in r.coords] for r in p.interiors]))
    return MultiPolygon(out) if len(out) > 1 else (out[0] if out else Polygon())


# ---------- load ----------
systems = list(csv.DictReader(open("us/data/systems.csv", encoding="utf-8")))
order = [r["pwsid"] for r in systems]
state_of = {r["pwsid"]: r["state"] for r in systems}
parts = {}
for f in epa_features():
    pid = " ".join(str(f["properties"].get("PWSID") or "").split()).upper()
    if pid and f.get("geometry"):
        parts.setdefault(pid, []).append(shape(f["geometry"]))
states = {}
for rec, gi in read_shapefile(STATE_ZIP):
    if rec["STUSPS"] not in TERRITORIES:
        states[rec["STUSPS"]] = shape(gi).buffer(0)
print(f"loaded {len(parts)} system shapes, {len(states)} states | {time.time() - t0:.0f} s", flush=True)

# ---------- project ----------
pools = {"main": {}, "ak": {}, "hi": {}}   # lower 48 + DC, Alaska inset, Hawaii inset
def pool_of(st):
    return "ak" if st == "AK" else "hi" if st == "HI" else "main"
for st, g in states.items():
    pools[pool_of(st)][("st", st)] = project(g, proj_hi if st == "HI" else proj, st == "AK").buffer(0)
skipped_terr = 0
for pid, gs in parts.items():
    st = state_of.get(pid, "")
    if st in TERRITORIES or not st:
        skipped_terr += 1; continue
    try:
        g = unary_union([x.buffer(0) for x in gs]) if len(gs) > 1 else gs[0].buffer(0)
    except Exception:
        g = gs[0].buffer(0)
    pools[pool_of(st)][("s", pid)] = project(g, proj_hi if st == "HI" else proj, st == "AK").buffer(0)
print(f"projected | not drawn (territory or no state): {skipped_terr} | {time.time() - t0:.0f} s", flush=True)


def bounds(pool):
    gs = [g for k, g in pool.items() if k[0] == "st"]
    return (min(g.bounds[0] for g in gs), min(g.bounds[1] for g in gs),
            max(g.bounds[2] for g in gs), max(g.bounds[3] for g in gs))


# ---------- fit: lower 48 fill the width; the two insets sit at the bottom left ----------
minx, miny, maxx, maxy = bounds(pools["main"])
pad = 0.01 * (maxx - minx)
minx -= pad; maxx += pad; miny -= pad; maxy += pad
S = W / (maxx - minx)
H = math.ceil((maxy - miny) * S)
AK_W, HI_W, GAP = 1800.0, 1100.0, 120.0     # inset widths in viewBox units (Risk Map: Hawaii 120 of 1000)
FRAME = {}                                  # pool -> (x0, y0, scale, src minx, src maxy, w, h)
x = GAP
for key, width in (("ak", AK_W), ("hi", HI_W)):
    bx0, by0, bx1, by1 = bounds(pools[key])
    sc = width / (bx1 - bx0)
    FRAME[key] = [x, 0.0, sc, bx0, by1, width, (by1 - by0) * sc]
    x += width + GAP
# the insets sit just below the lowest point of the lower 48 within their width
# (southern California, Arizona and New Mexico's borders); the view grows if needed
right = x
low = 0.0
for k, g in pools["main"].items():
    if k[0] == "st":
        for px, py in ((px, py) for p in polys(g) for px, py in p.exterior.coords):
            vx, vy = (px - minx) * S, (maxy - py) * S
            if vx <= right and vy > low:
                low = vy
top = low + GAP
for key in ("ak", "hi"):
    FRAME[key][1] = top
H = max(H, math.ceil(top + max(FRAME[k][6] for k in FRAME) + GAP))


def view(g, key):
    if key == "main":
        def tv(x, y):
            return (x - minx) * S, (maxy - y) * S
    else:
        x0, y0, sc, bx0, by1, _, _ = FRAME[key]
        def tv(x, y):
            return x0 + (x - bx0) * sc, y0 + (by1 - y) * sc
    out = []
    for p in polys(g):
        out.append(Polygon([tv(x, y) for x, y in p.exterior.coords], [[tv(x, y) for x, y in r.coords] for r in p.interiors]))
    return (MultiPolygon(out) if len(out) > 1 else (out[0] if out else Polygon())).buffer(0)


def prune(g, part_min, hole_min):
    ps = polys(g)
    if not ps:
        return g
    total = sum(p.area for p in ps)
    biggest = max(ps, key=lambda p: p.area)
    keep = []
    for p in ps:
        if p is not biggest and (p.area < part_min or p.area < total * PART_SHARE):
            continue
        holes = [r.coords for r in p.interiors if Polygon(r.coords).area >= max(hole_min, p.area * HOLE_SHARE)]
        keep.append(Polygon(p.exterior.coords, holes))
    return MultiPolygon(keep) if len(keep) > 1 else keep[0]


def ring_path(coords):
    pts = []
    for x, y in coords:
        q = (int(round(x)), int(round(y)))
        if not pts or q != pts[-1]:
            pts.append(q)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    if len(set(pts)) < 3:
        return ""
    steps = " ".join("%d %d" % (bx - ax, by - ay) for (ax, ay), (bx, by) in zip(pts, pts[1:]))
    return ("M%d %d" % pts[0] + "l" + steps + "z").replace(" -", "-")


def path(g):
    out = []
    for p in polys(g):
        for ring in [p.exterior] + list(p.interiors):
            r = ring_path(ring.coords)
            if r:
                out.append(r)
    return "".join(out)


# ---------- simplify every system, measure ----------
sys_path, sys_area = {}, {}
for pk, pool in pools.items():
    for (kind, key), g in pool.items():
        if kind != "s":
            continue
        v = view(g, pk)
        if v.is_empty:
            continue
        a = v.area
        tol = max(TOL_MIN, min(TOL_MAX, TOL_K * math.sqrt(a)))
        g2 = v.simplify(tol, preserve_topology=True).buffer(0)
        g2 = prune(g2, PART_MIN, HOLE_MIN) if not g2.is_empty else v
        d = path(g2 if not g2.is_empty else v)
        if not d:
            c = v.representative_point(); x, y = int(round(c.x)), int(round(c.y))
            d = "M%d %dl1 1-1 1-1-1z" % (x, y - 1)
        sys_path[key] = d; sys_area[key] = a
print(f"simplified {len(sys_path)} systems | {time.time() - t0:.0f} s", flush=True)

# ---------- state outlines ----------
st_parts = []
for pk, pool in pools.items():
    for (kind, key), g in sorted(pool.items()):
        if kind != "st":
            continue
        v = view(g, pk).simplify(ST_TOL, preserve_topology=True).buffer(0)
        keep = [p for p in polys(v) if p.area >= ST_PART_MIN]
        st_parts.append(path(MultiPolygon(keep) if len(keep) > 1 else (keep[0] if keep else Polygon())))
st_path = "".join(st_parts)

# ---------- size at several thresholds ----------
pop = {r["pwsid"]: int(r["population"] or 0) for r in systems}
people = sum(pop.values())
print("threshold (sq units) | systems drawn | people in drawn systems | path MB")
for th in (0, 2, 4, 8, 12, 16, 25, 50, 100):
    keys = [k for k in sys_path if sys_area[k] >= th]
    mb = (sum(len(sys_path[k]) + 3 for k in keys) + 3 * (len(order) - len(keys)) + len(st_path)) / 1e6
    print(f"  {th:>5} | {len(keys):>6,} | {100 * sum(pop.get(k, 0) for k in keys) / people:5.1f}% | {mb:.2f}")

paths = [sys_path[p] if p in sys_path and sys_area[p] >= AMIN else "" for p in order]
drawn = sum(1 for d in paths if d)
small = sum(1 for p in order if p in sys_path and sys_area[p] < AMIN)
unit_km = (1 / S) * 6371.0088   # main map; the Alaska inset is shrunk, so its units are larger
meta = {
    "v": 1, "built": datetime.date.today().isoformat(), "systems": len(paths), "drawn": drawn,
    "layout": {"vb": "SVG viewBox", "st": "state outlines (50 states and DC), one path",
               "ak_box": "Alaska inset frame [x, y, w, h] (shrunk, not to the main map's scale)",
               "hi_box": "Hawaii inset frame [x, y, w, h] (own projection and scale)",
               "p": "one path per entry in us-water.v1.json systems (same order as us/data/systems.csv); "
                    "empty when not drawn (too small to see at full view, a territory, or no shape)"},
    "projection": "Albers equal-area conic, spherical, parallels 30 and 60 N, centre 45 N 100 W (the Risk Map's); "
                  "Alaska inset in the same projection, shrunk; Hawaii inset in its own Albers (parallels 8 and 18 N, centre 13 N 157 W); "
                  "view fitted to the lower 48 states and DC",
    "min_drawn_area_sq_units": AMIN,
    "unit_km_approx": round(unit_km, 2),
    "credit": "Water system boundaries: US EPA, Community Water System Service Area Boundaries v3.0 "
              "(Copyright (c) 2025 US EPA, MIT License); boundaries are estimates. "
              "State outlines: US Census Bureau, 2021 cartographic boundary files.",
}
out = {"meta": meta, "vb": [0, 0, int(W), int(H)], "st": st_path,
       "ak_box": [round(FRAME["ak"][0] - 40), round(FRAME["ak"][1] - 40), round(FRAME["ak"][5] + 80), round(FRAME["ak"][6] + 80)],
       "hi_box": [round(FRAME["hi"][0] - 40), round(FRAME["hi"][1] - 40), round(FRAME["hi"][5] + 80), round(FRAME["hi"][6] + 80)],
       "p": paths}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, separators=(",", ":"))
size = os.path.getsize(OUT)
print(f"viewBox {out['vb']} | one unit ~ {unit_km:.2f} km | drawn {drawn:,} of {len(paths):,} "
      f"(under {AMIN} sq units, not drawn: {small:,}; no shape or territory: {len(paths) - drawn - small:,}) | "
      f"people in drawn systems {100 * sum(pop[p] for p, d in zip(order, paths) if d) / people:.1f}% | "
      f"state outline chars {len(st_path):,} | us-map.v1.json {size / 1e6:.2f} MB | {time.time() - t0:.0f} s")
