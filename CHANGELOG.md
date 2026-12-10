# Changelog

All notable changes to the TAZ (and future MAZ) dataset are documented here.
Releases are tagged in Git as `vMAJOR.MINOR.PATCH` (e.g., `v9.1.0`); pre-releases
carry a `-betaN` suffix (e.g., `v10.0.0-beta3`).

## [Unreleased]

## [v10.0.0-beta6] - 2026-12-10
### Changed
- **Breaking: the MAZ ID column `MAZID` is renamed `maz_id`** (in the shapefile and
  on ArcGIS Online). Values, shapes and the `TAZID` column are unchanged. Update
  scripts, maps and queries that use `MAZID`.
- TAZ attributes recalculated from the shapes (geometry unchanged). Source:
  WFRCAnalytics/TDM-INP-Microzones `output/` (46bd22cb).
  - `ACRES`, `Shape_Leng`, `Shape_Area` from the shapes (changes the 13 TAZ fitted to
    county lines in beta5).
  - `X`/`Y` set to the geometric centroid where `ADJ_XY` = 0; the 11 hand-placed
    `ADJ_XY` = 1 centroids are kept. 145 centroids moved, by up to 901 m.
  - `DEVACRES` from the developable part of the environmental constraints, and 0 in
    TAZ marked undevelopable; `DEVPBLEPCT` = `DEVACRES` / `ACRES`. Changed in 18
    TAZ (total 1,448,655 → 1,344,064 acres); 6 TAZ now have 0.
- `validate.py` and `metadata/maz.yml` use `maz_id`; `ACRES`, `X`, `Y` and `ADJ_XY`
  descriptions updated in `metadata/taz.yml`.
### Fixed
- Resolves the beta5 known issue of `ACRES`, `DEVACRES`, `DEVPBLEPCT`, `X` and `Y`
  not matching the 13 moved TAZ.
### Known issues
- Zero-width spikes in 604 MAZ and 7 TAZ remain (to be fixed before the final
  release).

## [v10.0.0-beta5] - 2026-12-08
### Added
- ArcGIS Online metadata from `metadata/taz.yml` and `metadata/maz.yml`: item
  summary, description and tags, plus a readable alias and a description for every
  field, and code labels (coded-value domains) for `CO_FIPS`, `DISTSUPER`,
  `DISTLRG`, `DISTMED`, `SUBAREAID`, `MARGINAL`, `ADJ_XY`, `CBD` and `REMM`.
  Column names and stored values are unchanged. `sync_agol.py` applies it on every
  sync; `--metadata-only` updates it without reloading features.
- Zipped TAZ/MAZ shapefiles attached to every GitHub release
  (`scripts/package_release.py`), including past releases.
### Changed
- TAZ and MAZ fitted to the UGRC county boundaries (county > TAZ > MAZ). Source:
  WFRCAnalytics/TDM-INP-Microzones `output/` (61d5e67a).
- TAZ: same 3,562 zones, IDs and attribute values; 13 TAZ boundaries moved, by up
  to 323 m (TAZ 551, 635, 859, 875, 888, 893, 902, 906, 939, 941, 2148, 2216,
  3516). Only `Shape_Leng`/`Shape_Area` were recalculated.
- MAZ: same 14,332 zones. 409 MAZIDs renumbered, 9 MAZ reshaped, and MAZ 2690
  moved from TAZ 551 to TAZ 635.
### Known issues
- `ACRES`, `DEVACRES`, `DEVPBLEPCT`, `X` and `Y` were not recalculated for the 13
  moved TAZ (`ACRES` is off by up to 115 acres, e.g. TAZ 875 by +64). To be
  revisited for the final release.
- Zero-width spikes in 604 MAZ (up to 779 m) and 7 TAZ (up to 100 m). ArcGIS Online
  drops them on load, so its outlines differ slightly from the shapefile. To be
  fixed before the final release.

