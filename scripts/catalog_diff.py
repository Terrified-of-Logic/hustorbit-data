#!/usr/bin/env python3
"""Compare the working public catalog with a Git revision (HEAD by default)."""

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPETITIONS = "data/competitions"
ACADEMIC = "data/academic/bundle.json"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True)


def snapshot(revision):
    if revision:
        commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").strip()
        paths = git("ls-tree", "-r", "--name-only", commit, "--", COMPETITIONS).splitlines()

        def read(path):
            return json.loads(git("show", f"{commit}:{path}"))
    else:
        paths = [str(path.relative_to(ROOT)) for path in (ROOT / COMPETITIONS).glob("*.json")]

        def read(path):
            return json.loads((ROOT / path).read_text(encoding="utf-8"))

    competitions = [read(path) for path in paths if path.endswith(".json")]
    academic = read(ACADEMIC)
    return {
        "competitions": {item["edition_id"]: item for item in competitions},
        "curricula": {item["id"]: item for item in academic["curricula"]},
        "policies": {item["id"]: item for item in academic["policies"]},
    }


def compare(before, after):
    result = []
    for kind, prior in before.items():
        current = after[kind]
        for key in sorted(prior.keys() | current.keys()):
            if key not in prior:
                result.append({"kind": kind, "id": key, "action": "added"})
            elif key not in current:
                result.append({"kind": kind, "id": key, "action": "removed"})
            elif prior[key] != current[key]:
                fields = sorted(field for field in prior[key].keys() | current[key].keys()
                                if field not in prior[key] or field not in current[key]
                                or prior[key][field] != current[key][field])
                result.append({"kind": kind, "id": key, "action": "changed", "fields": fields})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", nargs="?", default="HEAD")
    parser.add_argument("head", nargs="?", help="Compare a Git revision instead of the working tree")
    args = parser.parse_args()
    print(json.dumps(compare(snapshot(args.base), snapshot(args.head)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
