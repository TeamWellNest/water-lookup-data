"""Merge EPA's system list, the ZIP code table and any hand-checked report
links into the data file the US Water Report Finder page loads, and write the
research lists for the agents who find each system's yearly report page.

Reads:  us/data/systems.csv              (from 02; its row order IS the system index order,
                                          largest population first; 04_map.py uses the same order)
        raw/us/work/zip_systems.json     (from 03)
        raw/us/epa/item.json             (from 01: version notes and modified date)
        us/research/batch-*.csv          hand-checked report links (optional). Columns:
                                         pwsid,name,state,population,report_url,report_status,note,checked
                                         Read in batch-number order; a later file wins for the same
                                         pwsid. The *-input.csv and *-edits.csv files are not batches.
        us/research/edits.csv            HAND CORRECTIONS, applied last, field by field: pwsid plus
                                         only the columns being overridden (report_url, report_status,
                                         note, checked, name). An empty cell changes nothing; the
                                         word (empty) clears the field.
        us/research/states.csv           the state table (50 states, DC, PR, GU, VI, AS, MP): each one's
                                         drinking water agency, its drinking water page and its look-up
                                         tool. Columns: code,name,agency,page_url,page_status,finder_url,
                                         finder_status,note,checked
        us/research/states-rechecks.csv  (optional) later rows, same columns; a row REPLACES the
                                         states.csv row for the same code
        us/research/states-edits.csv     (optional) HAND CORRECTIONS to the state table, applied last,
                                         field by field: code plus only the columns being overridden;
                                         same rules as edits.csv
Writes: us/data/us-water.v1.json         compact arrays (layout in meta.layout); when it would pass
                                         3 MB the ZIP table moves to us/data/zip/N.json (one file per
                                         first digit) and meta.zip_split says so
        us/data/systems-checked.csv      every hand-checked row after edits
        us/data/states.csv               the checked state table after rechecks and edits (committed)
        us/research/top-systems.csv      all systems ranked by population (for the research agents)
        us/research/batch-01-input.csv ... batch-12-input.csv   the first 600, 50 rows each
        raw/us/work/summary.json         counts, refused rows, non-https links

Validation (same rules as the Canada 03_assemble.py): whitespace squeezed; a row whose pwsid is
not in systems.csv is refused; report_status must be ok / could_not_read / none_found; checked
must be YYYY-MM-DD; a note starting "not researched" is skipped AND withdraws any earlier row for
the same pwsid (batch-95-withdrawn.csv uses this); every URL must start with
https:// (any other link is listed in the summary and left out of the data file); a status other
than none_found with no link becomes none_found.

State table rules: code must be a known state or territory code; page_status and finder_status are
ok / could_not_read / empty (empty = none, and then the URL must be empty too); checked must be
YYYY-MM-DD; note is 120 characters at most. A row failing any of these is refused (listed in the
summary). A URL that is not https:// or that ends in .pdf is left out of the data with its status
(listed in the summary); the rest of the row stays. The page links a URL only when its status is ok
or could_not_read.

Run (from WaterLookupData/):  ../RiskMapData/.venv/bin/python -I us/pipeline/05_assemble.py
"""
import csv, datetime, glob, json, os, re, urllib.parse

SYSTEMS = "us/data/systems.csv"
ZIPS = "raw/us/work/zip_systems.json"
ITEM = "raw/us/epa/item.json"
OUT = "us/data/us-water.v1.json"
COLS = ["pwsid", "name", "state", "population", "report_url", "report_status", "note", "checked"]
EDITABLE = {"name", "report_url", "report_status", "note", "checked"}
EDITS = "us/research/edits.csv"
SCOLS = ["code", "name", "agency", "page_url", "page_status", "finder_url", "finder_status", "note", "checked"]
SEDITABLE = set(SCOLS[1:])
STATE_FILES = ("us/research/states.csv", "us/research/states-rechecks.csv")
SEDITS = "us/research/states-edits.csv"
STATE_CODES = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS",
               "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC",
               "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
               "PR", "GU", "VI", "AS", "MP"]
