import os
from pathlib import Path

import geopandas as gpd
import pandas as pd
from arcgis.features import FeatureLayer, FeatureLayerCollection, GeoAccessor
from arcgis.gis import GIS

# Fields that are managed by Esri (OID/GlobalID/Shape/editor-tracking) and must
# never be added or removed by schema sync, regardless of what's in the data.
_SYSTEM_FIELDS = {
    "objectid",
    "globalid",
    "shape",
    "shape_length",
    "shape_area",
    "shape__length",
    "shape__area",
    "created_user",
    "created_date",
    "last_edited_user",
    "last_edited_date",
}
_SYSTEM_FIELD_TYPES = {"esriFieldTypeOID", "esriFieldTypeGlobalID", "esriFieldTypeGeometry"}

RELEASES_URL = "https://github.com/WFRCAnalytics/TDM-GEO-AnalysisZones/releases"
ADD_BATCH_SIZE = 250  # features per applyEdits request when overwriting a layer

# Layer registry — the only place that needs to change when a layer's format or
# path changes. Add MAZ (and any future layers) here when ready.
LAYERS: dict[str, dict] = {
    "taz": {
        "data_path": Path("data/taz/WFv1000_TAZ.shp"),
        "title": "Wasatch Front TAZ",
        "description_template": (
            "Traffic Analysis Zones (TAZ) for the Wasatch Front Travel Demand Model.\n\n"
            "Current version: {version}\n\n"
            "For all official releases and version history, visit:\n"
            f"{RELEASES_URL}"
        ),
        "tags": "TAZ, TDM, Wasatch Front, Transportation, WFRC",
        "item_id_env": "AGOL_TAZ_ITEM_ID",
    },
    "maz": {
        "data_path": Path("data/maz/WFv1000_MAZ.shp"),
        "title": "Wasatch Front MAZ",
        "description_template": (
            "Micro-Analysis Zones (MAZ) for the Wasatch Front Activity-Based Model.\n\n"
            "Current version: {version}\n\n"
            "For all official releases and version history, visit:\n"
            f"{RELEASES_URL}"
        ),
        "tags": "MAZ, ABM, Wasatch Front, Transportation, WFRC",
        "item_id_env": "AGOL_MAZ_ITEM_ID",
    },
}


def connect() -> GIS:
    gis = GIS(
        os.environ["AGOL_PORTAL_URL"], os.environ["AGOL_USERNAME"], os.environ["AGOL_PASSWORD"]
    )
    print(f"Connected as: {gis.properties.user.username}")
    return gis


def _to_sedf(gdf: gpd.GeoDataFrame):
    return GeoAccessor.from_geodataframe(gdf)


_INT_RANGES = {
    "esriFieldTypeSmallInteger": (-(2**15), 2**15 - 1),
    "esriFieldTypeInteger": (-(2**31), 2**31 - 1),
    "esriFieldTypeBigInteger": (-(2**53), 2**53),
}


def _fits_int(series: pd.Series, esri_type: str) -> bool:
    """True if every non-null value fits the given Esri integer type."""
    lo, hi = _INT_RANGES[esri_type]
    values = series.dropna()
    return values.empty or (values.min() >= lo and values.max() <= hi)


def _esri_field_def(name: str, series: pd.Series) -> dict:
    """Infer an Esri field definition for a new field from its pandas dtype."""
    dtype = series.dtype
    if pd.api.types.is_bool_dtype(dtype):
        esri_type = "esriFieldTypeSmallInteger"
    elif pd.api.types.is_datetime64_any_dtype(dtype):
        esri_type = "esriFieldTypeDate"
    elif pd.api.types.is_integer_dtype(dtype):
        max_abs = series.abs().max()
        esri_type = (
            "esriFieldTypeInteger"
            if pd.isna(max_abs) or max_abs < 2**31
            else "esriFieldTypeBigInteger"
        )
    elif pd.api.types.is_float_dtype(dtype):
        esri_type = "esriFieldTypeDouble"
    else:
        esri_type = "esriFieldTypeString"

    field = {
        "name": name,
        "type": esri_type,
        "alias": name,
        "nullable": True,
        "editable": True,
    }
    if esri_type == "esriFieldTypeString":
        max_len = series.dropna().astype(str).map(len).max()
        field["length"] = max(255, int(max_len) if pd.notna(max_len) else 0)
    return field


