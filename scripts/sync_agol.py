"""Overwrite a hosted feature service with the current layer data.

Then applies metadata/<layer>.yml: item summary, description (with the
version and a link to the GitHub releases page) and tags, plus field aliases,
descriptions and coded-value domains. The title is kept stable across releases.

Usage:
    uv run python scripts/sync_agol.py --layer taz --version v8.4.0
    uv run python scripts/sync_agol.py --layer maz --version v1.0.0
    uv run python scripts/sync_agol.py --layer taz --version v8.4.0 --metadata-only
"""
import argparse
import os
import sys

import geopandas as gpd
from dotenv import load_dotenv

from analysiszones import agol, validate

load_dotenv()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layer", choices=list(agol.LAYERS), required=True)
    parser.add_argument("--version", required=True, help="Release version tag, e.g. v8.4.0")
    parser.add_argument(
        "--skip-validation", action="store_true",
        help="Skip pre-flight data validation (not recommended)",
    )
    parser.add_argument(
        "--metadata-only", action="store_true",
        help="Only apply metadata/<layer>.yml; leave the features as they are",
    )
    args = parser.parse_args()

    cfg = agol.LAYERS[args.layer]
    env_var = cfg["item_id_env"]

    for var in ("AGOL_PORTAL_URL", "AGOL_USERNAME", "AGOL_PASSWORD", env_var):
        if not os.environ.get(var):
            hint = f"Run publish_agol.py --layer {args.layer} first." if var == env_var else "Check your .env."
            print(f"ERROR: {var} is not set. {hint}")
            sys.exit(1)

    data_path = cfg["data_path"]
    if not data_path.exists():
        print(f"ERROR: Data file not found at {data_path}")
        sys.exit(1)

    if args.skip_validation or args.metadata_only:
        if not args.metadata_only:
            print("WARNING: skipping data validation (--skip-validation).")
    else:
        print(f"Validating {data_path} ...")
        if not validate.run(data_path, args.layer):
            print("ERROR: Validation failed. Fix the data, or re-run with --skip-validation to override.")
            sys.exit(1)

    print(f"Reading {args.layer.upper()} data from {data_path} ...")
    gdf = gpd.read_file(data_path, engine="pyogrio")

    print("Connecting to ArcGIS Online ...")
    gis = agol.connect()

    item_id = os.environ[env_var]
    if args.metadata_only:
        print(f"Updating metadata of '{cfg['title']}' -> {args.version} (item: {item_id}) ...")
        agol.update_metadata(gis, args.layer, gdf, version=args.version)
        print("Done: metadata updated; features unchanged.")
        return

    print(f"Overwriting '{cfg['title']}' -> {args.version} (item: {item_id}) ...")
    result = agol.overwrite_feature_service(gis, args.layer, gdf, version=args.version)

    added = len(result.get("addResults", []))
    failed = sum(1 for r in result.get("addResults", []) if not r.get("success"))
    print(f"Done: {added} features synced, {failed} failed.")


if __name__ == "__main__":
    main()