LINK_STATUS = {"ok", "could_not_read"}
NOTE_MAX = 120
STATUS = {"ok", "could_not_read", "none_found"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LIMIT = 3_000_000
BATCH, FIRST = 50, 600
BOUNDARY = ["System Sourced", "Modeled"]
CREDITS = [
    "Water system boundaries and system list: US EPA, Community Water System Service Area Boundaries "
    "(version 3.0, March 17, 2026). Copyright (c) 2025 US EPA, MIT License. "
    "Boundaries are estimates; many are modeled by EPA. Use of this data does not imply EPA endorsement.",
    "ZIP code areas: US Census Bureau, 2020 ZIP Code Tabulation Areas (cartographic boundary file). "
    "ZIP code areas approximate postal ZIP codes.",
    "Report links: checked by WellNest on the date shown on each row. We link to each system's own page "
    "and never copy its report.",
]


def clean(v):
    return " ".join((v or "").split())


def read_rows(path):
    try:
        text = open(path, encoding="utf-8-sig", newline="").read()
    except OSError as e:
        yield None, f"unreadable: {e}"; return
    rd = csv.reader(text.splitlines())
    hdr = [clean(h) for h in (next(rd, None) or [])]
    if hdr != COLS:
        yield None, f"header does not match: {hdr}"; return
    for rec in rd:
        if not any(x.strip() for x in rec):
            continue
        if len(rec) != len(COLS):
            yield None, f"{len(rec)} fields, expected {len(COLS)}: {','.join(rec)[:80]}"; continue
        yield {k: clean(v) for k, v in zip(COLS, rec)}, None


def apply_edits(path, table, log):
    if not os.path.exists(path):
        return 0
    n = 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        cols = [clean(c) for c in (rd.fieldnames or [])]
        bad = [c for c in cols[1:] if c not in EDITABLE]
        if not cols or cols[0] != "pwsid" or bad:
            log.append(f"edits.csv refused, header {cols} (allowed: pwsid + {sorted(EDITABLE)})"); return 0
        for rec in rd:
            rec = {clean(k): v for k, v in rec.items() if k}
            pid = clean(rec.get("pwsid", "")).upper()
            if not pid:
                continue
            if pid not in table:
                log.append(f"edits.csv: {pid} has no checked row (add it to a batch file first)"); continue
            for c in cols[1:]:
                v = rec.get(c)
                if v is None or not v.strip():
                    continue
                table[pid][c] = "" if v.strip() == "(empty)" else clean(v)
            n += 1
    return n


def read_state_file(path):
    try:
        text = open(path, encoding="utf-8-sig", newline="").read()
    except OSError as e:
        yield None, f"unreadable: {e}"; return
    rd = csv.reader(text.splitlines())
    hdr = [clean(h) for h in (next(rd, None) or [])]
    if hdr != SCOLS:
        yield None, f"header does not match: {hdr}"; return
    for rec in rd:
        if not any(x.strip() for x in rec):
            continue
        if len(rec) != len(SCOLS):
            yield None, f"{len(rec)} fields, expected {len(SCOLS)}: {','.join(rec)[:80]}"; continue
        yield {k: clean(v) for k, v in zip(SCOLS, rec)}, None


def build_states(log):
    """The state table: states.csv, then states-rechecks.csv (a row replaces the row for the same code), then
    states-edits.csv field by field. Returns (rows for states.csv, table for the JSON, refused, links left out)."""
    by_code, refused, left_out = {}, [], []
    for path in STATE_FILES:
        if not os.path.exists(path):
            if path == STATE_FILES[0]:
                refused.append({"file": path, "why": "missing"})
            continue
        for row, why in read_state_file(path):
            if row is None:
                refused.append({"file": os.path.basename(path), "why": why}); continue
            row["code"] = row["code"].upper()
            by_code[row["code"]] = row
    if os.path.exists(SEDITS):
        with open(SEDITS, encoding="utf-8-sig", newline="") as f:
            rd = csv.DictReader(f)
            cols = [clean(c) for c in (rd.fieldnames or [])]
            bad = [c for c in cols[1:] if c not in SEDITABLE]
            if not cols or cols[0] != "code" or bad:
                log.append(f"states-edits.csv refused, header {cols} (allowed: code + {sorted(SEDITABLE)})")
            else:
                for rec in rd:
                    rec = {clean(k): v for k, v in rec.items() if k}
                    code = clean(rec.get("code", "")).upper()
                    if not code:
                        continue
                    if code not in by_code:
                        log.append(f"states-edits.csv: {code} has no row in states.csv"); continue
                    for c in cols[1:]:
                        v = rec.get(c)
                        if v is None or not v.strip():
                            continue
                        by_code[code][c] = "" if v.strip() == "(empty)" else clean(v)
                    log.append(f"states-edits.csv: {code} edited")
    rows, table = [], {}
    for code in sorted(by_code, key=lambda c: STATE_CODES.index(c) if c in STATE_CODES else 999):
        row = by_code[code]
        why = []
        if code not in STATE_CODES:
            why.append("unknown code")
        if not row["name"] or not row["agency"]:
            why.append("name or agency empty")
        if not DATE_RE.match(row["checked"]):
            why.append(f"checked date {row['checked']!r}")
        if len(row["note"]) > NOTE_MAX:
            why.append(f"note is {len(row['note'])} characters (at most {NOTE_MAX})")
        for u, st in (("page_url", "page_status"), ("finder_url", "finder_status")):
            if row[st] and row[st] not in LINK_STATUS:
                why.append(f"{st} {row[st]!r}")
            elif row[u] and not row[st]:
                why.append(f"{u} given with no {st}")
            elif row[st] and not row[u]:
                why.append(f"{st} {row[st]!r} with no {u}")
        if why:
            refused.append({"file": "states", "why": f"{code}: " + "; ".join(why)}); continue
        out = dict(row)
        for u, st in (("page_url", "page_status"), ("finder_url", "finder_status")):
            v = out[u]
            if v and (not v.startswith("https://") or urllib.parse.urlsplit(v).path.lower().endswith(".pdf")):
                left_out.append({"code": code, "field": u, "url": v})
                out[u], out[st] = "", ""
        rows.append(out)
        table[code] = [out["name"], out["agency"], out["page_url"], out["page_status"],
                       out["finder_url"], out["finder_status"], out["note"], out["checked"]]
    return rows, table, refused, left_out


def main():
    today = datetime.date.today().isoformat()
    systems = list(csv.DictReader(open(SYSTEMS, encoding="utf-8")))
    idx = {r["pwsid"]: i for i, r in enumerate(systems)}
    zips = json.load(open(ZIPS))
    item = json.load(open(ITEM)) if os.path.exists(ITEM) else {}

    # ---------- hand-checked rows ----------
    def batch_no(f):
        m = re.match(r"batch-(\d+)", os.path.basename(f))
        return (int(m.group(1)) if m else 999, f)
    files = sorted((f for f in glob.glob("us/research/batch-*.csv") if not f.endswith(("-input.csv", "-edits.csv"))),
                   key=batch_no)
    checked, refused, per_file, dupes, skipped = {}, [], {}, 0, 0
    for path in files:
        good = 0
        for row, why in read_rows(path):
            fn = os.path.basename(path)
            if row is None:
                refused.append({"file": fn, "why": why}); continue
            pid = row["pwsid"].upper(); row["pwsid"] = pid
            if pid not in idx:
                refused.append({"file": fn, "why": f"pwsid {pid!r} not in systems.csv"}); continue
            if row["report_status"] not in STATUS:
                refused.append({"file": fn, "why": f"{pid}: report_status {row['report_status']!r}"}); continue
            if not DATE_RE.match(row["checked"]):
                refused.append({"file": fn, "why": f"{pid}: checked date {row['checked']!r}"}); continue
            if row["note"].lower().startswith("not researched"):
                skipped += 1
                checked.pop(pid, None)  # a later "not researched" row withdraws an earlier row for the same system
                continue
            s = systems[idx[pid]]
            # EPA is the reference for name, state and population; edits.csv may change the name
            row["name"], row["state"], row["population"] = s["name"], s["state"], s["population"]
            if pid in checked:
                dupes += 1
            checked[pid] = row; good += 1
        per_file[os.path.basename(path)] = good
    edit_log = []
    edited = apply_edits(EDITS, checked, edit_log)
    non_https = []
    for pid, row in checked.items():
        if row["report_status"] not in STATUS:
            edit_log.append(f"{pid}: report_status {row['report_status']!r} after edits, set to none_found")
            row["report_status"] = "none_found"
        u = row["report_url"]
        if u and not u.startswith("https://"):
            non_https.append({"pwsid": pid, "url": u})
        if row["report_status"] != "none_found" and not u.startswith("https://"):
            row["report_status"] = "none_found"
    os.makedirs("us/data", exist_ok=True)
    rows = sorted(checked.values(), key=lambda r: idx[r["pwsid"]])
    with open("us/data/systems-checked.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS); w.writeheader(); w.writerows(rows)

    # ---------- states ----------
    state_log = []
    state_rows, states, state_refused, state_left_out = build_states(state_log)
    with open("us/data/states.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SCOLS); w.writeheader(); w.writerows(state_rows)
    sys_states = {s["state"] for s in systems}
    states_missing = sorted(sys_states - set(states))

    # ---------- reports (unique) and systems ----------
    rep_keys, reports = {}, []
    sys_rows = []
    for s in systems:
        r = checked.get(s["pwsid"])
        ri = -1
        if r:
            url = r["report_url"] if r["report_url"].startswith("https://") else ""
            key = (url, r["report_status"], r["note"], r["checked"])
            if key not in rep_keys:
                rep_keys[key] = len(reports); reports.append(list(key))
            ri = rep_keys[key]
        name = r["name"] if r and r["name"] else s["name"]
        b = BOUNDARY.index(s["boundary"]) if s["boundary"] in BOUNDARY else -1
        sys_rows.append([s["pwsid"], name, s["state"], int(s["population"] or 0), b, ri])

    zip_rows, missing = {}, 0
    for z, lst in sorted(zips.items()):
        flat = []
        for pid, share in lst:
            if pid in idx:
                flat += [idx[pid], share]
            else:
                missing += 1
        if flat:
            zip_rows[z] = flat

    people = sum(r[3] for r in sys_rows)
    # systems with a hand-checked report link (ok or could_not_read, https) and the people they serve (EPA figures;
    # water resold between systems is counted twice in the EPA sum, so the share is approximate)
    linked = [r for r in rows if r["report_status"] in ("ok", "could_not_read")]
    linked_people = sum(int(systems[idx[r["pwsid"]]]["population"] or 0) for r in linked)
    modeled = sum(1 for r in sys_rows if r[4] == 1)
    meta = {
        "built": today,
        "source": {"name": "US EPA Community Water System Service Area Boundaries", "version": "3.0 (March 17, 2026)",
                   "item": "https://www.arcgis.com/home/item.html?id=80c6912ef14f46e480f5afd807767b4b",
                   "item_modified": datetime.datetime.utcfromtimestamp(item["modified"] / 1000).date().isoformat() if item.get("modified") else "",
                   "license": "MIT License, Copyright (c) 2025 US EPA",
                   "zcta": "US Census Bureau, cb_2020_us_zcta520_500k"},
        "layout": {"systems": ["pwsid", "name", "state", "population_served", "boundary_index (meta.boundary) or -1",
                               "report_index or -1"],
                   "reports": ["report_url (https only, or empty)", "report_status", "note", "checked"],
                   "states": "state or territory code (the systems' state field) -> [name, agency, page_url (https only, "
                             "or empty), page_status (ok / could_not_read / empty), finder_url (https only, or empty), "
                             "finder_status (ok / could_not_read / empty), note (public, 120 characters at most, or empty), "
                             "checked]; link a URL only when its status is ok or could_not_read",
                   "zip": "ZIP code -> flat list [system index, percent of the ZIP code's area, system index, percent, ...], "
                          "largest share first, at most 8 systems"},
        "boundary": BOUNDARY,
        "counts": {"systems": len(sys_rows), "people_served_sum": people, "modeled": modeled,
                   "system_sourced": sum(1 for r in sys_rows if r[4] == 0),
                   "modeled_percent": round(100 * modeled / len(sys_rows), 1),
                   "zip_codes": len(zip_rows), "checked_systems": len(rows),
                   "with_report_link": len(linked),
                   "people_served_with_report_link": linked_people,
                   "people_served_with_report_link_percent": round(100 * linked_people / people, 1) if people else 0.0,
                   "states": len(states),
                   "states_with_page": sum(1 for v in states.values() if v[2] and v[3] in LINK_STATUS),
                   "states_with_finder": sum(1 for v in states.values() if v[4] and v[5] in LINK_STATUS),
                   "states_page_could_not_read": sum(1 for v in states.values() if v[2] and v[3] == "could_not_read"),
                   "states_finder_could_not_read": sum(1 for v in states.values() if v[4] and v[5] == "could_not_read")},
        "credits": CREDITS,
    }
    data = {"meta": meta, "reports": reports, "systems": sys_rows, "states": states, "zip": zip_rows}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    split = False
    if len(blob.encode()) <= LIMIT and glob.glob("us/data/zip/*.json"):
        print("WARNING: us/data/zip/ holds files from an earlier split run; this run keeps the ZIP table inside "
              "us-water.v1.json, so those files are stale (not deleted by this script)")
    if len(blob.encode()) > LIMIT:
        split = True
        os.makedirs("us/data/zip", exist_ok=True)
        groups = {}
        for z, v in zip_rows.items():
            groups.setdefault(z[0], {})[z] = v
        meta["zip_split"] = "ZIP table split by first digit: us/data/zip/<digit>.json, each {\"zip\": {...}}"
        meta["zip_files"] = {d: len(g) for d, g in sorted(groups.items())}
        for d, g in groups.items():
            with open(f"us/data/zip/{d}.json", "w", encoding="utf-8") as f:
                json.dump({"built": today, "zip": g}, f, separators=(",", ":"))
        data["zip"] = {}
        blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(blob)
    size = os.path.getsize(OUT)

    # ---------- research lists ----------
    os.makedirs("us/research", exist_ok=True)
    rcols = ["pwsid", "name", "state", "population", "county"]
    with open("us/research/top-systems.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(rcols)
        for s in systems:
            w.writerow([s[c] for c in rcols])
    nb = 0
    for k in range(0, FIRST, BATCH):
        nb += 1
        with open(f"us/research/batch-{nb:02d}-input.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f); w.writerow(rcols)
            for s in systems[k:k + BATCH]:
                w.writerow([s[c] for c in rcols])

    zsizes = {os.path.basename(p): os.path.getsize(p) for p in sorted(glob.glob("us/data/zip/*.json"))}
    summary = {"built": today, "batch_files": per_file, "checked_rows": len(rows), "refused_rows": refused,
               "replaced_by_later_file": dupes, "not_researched_skipped": skipped, "edits_applied": edited,
               "edit_problems": edit_log, "non_https_urls_left_out": non_https, "zip_entries_unknown_pwsid": missing,
               "us_water_bytes": size, "states_loaded": sorted(states), "state_rows_refused": state_refused,
               "state_links_left_out": state_left_out, "state_edit_log": state_log,
               "system_states_with_no_state_row": states_missing, "zip_split": split, "zip_file_bytes": zsizes, "counts": meta["counts"]}
    json.dump(summary, open("raw/us/work/summary.json", "w"), indent=1)
    print(f"systems: {len(sys_rows):,} | people served (sum): {people:,} | modeled boundaries: {modeled:,} ({meta['counts']['modeled_percent']}%)")
    print(f"with a report link: {len(linked):,} systems, serving {linked_people:,} ({meta['counts']['people_served_with_report_link_percent']}% of the EPA sum)")
    print(f"ZIP codes: {len(zip_rows):,} | ZIP entries with an unknown PWSID: {missing}")
    print(f"batch files: {per_file} | checked rows: {len(rows)} | refused: {len(refused)} | edits: {edited} {edit_log} | non-https: {len(non_https)}")
    print(f"us-water.v1.json {size / 1e6:.2f} MB" + (f" | ZIP table split by first digit: {sum(zsizes.values()) / 1e6:.2f} MB in {len(zsizes)} files "
          f"(largest {max(zsizes.values()) / 1e3:.0f} KB)" if split else " | ZIP table inside (one file)"))
    c = meta["counts"]
    print(f"states: {c['states']} loaded ({c['states_with_page']} with a page, {c['states_with_finder']} with a look-up tool; "
          f"could_not_read: {c['states_page_could_not_read']} pages, {c['states_finder_could_not_read']} tools) | refused: {state_refused} "
          f"| links left out: {state_left_out} | edits: {state_log} | system states with no row: {states_missing}")
    print(f"research: top-systems.csv ({len(systems):,} rows), {nb} batch input files of {BATCH}")


if __name__ == "__main__":
    main()
