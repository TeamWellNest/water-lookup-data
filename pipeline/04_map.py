"""Build the map file for the Water Report Finder page: one projected,
simplified SVG path per place in data/water.v1.json (same order as its
`places` array), plus the province and territory outlines.

Projection: Albers equal-area conic (the Risk Map's projection family),
spherical, standard parallels 50 N and 70 N, centered on 96 W (the usual
parameters for a map of Canada alone). The view is cropped at the top like the
Risk Map's: the High Arctic band north of the most northern place (Grise Fiord,
about 76.4 N) is cut from the view, so the south gets the room. Only
uninhabited islands are lost.

Land only: the census subdivision (CSD) shapes from 01_boundaries.py come from
the Digital Boundary Files service (the Cartographic one timed out on Dec 9,
2026), whose shapes run out into lakes and sea. Each CSD is clipped to its own
census division's CARTOGRAPHIC (land-only) shape, read in place from
../RiskMapData/raw/statcan/, so Toronto stops at the lakeshore.

Simplification: after projection, per shape, topology-safe, with a tolerance
that grows with the size of the shape (big northern areas coarse, small towns
fine), then tiny islets and lakes are pruned (as the Risk Map does). The
province outlines are the union of the same simplified shapes (places with no
people included), so their edges sit on the place edges.

Encoding: coordinates are whole viewBox units (viewBox width 10000); each ring
starts with an absolute M, then relative l steps, closed with z. Only the
characters digits, space, minus, M, l, z appear; the page checks every path
against a strict pattern before it draws it.

Reads:  raw/statcan/csd_2021_wgs84_generalized0.002deg.geojson   (from 01)
        ../RiskMapData/raw/statcan/lcd_000b21s_e_cartographic_wgs84_generalized0.002deg.geojson
        pipeline/out/place_ids.json      csduid per place index (from 03)
Writes: data/map.v1.json   {meta, vb:[0,0,W,H], prov:"outline path", p:["path or empty", ...]}
                           p[i] is the shape of water.v1.json places[i]; "" when
                           the place has no drawable shape.

Run (from WaterLookupData/, after 03_assemble.py):
    ../RiskMapData/.venv/bin/python -I pipeline/04_map.py
"""
import datetime, json, math, os, time
from shapely.geometry import shape, Polygon, MultiPolygon
from shapely.ops import unary_union

CSD_FILE = "raw/statcan/csd_2021_wgs84_generalized0.002deg.geojson"
CD_FILE = "../RiskMapData/raw/statcan/lcd_000b21s_e_cartographic_wgs84_generalized0.002deg.geojson"
IDS_FILE = "pipeline/out/place_ids.json"
WATER = "data/water.v1.json"
OUT = "data/map.v1.json"
W = 10000.0              # viewBox width; coordinates are whole units
TOP_LAT_PAD = 0.35       # degrees of room kept above the most northern place
TOL_K, TOL_MIN, TOL_MAX = 0.008, 0.4, 12.0   # tolerance = clamp(K * sqrt(area), MIN, MAX), viewBox units
PART_MIN, PART_SHARE = 0.6, 0.0008            # islets: under 0.6 sq units, or under 0.08% of the shape, are dropped
HOLE_MIN, HOLE_SHARE = 2.0, 0.002             # lakes inside a shape: same idea
PROV_PART_MIN, PROV_HOLE_MIN = 6.0, 40.0      # outline: islets and inner slivers dropped

t0 = time.time()

# ---------- projection: Albers equal-area conic, spherical ----------
PHI1, PHI2, PHI0, LAM0 = map(math.radians, (50, 70, 40, -96))
N = (math.sin(PHI1) + math.sin(PHI2)) / 2
C = math.cos(PHI1) ** 2 + 2 * N * math.sin(PHI1)
RHO0 = math.sqrt(C - 2 * N * math.sin(PHI0)) / N


def proj(lon, lat):
    lam, phi = math.radians(lon), math.radians(lat)
    rho = math.sqrt(max(C - 2 * N * math.sin(phi), 0)) / N
    th = N * (lam - LAM0)
    return rho * math.sin(th), RHO0 - rho * math.cos(th)


def polys(g):
    if g is None or g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    if g.geom_type == "MultiPolygon":
        return list(g.geoms)
    if g.geom_type == "GeometryCollection":
        out = []
        for x in g.geoms:
            out += polys(x)
        return out
    return []


def project(g):
    out = []
    for p in polys(g):
        ext = [proj(x, y) for x, y in p.exterior.coords]
        ints = [[proj(x, y) for x, y in r.coords] for r in p.interiors]
        out.append(Polygon(ext, ints))
    return MultiPolygon(out) if len(out) > 1 else (out[0] if out else Polygon())


# ---------- load ----------
ids = json.load(open(IDS_FILE))
water_n = len(json.load(open(WATER))["places"])
if water_n != len(ids):
    raise SystemExit(f"place_ids.json has {len(ids)} places, water.v1.json has {water_n}: rerun 03_assemble.py first")
csd = {}
for f in json.load(open(CSD_FILE))["features"]:
    p = f["properties"]
    csd[str(p["CSDUID"])] = (str(p["PRUID"]), shape(f["geometry"]).buffer(0))
cd = {}
for f in json.load(open(CD_FILE))["features"]:
    cd[str(f["properties"]["CDUID"])] = shape(f["geometry"]).buffer(0)
print(f"loaded {len(csd)} CSDs, {len(cd)} census divisions | {time.time() - t0:.1f} s")