def _sync_schema(layer: FeatureLayer, gdf: gpd.GeoDataFrame) -> None:
    """Add/remove fields on the hosted layer so its schema matches gdf's columns.

    System fields (OID, GlobalID, Shape*, editor tracking) are never touched.
    """
    existing_fields = {f["name"]: f for f in layer.properties.fields}
    existing_user_fields = {
        name
        for name, f in existing_fields.items()
        if name.lower() not in _SYSTEM_FIELDS and f["type"] not in _SYSTEM_FIELD_TYPES
    }
    existing_lower = {name.lower(): name for name in existing_user_fields}

    gdf_columns = [c for c in gdf.columns if c != gdf.geometry.name]
    gdf_lower = {c.lower() for c in gdf_columns}

    # Skip system-named columns (e.g. Shape_Area from the shapefile): they are
    # excluded from existing_lower above, so they'd otherwise always look new
    # and the add would fail with a duplicate-column error.
    to_add = [
        c for c in gdf_columns
        if c.lower() not in existing_lower and c.lower() not in _SYSTEM_FIELDS
    ]
    to_remove = [
        existing_lower[name_lower]
        for name_lower in existing_lower
        if name_lower not in gdf_lower
    ]

    # Fields present on both sides whose type no longer matches the source data
    # (e.g. Double -> Integer): drop and recreate them. Safe because every
    # feature is deleted and re-added right after the schema sync. The
    # recreated fields move to the end of the hosted layer's field list.
    gdf_by_lower = {c.lower(): c for c in gdf_columns}
    to_retype = []
    for name_lower, hosted_name in existing_lower.items():
        col = gdf_by_lower.get(name_lower)
        if col is None:
            continue
        wanted = _esri_field_def(col, gdf[col])["type"]
        current = existing_fields[hosted_name]["type"]
        if current in _INT_RANGES and wanted in _INT_RANGES:
            # Any integer width is fine as long as the values fit (shapefile
            # publishing makes narrow columns SmallInteger, for example).
            if _fits_int(gdf[col], current):
                continue
        if wanted != current and "esriFieldTypeString" not in (wanted, current):
            to_retype.append((hosted_name, col, current, wanted))
    if to_retype:
        print("Changing field type(s) on hosted layer: " + ", ".join(
            f"{h} ({c.removeprefix('esriFieldType')} -> {w.removeprefix('esriFieldType')})"
            for h, _, c, w in to_retype
        ))
        result = layer.manager.delete_from_definition(
            {"fields": [{"name": h} for h, _, _, _ in to_retype]}
        )
        if not result.get("success", True):
            raise RuntimeError(f"Failed to remove fields for retyping: {result}")
        new_fields = []
        for hosted_name, col, _, _ in to_retype:
            field = _esri_field_def(hosted_name, gdf[col])
            field["alias"] = existing_fields[hosted_name].get("alias") or hosted_name
            new_fields.append(field)
        result = layer.manager.add_to_definition({"fields": new_fields})
        if not result.get("success", True):
            raise RuntimeError(f"Failed to re-add retyped fields: {result}")

    if to_add:
        new_fields = [_esri_field_def(name, gdf[name]) for name in to_add]
        print(f"Adding field(s) to hosted layer schema: {', '.join(to_add)}")
        result = layer.manager.add_to_definition({"fields": new_fields})
        if not result.get("success", True):
            raise RuntimeError(f"Failed to add fields {to_add}: {result}")

    if to_remove:
        print(f"Removing field(s) from hosted layer schema: {', '.join(to_remove)}")
        result = layer.manager.delete_from_definition(
            {"fields": [{"name": name} for name in to_remove]}
        )
        if not result.get("success", True):
            raise RuntimeError(f"Failed to remove fields {to_remove}: {result}")

    if not to_add and not to_remove and not to_retype:
        print("Hosted layer schema already matches source data — no field changes needed.")


def publish(
    gis: GIS, layer: str, gdf: gpd.GeoDataFrame, *, version: str, public: bool = False
) -> str:
    """Publish a GeoDataFrame as a new hosted feature layer. Returns item ID."""
    cfg = LAYERS[layer]
    description = cfg["description_template"].format(version=version)
    sdf = _to_sedf(gdf)
    feature_layer = sdf.spatial.to_featurelayer(
        title=cfg["title"], gis=gis, tags=cfg["tags"], description=description
    )
    if public:
        feature_layer.update(item_properties={"access": "public"})
    return feature_layer.id


def overwrite_feature_service(
    gis: GIS, item_id: str, gdf: gpd.GeoDataFrame, *, version: str
) -> dict:
    """Replace all features in an existing hosted feature layer with gdf contents."""
    item = gis.content.get(item_id)
    if item is None:
        raise ValueError(f"Item {item_id!r} not found on {gis.url}")

    cfg = next(
        c
        for c in LAYERS.values()
        if c["item_id_env"] and os.environ.get(c["item_id_env"]) == item_id
    )
    description = cfg["description_template"].format(version=version)
    try:
        item.update(item_properties={"description": description})
    except Exception as e:
        print(f"Warning: could not update item description ({e}). Continuing with data sync ...")

    layer = FeatureLayerCollection.fromitem(item).layers[0]
    _sync_schema(layer, gdf)
    layer.delete_features(where="1=1")

    sdf = _to_sedf(gdf)
    features = sdf.spatial.to_featureset().features
    # Upload in batches: a single applyEdits with every feature can exceed the
    # service's request size limit (HTTP 413) for detailed geometries.
    results = []
    for start in range(0, len(features), ADD_BATCH_SIZE):
        batch = features[start : start + ADD_BATCH_SIZE]
        res = layer.edit_features(adds=batch)
        failed = [r for r in res.get("addResults", []) if not r.get("success")]
        if failed:
            raise RuntimeError(
                f"{len(failed)} features failed to add in batch starting at {start}: {failed[:3]}"
            )
        results.extend(res.get("addResults", []))
        print(f"  Added {start + len(batch):,} / {len(features):,} features")
    return {"addResults": results}
