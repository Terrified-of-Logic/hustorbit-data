#!/usr/bin/env python3
"""Validate the academic JSON produced by build_academic.py.

    python3 data/academic/scripts/validate_academic.py

Exit code 0 means the bundle is structurally sound. Curricula that are
explicitly marked pending_review may retain declared source conflicts; any
undeclared integrity error is a failure.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
sys.dont_write_bytecode = True
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "data" / "academic"
CODE_RE = re.compile(r"^(?:[A-Z]{2,6}\d{3,6}[A-Z]?|\d{7,10})$")
ID_RE = re.compile(r"^cur-\d{4}-[A-Z0-9]+-[0-9a-f]{4}-(?:standard|v\d{2})(?:-\d+)?$")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    bundle = load(OUT / "bundle.json")
    v1 = load(OUT / "bundle-v1.json")
    manifest = load(OUT / "index.json")

    if bundle.get("schemaVersion") != 2:
        errors.append("bundle.json schemaVersion must be 2")
    if v1.get("schemaVersion") != 1:
        errors.append("bundle-v1.json schemaVersion must be 1")
    if not bundle.get("curricula"):
        errors.append("bundle.json has no curricula")

    by_id: dict[str, dict] = {}
    per_file_ids: dict[str, str] = {}
    for cur in bundle["curricula"]:
        cid = cur.get("id", "")
        if cid in by_id:
            errors.append(f"duplicate curriculum id {cid}")
        by_id[cid] = cur

    for path in sorted((OUT / "curricula").glob("*/*.json")):
        frag = load(path)
        if frag.get("schemaVersion") != 2 or len(frag.get("curricula", [])) != 1:
            errors.append(f"{path}: fragment must be schemaVersion 2 with one curriculum")
            continue
        cid = frag["curricula"][0].get("id")
        if cid in per_file_ids:
            errors.append(f"{path}: duplicate id {cid} in per-plan files")
        per_file_ids[cid] = str(path)

    if set(per_file_ids) != set(by_id):
        errors.append(f"per-plan files ({len(per_file_ids)}) and bundle ({len(by_id)}) id sets differ")

    report_curricula = []
    for cid, cur in by_id.items():
        ce: list[str] = []
        cw: list[str] = []
        declared = {i.get("code") for i in cur.get("review", {}).get("issues", [])}
        status = cur.get("status")
        review_status = cur.get("review", {}).get("status")

        def err(msg: str) -> None:
            ce.append(msg)

        def warn(msg: str) -> None:
            cw.append(msg)

        if not ID_RE.match(cid):
            err(f"id does not match stable pattern: {cid}")
        for key in ("college", "major", "version", "coverage", "sourceUrl", "direction", "verifiedAt"):
            if not cur.get(key):
                err(f"missing {key}")
        if cur.get("effectiveFrom") != 2026:
            err("effectiveFrom must be 2026")
        if cur.get("majorCode") is None and cur.get("majorCodeStatus") != "not_published":
            err("null majorCode must be marked not_published")
        if cur.get("majorCode") and not re.fullmatch(r"[0-9]{6}[A-Z]{0,3}", str(cur["majorCode"])):
            err(f"invalid majorCode {cur['majorCode']}")
        if not isinstance(cur.get("durationYears"), int) or not 4 <= cur["durationYears"] <= 8:
            err("durationYears must be 4..8")
        if cur.get("undergraduateYears") and cur["undergraduateYears"] > cur["durationYears"]:
            err("undergraduateYears exceeds durationYears")

        # source file + hashes
        f = cur.get("file", {})
        src = cur.get("source", {})
        local_path = ROOT / f.get("path", "")
        if not local_path.exists():
            err(f"file missing: {f.get('path')}")
        else:
            if sha256(local_path) != f.get("sha256"):
                err("file.sha256 does not match local PDF")
        if not isinstance(f.get("sha256"), str) or len(f.get("sha256")) != 64:
            err("file.sha256 must be a full SHA-256")
        if not src.get("volumePdfPages", {}).get("start"):
            err("source.volumePdfPages.start missing")
        if src.get("sha256") != f.get("sha256"):
            err("source.sha256 differs from file.sha256")
        if not src.get("localPdfPages", {}).get("end"):
            err("source.localPdfPages.end missing")
        page_map = src.get("pageMap", {})
        n_local = src.get("localPdfPages", {}).get("end") or 0
        if len(page_map.get("local", [])) != n_local:
            err("source.pageMap.local length differs from localPdfPages.end")
        if len(page_map.get("printed", [])) != n_local or len(page_map.get("volume", [])) != n_local:
            err("source.pageMap printed/volume length differs from local pages")

        # modules
        module_ids = set()
        all_courses = []
        course_owner: dict[str, tuple[str, bool, str | None]] = {}
        module_sum = 0.0
        max_semester = cur.get("maxSemester") or max(8, cur.get("durationYears", 4) * 2)
        if max_semester < cur.get("durationYears", 4) * 2:
            err("maxSemester is smaller than durationYears * 2")
        for m in cur.get("modules", []):
            mid = m.get("id")
            if not mid or mid in module_ids:
                err(f"duplicate or empty module id {mid}")
            module_ids.add(mid)
            if not m.get("name"):
                err(f"module {mid} missing name")
            if m.get("requiredCredits", -1) < 0:
                err(f"module {mid} negative requiredCredits")
            module_sum += m.get("requiredCredits", 0)
            if m.get("totalMinCredits") is not None and abs(m.get("totalMinCredits", 0) - m.get("requiredCredits", 0)) > 0.01:
                err(f"module {mid} totalMinCredits != requiredCredits")
            keys = set()
            for c in m.get("courses", []):
                all_courses.append((mid, c))
                key = c.get("courseKey")
                if not key or key in keys:
                    err(f"duplicate/empty courseKey {key} in module {mid}")
                keys.add(key)
                if not c.get("name"):
                    err(f"course {key} missing name")
                if c.get("credits") is None or c.get("credits") < 0:
                    err(f"course {key} invalid credits")
                code = c.get("code")
                if code and not CODE_RE.match(code):
                    err(f"course {key} invalid code {code}")
                if c.get("codeStatus") == "official" and not code:
                    err(f"course {key} official but code missing")
                if c.get("codeStatus") == "missing" and code:
                    err(f"course {key} marked missing but has code")
                sem = c.get("semester")
                if sem is not None:
                    if not 1 <= sem <= max_semester:
                        err(f"course {key} semester {sem} outside 1..{max_semester}")
                    if c.get("semesterEnd") and not sem <= c["semesterEnd"] <= max_semester:
                        err(f"course {key} semesterEnd invalid")
                    if c.get("semesterList"):
                        if c["semesterList"] != sorted(set(c["semesterList"])):
                            err(f"course {key} semesterList not sorted/unique")
                        if any(not 1 <= x <= max_semester for x in c["semesterList"]):
                            err(f"course {key} semesterList out of range")
                        if c["semester"] != min(c["semesterList"]) or c.get("semesterEnd") != max(c["semesterList"]):
                            err(f"course {key} semester/semesterEnd do not match semesterList")
                elif c.get("semesterStatus") != "not_published":
                    err(f"course {key} has null semester without semesterStatus")
                if c.get("codeConflict") and "course_code_conflict" not in declared:
                    err(f"course {key} conflict not declared in review")
                if key in course_owner:
                    prev_mid, prev_cross, prev_primary = course_owner[key]
                    if not ((c.get("crossListed") and c.get("primaryModuleId") == prev_mid)
                            or (prev_cross and prev_primary == mid)):
                        err(f"courseKey {key} appears in {prev_mid} and {mid} without crossListed/primaryModuleId")
                else:
                    course_owner[key] = (mid, bool(c.get("crossListed")), c.get("primaryModuleId"))

        cross_count = sum(1 for _, c in all_courses if c.get("crossListed"))
        declared_cross = cur.get("creditRequirements", {}).get("accounting", {}).get("crossListedCourses")
        if declared_cross is not None and declared_cross != cross_count:
            err("accounting.crossListedCourses != actual cross-listed courses")
        if abs(module_sum - cur.get("creditRequirements", {}).get("accounting", {}).get("moduleCreditSum", -1)) > 0.01:
            err("accounting.moduleCreditSum != sum(module.requiredCredits)")
        total = cur.get("creditRequirements", {}).get("totalMinCredits", -1)
        if total < 0:
            err("negative totalMinCredits")
        if abs(module_sum - total) > 0.51:
            allowed = ("credit_sum_mismatch" in declared or "credit_sum_alternatives" in declared)
            if not allowed:
                err(f"module sum {module_sum} != total {total} without declared exception")
            elif status != "pending_review":
                err("credit-sum exception must be pending_review")

        # elective groups
        codes = {c.get("code") for _, c in all_courses if c.get("code")}
        keys = {c.get("courseKey") for _, c in all_courses}
        group_ids = set()
        for g in cur.get("electiveGroups", []):
            gid = g.get("id")
            if not gid or gid in group_ids:
                err(f"duplicate/empty elective group id {gid}")
            group_ids.add(gid)
            if g.get("minCredits", -1) < 0:
                err(f"elective group {gid} negative minCredits")
            for opt in g.get("options", []):
                if opt not in codes:
                    err(f"elective group {gid} references missing code {opt}")
            for opt in g.get("optionKeys", []):
                if opt not in keys:
                    err(f"elective group {gid} references missing key {opt}")
            subgroup_ids = set()
            for sg in g.get("subgroups", []):
                sid = sg.get("id")
                if not sid or sid in subgroup_ids:
                    err(f"duplicate subgroup id {sid} in {gid}")
                subgroup_ids.add(sid)
                for opt in sg.get("options", []):
                    if opt not in g.get("options", []):
                        err(f"subgroup {sid} option {opt} not in parent options")

        # practice references
        practice_keys = set()
        for p in cur.get("practice", []):
            key = p.get("courseKey")
            if key in practice_keys:
                err(f"duplicate practice item {key}")
            practice_keys.add(key)
            if key not in keys:
                err(f"practice item {key} does not reference a module course")
            if p.get("semester") is not None and not 1 <= p["semester"] <= max_semester:
                err(f"practice item {key} semester out of range")

        # extracurricular sanity
        extra = cur.get("extracurricular", {})
        req_sum = sum(c.get("credits", 0) for c in extra.get("requiredCourses", []))
        diff = abs(req_sum - extra.get("requiredCredits", 0))
        if extra.get("requiredCourses") and diff > 0.51:
            if abs(diff - extra.get("unparsedRequiredCredits", 0)) > 0.01:
                warn(f"extracurricular required course sum {req_sum} != requiredCredits {extra.get('requiredCredits')}")

        # status consistency
        hard = [i for i in cur.get("review", {}).get("issues", []) if i.get("severity") == "error"]
        if hard and status != "pending_review":
            err("review has error-severity issues but status is not pending_review")
        if not hard and status == "pending_review":
            # pending may be used for unresolved warnings by policy
            pass
        if review_status not in ("machine_verified", "needs_review"):
            err(f"invalid review.status {review_status}")

        # page refs within local pages
        for m in cur.get("modules", []):
            for p in m.get("sourcePageRefs", {}).get("local", []) or []:
                if not 1 <= p <= n_local:
                    err(f"module {m.get('id')} source page {p} outside local PDF")
        for g in cur.get("electiveGroups", []):
            for p in g.get("sourcePageRefs", {}).get("local", []) or []:
                if not 1 <= p <= n_local:
                    err(f"elective group {g.get('id')} source page {p} outside local PDF")

        report_curricula.append({"id": cid, "status": status, "review": review_status,
                                 "errors": ce, "warnings": cw})
        errors.extend(f"{cid}: {e}" for e in ce)
        warnings.extend(f"{cid}: {w}" for w in cw)

    # manifest consistency
    entries = manifest.get("curricula", [])
    if len(entries) != len(by_id):
        errors.append(f"manifest has {len(entries)} entries, bundle has {len(by_id)}")
    for e in entries:
        cid = e.get("id")
        if cid not in by_id:
            errors.append(f"manifest references missing curriculum {cid}")
            continue
        cur = by_id[cid]
        if e.get("sha256") != cur.get("file", {}).get("sha256"):
            errors.append(f"manifest sha256 mismatch for {cid}")
        if e.get("json") != f"data/academic/curricula/{cur['college']}/{cid}.json":
            errors.append(f"manifest json path mismatch for {cid}")

    # v1 bundle structural checks
    v1_ids = set()
    for cur in v1.get("curricula", []):
        cid = cur.get("id")
        if cid in v1_ids:
            errors.append(f"v1 duplicate id {cid}")
        v1_ids.add(cid)
        for key in ("college", "major", "version", "coverage", "sourceUrl", "direction"):
            if not cur.get(key):
                errors.append(f"v1 {cid}: missing {key}")
        if not cur.get("modules"):
            errors.append(f"v1 {cid}: no modules")
        codes = set()
        for m in cur.get("modules", []):
            if m.get("requiredCredits", -1) < 0:
                errors.append(f"v1 {cid}: negative module credits")
            for c in m.get("courses", []):
                if not c.get("code") or not c.get("name"):
                    errors.append(f"v1 {cid}: course missing code/name")
                if not 1 <= c.get("semester", 0) <= 8:
                    errors.append(f"v1 {cid}: course semester outside 1..8")
                if c.get("semesterEnd") and not c["semester"] <= c["semesterEnd"] <= 8:
                    errors.append(f"v1 {cid}: semesterEnd outside 1..8")
                codes.add(c.get("code"))
        for g in cur.get("electiveGroups", []):
            for opt in g.get("options", []):
                if opt not in codes:
                    errors.append(f"v1 {cid}: elective option {opt} missing from courses")
        for p in cur.get("practice", []):
            if not 1 <= p.get("semester", 0) <= 8:
                errors.append(f"v1 {cid}: practice semester outside 1..8")

    report = {
        "checkedAt": manifest.get("generatedAt"),
        "summary": {
            "curricula": len(by_id),
            "published": sum(1 for c in by_id.values() if c.get("status") == "published"),
            "pendingReview": sum(1 for c in by_id.values() if c.get("status") != "published"),
            "v1Curricula": len(v1_ids),
            "errors": len(errors),
            "warnings": len(warnings),
        },
        "errors": errors,
        "warnings": warnings,
        "curricula": report_curricula,
    }
    (OUT / "validation-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    if errors:
        for e in errors[:40]:
            print("ERROR", e, file=sys.stderr)
        print(f"... {len(errors)} errors total; see data/academic/validation-report.json", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