# ---------- clip to land, project ----------
proj_geom, clipped_away = {}, 0
for uid, (pr, g) in csd.items():
    land = cd.get(uid[:4])
    if land is not None:
        g2 = g.intersection(land)
        if g2.is_empty or g2.area < g.area * 0.002:
            clipped_away += 1   # a CSD that is (almost) all water in the cartographic file: keep its own shape
        else:
            g = g2
    proj_geom[uid] = (pr, project(g).buffer(0))
print(f"clipped to land; {clipped_away} kept unclipped | {time.time() - t0:.1f} s")

# ---------- fit: crop the High Arctic above the most northern place ----------
drawn_ids = [u for u in ids if u in proj_geom]
top_lat = max(csd[u][1].bounds[3] for u in drawn_ids)
north_place = max(drawn_ids, key=lambda u: proj_geom[u][1].bounds[3])
minx = min(g.bounds[0] for _, g in proj_geom.values())
maxx = max(g.bounds[2] for _, g in proj_geom.values())
miny = min(g.bounds[1] for _, g in proj_geom.values())
# the top edge: the highest projected point of any place, plus a little room
pad = proj(-96, 76 + TOP_LAT_PAD)[1] - proj(-96, 76)[1]
maxy = proj_geom[north_place][1].bounds[3] + pad
S = W / (maxx - minx)
H = math.ceil((maxy - miny) * S)


def to_view(g):
    out = []
    for p in polys(g):
        ext = [((x - minx) * S, (maxy - y) * S) for x, y in p.exterior.coords]
        ints = [[((x - minx) * S, (maxy - y) * S) for x, y in r.coords] for r in p.interiors]
        out.append(Polygon(ext, ints))
    return MultiPolygon(out) if len(out) > 1 else (out[0] if out else Polygon())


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
        holes = [r.coords for r in p.interiors
                 if Polygon(r.coords).area >= max(hole_min, p.area * HOLE_SHARE)]
        keep.append(Polygon(p.exterior.coords, holes))
    return MultiPolygon(keep) if len(keep) > 1 else keep[0]


view = {}
for uid, (pr, g) in proj_geom.items():
    g = to_view(g).buffer(0)
    if g.is_empty:
        continue
    tol = max(TOL_MIN, min(TOL_MAX, TOL_K * math.sqrt(g.area)))
    g2 = g.simplify(tol, preserve_topology=True).buffer(0)
    g2 = prune(g2, PART_MIN, HOLE_MIN) if not g2.is_empty else g
    view[uid] = (pr, g2 if not g2.is_empty else g)
print(f"simplified {len(view)} shapes | {time.time() - t0:.1f} s")


# ---------- path encoding: absolute M per ring, relative l steps, whole units ----------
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
    out = ["M%d %d" % pts[0]]
    steps = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        steps.append("%d %d" % (bx - ax, by - ay))
    out.append("l" + " ".join(steps) + "z")
    return "".join(out).replace(" -", "-")


def path(g):
    parts = []
    for p in polys(g):
        for ring in [p.exterior] + list(p.interiors):
            r = ring_path(ring.coords)
            if r:
                parts.append(r)
    return "".join(parts)


paths, missing, empty = [], 0, 0
for uid in ids:
    if uid not in view:
        paths.append(""); missing += 1; continue
    d = path(view[uid][1])
    if not d:
        # smaller than one viewBox unit (about half a kilometre): a small diamond
        # on its centre, so the place can still be found and clicked at full zoom
        c = view[uid][1].representative_point()
        x, y = int(round(c.x)), int(round(c.y))
        d = "M%d %dl1 1-1 1-1-1z" % (x, y - 1)
        empty += 1
    paths.append(d)

# ---------- province and territory outlines from the same simplified shapes ----------
groups = {}
for uid, (pr, g) in view.items():
    groups.setdefault(pr, []).append(g.buffer(0.6, join_style=2))
prov_parts = []
for pr, gs in sorted(groups.items()):
    u = unary_union(gs).buffer(-0.6, join_style=2)
    u = u.simplify(0.8, preserve_topology=True).buffer(0)
    ps = polys(u)
    keep = []
    for p in ps:
        if p.area < PROV_PART_MIN:
            continue
        keep.append(Polygon(p.exterior.coords, [r.coords for r in p.interiors if Polygon(r.coords).area >= PROV_HOLE_MIN]))
    prov_parts.append(path(MultiPolygon(keep) if len(keep) > 1 else (keep[0] if keep else Polygon())))
prov = "".join(prov_parts)
print(f"outlines | {time.time() - t0:.1f} s")

meta = {
    "v": 1,
    "built": datetime.date.today().isoformat(),
    "places": len(paths),
    "layout": {"vb": "SVG viewBox", "prov": "province and territory outlines, one path",
               "p": "one path per entry in water.v1.json places, same order; empty when not drawable"},
    "projection": "Albers equal-area conic, spherical, parallels 50 and 70 N, center 96 W; "
                  f"view cropped at the top above the most northern place ({top_lat:.1f} N)",
    "credit": "Adapted from Statistics Canada, 2021 Census Boundary Files (census subdivisions, census divisions). "
              "This does not constitute an endorsement by Statistics Canada of this product. "
              "Contains information licensed under the Open Government Licence - Canada.",
}
out = {"meta": meta, "vb": [0, 0, int(W), int(H)], "prov": prov, "p": paths}
os.makedirs("data", exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
size = os.path.getsize(OUT)
drawn = sum(1 for d in paths if d)
print(f"viewBox {out['vb']} | top of view {top_lat:.2f} N ({north_place}) | paths drawn {drawn} of {len(paths)} "
      f"(no boundary {missing}; {empty} under one unit drawn as a small diamond) | place chars {sum(map(len, paths)):,} | outline chars {len(prov):,} "
      f"| map.v1.json {size / 1e6:.2f} MB | {time.time() - t0:.1f} s")
