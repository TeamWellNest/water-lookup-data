"""For each postal area (forward sortation area, FSA: the first three
characters of a Canadian postal code), list the census subdivisions (CSDs:
cities, towns, townships, reserves) it overlaps, by spatial join. Same
pattern as RiskMapData/pipeline/03_lookups.py.

Rules:
  - keep a CSD for an FSA when the overlap is at least 2 percent of the FSA's
    area OR at least 20 percent of the CSD's area. A CSD's area here is its
    LAND area, measured as its total overlap with all postal areas (which are
    land only), so a lakeshore or coastal CSD drawn out over the water is not
    penalized;
  - drop CSDs whose 2021 population is a true 0; keep CSDs with NO count
    ("..", incompletely enumerated reserves such as Six Nations), sorted last;
  - sort by CSD population, largest first; cap at 12;
  - an FSA where nothing passes keeps its single largest populated overlap,
    so every FSA that touches a populated place answers with something.

Reads:  raw/statcan/csd_2021_wgs84_generalized0.002deg.geojson (from 01)
        ../RiskMapData/raw/statcan/lfsa000b21s_e_cartographic_wgs84_generalized0.0005deg.geojson
        pipeline/out/csd_pop.csv, raw/statcan/98100002.csv (which counts are missing)
Writes: pipeline/out/fsa_places.json   {"K2P": ["3506008", ...], ...}
Prints how many FSAs map to exactly one place, 2 to 4, and 5 or more.

Run (from WaterLookupData/):  ../RiskMapData/.venv/bin/python -I pipeline/02_fsa_places.py
"""
import csv, json, time
from shapely.geometry import shape
from shapely.strtree import STRtree

CSD_FILE = "raw/statcan/csd_2021_wgs84_generalized0.002deg.geojson"
FSA_FILE = "../RiskMapData/raw/statcan/lfsa000b21s_e_cartographic_wgs84_generalized0.0005deg.geojson"
POP_FILE = "pipeline/out/csd_pop.csv"
OUT = "pipeline/out/fsa_places.json"
MIN_FSA_SHARE, MIN_CSD_SHARE, CAP = 0.02, 0.20, 12


def no_count_csds(path="raw/statcan/98100002.csv"):
    """CSDs with NO 2021 population count ('..': incompletely enumerated reserves
    such as Six Nations and Kahnawake). csd_pop.csv shows them as 0; they are
    kept, unlike places whose count is a true zero."""
    out = set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f); next(r, None)
        for row in r:
            if len(row) > 4 and row[2].startswith("2021A0005") and row[4].strip() in ("..", "x", "F", ""):
                out.add(row[2][-7:])
    return out


def main():
    t0 = time.time()
    pop = {}
    with open(POP_FILE, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                pop[row["csduid"].strip()] = int(row["population"] or 0)
            except ValueError:
                pop[row["csduid"].strip()] = 0
    nocount = no_count_csds()
    for uid in nocount:
        pop[uid] = -1  # no count: kept, sorted after every counted place
    csds = json.load(open(CSD_FILE))["features"]
    fsas = json.load(open(FSA_FILE))["features"]
    geoms, ids = [], []
    for c in csds:
        uid = str(c["properties"]["CSDUID"])
        if pop.get(uid, 0) == 0 or uid not in pop or not c.get("geometry"):
            continue
        geoms.append(shape(c["geometry"]).buffer(0))
        ids.append(uid)
    tree = STRtree(geoms)
    # pass 1: every FSA x CSD overlap, and each CSD's land area (sum of its overlaps)
    land = [0.0] * len(geoms)
    overlaps = []
    for f in fsas:
        fid = f["properties"]["CFSAUID"]
        g = shape(f["geometry"]).buffer(0)
        hits = []
        for i in tree.query(g, predicate="intersects"):
            a = g.intersection(geoms[i]).area
            if a > 0:
                hits.append((a, i))
                land[i] += a
        overlaps.append((fid, g.area or 1e-12, hits))
    areas = land
    # pass 2: apply the rules
    out, fallback, empty = {}, 0, 0
    for fid, ga, hits in overlaps:
        keep = [i for a, i in hits if a / ga >= MIN_FSA_SHARE or (areas[i] and a / areas[i] >= MIN_CSD_SHARE)]
        if not keep and hits:
            keep = [max(hits)[1]]
            fallback += 1
        if not keep:
            empty += 1
            continue
        keep.sort(key=lambda i: -pop[ids[i]])
        out[fid] = [ids[i] for i in keep[:CAP]]
    json.dump(out, open(OUT, "w"), separators=(",", ":"), sort_keys=True)
    n = [len(v) for v in out.values()]
    print(f"FSAs in file: {len(fsas)} | mapped: {len(out)} | no populated overlap: {empty} | kept by largest-overlap fallback: {fallback}")
    print(f"exactly one place: {sum(1 for x in n if x == 1)} | 2 to 4: {sum(1 for x in n if 2 <= x <= 4)} | 5 or more: {sum(1 for x in n if x >= 5)} | capped at {CAP}: {sum(1 for x in n if x >= CAP)}")
    print("wrote", OUT, "in", round(time.time() - t0, 1), "s")


if __name__ == "__main__":
    main()
