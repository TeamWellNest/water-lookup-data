"""Merge the hand-checked research rows, the province table, the census
subdivision (CSD) list and the postal area table into the one data file the
Water Report Finder page loads, plus the two human-readable source-of-truth
tables that live in the repo.

Reads:  research/batch-*.csv          hand-checked rows (never edited here; a
                                      missing or half-written file is fine: bad
                                      rows are skipped and counted). An optional
                                      last column lead_note (batches 7 on) is
                                      read when present. Files are
                                      read in batch-number order and a later file wins
                                      for the same csduid, so batch-5-rechecks.csv
                                      replaces the first-round rows it rechecked.
                                      The *-input.csv and *-edits.csv files are
                                      not batches.
        research/batch-6-edits.csv    HAND CORRECTIONS, applied last, field by
                                      field: csduid plus only the columns being
                                      overridden. An empty cell changes nothing;
                                      the word (empty) clears the field. Also
                                      carries lead_note (the condition on a
                                      free lead test, a few words).
        research/provinces.csv        13 provinces and territories + a CA row
        research/provinces-rechecks.csv  (optional) later rows that replace the
                                      first-round row for the same code; an FN
                                      row (Indigenous Services Canada) is kept
                                      in the data; the page links it on the
                                      First Nations fallback card
        research/provinces-edits.csv  (optional) hand corrections by code, same
                                      rules as batch-6-edits.csv
        pipeline/out/csd_pop.csv      csduid,name,province,population (2021 Census)
        raw/statcan/98100002.csv      which places have NO 2021 count (kept, population null)
        pipeline/out/fsa_places.json  FSA -> CSD list (from 02)
        raw/statcan/csd_2021_wgs84_generalized0.002deg.geojson
                                      CSD type codes (from 01)
Writes: data/water.v1.json            compact, arrays not objects (layout in meta.layout)
        pipeline/out/place_ids.json   the csduid of every entry in places, in the same
                                      order (read by 04_map.py, so the map's paths line
                                      up with the place indexes)
        data/places-checked.csv       every hand-checked row, sorted by province then population
        data/provinces.csv            copy of the province table
        pipeline/out/summary.json     coverage numbers, counts by status and by province,
                                      rows refused and why, the 25 largest places

Validation: whitespace stripped; a row whose csduid is not in csd_pop.csv is
refused; every URL must start with https:// (an http:// URL is reported and
listed in the summary, never rewritten; the page refuses to link it); a row
whose note is "not researched" is not a hand-checked row and stays out.

Run (from WaterLookupData/):  ../RiskMapData/.venv/bin/python -I pipeline/03_assemble.py
"""
import csv, datetime, glob, json, os, re

CANADA_POP = 36991981
COLS = ["csduid", "name", "province", "population", "supplier", "report_url", "report_status",
        "lead_test", "lead_url", "note", "checked"]
OUT_COLS = COLS + ["lead_note"]
EDITABLE = {"supplier", "report_url", "report_status", "lead_test", "lead_url", "note", "checked", "lead_note"}
PEDITABLE = {"name", "agency", "page_url", "page_status", "finder_url", "finder_status", "note", "checked"}
EDITS = "research/batch-6-edits.csv"
PEDITS = "research/provinces-edits.csv"
PCOLS = ["code", "name", "agency", "page_url", "page_status", "finder_url", "finder_status", "note", "checked"]
STATUS = {"ok", "could_not_read", "none_found"}
LEAD = {"yes", "no", "unknown"}
PROV_ORDER = ["NL", "PE", "NS", "NB", "QC", "ON", "MB", "SK", "AB", "BC", "YT", "NT", "NU"]
PR_CODE = {"10": "NL", "11": "PE", "12": "NS", "13": "NB", "24": "QC", "35": "ON", "46": "MB",
           "47": "SK", "48": "AB", "59": "BC", "60": "YT", "61": "NT", "62": "NU"}
