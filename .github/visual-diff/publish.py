"""Update a gh-pages checkout for the visual diff dashboard."""

import argparse
import json
import shutil
from pathlib import Path

from common import now_iso


def load_index(pages_dir):
    path = pages_dir / "prs.json"
    if not path.is_file():
        return {"generated": now_iso(), "prs": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("prs", [])
    return data


def write_index(pages_dir, data):
    data["generated"] = now_iso()
    data["prs"].sort(key=lambda item: -int(item["number"]))
    (pages_dir / "prs.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )


def copy_site(pages_dir, site_dir):
    pages_dir = Path(pages_dir)
    for item in Path(site_dir).iterdir():
        if item.is_file():
            shutil.copyfile(item, pages_dir / item.name)
    (pages_dir / ".nojekyll").write_text("", encoding="utf-8")
    if not (pages_dir / "prs.json").is_file():
        write_index(pages_dir, {"prs": []})


def publish_pr(args):
    pages_dir = Path(args.pages)
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    number = int(args.pr_number)
    copy_site(pages_dir, args.site)
    target = pages_dir / "pr" / str(number)
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(args.pr_dir, target)

    index = load_index(pages_dir)
    entry = {
        "number": number,
        "title": summary["title"],
        "branch": summary["branch"],
        "baseSha": summary["baseSha"],
        "headSha": summary["headSha"],
        "updated": summary.get("updated") or now_iso(),
        "changed": summary["changed"],
        "added": summary["added"],
        "removed": summary["removed"],
        "total": summary["total"],
    }
    index["prs"] = [item for item in index["prs"] if int(item["number"]) != number]
    index["prs"].append(entry)
    write_index(pages_dir, index)
    print(
        f"published PR #{number}: {entry['changed']} changed, "
        f"{entry['added']} added, {entry['removed']} removed, "
        f"{entry['total']} screens"
    )


def remove_pr(pages_dir, number):
    pages_dir = Path(pages_dir)
    number = int(number)
    changed = False
    target = pages_dir / "pr" / str(number)
    if target.exists():
        shutil.rmtree(target)
        changed = True
    index_path = pages_dir / "prs.json"
    if index_path.is_file():
        index = load_index(pages_dir)
        remaining = [item for item in index["prs"] if int(item["number"]) != number]
        if len(remaining) != len(index["prs"]):
            index["prs"] = remaining
            write_index(pages_dir, index)
            changed = True
    pr_root = pages_dir / "pr"
    if pr_root.is_dir() and not any(pr_root.iterdir()):
        pr_root.rmdir()
    print(f"removed PR #{number}" if changed else f"PR #{number} was not published")
    return changed


def prune(args):
    pages_dir = Path(args.pages)
    keep = {int(value) for value in args.open.split(",") if value.strip()}
    stale = []
    pr_root = pages_dir / "pr"
    if pr_root.is_dir():
        for child in sorted(pr_root.iterdir()):
            if child.is_dir() and child.name.isdigit():
                if int(child.name) not in keep:
                    stale.append(int(child.name))
    index_path = pages_dir / "prs.json"
    if index_path.is_file():
        index = load_index(pages_dir)
        for item in index["prs"]:
            number = int(item["number"])
            if number not in keep and number not in stale:
                stale.append(number)
    for number in stale:
        remove_pr(pages_dir, number)
    if not stale:
        print("nothing to prune")
    else:
        print(f"pruned {len(stale)} stale entries: {', '.join(map(str, stale))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    publish_parser = subparsers.add_parser("publish-pr")
    publish_parser.add_argument("--pages", required=True)
    publish_parser.add_argument("--site", required=True)
    publish_parser.add_argument("--pr-dir", required=True)
    publish_parser.add_argument("--summary", required=True)
    publish_parser.add_argument("--pr-number", required=True)
    publish_parser.set_defaults(func=publish_pr)

    remove_parser = subparsers.add_parser("remove-pr")
    remove_parser.add_argument("--pages", required=True)
    remove_parser.add_argument("--pr-number", required=True)
    remove_parser.set_defaults(func=lambda args: remove_pr(args.pages, args.pr_number))

    prune_parser = subparsers.add_parser("prune")
    prune_parser.add_argument("--pages", required=True)
    prune_parser.add_argument("--open", required=True)
    prune_parser.set_defaults(func=prune)

    site_parser = subparsers.add_parser("publish-site")
    site_parser.add_argument("--pages", required=True)
    site_parser.add_argument("--site", required=True)
    site_parser.set_defaults(func=lambda args: copy_site(args.pages, args.site))

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
