"""Pre-release validation for analysis-zone layers.

Checks are split into *errors* (block a release / AGOL ingest) and *warnings*
(reported, never block):

Errors
  - CRS, required fields, unique ID field
  - null / empty / invalid geometries
  - duplicate geometries
  - overlaps between zones larger than OVERLAP_TOL_M2
  - (MAZ) MAZ TAZID values missing from the TAZ layer, TAZs with no MAZ

Warnings
  - gaps (interior holes) in the layer footprint larger than GAP_TOL_M2
  - (MAZ) areas of a TAZ not covered by its MAZs (edge slivers)
  - (MAZ) MAZs falling less than PARENT_INSIDE_MIN inside their parent TAZ
"""
from pathlib import Path

import geopandas as gpd
import numpy as np
from shapely.geometry import Polygon

# ── Configuration ─────────────────────────────────────────────────────────────
EXPECTED_CRS = "EPSG:26912"   # NAD83 UTM Zone 12N — standard for Wasatch Front
ID_FIELD = {"taz": "TAZID", "maz": "MAZID"}
# MAZ also carries TAZID (parent zone), which is intentionally NOT unique there.
REQUIRED_FIELDS = {"taz": ["TAZID"], "maz": ["MAZID", "TAZID"]}
OVERLAP_TOL_M2 = 1.0          # overlaps below this are treated as numeric noise
GAP_TOL_M2 = 1.0              # gaps below this are treated as numeric noise
PARENT_INSIDE_MIN = 0.99      # MAZ must be >= this fraction inside its parent TAZ
MAX_LISTED = 8                # max offending IDs to print per check
# ─────────────────────────────────────────────────────────────────────────────


def load(shp_path: Path) -> gpd.GeoDataFrame:
    return gpd.read_file(shp_path, engine="pyogrio")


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


def _check_geometry(gdf: gpd.GeoDataFrame, layer: str) -> list[str]:
    errors = []
    ids = _ids(gdf, layer)
    geom = gdf.geometry.reset_index(drop=True)
    null = geom.isna() | geom.is_empty
    if null.any():
        errors.append(f"{int(null.sum())} null/empty geometries: {_fmt(ids[null])}")
    invalid = ~null & ~geom.is_valid
    if invalid.any():
        errors.append(f"{int(invalid.sum())} invalid geometries: {_fmt(ids[invalid])}")
    return errors


def _check_duplicate_geometries(gdf: gpd.GeoDataFrame, layer: str) -> list[str]:
    ids = _ids(gdf, layer)
    wkb = gdf.geometry.make_valid().normalize().to_wkb().reset_index(drop=True)
    dup = wkb.duplicated(keep=False)
    if dup.any():
        return [f"{int(dup.sum())} features share an identical geometry: {_fmt(ids[dup])}"]
    return []


def _check_overlaps(gdf: gpd.GeoDataFrame, layer: str) -> list[str]:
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
    order = np.argsort(-areas[bad])
    pairs = [
        f"{ids.iloc[a]}/{ids.iloc[b]} ({ar:,.1f} m2)"
        for a, b, ar in zip(left[bad][order], right[bad][order], areas[bad][order])
    ]
    return [f"{int(bad.sum())} overlapping zone pairs > {OVERLAP_TOL_M2} m2: {_fmt(pairs)}"]


def _warn_gaps(gdf: gpd.GeoDataFrame) -> list[str]:
    """Interior holes in the dissolved layer footprint."""
    union = gdf.geometry.make_valid().union_all()
    parts = list(union.geoms) if union.geom_type == "MultiPolygon" else [union]
    holes = [Polygon(r) for p in parts for r in p.interiors]
    holes = [h for h in holes if h.area > GAP_TOL_M2]
    if not holes:
        return []
    holes.sort(key=lambda h: -h.area)
    desc = [f"{h.area:,.1f} m2 @ ({h.centroid.x:.0f}, {h.centroid.y:.0f})" for h in holes]
    return [f"{len(holes)} gaps > {GAP_TOL_M2} m2 in layer footprint: {_fmt(desc)}"]


def _check_maz_vs_taz(
    maz: gpd.GeoDataFrame, taz: gpd.GeoDataFrame
) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    orphan = sorted(set(maz["TAZID"]) - set(taz["TAZID"]))
    if orphan:
        errors.append(f"{len(orphan)} MAZ TAZID values not in TAZ layer: {_fmt(orphan)}")
    empty = sorted(set(taz["TAZID"]) - set(maz["TAZID"]))
    if empty:
        errors.append(f"{len(empty)} TAZs have no MAZ: {_fmt(empty)}")

    mg = maz.geometry.make_valid().reset_index(drop=True)
    maz_ids = maz["MAZID"].reset_index(drop=True)
    tg = taz.set_index("TAZID").geometry.make_valid()
    tree = mg.sindex

    outside = []
    for i, z in enumerate(maz["TAZID"].values):
        if z in tg.index and mg.iloc[i].area > 0:
            frac = mg.iloc[i].intersection(tg[z]).area / mg.iloc[i].area
            if frac < PARENT_INSIDE_MIN:
                outside.append(f"{maz_ids.iloc[i]} ({frac:.1%})")
    if outside:
        warnings.append(
            f"{len(outside)} MAZs < {PARENT_INSIDE_MIN:.0%} inside parent TAZ: {_fmt(outside)}"
        )

    slivers = []
    for z, tgeom in tg.items():
        idx = tree.query(tgeom, predicate="intersects")
        diff = tgeom.difference(mg.iloc[idx].union_all())
        pieces = diff.geoms if hasattr(diff, "geoms") else [diff]
        slivers += [(p.area, z) for p in pieces if p.area > GAP_TOL_M2]
    if slivers:
        slivers.sort(reverse=True)
        total = sum(a for a, _ in slivers)
        listed = _fmt(f"TAZ {int(z)} {a:,.1f} m2" for a, z in slivers)
        warnings.append(
            f"{len(slivers)} TAZ areas not covered by MAZs (> {GAP_TOL_M2} m2, "
            f"{total:,.0f} m2 total); largest: {listed}"
        )
    return errors, warnings


def run(shp_path: Path, layer: str = "taz", taz_path: Path | None = None) -> bool:
    """Validate a layer. Prints results; return True if there are no errors.

    For layer="maz", taz_path (default: the TAZ layer in the registry) is used
    for parent-zone consistency checks.
    """
    gdf = load(shp_path)
    errors = (
        _check_crs(gdf)
        + _check_schema(gdf, layer)
        + _check_duplicate_ids(gdf, layer)
        + _check_geometry(gdf, layer)
    )
    warnings: list[str] = []

    # Topology checks use make_valid() internally, so they still run (and report
    # alongside) an invalid-geometry error. They can't run on null geometries.
    if not gdf.geometry.isna().any():
        errors += _check_duplicate_geometries(gdf, layer) + _check_overlaps(gdf, layer)
        warnings += _warn_gaps(gdf)

        if layer == "maz":
            if taz_path is None:
                from analysiszones import agol

                taz_path = agol.LAYERS["taz"]["data_path"]
            if Path(taz_path).exists():
                e, w = _check_maz_vs_taz(gdf, load(Path(taz_path)))
                errors += e
                warnings += w
            else:
                warnings.append(f"TAZ layer not found at {taz_path}; skipped MAZ-vs-TAZ checks")

    for w in warnings:
        print(f"  WARN  {w}")
    if errors:
        for e in errors:
            print(f"  FAIL  {e}")
        return False
    print(f"  OK    {len(gdf)} features  CRS={gdf.crs}")
    return True
