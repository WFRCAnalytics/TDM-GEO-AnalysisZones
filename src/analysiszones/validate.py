"""Pre-release validation for analysis-zone layers.

Checks are split into *errors* (block a release / AGOL ingest) and *warnings*
(reported, never block):

Errors
  - CRS, required fields, unique ID field
  - null / empty / invalid geometries
  - duplicate geometries
  - overlaps between zones larger than OVERLAP_TOL_M2
  - gaps (interior holes) in the layer footprint larger than GAP_TOL_M2
  - (MAZ) MAZ TAZID values missing from the TAZ layer, TAZs with no MAZ
  - (MAZ) every MAZ must nest perfectly inside its parent TAZ: no MAZ area
    outside its parent, and no TAZ area left uncovered by its own MAZs
    (both beyond NEST_TOL_M2)

Tolerances exist only to absorb floating-point noise (~1e-7 m2 in practice).
"""
from pathlib import Path

import geopandas as gpd
import numpy as np
from shapely.geometry import Polygon

# ── Configuration ─────────────────────────────────────────────────────────────
EXPECTED_CRS = "EPSG:26912"   # NAD83 UTM Zone 12N — standard for Wasatch Front
ID_FIELD = {"taz": "TAZID", "maz": "maz_id"}
# MAZ also carries TAZID (parent zone), which is intentionally NOT unique there.
REQUIRED_FIELDS = {"taz": ["TAZID"], "maz": ["maz_id", "TAZID"]}
OVERLAP_TOL_M2 = 0.01         # overlaps below this are treated as numeric noise
GAP_TOL_M2 = 0.01             # gaps below this are treated as numeric noise
NEST_TOL_M2 = 0.01            # MAZ/TAZ boundary mismatch below this is numeric noise
REPORT_DIR = Path("exports/qa")   # where spatial issue reports are written (git-ignored)
MAX_LISTED = 8                # max offending IDs to print per check
# ─────────────────────────────────────────────────────────────────────────────


def load(shp_path: Path) -> gpd.GeoDataFrame:
    return gpd.read_file(shp_path, engine="pyogrio")


def default_report_path(layer: str) -> Path:
    return REPORT_DIR / f"{layer}_issues.gpkg"


def _issue(issues, kind, geom, feature_id=None, taz_id=None):
    """Record an offending piece of geometry for the spatial QA report."""
    if issues is not None and geom is not None and not geom.is_empty:
        issues.append(
            {"kind": kind, "feature_id": None if feature_id is None else str(feature_id),
             "taz_id": None if taz_id is None else int(taz_id),
             "area_m2": round(geom.area, 4), "geometry": geom}
        )