## [v10.0.0-beta4] - 2026-12-03
### Added
- First MAZ pre-release published to ArcGIS Online
  ([Wasatch Front MAZ](https://wfrc.maps.arcgis.com/home/item.html?id=6fe1549d16b8444a96abe0c838db6a1c)).
### Changed
- MAZ and TAZ rebuilt together so every MAZ nests exactly within its parent TAZ;
  TAZ boundaries are now dissolved from the cleaned MAZ. Source:
  WFRCAnalytics/TDM-INP-Microzones `output/` (38e33e42).
- Redundant vertices on straight edges removed (no edge moved more than 0.5 mm;
  shared MAZ/TAZ edges stay identical), and `.dbf` columns narrowed. The 21
  whole-number TAZ fields and MAZ `MAZID`/`TAZID` are now Integer, sized to fit
  current values (e.g. `TAZID` is 4 digits wide).
- TAZ: 3,562 features (unchanged); geometry updated for 3,555 TAZs. Only
  `Shape_Leng`/`Shape_Area` attribute values changed.
- MAZ: 14,164 → 14,332 features. Removed fields `ACRES`, `CITYGRP`, `CITY_NAME`,
  `CO_FIPS`, `CO_NAME`, `DLRG_NAME`, `DSUP_NAME`, `PLANAREA`, `X`, `Y`,
  `Shape_Area`, `Shape_Leng`.
- Removed stale TAZ `.sbn`/`.sbx` spatial index and `.shp.xml` metadata files.
- ArcGIS Online: whole-number fields in the hosted TAZ (21 fields, incl. `TAZID`)
  and MAZ (`MAZID`, `TAZID`) layers changed from Double to integer types to match
  the shapefiles. Most are stored as SmallInteger (max 32,767). Both layers were
  overwritten from their source items so the field order matches the shapefiles;
  item IDs, URLs and public sharing are unchanged.
### Fixed
- `sync_agol.py` uploads features in batches of 250 to avoid HTTP 413 errors on
  large layers.
- `sync_agol.py` now changes a hosted field's type when the source data's type
  changes (it previously only added or removed fields by name). Integer fields
  of different widths are treated as compatible, and only change type if the
  values no longer fit.

## [v10.0.0-beta3] - 2026-12-02
### Changed
- Set `ECOEDPASS` = 2018 for TAZ 2966 (BYU) so BYU trips receive the Ed Pass
  transit fare discount like other university TAZs. Attributes only; geometry
  unchanged. Source: WF-TDM-Development `v10x` (c363899f).

## [v10.0.0-beta2] - 2026-08-21
### Added
- 16 new TAZs (3,546 → 3,562 features).
- New fields `MARGINAL` and `TAZID_V911`.
### Changed
- Updated geometry for 1,321 TAZs, including a sliver fix.
- Updated attributes, including acreage (`ACRES`, `DEVACRES`, `DEVPBLEPCT`),
  centroids (`X`, `Y`), city (`CITY_*`), district (`DISTLRG`, `DISTMED`,
  `DISTSML` and names), `CITYGRP`, `REMM`, `TERMTIME`, parking cost, `WALK100`
  and `ECOEDPASS` values.
- Removed duplicate TAZ columns.

## [v10.0.0-beta] - 2026-05-05
### Changed
- Renamed shapefile to `WFv1000_TAZ.shp` for the v10 model. Data identical to v9.1.0.

## [v9.1.0] - 2024-10-31
### Changed
- Renamed shapefile to `WFv910_TAZ.shp`.
- Updated TAZ geometry and attribute data. See the
  [v9.1.0 TAZ input notes](https://wfrc.utah.gov/wftdm-docs/v9x/v910/whats-new/1-input-updates.html#taz-shapefile).

## [v9.0.1] - 2024-04-12
### Changed
- Renamed shapefile to WFv901_TAZ_20240412.shp (versioned naming convention).
- Updated TAZ attribute data.

## [v9.0.0] - 2023-07-21
### Changed
- Updated TAZ geometry and attribute data (3,546 features).

## [v8.3.2] - 2021-11-10
### Changed
- Updated TAZ attribute data (TAZ.dbf).

## [v8.3.0] - 2019-09-18
### Added
- Initial versioned release of Wasatch Front TAZ shapefile.
- 2,881 TAZ features in NAD83 UTM Zone 12N (EPSG:26912).
