# WellNest Water Report Finder: data

Open data prepared for the Canadian water report finder on wellnesthq.com
(`/water-report`). A person types a postal code or a place
name and gets their water supplier, a link to the official page that holds
its yearly drinking water quality report, a lead line, and the date we
checked. Built and maintained by WellNestHQ Inc.

## What this data is, and is not

- **We link to each supplier's own page and never copy its report.** Every
  link points at the supplier's or a government's own web page (the stable
  page that holds the yearly report, not the yearly PDF, whose address
  changes). Nothing from a report is reproduced here.
- **Every row carries the date it was checked** (`checked`, YYYY-MM-DD). The
  page shows it on every result.
- Every link was opened by a person or an agent working for us before it was
  written down. `report_status` says how that went: `ok` (opened and read),
  `could_not_read` (the right page, but it refuses automated visits; the page
  tells the reader it may still open for them), `none_found` (no report page
  found; the page shows the fallback steps).
- No health claims. The lead line on the page sticks to Health Canada's
  guideline and the age of a home's plumbing.

## Files

| File | What it is |
|---|---|
| `data/water.v1.json` | The one file the page loads. Compact, arrays not objects; the layout is spelled out in `meta.layout`. `suppliers` (unique supplier rows), `provinces` (code to name, agency, oversight page, finder tool, note, checked), `places` (every census subdivision with people in it: name, province, StatCan type code, 2021 population (null for the 63 reserves with no 2021 count, such as Six Nations and Kahnawake; places whose count is a true zero are left out), supplier index or -1), `fsa` (postal area to place indexes). |
| `data/map.v1.json` | The map the page draws, loaded after `water.v1.json`. `vb` (SVG viewBox), `prov` (province and territory outlines, one path), `p` (one path per entry in `water.v1.json` `places`, same order; empty when a place has no shape). Albers equal-area conic (parallels 50 and 70 N, center 96 W), the Risk Map's projection family; the High Arctic above the most northern place (Grise Fiord) is cropped from the view. Place shapes are clipped to land, simplified harder for big shapes than small ones, with tiny islets and lakes pruned; a place under one unit is a small diamond. Whole-unit coordinates, relative steps. |
| `data/places-checked.csv` | Source of truth for the hand-checked rows, sorted by province then population. Columns: `csduid,name,province,population,supplier,report_url,report_status,lead_test,lead_url,note,checked,lead_note`. |
| `research/batch-6-edits.csv` | **The place for hand corrections.** `csduid` plus only the columns being overridden, applied last by `03_assemble.py`, field by field: an empty cell changes nothing, the word `(empty)` clears the field. It sets every place's `note` (one plain sentence a resident needs, 120 characters at most, or empty) and `lead_note` (the condition on a free lead test in a few words, such as "homes built before 1960"). `research/provinces-edits.csv` does the same for the province rows, by `code`. |
| `data/provinces.csv` | Source of truth for the province and territory rows plus a `CA` row (Health Canada's lead page). Columns: `code,name,agency,page_url,page_status,finder_url,finder_status,note,checked`. |
| `us/data/states.csv` | Source of truth for the United States state table (50 states, DC, PR, GU, VI, AS, MP): each one's drinking water agency, its drinking water page and its look-up tool. Same columns as `data/provinces.csv`. Built by `us/pipeline/05_assemble.py` from `us/research/states.csv`, then `us/research/states-rechecks.csv` (a row replaces the row for the same code), then the optional `us/research/states-edits.csv` (hand corrections by `code`, field by field, same rules as `research/batch-6-edits.csv`). Lands in `us/data/us-water.v1.json` as `states`. The page shows it on a US card with no report link. |
| `pipeline/` | The scripts that build everything (see below). Raw downloads go to `raw/`, which is not committed; download links in `pipeline/SOURCES.md`. |
| `pipeline/out/summary.json` | Coverage numbers, counts by status and by province, the 25 largest places. The only file from `pipeline/out/` that is committed. |

Served to the page through jsDelivr, pinned to a commit (the same commit for both files):
`https://cdn.jsdelivr.net/gh/TeamWellNest/water-lookup-data@<commit>/data/water.v1.json` and
`https://cdn.jsdelivr.net/gh/TeamWellNest/water-lookup-data@<commit>/data/map.v1.json`.

## Build

Python 3.9+ with shapely (the RiskMapData virtual environment already has it).
From this folder:

```
../RiskMapData/.venv/bin/python -I pipeline/01_boundaries.py   # CSD boundaries from StatCan -> raw/statcan/
../RiskMapData/.venv/bin/python -I pipeline/02_fsa_places.py   # postal area -> places, by overlap
../RiskMapData/.venv/bin/python -I pipeline/03_assemble.py     # -> data/*, pipeline/out/summary.json, pipeline/out/place_ids.json
../RiskMapData/.venv/bin/python -I pipeline/04_map.py          # -> data/map.v1.json (about 95 s)
../RiskMapData/.venv/bin/python -I pipeline/check_links.py     # opens every Canada and US link -> pipeline/out/link-report.csv, link-summary.json
```

`02` also needs the postal area (FSA) boundaries, and `04` the census
division (land only) boundaries, both read in place from
`../RiskMapData/raw/statcan/`. `04` runs after `03` and stops if the place
list it reads does not match `water.v1.json`. Research batch files may carry
an optional last column `lead_note`; `03` reads it when it is there. `03` reads the research rows in
`research/batch-*.csv` and `research/provinces.csv` (working files from the
research round; the checked result is copied into `data/`).

## How to refresh (every few months, and whenever someone writes in about a wrong link)

1. Run `check_links.py`. It never edits the data. It reads both countries'
   checked tables (`data/places-checked.csv`, `data/provinces.csv`,
   `us/data/systems-checked.csv`, `us/data/states.csv`) and writes one report,
   `pipeline/out/link-report.csv` (url, HTTP code, final address, ok /
   redirected-elsewhere / blocked-checker / failed, which rows use it) and
   prints both counts, overall and by country (also in
   `pipeline/out/link-summary.json`). The GitHub workflow
   `.github/workflows/check-links.yml` runs it monthly as is. US fixes go in
   `us/research/edits.csv` (or a new batch file), state page fixes in
   `us/research/states-edits.csv`; rerun `us/pipeline/05_assemble.py`. `blocked-checker` is HTTP 403 (the site refuses
   automated visits). It exits 1 only on a real failure (404, 410, 5xx after
   the retry, DNS, timeout, connection error).
2. Open every failed, blocked or redirected link in a browser. A page that
   opens and is right needs nothing. A wrong or gone page: find the right one
   on the same official site and put the fix in `research/batch-6-edits.csv`
   (or `research/provinces-edits.csv`), with today's date in `checked`. A page
   that will not open in a browser either: `report_status` `could_not_read`.
3. Rerun `03_assemble.py` (and `04_map.py` if the place list or the
   boundaries changed). Never hand-edit the files in `data/`; they are
   rebuilt from `research/` every run.
4. Commit, push, and re-pin the new commit hash in the page's `data-wn-src`
   and `data-wn-map` attributes (`MainWebsiteV3Audit/Water Report Finder/block-01-css-content.html`),
   then update the static numbers and the 25-place list in that block from
   `pipeline/out/summary.json` and bump "Data last checked".

## Sources and credits

- **Places, population and boundaries:** Adapted from Statistics Canada, 2021
  Census of Population and 2021 Census Boundary Files. This does not
  constitute an endorsement by Statistics Canada of this product. Contains
  information licensed under the Open Government Licence - Canada.
- **Suppliers and report pages:** each supplier's own web page, linked, never
  copied; checked by WellNest on the date in each row.
- **Province and territory pages:** each government's own drinking water page.

## License

The pipeline code and the file layout are released under the MIT License (see
`LICENSE`). The statistics and boundaries remain the work of Statistics
Canada, and each report remains the work of its supplier; please credit them,
not us.

## United States

Data for the United States side of the finder (`/water-report`, United
States) lives in `us/` (built Dec 9, 2026). A ZIP code gives the community water systems that serve
it, from US EPA's Community Water System Service Area Boundaries v3.0
(44,613 systems; Copyright (c) 2025 US EPA, MIT License) overlaid on the
Census Bureau's 2020 ZIP code areas. **The boundaries are estimates:** 43% of
systems (14% of people served) have a boundary modeled by EPA, and EPA does
not vouch for the rest. Files: `us/data/us-water.v1.json` (systems, report
links, layout in `meta.layout`) with its ZIP table in `us/data/zip/<first
digit>.json`, `us/data/us-map.v1.json` (map paths, same order as the
systems), `us/data/systems.csv` (one row per system; 5.9 MB, rebuilt by `02`, not
committed: see `.gitignore`), `us/data/systems-checked.csv` (every
hand-checked row; this IS committed). Report links come from
hand-checked `us/research/batch-*.csv` files: 1,917 systems checked, 1,853 with a report
link on Dec 11, 2026, serving 68.3 percent of the people in EPA's count. Systems
ranked 1 to 2,000 by people served are researched (batches 01 to 40; third round:
ranks 951 to 1,300 in `batch-20.csv` to `batch-26.csv`, browser rechecks
`batch-26r1-rechecks.csv` to `batch-26r4-rechecks.csv`; fourth and fifth rounds,
Dec 11, 2026: ranks 1,301 to 2,000 in `batch-27.csv` to `batch-40.csv`, browser
rechecks `batch-33r1` to `batch-33r5` and `batch-40r1` to `batch-40r5`). A
later row whose note starts "not researched" withdraws an earlier row for the
same system (`batch-95-withdrawn.csv`: Birmingham and Kansas City;
`batch-96-withdrawn.csv`: Bessemer, still withdrawn, and Cal Water
Hermosa/Redondo, which has a link again from `batch-99b-rechecks.csv`;
`batch-99z-withdrawn.csv`: Paramount CA; their addresses were not confirmed
on an opened page; `batch-33w-withdrawn.csv` and `batch-40w-withdrawn.csv`:
eight systems for the same reason; rows in the `batch-26r*`, `batch-33r*` and
`batch-40r*` rechecks that start "not researched" also have no link). The page fetches all ten
ZIP files on the first ZIP code search, so no part of a ZIP code reaches the
file host. Sources, licence
text and how to refresh: `us/SOURCES.md`. Scripts: `us/pipeline/01` to `05`.
