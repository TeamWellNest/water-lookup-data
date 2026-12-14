# United States data: sources, licence, refresh

Built Dec 9, 2026. Downloads live in `../raw/us/` (not committed).

## What the data is

- **Water systems and their service areas:** US EPA, Community Water System
  Service Area Boundaries, version 3.0 (released March 17, 2026; the ArcGIS
  item was last modified May 29, 2026). Layer 0 ("Final") holds the 44,615
  community water systems (EPA's ~80,000 non-community systems, such as
  schools and campgrounds, are not in this layer and are not used).
- **ZIP codes:** US Census Bureau, 2020 ZIP Code Tabulation Areas (ZCTA5),
  cartographic boundary file 1:500,000. ZCTAs approximate postal ZIP codes;
  PO-box-only ZIP codes have no ZCTA.
- **State outlines and counties:** US Census Bureau, 2021 cartographic
  boundary files (states and counties, 1:20,000,000), read in place from
  `../../RiskMapData/raw/census/`.
- **Report links:** none yet. They come from hand-checked research files
  (`research/batch-*.csv`); EPA publishes no report web address for any system.

## State drinking water pages (Dec 14, 2026)

- **What it is:** one row for each of the 50 states, DC, Puerto Rico, Guam,
  the US Virgin Islands, American Samoa and the Northern Mariana Islands (56
  rows): the agency that oversees drinking water there, its drinking water
  page, its look-up tool for water systems when it has one, one public note
  (120 characters at most), and the date checked. DC and Wyoming name US EPA
  regions as the agency: EPA runs those two programs. The page shows the row
  on every US card with no report link.
- **Where it comes from:** hand research on Dec 14, 2026, each page opened on
  the agency's own site: `research/states.csv` (first pass) and
  `research/states-rechecks.csv` (27 browser rechecks; a recheck row replaces
  the first-pass row for the same code). Statuses: `ok` (opened and read),
  `could_not_read` (the right address, but it refuses automated visits; the
  page says it may still open for the reader), empty with an empty URL
  (none). On Dec 14, 2026: 56 pages (5 `could_not_read`), 35 look-up tools (7
  `could_not_read`).
- **Built by:** `pipeline/05_assemble.py` into `data/states.csv` (the checked
  table, committed) and the `states` table in `data/us-water.v1.json`
  (layout in `meta.layout.states`, counts in `meta.counts`). Rows are
  refused for an unknown code, a status word other than `ok` /
  `could_not_read` / empty, a status with no URL or a URL with no status, a
  bad date, or a note over 120 characters; a URL that is not https or ends in
  `.pdf` is left out. Both are listed in `raw/us/work/summary.json` and
  printed.
- **How to correct a row:** never edit `states.csv` or
  `states-rechecks.csv` by hand after the fact. Add the fix to
  `research/states-edits.csv`: a `code` column plus only the columns being
  changed (`name`, `agency`, `page_url`, `page_status`, `finder_url`,
  `finder_status`, `note`, `checked`), applied last, field by field; an empty
  cell changes nothing and the word `(empty)` clears the field. Put today's
  date in `checked`. Then rerun `pipeline/05_assemble.py`. The monthly
  `../pipeline/check_links.py` opens every state page and tool too.

## Exact URLs used

| File | URL |
|---|---|
| `raw/us/epa/page-NNNN.geojson` (179 pages of 250) | `https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Water_System_Boundaries/FeatureServer/0/query` (GeoJSON, WGS84, maxAllowableOffset 0.0001 degrees, 5 decimals) |
| `raw/us/epa/item.json` | `https://www.arcgis.com/sharing/rest/content/items/80c6912ef14f46e480f5afd807767b4b?f=json` (title "Community Water Service Area Boundaries", owner US EPA) |
| `raw/us/epa/layer.json` | `.../Water_System_Boundaries/FeatureServer/0?f=json` |
| `raw/us/census/cb_2020_us_zcta520_500k.zip` | `https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_zcta520_500k.zip` (66,655,314 bytes) |

EPA's page about the data: https://www.epa.gov/ground-water-and-drinking-water/community-water-system-service-area-boundaries (last updated August 10, 2026).

## Licence and terms, as published

- The ArcGIS item's licence field (read Dec 9, 2026), in full:
  "MIT License Copyright (c) 2025 US EPA. Permission is hereby granted, free
  of charge, to any person obtaining a copy of this software and associated
  documentation files (the "Software"), to deal in the Software without
  restriction, including without limitation the rights to use, copy, modify,
  merge, publish, distribute, sublicense, and/or sell copies of the Software,
  and to permit persons to whom the Software is furnished to do so, subject
  to the following conditions: The above copyright notice and this permission
  notice shall be included in all copies or substantial portions of the
  Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
  EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
  MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN
  NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
  DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
  OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE
  USE OR OTHER DEALINGS IN THE SOFTWARE."
  Credit field ("access information"): "US EPA".
- EPA's own page states no licence. Its disclaimer, in EPA's words: "the EPA
  disclaims responsibility for the spatial accuracy and attribution of these
  GIS features and makes no warranty concerning their fidelity", and "The
  modeled water system areas are estimates and should not be treated as
  exact reflections of true service areas."
- Census Bureau boundary files are US government works (public domain).

Credit line used in the data files:
"Water system boundaries and system list: US EPA, Community Water System
Service Area Boundaries (version 3.0, March 17, 2026). Copyright (c) 2025 US
EPA, MIT License. Boundaries are estimates; many are modeled by EPA. Use of
this data does not imply EPA endorsement."

## Boundaries are estimates

EPA's own field `Symbology_Field` says how each boundary was made. In this
build: 25,374 systems (56.9%, serving 85.8% of people) are "System Sourced"
(from a state or the utility) and 19,239 (43.1%, serving 14.2% of people) are
"Modeled" by EPA. Every system row keeps that field. Even system-sourced
shapes are not verified by EPA.

## Where these numbers differ from the research note (Dec 9, 2026)

- EPA's page says "Approximately 60%" of community boundaries are from states
  or systems; the ArcGIS item says 56%; the layer itself counts 56.9%.
- EPA's page says the community dataset used SDWIS "submission year 2023
  quarter 4"; the ArcGIS item says "2025 Quarter 2". Not resolved.
- Two PWSIDs appear twice in the layer (IA2576705, ND2801430), so there are
  44,613 unique systems, not 44,615.
- Population served sums to 320,167,412 (water resold between systems is
  counted twice). 564 / 2,552 / 7,176 / 11,803 systems cover 50 / 75 / 90 /
  95 percent of that sum.
- EPA's layer has no primary source type (ground or surface water) field and
  no city-served field. `county` in `data/systems.csv` and the research lists
  is computed by WellNest (the county holding a point inside the boundary),
  not from EPA.

## How to refresh

From `WaterLookupData/`, with `../RiskMapData/.venv/bin/python -I`:

1. `us/pipeline/01_download.py` (resumable; to start over on a new EPA
   version, move the old `raw/us/epa/` pages aside first, since pages on disk
   are reused). Check `raw/us/epa/item.json` for a new version note and
   licence, and update this file and the credit lines in `05_assemble.py`
   and `04_map.py`.
2. `us/pipeline/02_systems.py`, `03_zip_systems.py` (about 35 s),
   `04_map.py` (about 30 s), `05_assemble.py`.
3. Never hand-edit `us/data/`; corrections go in `us/research/edits.csv`
   (state rows: `us/research/states-edits.csv`).
