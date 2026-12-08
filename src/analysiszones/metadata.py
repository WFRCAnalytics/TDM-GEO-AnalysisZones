"""ArcGIS Online metadata (item description, field aliases, descriptions and
coded-value domains) read from metadata/<layer>.yml.

Column names are never changed: only what ArcGIS Online shows. Applying is
idempotent, so it runs at the end of every sync and restores anything a field
retype or a layer overwrite wiped.
"""
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import yaml

METADATA_DIR = Path("metadata")

# ArcGIS "fieldValueType" values accepted in field descriptions.
VALUE_TYPES = {
    "nameOrTitle", "description", "typeOrCategory", "countOrAmount",
    "percentageOrRatio", "measurement", "currency", "uniqueIdentifier",
    "phoneNumber", "emailAddress", "orderedOrRanked", "binary",
    "locationOrPlaceName", "coordinate", "dateAndTime",
}
_SYSTEM_TYPES = {"esriFieldTypeOID", "esriFieldTypeGlobalID", "esriFieldTypeGeometry"}


def load(layer: str) -> dict:
    with open(METADATA_DIR / f"{layer}.yml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _coded_values(name: str, spec: dict, gdf: gpd.GeoDataFrame) -> list[dict]:
    """Build [{code, name}] for a field's domain, checking it covers the data."""
    values = gdf[name].dropna()
    if "from_column" in spec:
        label_col = spec["from_column"]
        pairs = gdf[[name, label_col]].dropna().drop_duplicates()
        if pairs[name].duplicated().any() or pairs[label_col].duplicated().any():
            bad = pairs[pairs[name].duplicated(keep=False) | pairs[label_col].duplicated(keep=False)]
            raise ValueError(f"{name}: codes and {label_col} labels are not one-to-one: {bad.head().values.tolist()}")
        codes = dict(zip(pairs[name], pairs[label_col].astype(str)))
    else:
        codes = spec["codes"]
    for code, label in codes.items():
        if not isinstance(label, str) or not label.strip() or label.strip().lower() == "todo":
            raise ValueError(f"{name}: label for code {code!r} is missing or not text: {label!r}")
    missing = sorted(set(values.unique()) - set(codes))
    if missing:
        raise ValueError(f"{name}: data has values with no domain label: {missing[:10]}")
    cast = int if pd.api.types.is_integer_dtype(gdf[name]) else (lambda v: v)
    return [{"name": label, "code": cast(code)} for code, label in sorted(codes.items())]


def check(layer: str, gdf: gpd.GeoDataFrame) -> dict:
    """Validate metadata/<layer>.yml against the data. Returns the parsed metadata.

    Raises ValueError before anything is sent to ArcGIS Online.
    """
    meta = load(layer)
    fields = meta.get("fields") or {}
    columns = [c for c in gdf.columns if c != gdf.geometry.name]
    problems = []
    if missing := [c for c in columns if c not in fields]:
        problems.append(f"columns with no metadata entry: {missing}")
    if extra := [c for c in fields if c not in columns]:
        problems.append(f"metadata entries with no column: {extra}")
    for name, spec in fields.items():
        if not spec.get("alias"):
            problems.append(f"{name}: no alias")
        if spec.get("value_type") not in VALUE_TYPES:
            problems.append(f"{name}: unknown value_type {spec.get('value_type')!r}")
        if "domain" in spec and name in gdf.columns:
            try:
                _coded_values(name, spec["domain"], gdf)
            except ValueError as e:
                problems.append(str(e))
    if problems:
        raise ValueError(f"metadata/{layer}.yml does not match the data:\n  - " + "\n  - ".join(problems))
    return meta


def _fill(text: str, version: str, releases_url: str) -> str:
    return text.replace("{version}", version).replace("{releases_url}", releases_url).strip()


def item_properties(meta: dict, *, version: str, releases_url: str) -> dict:
    """Item properties to send; empty credits/license are left as they are."""
    item = meta["item"]
    props = {
        "snippet": _fill(item["snippet"], version, releases_url),
        "description": _fill(item["description"], version, releases_url),
        "tags": ",".join(item["tags"]),
    }
    if item.get("access_information"):
        props["accessInformation"] = item["access_information"]
    if item.get("license_info"):
        props["licenseInfo"] = item["license_info"]
    return props


def field_definitions(layer: str, meta: dict, gdf: gpd.GeoDataFrame) -> dict[str, dict]:
    """Desired alias / description / domain per column name."""
    out = {}
    for name, spec in meta["fields"].items():
        desc = spec.get("description")
        d = {
            "alias": spec["alias"],
            "description": json.dumps(
                {"value": desc or "", "fieldValueType": spec["value_type"]}, ensure_ascii=False
            ),
            "domain": None,
        }
        if "domain" in spec:
            d["domain"] = {
                "type": "codedValue",
                "name": f"{layer.upper()}_{name}",
                "codedValues": _coded_values(name, spec["domain"], gdf),
            }
        out[name] = d
    return out


def _same_description(a, b) -> bool:
    try:
        return json.loads(a or "{}") == json.loads(b or "{}")
    except (TypeError, ValueError):
        return a == b


def _same_domain(current, wanted) -> bool:
    if not current and not wanted:
        return True
    if not current or not wanted:
        return False
    norm = lambda d: sorted((str(c["code"]), c["name"]) for c in d.get("codedValues", []))
    return current.get("type") == wanted["type"] and norm(current) == norm(wanted)


def apply(item, feature_layer, layer: str, gdf: gpd.GeoDataFrame, *, version: str, releases_url: str) -> None:
    """Update the item and the hosted layer's fields from metadata/<layer>.yml."""
    meta = check(layer, gdf)

    if not item.update(item_properties=item_properties(meta, version=version, releases_url=releases_url)):
        raise RuntimeError("Failed to update item description, snippet or tags")
    print("  Item summary, description and tags updated.")

    hosted = {
        f["name"].lower(): f
        for f in feature_layer.properties.fields
        if f["type"] not in _SYSTEM_TYPES
    }
    updates = []
    for name, wanted in field_definitions(layer, meta, gdf).items():
        current = hosted.get(name.lower())
        if current is None:
            raise RuntimeError(f"Field {name} is in metadata/{layer}.yml but not on the hosted layer")
        if (
            current.get("alias") == wanted["alias"]
            and _same_description(current.get("description"), wanted["description"])
            and _same_domain(current.get("domain"), wanted["domain"])
        ):
            continue
        updates.append({"name": current["name"], **wanted})

    if not updates:
        print("  Field aliases, descriptions and domains already up to date.")
        return
    result = feature_layer.manager.update_definition({"fields": updates})
    if not result.get("success", False):
        raise RuntimeError(f"Failed to update field metadata: {result}")
    print(f"  Updated alias/description/domain for {len(updates)} field(s).")
