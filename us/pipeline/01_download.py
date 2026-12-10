"""Download the United States source files into ../raw/us/ (never committed).

1. EPA Community Water System Service Area Boundaries, layer 0 ("Final") of
   EPA's own ArcGIS feature service (service item 80c6912ef14f46e480f5afd807767b4b,
   owner: US EPA). Paged by OBJECTID, 250 features a page, as GeoJSON in
   WGS84 (EPSG:4326). Geometry is thinned on the server with
   maxAllowableOffset 0.0001 degrees (about 10 m) and 5 decimals, which is far
   finer than anything the look-up or the map needs. Each page is its own file
   (raw/us/epa/page-NNNN.geojson); a page already on disk and complete is
   skipped, so a stopped run picks up where it left off. Polite: one request
   at a time, a short pause between pages, retries with back-off.
   The item's own metadata (title, version notes, licence text, modified
   date) is saved next to the pages as item.json and layer.json.
2. US Census Bureau 2020 cartographic boundary file of ZIP Code Tabulation
   Areas (ZCTA5, 1:500,000), public domain. Saved as
   raw/us/census/cb_2020_us_zcta520_500k.zip.
   State outlines and the ZCTA to county table are read in place from
   ../RiskMapData/raw/ (already downloaded for the Risk Map).

Run (from WaterLookupData/):
    ../RiskMapData/.venv/bin/python -I us/pipeline/01_download.py
"""
import json, os, sys, time, urllib.parse, urllib.request

SERVICE = "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Water_System_Boundaries/FeatureServer"
ITEM = "https://www.arcgis.com/sharing/rest/content/items/80c6912ef14f46e480f5afd807767b4b"
ZCTA_URL = "https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_zcta520_500k.zip"
OUT_EPA = "raw/us/epa"
OUT_CENSUS = "raw/us/census"
PAGE = 250
FIELDS = ["OBJECTID", "PWSID", "PWS_Name", "Primacy_Agency", "Population_Served_Count",
          "Service_Connections_Count", "Pop_Cat_5", "Symbology_Field", "Model_Method",
          "Service_Area_Type", "Data_Provider_Type", "Verification_Status", "Area_SqKM"]
UA = {"User-Agent": "water-lookup-data-pipeline/1.0 (python urllib)"}


def get(url, params=None, tries=6, timeout=180):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception as e:  # network or server error: back off and retry
            wait = min(60, 3 * 2 ** k)
            print(f"  retry {k + 1}/{tries} after {type(e).__name__}: {e} (waiting {wait} s)", flush=True)
            time.sleep(wait)
    raise SystemExit(f"gave up on {url[:120]}")


def get_json(url, params):
    d = json.loads(get(url, params))
    if isinstance(d, dict) and "error" in d:
        raise RuntimeError(d["error"])
    return d


def epa():
    os.makedirs(OUT_EPA, exist_ok=True)
    item = get_json(ITEM, {"f": "json"})
    layer = get_json(SERVICE + "/0", {"f": "json"})
    json.dump(item, open(os.path.join(OUT_EPA, "item.json"), "w"), indent=1)
    json.dump(layer, open(os.path.join(OUT_EPA, "layer.json"), "w"), indent=1)
    ids = get_json(SERVICE + "/0/query", {"where": "1=1", "returnIdsOnly": "true", "f": "json"})["objectIds"]
    ids.sort()
    print(f"EPA layer 0: {len(ids)} features; pages of {PAGE}", flush=True)
    pages = [ids[i:i + PAGE] for i in range(0, len(ids), PAGE)]
    got = 0
    for n, chunk in enumerate(pages):
        path = os.path.join(OUT_EPA, f"page-{n:04d}.geojson")
        if os.path.exists(path):
            try:
                if len(json.load(open(path))["features"]) == len(chunk):
                    got += len(chunk); continue
            except Exception:
                pass
        params = {"where": f"OBJECTID>={chunk[0]} AND OBJECTID<={chunk[-1]}", "outFields": ",".join(FIELDS),
                  "returnGeometry": "true", "outSR": "4326", "maxAllowableOffset": "0.0001",
                  "geometryPrecision": "5", "orderByFields": "OBJECTID", "f": "geojson"}
        for attempt in range(4):
            raw = get(SERVICE + "/0/query", params)
            d = json.loads(raw)
            feats = d.get("features")
            if feats is not None and len(feats) == len(chunk):
                break
            print(f"  page {n}: got {len(feats) if feats is not None else d.get('error')}, expected {len(chunk)}; retrying", flush=True)
            time.sleep(5)
        else:
            raise SystemExit(f"page {n} incomplete after retries")
        tmp = path + ".part"
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, path)
        got += len(chunk)
        if n % 10 == 0:
            print(f"  page {n + 1}/{len(pages)} | {got} features", flush=True)
        time.sleep(0.5)
    print(f"EPA done: {got} of {len(ids)} features in {len(pages)} pages", flush=True)


def census():
    os.makedirs(OUT_CENSUS, exist_ok=True)
    path = os.path.join(OUT_CENSUS, os.path.basename(ZCTA_URL))
    if os.path.exists(path) and os.path.getsize(path) > 60_000_000:
        print("ZCTA file already here", flush=True); return
    data = get(ZCTA_URL, timeout=600)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    print(f"ZCTA file: {len(data):,} bytes", flush=True)


if __name__ == "__main__":
    which = sys.argv[1:] or ["census", "epa"]
    if "census" in which:
        census()
    if "epa" in which:
        epa()
