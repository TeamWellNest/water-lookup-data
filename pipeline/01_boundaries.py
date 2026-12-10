"""Download the 2021 census subdivision (CSD) boundaries from the Statistics
Canada public REST service, in WGS84 (outSR 4326), generalized on the server
(maxAllowableOffset 0.002 degrees). Fields: CSDUID, CSDNAME, CSDTYPE, PRUID.

Source order: the Cartographic Boundary Files service (layer 9) first. If its
query endpoint does not answer (on Dec 9, 2026 it returned 504 Gateway
Time-out on every query while the Digital Boundary Files service answered at
once), the Digital Boundary Files service (layer 9, same CSDs, same fields;
its shapes run out into lakes and sea) is used instead. 02_fsa_places.py
measures each CSD by its overlap with the land-only postal areas, so either
source gives the same join. The source used is written to SOURCE_USED.txt.

Reads:  nothing local.
Writes: raw/statcan/csd_2021_wgs84_generalized0.002deg.geojson
        raw/statcan/csd_2021_SOURCE_USED.txt
        (raw/ is never committed).

Polite paging: 250 features per request, a short pause between pages, up to
5 tries per page with a growing wait. Plain Python, no extra packages.

Run (from WaterLookupData/):  ../RiskMapData/.venv/bin/python -I pipeline/01_boundaries.py
"""
import json, os, sys, time, urllib.parse, urllib.request

SERVICES = [
    "https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer/9/query",
    "https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Digital_boundary_files/MapServer/9/query",
]
BASE = SERVICES[0]
OUT = "raw/statcan/csd_2021_wgs84_generalized0.002deg.geojson"
USED = "raw/statcan/csd_2021_SOURCE_USED.txt"
PAGE = 250
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def get(params, tries=5, timeout=120):
    url = BASE + "?" + urllib.parse.urlencode(params)
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            if "error" in data:
                raise RuntimeError(str(data["error"])[:200])
            return data
        except Exception as e:  # network error, timeout, server error: wait and retry
            last = e
            wait = 3 * (attempt + 1)
            print(f"  retry {attempt + 1} in {wait}s: {str(e)[:120]}", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"giving up after {tries} tries: {last}")


def pick_service():
    """First service whose query endpoint answers a small count request."""
    global BASE
    for svc in SERVICES:
        BASE = svc
        try:
            n = get({"where": "OBJECTID>0", "returnCountOnly": "true", "f": "json"}, tries=1, timeout=45).get("count")
            if n:
                print("using", svc, flush=True)
                return n
        except RuntimeError as e:
            print("no answer from", svc, "-", str(e)[:100], flush=True)
    raise SystemExit("no StatCan boundary service answered; try again later")


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    total = pick_service()
    print("CSDs on the server:", total, flush=True)
    feats, offset = [], 0
    while True:
        page = get({
            "where": "OBJECTID>0",
            "outFields": "CSDUID,CSDNAME,CSDTYPE,PRUID",
            "returnGeometry": "true",
            "outSR": "4326",
            "maxAllowableOffset": "0.002",
            "geometryPrecision": "5",
            "orderByFields": "OBJECTID",
            "resultOffset": str(offset),
            "resultRecordCount": str(PAGE),
            "f": "geojson",
        })
        got = page.get("features", [])
        feats.extend(got)
        offset += len(got)
        print(f"  {offset} / {total}", flush=True)
        if not got or (total and offset >= total):
            break
        time.sleep(0.5)
    ids = {f["properties"]["CSDUID"] for f in feats}
    if total and len(ids) != total:
        print(f"WARNING: {len(ids)} unique CSDs, server says {total}", file=sys.stderr)
    json.dump({"type": "FeatureCollection", "features": feats}, open(OUT, "w"), separators=(",", ":"))
    open(USED, "w").write(BASE + "\n")
    print("wrote", OUT, len(feats), "features,", round(os.path.getsize(OUT) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
