#!/usr/bin/env python3
"""Verify that a GitHub release includes the required Raspberry Pi image assets."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Optional, Tuple


def expected_asset_names(tag: str) -> Tuple[str, str]:
    """Return the expected image and checksum asset names for a release tag."""
    match = re.fullmatch(r"v(\d+\.\d+\.\d+)", tag)
    if match is None:
        raise ValueError(f"Release tag must look like vX.Y.Z, got {tag!r}")
    image_name = f"snackattack-{match.group(1)}.img.xz"
    return image_name, f"{image_name}.sha256"


def fetch_release(tag: str) -> Tuple[Optional[dict], Optional[str]]:
    """Read release metadata through the GitHub CLI."""
    result = subprocess.run(
        [
            "gh",
            "release",
            "view",
            tag,
            "--json",
            "tagName,isDraft,isPrerelease,assets",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return (
            None,
            (result.stderr or result.stdout).strip() or "gh release view failed",
        )
    try:
        data = json.loads(result.stdout)
    except ValueError as error:
        return None, f"Could not parse gh release output: {error}"
    if not isinstance(data, dict):
        return None, "Unexpected release metadata format"
    return data, None


def verify_checksum_asset(
    tag: str, image_name: str, checksum_name: str
) -> Optional[str]:
    """Download the checksum asset and verify it describes the image file."""
    with tempfile.TemporaryDirectory(prefix="release-assets-") as directory:
        result = subprocess.run(
            [
                "gh",
                "release",
                "download",
                tag,
                "--pattern",
                checksum_name,
                "--dir",
                directory,
                "--clobber",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return (
                result.stderr or result.stdout
            ).strip() or "checksum download failed"
        checksum_path = Path(directory) / checksum_name
        try:
            content = checksum_path.read_text(encoding="utf-8").strip()
        except OSError as error:
            return f"Could not read checksum asset: {error}"
    parts = content.split()
    if len(parts) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
        return f"Checksum asset has an invalid format: {content!r}"
    if parts[1].lstrip("*") != image_name:
        return f"Checksum asset names {parts[1]!r}, expected {image_name!r}"
    return None


def verify_release(
    tag: str, wait_seconds: float = 0.0, poll_interval: float = 10.0
) -> bool:
    """Check the release has both image assets and a matching checksum."""
    try:
        image_name, checksum_name = expected_asset_names(tag)
    except ValueError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return False
    deadline = time.monotonic() + max(0.0, wait_seconds)
    last_error = None
    while True:
        data, error = fetch_release(tag)
        if data is not None:
            if data.get("isDraft") or data.get("isPrerelease"):
                print(
                    f"ERROR: Release {tag} must not be a draft or prerelease",
                    file=sys.stderr,
                )
                return False
            assets = {
                asset.get("name"): asset
                for asset in data.get("assets", [])
                if isinstance(asset, dict) and asset.get("name")
            }
            missing = [
                name for name in (image_name, checksum_name) if name not in assets
            ]
            if not missing:
                for name in (image_name, checksum_name):
                    size = assets[name].get("size", 0)
                    if not isinstance(size, int) or size <= 0:
                        print(f"ERROR: Release asset {name} is empty", file=sys.stderr)
                        return False
                checksum_error = verify_checksum_asset(tag, image_name, checksum_name)
                if checksum_error:
                    print(f"ERROR: {checksum_error}", file=sys.stderr)
                    return False
                print(f"OK: {tag} includes {image_name} and {checksum_name}")
                return True
            last_error = f"Release {tag} is missing assets: {', '.join(missing)}"
        else:
            last_error = error or f"Could not read release {tag}"
        if time.monotonic() >= deadline:
            print(f"ERROR: {last_error}", file=sys.stderr)
            return False
        time.sleep(poll_interval)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify a release includes the required Pi image assets"
    )
    parser.add_argument("tag", help="Release tag, for example v0.1.0")
    parser.add_argument(
        "--wait",
        type=float,
        default=0.0,
        help="Seconds to keep polling for newly uploaded assets",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=10.0,
        help="Polling interval in seconds when --wait is used",
    )
    args = parser.parse_args()
    return 0 if verify_release(args.tag, args.wait, args.poll_interval) else 1


if __name__ == "__main__":
    sys.exit(main())
