"""Compare two visual diff capture directories and build a dashboard entry."""

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from common import now_iso

DIFF_THRESHOLD = 12
DIFF_HIGHLIGHT = (255, 61, 139, 255)
DIFF_DIM_COLOR = (10, 12, 18, 255)
DIFF_DIM_FACTOR = 0.6


def load_manifest(captures_dir):
    path = Path(captures_dir) / "capture.json"
    if not path.is_file():
        raise SystemExit(f"missing capture manifest: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def image_size(path):
    with Image.open(path) as image_file:
        return image_file.size


def diff_bbox(mask):
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return [
        int(xs.min()),
        int(ys.min()),
        int(xs.max() - xs.min() + 1),
        int(ys.max() - ys.min() + 1),
    ]


def save_diff_image(after, mask, target):
    dimmed = Image.blend(
        after.convert("RGBA"),
        Image.new("RGBA", after.size, DIFF_DIM_COLOR),
        DIFF_DIM_FACTOR,
    )
    if mask is not None:
        pixels = np.array(dimmed)
        pixels[mask] = DIFF_HIGHLIGHT
        dimmed = Image.fromarray(pixels, "RGBA")
    dimmed.convert("RGB").save(target, optimize=True)


def compare_pair(before_path, after_path, threshold):
    """Return status, change stats and the decoded images for one screen."""
    with Image.open(before_path) as before_file, Image.open(after_path) as after_file:
        before = before_file.convert("RGB")
        after = after_file.convert("RGB")

    result = {
        "after": after,
        "mask": None,
        "status": "unchanged",
        "changedPixels": 0,
        "changedPct": 0.0,
        "bbox": None,
    }
    if before.size != after.size:
        width, height = after.size
        result.update(status="changed", changedPixels=width * height, changedPct=100.0)
        return result

    delta = np.abs(
        np.asarray(before, dtype=np.int16) - np.asarray(after, dtype=np.int16)
    ).max(axis=2)
    mask = delta > threshold
    count = int(mask.sum())
    if count == 0:
        return result

    width, height = after.size
    result.update(
        status="changed",
        changedPixels=count,
        changedPct=round(count / (width * height) * 100, 3),
        bbox=diff_bbox(mask),
        mask=mask,
    )
    return result


def screen_entry(item, status, width, height, **stats):
    return {
        "id": item["id"],
        "name": item["name"],
        "status": status,
        "width": width,
        "height": height,
        "changedPixels": stats.get("changedPixels", 0),
        "changedPct": stats.get("changedPct", 0.0),
        "bbox": stats.get("bbox"),
        "before": stats.get("before"),
        "after": stats.get("after"),
        "diff": stats.get("diff"),
    }


def output_head_screen(base_dir, head_dir, item, base_item, out_dir, threshold):
    """Write one head screen's files and return its manifest entry."""
    screen_dir = out_dir / item["id"]
    screen_dir.mkdir(parents=True, exist_ok=True)
    after_source = head_dir / item["file"]
    if not after_source.is_file():
        raise SystemExit(f"missing head screenshot: {after_source}")
    width, height = image_size(after_source)
    after_path = f"{item['id']}/after.png"
    shutil.copyfile(after_source, screen_dir / "after.png")

    before_source = base_dir / base_item["file"] if base_item else None
    if before_source is None or not before_source.is_file():
        return screen_entry(
            item,
            "added",
            width,
            height,
            changedPixels=width * height,
            changedPct=100.0,
            after=after_path,
        )

    result = compare_pair(before_source, after_source, threshold)
    if result["status"] == "unchanged":
        return screen_entry(item, "unchanged", width, height, after=after_path)

    shutil.copyfile(before_source, screen_dir / "before.png")
    save_diff_image(result["after"], result["mask"], screen_dir / "diff.png")
    return screen_entry(
        item,
        "changed",
        width,
        height,
        changedPixels=result["changedPixels"],
        changedPct=result["changedPct"],
        bbox=result["bbox"],
        before=f"{item['id']}/before.png",
        after=after_path,
        diff=f"{item['id']}/diff.png",
    )


def output_removed_screen(base_dir, base_item, out_dir):
    """Write a base-only screen's file and return its manifest entry."""
    before_source = base_dir / base_item["file"]
    if not before_source.is_file():
        raise SystemExit(f"missing base screenshot: {before_source}")
    screen_dir = out_dir / base_item["id"]
    screen_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(before_source, screen_dir / "before.png")
    width, height = image_size(before_source)
    return screen_entry(
        base_item,
        "removed",
        width,
        height,
        changedPixels=width * height,
        changedPct=100.0,
        before=f"{base_item['id']}/before.png",
    )


def collect_screens(base_dir, head_dir, out_dir, threshold):
    base_manifest = load_manifest(base_dir)
    head_manifest = load_manifest(head_dir)
    base_screens = {item["key"]: item for item in base_manifest.get("screens", [])}
    head_keys = {item["key"] for item in head_manifest.get("screens", [])}

    screens = [
        output_head_screen(
            base_dir, head_dir, item, base_screens.get(item["key"]), out_dir, threshold
        )
        for item in head_manifest.get("screens", [])
    ]
    screens.extend(
        output_removed_screen(base_dir, base_item, out_dir)
        for key, base_item in base_screens.items()
        if key not in head_keys
    )
    return screens


def count_screens(screens):
    counts = {"changed": 0, "added": 0, "removed": 0, "unchanged": 0}
    for screen in screens:
        counts[screen["status"]] += 1
    return counts


def print_report(screens, counts):
    lines = [
        f"Visual diff: {counts['changed']} changed, {counts['added']} added, "
        f"{counts['removed']} removed, {counts['unchanged']} unchanged"
    ]
    for screen in screens:
        if screen["status"] == "unchanged":
            continue
        detail = (
            f"{screen['changedPct']:.2f}%"
            if screen["status"] == "changed"
            else screen["status"]
        )
        lines.append(f"  {screen['status']:9s} {screen['name']} ({detail})")
    print("\n".join(lines))


def write_summary(args, screens, counts, generated):
    summary = {
        "number": args.number,
        "title": args.title,
        "branch": args.branch,
        "baseSha": args.base_sha,
        "headSha": args.head_sha,
        "updated": generated,
        "changed": counts["changed"],
        "added": counts["added"],
        "removed": counts["removed"],
        "total": len(screens),
        "screens": [
            {
                "id": screen["id"],
                "name": screen["name"],
                "status": screen["status"],
                "changedPct": screen["changedPct"],
            }
            for screen in screens
        ],
    }
    summary_path = Path(args.summary_out)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def build_dashboard_entry(args):
    base_dir = Path(args.base)
    head_dir = Path(args.head)
    out_dir = Path(args.out)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    screens = collect_screens(base_dir, head_dir, out_dir, args.threshold)
    generated = now_iso()
    dashboard = {
        "number": args.number,
        "title": args.title,
        "branch": args.branch,
        "baseSha": args.base_sha,
        "headSha": args.head_sha,
        "generated": generated,
        "prUrl": args.pr_url,
        "screens": screens,
    }
    (out_dir / "data.json").write_text(
        json.dumps(dashboard, indent=2) + "\n", encoding="utf-8"
    )

    counts = count_screens(screens)
    print_report(screens, counts)
    write_summary(args, screens, counts, generated)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--number", required=True, type=int)
    parser.add_argument("--title", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--head-sha", required=True)
    parser.add_argument("--pr-url", required=True)
    parser.add_argument("--summary-out", required=True)
    parser.add_argument("--threshold", type=int, default=DIFF_THRESHOLD)
    return parser.parse_args()


def main():
    args = parse_args()
    build_dashboard_entry(args)


if __name__ == "__main__":
    main()
