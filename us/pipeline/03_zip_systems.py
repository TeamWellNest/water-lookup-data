"""ZIP code (Census ZCTA) -> the community water systems that serve it, by
spatial overlap of the ZCTA shape with EPA's service area boundaries.

Rules (from the build brief):
  - keep a system for a ZCTA when the overlap is at least 5 percent of the
    ZCTA's area, OR the ZCTA covers at least 20 percent of the system's area
    (so a small town inside a big rural ZIP code is still listed);
  - sort by overlap share of the ZCTA, largest first; cap at 8;
  - store the share as a whole percent of the ZCTA's area (0 to 100), so the
    page can say "most of this ZIP code" or "part of this ZIP code".
A ZCTA with nothing kept has no community system on file: rural homes on
private wells, or a gap in EPA's boundaries. It is left out of the table.

Areas are measured on an equal-area projection (US Albers, EPSG:5070
parameters, spherical) so shares are true area shares. A PWSID drawn as more
than one feature is unioned first.

Reads:  raw/us/census/cb_2020_us_zcta520_500k.zip  (from 01)
        raw/us/epa/page-*.geojson                  (from 01)
        us/data/systems.csv                        (from 02, names for the spot checks)
Writes: raw/us/work/zip_systems.json   {"10001": [["NY7003493", 100], ...], ...}

Run (from WaterLookupData/):  ../RiskMapData/.venv/bin/python -I us/pipeline/03_zip_systems.py
"""
import csv, json, math, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shapely.geometry import shape, Polygon, MultiPolygon
from shapely.ops import unary_union, transform
from shapely.strtree import STRtree
from shapely import prepared
from common import epa_features, read_shapefile, ZCTA_ZIP, WORK

OUT = os.path.join(WORK, "zip_systems.json")
MIN_ZIP_SHARE, MIN_SYS_SHARE, CAP = 0.05, 0.20, 8
SPOT = ["10001", "60601", "90012", "77002", "85003", "19103", "98101", "80202", "02108", "30303",
        "33130", "48226", "55401", "97204", "20001"]

# Albers equal-area conic, spherical, US parameters (29.5 / 45.5, centre 23 N 96 W); metres
R = 6371008.8
P1, P2, P0, L0 = map(math.radians, (29.5, 45.5, 23.0, -96.0))
N = (math.sin(P1) + math.sin(P2)) / 2
C = math.cos(P1) ** 2 + 2 * N * math.sin(P1)
RHO0 = R * math.sqrt(C - 2 * N * math.sin(P0)) / N


def albers(x, y, z=None):
    import numpy as np
    lam, phi = np.radians(x), np.radians(y)
    rho = R * np.sqrt(np.maximum(C - 2 * N * np.sin(phi), 0)) / N
    th = N * (lam - L0)
    return rho * np.sin(th), RHO0 - rho * np.cos(th)


def fix_lon(g):
    """Aleutian parts past the antimeridian (positive longitude) shifted to -180..-190
    so they stay next to Alaska in the projection."""
    def f(x, y, z=None):
        import numpy as np
        x = np.asarray(x)
        return np.where(x > 0, x - 360, x), y
    return transform(f, g)


def main():
    t0 = time.time()
    names = {}
    with open("us/data/systems.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            names[r["pwsid"]] = r["name"]
    parts = {}
    for f in epa_features():
        a = f["properties"]; g = f.get("geometry")
        pid = " ".join(str(a.get("PWSID") or "").split()).upper()
        if not pid or not g:
            continue
        parts.setdefault(pid, []).append(shape(g))
    ids, geoms, bad = [], [], 0
    for pid, gs in parts.items():
        try:
            g = unary_union([x.buffer(0) for x in gs]) if len(gs) > 1 else gs[0].buffer(0)
            if g.bounds[0] < -170 or (g.bounds[2] > 170 and pid.startswith("AK")):
                g = fix_lon(g)
            g = transform(albers, g).buffer(0)
        except Exception:
            bad += 1; continue
        if g.is_empty:
            bad += 1; continue
        ids.append(pid); geoms.append(g)
    sys_area = [g.area for g in geoms]
    tree = STRtree(geoms)
    print(f"systems with a shape: {len(ids)} | unusable shapes: {bad} | {time.time() - t0:.0f} s", flush=True)

    out, counts, nz = {}, {"1": 0, "2-4": 0, "5+": 0, "none": 0}, 0
    capped = 0
    for rec, gi in read_shapefile(ZCTA_ZIP):
        z = rec["ZCTA5CE20"]
        nz += 1
        zg = shape(gi)
        if zg.bounds[0] < -170:
            zg = fix_lon(zg)
        zg = transform(albers, zg).buffer(0)
        za = zg.area or 1e-9
        pz = prepared.prep(zg)
        hits = []
        for i in tree.query(zg):
            g = geoms[i]
            if not pz.intersects(g):
                continue
            if pz.contains(g):
                a = sys_area[i]
            else:
                try:
                    a = zg.intersection(g).area
                except Exception:
                    a = zg.buffer(0).intersection(g.buffer(0)).area
            if a <= 0:
                continue
            if a / za >= MIN_ZIP_SHARE or a / (sys_area[i] or 1e-9) >= MIN_SYS_SHARE:
                hits.append((a / za, ids[i]))
        hits.sort(key=lambda h: (-h[0], h[1]))
        if len(hits) > CAP:
            capped += 1
        hits = hits[:CAP]
        k = len(hits)
        counts["none" if k == 0 else "1" if k == 1 else "2-4" if k <= 4 else "5+"] += 1
        if hits:
            out[z] = [[pid, min(100, int(round(100 * sh)))] for sh, pid in hits]
        if nz % 3000 == 0:
            print(f"  {nz} ZCTAs | {time.time() - t0:.0f} s", flush=True)
    os.makedirs(WORK, exist_ok=True)
    json.dump(out, open(OUT, "w"), separators=(",", ":"), sort_keys=True)
    print(f"ZCTAs in file: {nz} | with at least one system: {len(out)} | exactly one: {counts['1']} | "
          f"2 to 4: {counts['2-4']} | 5 or more: {counts['5+']} | none: {counts['none']} | more than {CAP} cut to {CAP}: {capped}")
    print("spot checks (share of the ZIP code's area, percent):")
    for z in SPOT:
        print(f"  {z}: " + ("; ".join(f"{names.get(p, p)} ({p}) {s}%" for p, s in out.get(z, [])) or "nothing"))
    print(f"wrote {OUT} in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