CREDITS = [
    "Adapted from Statistics Canada, 2021 Census of Population and 2021 Census Boundary Files. "
    "This does not constitute an endorsement by Statistics Canada of this product.",
    "Contains information licensed under the Open Government Licence - Canada.",
    "Supplier and report links: checked by WellNest on the date shown on each row. "
    "We link to each supplier's own page and never copy its report.",
]
# Link text for each province's finder tool, named for what it is (from the
# research notes in provinces.csv). None = not shown to residents: Ontario's is
# a yearly spreadsheet download, not a look-up.
FINDER_LABEL = {
    "NL": "Water Resources Portal: community water reports",
    "NS": "Nova Scotia's tool to read a water test result",
    "NB": "New Brunswick's drinking water data portal",
    "ON": None,
    "MB": "Manitoba's drinking water system data (to 2018)",
    "SK": "Saskatchewan's drinking water quality search",
    "AB": "Alberta's drinking water community finder",
    "NT": "Community water results from the 2023 wildfire testing",
}
PAGE_SUFFIX = {"QC": " (in French)"}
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


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def clean(v):
    return " ".join((v or "").split())


def read_rows(path, cols, optional=()):
    """Yield (row dict or None, reason). Copes with a file being written right now.
    The header must be cols, or cols followed by the optional columns (in that
    order, any leading subset); an optional column missing from the file reads
    as empty."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read()
    except OSError as e:
        yield None, f"unreadable: {e}"
        return
    reader = csv.reader(text.splitlines())
    header = next(reader, None)
    hdr = [clean(h) for h in header] if header else []
    extra = hdr[len(cols):]
    if not header or hdr[:len(cols)] != cols or extra != list(optional[:len(extra)]):
        yield None, f"header does not match: {header}"
        return
    use = cols + extra
    for rec in reader:
        if not any(x.strip() for x in rec):
            continue
        if len(rec) != len(use):
            yield None, f"{len(rec)} fields, expected {len(use)}: {','.join(rec)[:80]}"
            continue
        row = {k: clean(v) for k, v in zip(use, rec)}
        for k in optional:
            row.setdefault(k, "")
        yield row, None


def apply_edits(path, key, table, allowed, log):
    """Field-by-field hand corrections. Empty cell = no change; (empty) = clear."""
    if not os.path.exists(path):
        return 0
    n = 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        cols = [clean(c) for c in (rd.fieldnames or [])]
        bad = [c for c in cols[1:] if c not in allowed]
        if not cols or cols[0] != key or bad:
            log.append(f"{os.path.basename(path)}: refused, header {cols} (allowed: {key} + {sorted(allowed)})")
            return 0
        for rec in rd:
            rec = {clean(k): v for k, v in rec.items() if k}
            ident = clean(rec.get(key, "")).upper() if key == "code" else clean(rec.get(key, ""))
            if not ident:
                continue
            if ident not in table:
                log.append(f"{os.path.basename(path)}: {ident} not in the table"); continue
            for c in cols[1:]:
                v = rec.get(c)
                if v is None or not v.strip():
                    continue
                table[ident][c] = "" if v.strip() == "(empty)" else clean(v)
            n += 1
    return n


def popn(v):
    return int(v) if v not in (None, "") else 0


def main():
    today = datetime.date.today().isoformat()
    # --- census tables ---
    pop = {}
    with open("pipeline/out/csd_pop.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            pop[r["csduid"].strip()] = (clean(r["name"]), r["province"].strip(), int(r["population"] or 0))
    for uid in no_count_csds():
        if uid in pop:
            pop[uid] = (pop[uid][0], pop[uid][1], None)  # no 2021 count: kept, population null
    ctype = {}
    bfile = "raw/statcan/csd_2021_wgs84_generalized0.002deg.geojson"
    for feat in json.load(open(bfile))["features"]:
        p = feat["properties"]
        ctype[str(p["CSDUID"])] = p.get("CSDTYPE") or ""
    fsa_places = json.load(open("pipeline/out/fsa_places.json"))

    # --- hand-checked rows ---
    refused, http_rows, checked, dupes, not_researched, lead_fixed = [], [], {}, 0, 0, 0
    def batch_no(f):  # number order, so batch-10 comes after batch-9
        m = re.match(r"batch-(\d+)", os.path.basename(f))
        return (int(m.group(1)) if m else 999, f)
    files = sorted((f for f in glob.glob("research/batch-*.csv") if not f.endswith(("-input.csv", "-edits.csv"))), key=batch_no)
    per_file = {}
    for path in files:
        good = 0
        for row, why in read_rows(path, COLS, ("lead_note",)):
            if row is None:
                refused.append({"file": os.path.basename(path), "why": why})
                continue
            uid = row["csduid"]
            if uid not in pop:
                refused.append({"file": os.path.basename(path), "why": f"csduid {uid!r} not in csd_pop.csv"})
                continue
            if row["report_status"] not in STATUS:
                refused.append({"file": os.path.basename(path), "why": f"{uid}: report_status {row['report_status']!r}"})
                continue
            if not DATE_RE.match(row["checked"]):
                refused.append({"file": os.path.basename(path), "why": f"{uid}: checked date {row['checked']!r}"})
                continue
            if row["note"].lower().startswith("not researched"):
                not_researched += 1
                checked.pop(uid, None)  # a later "not researched" row withdraws an earlier row for the same place
                continue
            if row["lead_test"] not in LEAD:
                row["lead_test"] = "unknown"; lead_fixed += 1
            if row["lead_test"] == "yes" and not row["lead_url"]:
                row["lead_test"] = "unknown"; lead_fixed += 1
            # the census name, province and population are the reference
            row["name"], row["province"] = pop[uid][0], pop[uid][1]
            row["population"] = "" if pop[uid][2] is None else str(pop[uid][2])
            if row["lead_test"] != "yes":
                row["lead_note"] = ""  # a condition only means something on a free test
            if uid in checked:
                dupes += 1  # a later file (a recheck) replaces the earlier row
            checked[uid] = row
            good += 1
        per_file[os.path.basename(path)] = good

    edit_log = []
    edited = apply_edits(EDITS, "csduid", checked, EDITABLE, edit_log)
    for uid, row in checked.items():  # an edit must still leave a valid row
        if row["report_status"] not in STATUS:
            edit_log.append(f"{uid}: report_status {row['report_status']!r} after edits, set to none_found")
            row["report_status"] = "none_found"
        if row["report_status"] != "none_found" and not row["report_url"]:
            row["report_status"] = "none_found"
        if row["lead_test"] not in LEAD:
            row["lead_test"] = "unknown"
    for row in checked.values():  # after rechecks and edits
        for k in ("report_url", "lead_url"):
            u = row[k]
            if u and not u.startswith("https://"):
                http_rows.append({"csduid": row["csduid"], "name": row["name"], "field": k, "url": u})
    rows = sorted(checked.values(), key=lambda r: (PROV_ORDER.index(r["province"]) if r["province"] in PROV_ORDER else 99, -popn(r["population"])))
    os.makedirs("data", exist_ok=True)
    with open("data/places-checked.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_COLS)
        w.writeheader()
        w.writerows(rows)

    # --- provinces ---
    provinces, prov_rows, prov_refused = {}, [], []
    prov_by_code = {}
    if not os.path.exists("research/provinces.csv"):
        prov_refused.append("research/provinces.csv missing")
    for pfile in ("research/provinces.csv", "research/provinces-rechecks.csv"):
        if not os.path.exists(pfile):
            continue
        for row, why in read_rows(pfile, PCOLS):
            if row is None:
                prov_refused.append(f"{os.path.basename(pfile)}: {why}"); continue
            prov_by_code[row["code"].upper()] = row
    pedited = apply_edits(PEDITS, "code", prov_by_code, PEDITABLE, edit_log)
    order_codes = PROV_ORDER + ["CA", "FN"]
    for code, row in sorted(prov_by_code.items(), key=lambda kv: order_codes.index(kv[0]) if kv[0] in order_codes else 99):
        if code not in PROV_ORDER and code not in ("CA", "FN"):
            prov_refused.append(f"unknown code {code!r}"); continue
        for k in ("page_url", "finder_url"):
            u = row[k]
            if u and not u.startswith("https://"):
                http_rows.append({"csduid": code, "name": row["name"], "field": k, "url": u})
        prov_rows.append(row)
        page = row["page_url"] if row["page_status"] in ("ok", "could_not_read") else ""
        finder = row["finder_url"] if row["finder_status"] in ("ok", "could_not_read") else ""
        if FINDER_LABEL.get(code) is None:
            finder = ""
        page_label = f"{row['name']}'s drinking water page{PAGE_SUFFIX.get(code, '')}" if page else ""
        provinces[code] = [row["name"], row["agency"], page, finder, row["note"], row["checked"],
                           page_label, FINDER_LABEL.get(code) or ""]
    with open("data/provinces.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PCOLS)
        w.writeheader()
        w.writerows(prov_rows)

    # --- suppliers (unique rows) ---
    sup_keys, suppliers = {}, []
    for r in rows:
        key = (r["supplier"], r["report_url"], r["report_status"], r["lead_test"], r["lead_url"], r["note"], r["checked"], r["lead_note"])
        if key not in sup_keys:
            sup_keys[key] = len(suppliers); suppliers.append(list(key))

    # --- places: every CSD with population above 0, largest first, then the
    #     places with no 2021 count (population null); true zeros are dropped ---
    order = sorted((uid for uid, v in pop.items() if v[2] is None or v[2] > 0),
                   key=lambda u: (pop[u][2] is None, -(pop[u][2] or 0), pop[u][0]))
    pidx, places = {}, []
    for uid in order:
        name, prov, p = pop[uid]
        r = checked.get(uid)
        s = -1
        if r:
            s = sup_keys[(r["supplier"], r["report_url"], r["report_status"], r["lead_test"], r["lead_url"], r["note"], r["checked"], r["lead_note"])]
        pidx[uid] = len(places)
        places.append([name, prov, ctype.get(uid, ""), p, s])
    with open("pipeline/out/place_ids.json", "w", encoding="utf-8") as f:
        json.dump(order, f, separators=(",", ":"))
    fsa = {}
    for k, lst in sorted(fsa_places.items()):
        ix = [pidx[u] for u in lst if u in pidx]
        if ix:
            fsa[k] = ix

    # --- coverage ---
    checked_pop = sum(popn(r["population"]) for r in rows)
    linked = [r for r in rows if r["report_status"] in ("ok", "could_not_read") and r["report_url"].startswith("https://")]
    linked_pop = sum(popn(r["population"]) for r in linked)
    by_status = {s: sum(1 for r in rows if r["report_status"] == s) for s in sorted(STATUS)}
    by_lead = {s: sum(1 for r in rows if r["lead_test"] == s) for s in sorted(LEAD)}
    by_prov = {}
    for code in PROV_ORDER:
        pr = [r for r in rows if r["province"] == code]
        tot = sum(v[2] or 0 for v in pop.values() if v[1] == code)
        cp = sum(popn(r["population"]) for r in pr)
        by_prov[code] = {"rows": len(pr), "ok": sum(1 for r in pr if r["report_status"] == "ok"),
                         "could_not_read": sum(1 for r in pr if r["report_status"] == "could_not_read"),
                         "none_found": sum(1 for r in pr if r["report_status"] == "none_found"),
                         "population_checked": cp, "province_population": tot,
                         "percent": round(100 * cp / tot, 1) if tot else 0}
    types = {}
    for pl in places:
        types[pl[2]] = types.get(pl[2], 0) + 1
    top25 = []
    for uid in order[:25]:
        r = checked.get(uid)
        top25.append({"name": pop[uid][0], "province": pop[uid][1], "population": pop[uid][2],
                      "supplier": r["supplier"] if r else "", "report_url": r["report_url"] if r else "",
                      "report_status": r["report_status"] if r else "not checked"})
    meta = {
        "built": today,
        "layout": {"suppliers": ["supplier", "report_url", "report_status", "lead_test", "lead_url", "note", "checked", "lead_note"],
                   "provinces": ["name", "agency", "page_url", "finder_url", "note", "checked", "page_link_text", "finder_link_text"],
                   "places": ["name", "province", "csd_type", "population_2021_or_null_when_not_counted", "supplier_index_or_-1"],
                   "fsa": "FSA -> list of place indexes, largest population first"},
        "counts": {"places": len(places), "checked_places": len(rows), "suppliers": len(suppliers),
                   "fsa": len(fsa), "provinces": len(provinces)},
        "checked_population": checked_pop,
        "checked_population_percent": round(100 * checked_pop / CANADA_POP, 1),
        "canada_population": CANADA_POP,
        "credits": CREDITS,
    }
    data = {"meta": meta, "suppliers": suppliers, "provinces": provinces, "places": places, "fsa": fsa}
    with open("data/water.v1.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    size = os.path.getsize("data/water.v1.json")

    fsa_n = [len(v) for v in fsa.values()]
    summary = {
        "built": today,
        "batch_files": per_file,
        "checked_rows": len(rows),
        "checked_population": checked_pop,
        "checked_population_percent": meta["checked_population_percent"],
        "linked_rows": len(linked),
        "linked_population": linked_pop,
        "linked_population_percent": round(100 * linked_pop / CANADA_POP, 1),
        "canada_population": CANADA_POP,
        "by_report_status": by_status,
        "by_lead_test": by_lead,
        "by_province": by_prov,
        "provinces_loaded": sorted(provinces),
        "places_total": len(places),
        "csd_types": dict(sorted(types.items(), key=lambda kv: -kv[1])),
        "fsa_total": len(fsa),
        "fsa_one_place": sum(1 for x in fsa_n if x == 1),
        "fsa_2_to_4": sum(1 for x in fsa_n if 2 <= x <= 4),
        "fsa_5_plus": sum(1 for x in fsa_n if x >= 5),
        "places_without_a_2021_count": sum(1 for pl in places if pl[3] is None),
        "edits_applied": {"places": edited, "provinces": pedited},
        "edit_problems": edit_log,
        "lead_offer_lines": sum(1 for r in rows if r["lead_test"] == "yes" and r["lead_url"].startswith("https://")),
        "lead_offer_with_condition": sum(1 for r in rows if r["lead_test"] == "yes" and r["lead_url"].startswith("https://") and r["lead_note"]),
        "refused_rows": refused,
        "rows_replaced_by_a_later_file": dupes,
        "not_researched_rows_skipped": not_researched,
        "lead_test_set_to_unknown": lead_fixed,
        "province_rows_refused": prov_refused,
        "non_https_urls": http_rows,
        "water_json_bytes": size,
        "top25": top25,
    }
    json.dump(summary, open("pipeline/out/summary.json", "w"), ensure_ascii=False, indent=1)
    print(f"batch files: {per_file}")
    print(f"checked rows: {len(rows)} | population {checked_pop:,} ({meta['checked_population_percent']}% of Canada)")
    print(f"with a report link: {len(linked)} | population {linked_pop:,} ({summary['linked_population_percent']}%)")
    print(f"by status: {by_status} | lead: {by_lead}")
    print(f"refused rows: {len(refused)} | replaced by a later file: {dupes} | not researched: {not_researched} | non-https URLs: {len(http_rows)}")
    print(f"edits applied: places {edited}, provinces {pedited} | problems: {edit_log}")
    print(f"places with no 2021 count kept: {summary['places_without_a_2021_count']} | lead offer lines: {summary['lead_offer_lines']} ({summary['lead_offer_with_condition']} with a condition)")
    print(f"provinces loaded: {len(provinces)} {sorted(provinces)} | refused: {prov_refused}")
    print(f"places: {len(places)} | suppliers: {len(suppliers)} | fsa: {len(fsa)} | water.v1.json {size/1000:.0f} KB")


if __name__ == "__main__":
    main()
