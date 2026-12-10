# Raw downloads expected in raw/ (not committed)

| Folder | File | From |
|---|---|---|
| raw/statcan/ | 98100002.csv (+ 98100002_MetaData.csv) | Statistics Canada, table 98-10-0002-01, Population and dwelling counts: Canada and census subdivisions (municipalities), 2021 Census. https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810000201 (CSV download). Made into `pipeline/out/csd_pop.csv`. |
| raw/statcan/ | csd_2021_wgs84_generalized0.002deg.geojson | `pipeline/01_boundaries.py`: https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer (layer 9, census subdivisions, outSR 4326, maxAllowableOffset 0.002). When that query endpoint does not answer, the Digital Boundary Files service, same layer number: https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Digital_boundary_files/MapServer. The one used is named in csd_2021_SOURCE_USED.txt. |
| ../RiskMapData/raw/statcan/ | lfsa000b21s_e_cartographic_wgs84_generalized0.0005deg.geojson | Read in place (downloaded for the Risk Map). https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer (layer 14, forward sortation areas, outSR 4326). |
| ../RiskMapData/raw/statcan/ | lcd_000b21s_e_cartographic_wgs84_generalized0.002deg.geojson | Read in place (downloaded for the Risk Map). Census divisions, cartographic (land only), from the same Cartographic Boundary Files service. `pipeline/04_map.py` clips each census subdivision to its division's land shape so the map stops at lakeshores and coasts. |

Hand-checked rows: `research/batch-*.csv` and `research/provinces.csv`, written
by the Dec 9, 2026 research round (brief: `research/BRIEF.md`). Every URL in
them was opened before it was written down.

Credit line (exact wording, also on the page): "Adapted from Statistics
Canada, 2021 Census of Population and 2021 Census Boundary Files. This does
not constitute an endorsement by Statistics Canada of this product."

Python 3.9+, shapely. Run the scripts in order 01 to 04, then check_links,
with `../RiskMapData/.venv/bin/python -I`.

## United States

Downloads go to `raw/us/` (not committed). EPA Community Water System Service
Area Boundaries v3.0, layer 0 of
https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Water_System_Boundaries/FeatureServer
(item 80c6912ef14f46e480f5afd807767b4b; MIT License, Copyright (c) 2025 US
EPA; credit "US EPA"), and the Census Bureau's
https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_zcta520_500k.zip.
Boundaries are estimates; 43% are modeled by EPA. Full detail, licence text
and refresh steps: `us/SOURCES.md`.
