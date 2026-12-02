# Changelog

All notable changes to the TAZ (and future MAZ) dataset are documented here.
Releases are tagged in Git as `vMAJOR.MINOR.PATCH` (e.g., `v9.1.0`); pre-releases
carry a `-betaN` suffix (e.g., `v10.0.0-beta3`).

## [Unreleased]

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
