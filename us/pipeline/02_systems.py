"""One row per community water system from EPA's service area boundaries.

Reads:  raw/us/epa/page-*.geojson                  (from 01)
        ../RiskMapData/raw/census/cb_2021_us_state_20m.zip   (state for tribal systems)
        ../RiskMapData/raw/census/cb_2021_us_county_20m.zip  (county at the centre of each area)
Writes: us/data/systems.csv
        raw/us/work/name_samples.txt   20 before/after name samples
Columns of systems.csv:
  pwsid, name (cleaned for display), name_epa (as EPA wrote it), state (the
  state the system is in: the PWSID's two letters when they are a state or
  territory code; for tribal systems, whose PWSIDs start with an EPA region
  number or NN, the state holding the centre of the boundary), primacy_agency
  (EPA's field, as given), population (EPA Population_Served_Count),
  connections, boundary (EPA's Symbology_Field, as given: "System Sourced" or
  "Modeled"), model_method (EPA's field), service_area_type (EPA's field),
  county (computed by WellNest, NOT from EPA: the county holding a point inside
  the boundary, "Name County, ST"), area_sqkm (EPA's field).
EPA's layer has no primary source type (ground water / surface water) field,
and no city served field; neither is invented here.

Rows excluded: only a row with no PWSID (none expected). A PWSID that appears
more than once (EPA notes about 24 duplicates in v2.01) keeps one row (the
largest population, then the largest area); 03 unions all its shapes. Both are
counted and printed.

Run (from WaterLookupData/):  ../RiskMapData/.venv/bin/python -I us/pipeline/02_systems.py
"""
import csv, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shapely.geometry import shape, Point
from shapely.strtree import STRtree
from common import epa_features, read_shapefile, display_name, STATES, STATE_ZIP, COUNTY_ZIP, WORK

OUT = "us/data/systems.csv"
COLS = ["pwsid", "name", "name_epa", "state", "primacy_agency", "population", "connections", "boundary",
        "model_method", "service_area_type", "county", "area_sqkm"]


def s(v):
    return " ".join(str(v).split()) if v is not None else ""


def main():
    t0 = time.time()
    st_geoms, st_codes = [], []
    for rec, gi in read_shapefile(STATE_ZIP):
        st_geoms.append(shape(gi).buffer(0)); st_codes.append(rec["STUSPS"])
    st_tree = STRtree(st_geoms)
    co_geoms, co_names = [], []
    fips_st = {}
    for rec, gi in read_shapefile(STATE_ZIP):
        fips_st[rec["STATEFP"]] = rec["STUSPS"]
    for rec, gi in read_shapefile(COUNTY_ZIP):
        co_geoms.append(shape(gi).buffer(0))
        co_names.append(f"{rec['NAMELSAD']}, {fips_st.get(rec['STATEFP'], rec['STATEFP'])}")
    co_tree = STRtree(co_geoms)

    def lookup(tree, geoms, labels, pt):
        for i in tree.query(pt, predicate="intersects"):
            return labels[i]
        i = tree.nearest(pt)
        return labels[i] if geoms[i].distance(pt) < 0.25 else ""

    rows, no_id, no_geom, n_in = {}, 0, 0, 0
    dup_ids = {}
    for f in epa_features():
        n_in += 1
        a = f["properties"]
        pid = s(a.get("PWSID")).upper()
        if not pid:
            no_id += 1; continue
        g = f.get("geometry")
        pt = None
        if g:
            try:
                pt = shape(g).buffer(0).representative_point()
            except Exception:
                pt = None
        else:
            no_geom += 1
        pre = pid[:2]
        state = pre if pre in STATES else (lookup(st_tree, st_geoms, st_codes, pt) if pt else "")
        row = {"pwsid": pid, "name": display_name(a.get("PWS_Name")), "name_epa": s(a.get("PWS_Name")),
               "state": state, "primacy_agency": s(a.get("Primacy_Agency")),
               "population": int(a.get("Population_Served_Count") or 0),
               "connections": int(a.get("Service_Connections_Count") or 0),
               "boundary": s(a.get("Symbology_Field")), "model_method": s(a.get("Model_Method")),
               "service_area_type": s(a.get("Service_Area_Type")),
               "county": lookup(co_tree, co_geoms, co_names, pt) if pt else "",
               "area_sqkm": round(float(a.get("Area_SqKM") or 0), 3)}
        if pid in rows:
            dup_ids[pid] = dup_ids.get(pid, 1) + 1
            old = rows[pid]
            if (row["population"], row["area_sqkm"]) <= (old["population"], old["area_sqkm"]):
                continue
        rows[pid] = row
    out = sorted(rows.values(), key=lambda r: (-r["population"], r["pwsid"]))
    os.makedirs("us/data", exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader(); w.writerows(out)

    # ---------- counts ----------
    people = sum(r["population"] for r in out)
    print(f"features read: {n_in} | systems written: {len(out)} | excluded, no PWSID: {no_id} | "
          f"features without geometry (kept): {no_geom}")
    print(f"PWSIDs appearing more than once: {len(dup_ids)} ({sum(dup_ids.values()) - len(dup_ids)} extra rows folded in): "
          + ", ".join(f"{k} x{v}" for k, v in sorted(dup_ids.items())))
    print(f"people served (EPA sum; water resold between systems is counted twice): {people:,}")
    cum, marks, need = 0, [0.5, 0.75, 0.9, 0.95], {}
    for i, r in enumerate(out, 1):
        cum += r["population"]
        for m in marks:
            if m not in need and cum >= m * people:
                need[m] = i
    print("systems covering 50% / 75% / 90% / 95% of people served: "
          + " / ".join(f"{need[m]:,}" for m in marks))
    by = {}
    for r in out:
        b = by.setdefault(r["boundary"] or "(blank)", [0, 0]); b[0] += 1; b[1] += r["population"]
    for k, (n, p) in sorted(by.items(), key=lambda kv: -kv[1][0]):
        print(f"boundary {k!r}: {n:,} systems ({100 * n / len(out):.1f}%), {p:,} people ({100 * p / people:.1f}%)")
    zero = sum(1 for r in out if r["population"] == 0)
    print(f"systems with population 0 or blank (kept): {zero} | no state found: {sum(1 for r in out if not r['state'])} "
          f"| no county found: {sum(1 for r in out if not r['county'])}")
    tribal = [r for r in out if r["pwsid"][:2] not in STATES]
    print(f"tribal / EPA-region systems (state from the boundary): {len(tribal)}")
    print("by state (top 10):", sorted(((sum(1 for r in out if r['state'] == st), st) for st in {r['state'] for r in out}), reverse=True)[:10])
    # name samples: every 2,000th ALL-CAPS name that changed, from the population order
    changed = [r for r in out if r["name"] != r["name_epa"]]
    step = max(1, len(changed) // 20)
    samples = changed[::step][:20]
    os.makedirs(WORK, exist_ok=True)
    with open(os.path.join(WORK, "name_samples.txt"), "w") as f:
        for r in samples:
            f.write(f"{r['name_epa']}  ->  {r['name']}\n")
    print(f"names changed by cleaning: {len(changed):,} of {len(out):,}; samples in {WORK}/name_samples.txt")
    print(f"wrote {OUT} ({os.path.getsize(OUT) / 1e6:.1f} MB) in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
