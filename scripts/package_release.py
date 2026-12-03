"""Zip each layer's shapefile as it exists at a release tag, and optionally
upload the zips to that tag's GitHub release.

Files are read from git at the tag (not the working tree), so this works
retroactively for any past release. One zip per layer found under data/<layer>/,
named WasatchFront_<LAYER>_<tag>.zip, with the shapefile parts at the zip root.

Usage:
    uv run python scripts/package_release.py v10.0.0-beta4
    uv run python scripts/package_release.py v10.0.0-beta4 --upload
    uv run python scripts/package_release.py --all --upload   # every GitHub release
"""
import argparse
import json
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

OUT_DIR = Path("exports/release_zips")  # git-ignored


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def layer_files(tag: str) -> dict[str, list[str]]:
    """Map layer name -> list of repo paths under data/<layer>/ at tag."""
    paths = git("ls-tree", "-r", "--name-only", tag, "--", "data").decode().split()
    layers: dict[str, list[str]] = {}
    for p in paths:
        parts = PurePosixPath(p).parts
        if len(parts) == 3 and not parts[2].startswith("."):
            layers.setdefault(parts[1], []).append(p)
    return layers


def package(tag: str) -> list[Path]:
    out = OUT_DIR / tag
    out.mkdir(parents=True, exist_ok=True)
    zips = []
    for layer, paths in sorted(layer_files(tag).items()):
        zpath = out / f"WasatchFront_{layer.upper()}_{tag}.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(paths):
                zf.writestr(PurePosixPath(p).name, git("show", f"{tag}:{p}"))
        print(f"  {zpath}  ({len(paths)} files, {zpath.stat().st_size / 1e6:.1f} MB)")
        zips.append(zpath)
    return zips


def release_tags() -> list[str]:
    out = subprocess.run(
        ["gh", "release", "list", "--limit", "200", "--json", "tagName"],
        check=True, capture_output=True, text=True,
    ).stdout
    return [r["tagName"] for r in json.loads(out)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tag", nargs="?", help="Release tag, e.g. v10.0.0-beta4")
    parser.add_argument("--all", action="store_true", help="Package every tag that has a GitHub release")
    parser.add_argument("--upload", action="store_true", help="Upload zips to the GitHub release (replaces same-named assets)")
    args = parser.parse_args()
    if bool(args.tag) == args.all:
        parser.error("give a tag or --all")

    tags = release_tags() if args.all else [args.tag]
    for tag in tags:
        print(f"{tag}:")
        zips = package(tag)
        if not zips:
            print("  no layer data at this tag — skipped")
            continue
        if args.upload:
            subprocess.run(["gh", "release", "upload", tag, *map(str, zips), "--clobber"], check=True)
            print("  uploaded")


if __name__ == "__main__":
    sys.exit(main())