def _write_report(issues: list, crs, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    gdf = gpd.GeoDataFrame(issues, geometry="geometry", crs=crs)
    for kind, part in gdf.groupby("kind"):
        part.to_file(path, driver="GPKG", layer=kind)
    print(f"  Spatial QA report: {path}  (layers: {', '.join(sorted(gdf['kind'].unique()))})")


def _fmt(ids) -> str:
    ids = list(ids)
    shown = ", ".join(str(i) for i in ids[:MAX_LISTED])
    return shown + (f", ... (+{len(ids) - MAX_LISTED} more)" if len(ids) > MAX_LISTED else "")


def _ids(gdf: gpd.GeoDataFrame, layer: str):
    field = ID_FIELD[layer]
    return (gdf[field] if field in gdf.columns else gdf.index.to_series()).reset_index(drop=True)


def _check_crs(gdf: gpd.GeoDataFrame) -> list[str]:
    if gdf.crs is None:
        return ["CRS is not defined"]
    if gdf.crs.to_epsg() != int(EXPECTED_CRS.split(":")[1]):
        return [f"CRS is {gdf.crs}, expected {EXPECTED_CRS}"]
    return []


def _check_schema(gdf: gpd.GeoDataFrame, layer: str) -> list[str]:
    missing = [f for f in REQUIRED_FIELDS[layer] if f not in gdf.columns]
    return [f"Missing required fields: {missing}"] if missing else []


def _check_duplicate_ids(gdf: gpd.GeoDataFrame, layer: str) -> list[str]:
    field = ID_FIELD[layer]
    if field not in gdf.columns:
        return []
    dupes = gdf.loc[gdf[field].duplicated(keep=False), field].unique()
    return [f"{len(dupes)} duplicated {field} values: {_fmt(dupes)}"] if len(dupes) else []


def _check_geometry(gdf: gpd.GeoDataFrame, layer: str, issues=None) -> list[str]:
    errors = []
    ids = _ids(gdf, layer)
    geom = gdf.geometry.reset_index(drop=True)
    null = geom.isna() | geom.is_empty
    if null.any():
        errors.append(f"{int(null.sum())} null/empty geometries: {_fmt(ids[null])}")
    invalid = ~null & ~geom.is_valid
    if invalid.any():
        errors.append(f"{int(invalid.sum())} invalid geometries: {_fmt(ids[invalid])}")
        for i in invalid[invalid].index:
            _issue(issues, "invalid", geom.iloc[i], ids.iloc[i])
    return errors


def _check_duplicate_geometries(gdf: gpd.GeoDataFrame, layer: str) -> list[str]:
    ids = _ids(gdf, layer)
    wkb = gdf.geometry.make_valid().normalize().to_wkb().reset_index(drop=True)
    dup = wkb.duplicated(keep=False)
    if dup.any():
        return [f"{int(dup.sum())} features share an identical geometry: {_fmt(ids[dup])}"]
    return []


def _check_overlaps(gdf: gpd.GeoDataFrame, layer: str, issues=None) -> list[str]:
    ids = _ids(gdf, layer)
    geoms = gdf.geometry.make_valid().reset_index(drop=True)
    left, right = geoms.sindex.query(geoms.values, predicate="intersects")
    keep = left < right
    left, right = left[keep], right[keep]
    areas = np.array(
        [geoms.iloc[a].intersection(geoms.iloc[b]).area for a, b in zip(left, right)]
    )
    bad = areas > OVERLAP_TOL_M2
    if not bad.any():
        return []
    for a, b in zip(left[bad], right[bad]):
        _issue(issues, "overlap", geoms.iloc[a].intersection(geoms.iloc[b]),
               f"{ids.iloc[a]}/{ids.iloc[b]}")
    order = np.argsort(-areas[bad])
    pairs = [
        f"{ids.iloc[a]}/{ids.iloc[b]} ({ar:,.1f} m2)"
        for a, b, ar in zip(left[bad][order], right[bad][order], areas[bad][order])
    ]
    return [f"{int(bad.sum())} overlapping zone pairs > {OVERLAP_TOL_M2} m2: {_fmt(pairs)}"]


def _check_gaps(gdf: gpd.GeoDataFrame, issues=None) -> list[str]:
    """Interior holes in the dissolved layer footprint."""
    union = gdf.geometry.make_valid().union_all()
    parts = list(union.geoms) if union.geom_type == "MultiPolygon" else [union]
    holes = [Polygon(r) for p in parts for r in p.interiors]
    holes = [h for h in holes if h.area > GAP_TOL_M2]
    if not holes:
        return []
    for h in holes:
        _issue(issues, "gap", h)
    holes.sort(key=lambda h: -h.area)
    desc = [f"{h.area:,.1f} m2 @ ({h.centroid.x:.0f}, {h.centroid.y:.0f})" for h in holes]
    return [f"{len(holes)} gaps > {GAP_TOL_M2} m2 in layer footprint: {_fmt(desc)}"]


def _check_maz_vs_taz(
    maz: gpd.GeoDataFrame, taz: gpd.GeoDataFrame, issues=None
) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    orphan = sorted(set(maz["TAZID"]) - set(taz["TAZID"]))
    if orphan:
        errors.append(f"{len(orphan)} MAZ TAZID values not in TAZ layer: {_fmt(orphan)}")
    empty = sorted(set(taz["TAZID"]) - set(maz["TAZID"]))
    if empty:
        errors.append(f"{len(empty)} TAZs have no MAZ: {_fmt(empty)}")

    mg = maz.geometry.make_valid().reset_index(drop=True)
    maz_ids = maz[ID_FIELD["maz"]].reset_index(drop=True)
    tg = taz.set_index("TAZID").geometry.make_valid()

    # 1) MAZ area falling outside its parent TAZ.
    spill = []
    for i, z in enumerate(maz["TAZID"].values):
        if z in tg.index:
            piece = mg.iloc[i].difference(tg[z])
            a = piece.area
            if a > NEST_TOL_M2:
                spill.append((a, maz_ids.iloc[i], z))
                _issue(issues, "maz_outside_parent", piece, maz_ids.iloc[i], z)
    if spill:
        spill.sort(reverse=True)
        total = sum(a for a, _, _ in spill)
        worst = _fmt(f"MAZ {m} in TAZ {int(z)} ({a:,.2f} m2)" for a, m, z in spill)
        errors.append(
            f"{len(spill)} MAZs extend outside their parent TAZ by > {NEST_TOL_M2} m2 "
            f"({total:,.0f} m2 total); worst: {worst}"
        )

    # 2) TAZ area not covered by its own MAZs.
    by_taz = mg.groupby(maz["TAZID"].values)
    uncovered = []
    for z, tgeom in tg.items():
        if z in by_taz.groups:
            piece = tgeom.difference(mg.loc[by_taz.groups[z]].union_all())
            a = piece.area
            if a > NEST_TOL_M2:
                uncovered.append((a, z))
                _issue(issues, "taz_uncovered", piece, z, z)
    if uncovered:
        uncovered.sort(reverse=True)
        total = sum(a for a, _ in uncovered)
        worst = _fmt(f"TAZ {int(z)} ({a:,.2f} m2)" for a, z in uncovered)
        errors.append(
            f"{len(uncovered)} TAZs are not fully covered by their own MAZs by > "
            f"{NEST_TOL_M2} m2 ({total:,.0f} m2 total); worst: {worst}"
        )
    return errors, warnings


def run(
    shp_path: Path,
    layer: str = "taz",
    taz_path: Path | None = None,
    report_path: Path | None = None,
) -> bool:
    """Validate a layer. Prints results; return True if there are no errors.

    For layer="maz", taz_path (default: the TAZ layer in the registry) is used
    for parent-zone consistency checks.
    """
    gdf = load(shp_path)
    issues: list[dict] = []
    errors = (
        _check_crs(gdf)
        + _check_schema(gdf, layer)
        + _check_duplicate_ids(gdf, layer)
        + _check_geometry(gdf, layer, issues)
    )
    warnings: list[str] = []

    # Topology checks use make_valid() internally, so they still run (and report
    # alongside) an invalid-geometry error. They can't run on null geometries.
    if not gdf.geometry.isna().any():
        errors += _check_duplicate_geometries(gdf, layer) + _check_overlaps(gdf, layer, issues)
        errors += _check_gaps(gdf, issues)

        if layer == "maz":
            if taz_path is None:
                from analysiszones import agol

                taz_path = agol.LAYERS["taz"]["data_path"]
            if Path(taz_path).exists():
                e, w = _check_maz_vs_taz(gdf, load(Path(taz_path)), issues)
                errors += e
                warnings += w
            else:
                warnings.append(f"TAZ layer not found at {taz_path}; skipped MAZ-vs-TAZ checks")

    for w in warnings:
        print(f"  WARN  {w}")
    if issues:
        _write_report(issues, gdf.crs, report_path or default_report_path(layer))
    if errors:
        for e in errors:
            print(f"  FAIL  {e}")
        return False
    print(f"  OK    {len(gdf)} features  CRS={gdf.crs}")
    return True
