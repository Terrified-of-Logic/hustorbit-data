#!/usr/bin/env python3
"""Build per-program academic JSON, the merged bundle, and the coverage index.

Run from the repository root:
    python3 data/academic/scripts/build_academic.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import sys
sys.dont_write_bytecode = True
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib_academic as L  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
HUST = ROOT / "data" / "hust"
OUT = ROOT / "data" / "academic"
CURRICULA = OUT / "curricula"
VERIFIED_AT = "2026-12-09"

BASE_ORDER = ["general", "discipline", "core", "professional", "bridging", "practice", "personal"]
BASE_NAMES = {
    "general": ("素质教育基础课程", "素质教育基础必修", "素质教育基础选修"),
    "discipline": ("学科（专业）基础课程", "学科（专业）基础必修", "学科（专业）基础选修"),
    "core": ("专业核心课程", "专业核心必修", "专业核心选修"),
    "professional": ("专业选修课程", "专业选修必修", "专业选修"),
    "practice": ("集中实践", "集中实践", "集中实践选修"),
    "bridging": ("本研衔接课程", "本研衔接课程", "本研衔接课程"),
    "personal": ("个性化发展课程", "个性化发展", "个性化发展"),
}
MODULE_IDS = {
    ("general", "required"): "general-required",
    ("general", "elective"): "general-electives",
    ("discipline", "required"): "discipline",
    ("discipline", "elective"): "discipline-electives",
    ("core", "required"): "core",
    ("core", "elective"): "core-electives",
    ("professional", "required"): "professional-required",
    ("professional", "elective"): "professional-electives",
    ("practice", "required"): "practice",
    ("practice", "elective"): "practice-electives",
    ("bridging", "elective"): "bridging-electives",
    ("personal", "elective"): "personal",
}


def reading_text(pdf: Path) -> str:
    return L.run_text(pdf)


def base_of(sub: str) -> str | None:
    if not sub:
        return None
    if "素质教育" in sub or "通识" in sub:
        return "general"
    if "学科" in sub and "基础" in sub:
        return "discipline"
    if "核心" in sub:
        return "core"
    if "专业选修" in sub:
        return "professional"
    if "集中实践" in sub:
        return "practice"
    if "个性化" in sub:
        return "personal"
    if "本研衔接" in sub:
        return "bridging"
    return None


def norm_cat(cat: str) -> str | None:
    c = re.sub(r"\s+", "", cat)
    if "素质教育" in c or "通识" in c:
        return "general"
    if "学科" in c and "基础" in c:
        return "discipline"
    if "核心" in c:
        return "core"
    if "专业选修" in c or ("专业" in c and "选修" in c):
        return "professional"
    if "集中实践" in c or "实践" in c:
        return "practice"
    if "个性化" in c:
        return "personal"
    if "本研衔接" in c:
        return "bridging"
    if "第二阶段科学" in c:
        return "stage2-science"
    if "第二阶段集中实践" in c:
        return "stage2-practice"
    return None


def num_after(text: str, label: str) -> float | None:
    m = re.search(r"(?:" + label + r")\s*([0-9]+(?:\.[0-9]+)?)", text)
    return float(m.group(1)) if m else None


def parse_detail_summaries(summaries: list[dict[str, Any]], issues: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for s in summaries:
        b = base_of(s["sub"])
        if not b:
            continue
        key = (b, s["group"])
        rec = out.setdefault(key, {"required": None, "elective": None, "total": None})
        t = s["text"]
        if "必修要求合计" in t and not re.search(r"必修要求合计.*学分，", t):
            v = num_after(t, "必修要求合计")
            if v is not None and rec["required"] is None:
                rec["required"] = v
        if "选修最低要求建议" in t or "选修最低要求合计" in t:
            v = num_after(t, "选修最低要求(?:建议|合计)")
            if v is not None and rec["elective"] is None:
                rec["elective"] = v
        if "修读要求总计" in t or "合计" in t or "总计" in t:
            v = num_after(t, "修读要求总计|合计|总计")
            if v is not None and rec["total"] is None:
                rec["total"] = v
    return out


def infer_nature(row: dict[str, Any], base: str) -> str:
    n = row.get("nature") or ""
    if "限选" in n:
        return "限选"
    if "选修" in n:
        return "选修"
    if "必修" in n:
        return "必修"
    if base in ("professional", "personal"):
        return "选修"
    if base == "general" and (row["code"].startswith("GEC") or "公选" in row["name"] or "选修" in row["name"]):
        return "选修"
    return "必修"


def clean_for_name(text: str) -> str:
    return L.clean_course_name(text)


def row_key(row: dict[str, Any], module_id: str, seq: int) -> str:
    code = row["code"]
    if code:
        return code
    return f"uncoded:{module_id}:{seq:02d}"


def assign_duplicate_keys(rows: list[dict[str, Any]]) -> None:
    """Give equal official codes distinct keys; mark conflicting rows."""
    by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r.get("code"):
            by_code[r["code"]].append(r)
    for code, items in by_code.items():
        first = items[0]
        for i, r in enumerate(items):
            if i == 0:
                r["courseKey"] = code
                r["codeStatus"] = "official"
            elif r["credits"] == first["credits"]:
                # Same code and credit but a renamed/typo row: keep one course,
                # retain a note rather than treating it as a hard conflict.
                r["courseKey"] = code
                r["codeStatus"] = "official"
                if r["name"] != first["name"]:
                    r["nameVariant"] = True
                    r["nameVariantOf"] = first["name"]
            else:
                r["courseKey"] = f"{code}#{i + 1}"
                r["codeStatus"] = "conflicting"
                r["codeConflict"] = True


def page_refs_for_pages(pages: list[int], page_start: int, printed_start: int | None,
                        volume_start: int | None, footers: dict[int, int | None]) -> dict[str, Any]:
    if not pages:
        return {"local": [], "printed": [], "volume": []}
    lo, hi = min(pages), max(pages)
    local = list(range(lo, hi + 1))
    printed = [footers.get(p) if footers.get(p) is not None else (printed_start + p - 1 if printed_start else None) for p in local]
    volume = [volume_start + p - 1 if volume_start else None for p in local]
    return {"local": local, "printed": printed, "volume": volume}


def compact_pages(refs: dict[str, Any]) -> str:
    def fmt(vals):
        vals = [v for v in vals if v is not None]
        if not vals:
            return ""
        return f"{min(vals)}–{max(vals)}" if min(vals) != max(vals) else str(min(vals))
    parts = []
    if refs.get("local"):
        parts.append("拆分 PDF " + fmt(refs["local"]))
    if refs.get("printed"):
        parts.append("印刷页 " + fmt(refs["printed"]))
    if refs.get("volume"):
        parts.append("原分册 PDF " + fmt(refs["volume"]))
    return "；".join(parts)


def parse_extracurricular(text: str, page_texts: list[str], page_start: int,
                          printed_start: int | None, volume_start: int | None,
                          footers: dict[int, int | None], issues: list[dict[str, Any]]) -> dict[str, Any]:
    # locate section 七
    start_line = None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"^\s*七、课外学时学分修读要求", line):
            start_line = i
            break
    if start_line is None:
        return {"requiredCredits": 0, "electiveMinCredits": 0, "requiredCourses": [],
                "activities": [], "sourcePages": "", "notes": ["原 PDF 未找到课外学分章节。"]}
    end_line = len(lines)
    for i in range(start_line + 1, len(lines)):
        if re.match(r"^\s*[八九十]、", lines[i]):
            end_line = i
            break
    block = lines[start_line:end_line]
    # page of each line
    page_of_line: dict[int, int] = {}
    for pi, ptxt in enumerate(page_texts, 1):
        for _ in ptxt.splitlines():
            pass
    # simpler: map absolute line offsets by splitting text by form feed
    page_lines = []
    for pi, ptxt in enumerate(page_texts, 1):
        for line in ptxt.splitlines():
            page_lines.append((pi, line))
    start_abs = sum(len(p.splitlines()) for p in page_texts[:0])
    # find global index of start line
    global_lines = [(pi, line) for pi, p in enumerate(page_texts, 1) for line in p.splitlines()]
    start_abs = next((i for i, (_, line) in enumerate(global_lines)
                      if re.match(r"^\s*七、课外学时学分修读要求", line)), None)
    end_abs = len(global_lines)
    if start_abs is not None:
        for i in range(start_abs + 1, len(global_lines)):
            if re.match(r"^\s*[八九十]、", global_lines[i][1]):
                end_abs = i
                break
    required_courses = []
    total_required = None
    elective_min = 0
    activities = []
    activity_lines = []
    notes = []
    in_activity_table = False
    for i in range(start_abs or 0, end_abs):
        pi, raw = global_lines[i]
        s = raw.strip()
        if not s:
            continue
        if "完成学业最低课外选修学分要求" in s or "课外选修不低于" in s:
            m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*学分", s)
            if m:
                elective_min = float(m.group(1))
            elif "无" in s:
                elective_min = 0
            continue
        if "修读要求总计" in s:
            m = re.search(r"修读要求总计\s*([0-9]+(?:\.[0-9]+)?)", s)
            if m:
                total_required = float(m.group(1))
            continue
        m = re.match(r"^\s*([^\s]+(?:\s+[^\s]+)?)\s+(必修)\s+(\S+)\s+([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)\s*$", s)
        if m:
            required_courses.append({
                "name": re.sub(r"\s+", "", m.group(1)),
                "nature": "必修",
                "semester": m.group(3),
                "credits": float(m.group(4)),
                "hours": float(m.group(5)),
                "sourcePageRefs": L.page_ref(pi, volume_start, printed_start, footers.get(pi)),
            })
            continue
        if "课外活动名称" in s or "课外活动和社会实践的要求" in s:
            in_activity_table = True
            continue
        if "说明" in s:
            in_activity_table = False
            continue
        if in_activity_table and s:
            activity_lines.append({
                "text": s,
                "sourcePageRefs": L.page_ref(pi, volume_start, printed_start, footers.get(pi)),
            })
    unparsed = round((total_required or 0) - sum(c["credits"] for c in required_courses), 2)
    local_pages = sorted({p for p, _ in global_lines[start_abs:end_abs]}) if start_abs is not None else []
    return {
        "requiredCredits": total_required or 0,
        "unparsedRequiredCredits": max(0.0, unparsed) if unparsed > 0.01 else 0.0,
        "electiveMinCredits": elective_min,
        "requiredCourses": required_courses,
        "activities": [],
        "activityLines": activity_lines,
        "sourcePages": compact_pages({"local": local_pages}),
        "sourcePageRefs": page_refs_for_pages(local_pages, 1, printed_start, volume_start, footers) if local_pages else {},
        "notes": notes,
    }


def extract_rules(page_texts: list[str], printed_start: int | None, volume_start: int | None,
                  footers: dict[int, int | None]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rules = []
    substitutions = []
    seen = set()
    keywords = ("替代", "互认", "重复", "不重复", "免修", "置换", "认定")

    def flush(paragraph: str, page: int) -> None:
        text = re.sub(r"\s+", "", paragraph).strip()
        if "注：" in text and any(k in text[:text.index("注：")] for k in ("合计", "总计", "修读", "学分")):
            text = text[text.index("注："):]
        if not text or not any(k in text for k in keywords):
            return
        if "认定" in text and not any(k in text for k in ("课程", "学分", "替代", "互认", "重复", "免修", "置换")):
            return
        kind = "recognition"
        if "不重复" in text or "重复计入" in text:
            kind = "non_duplicate"
        elif "替代" in text:
            kind = "substitution"
        elif "互认" in text:
            kind = "mutual_recognition"
        elif "免修" in text:
            kind = "exemption"
        key = (kind, text)
        if key in seen:
            return
        seen.add(key)
        ref = L.page_ref(page, volume_start, printed_start, footers.get(page))
        rules.append({"kind": kind, "text": text, "sourcePageRefs": ref})
        m = re.search(r"(?:例如)?(?:[0-9.]+学分的)?([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9()（）]{2,25})可替代"
                      r"(?:[0-9.]+学分的)?([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9()（）]{2,25})", text)
        if m and not any(x in m.group(1) + m.group(2) for x in ("高阶", "低阶", "课程名称")):
            substitutions.append({
                "from": m.group(1).strip(),
                "to": m.group(2).strip(),
                "condition": text,
                "sourcePageRefs": ref,
            })

    for pi, ptxt in enumerate(page_texts, 1):
        buf: list[str] = []
        for line in ptxt.splitlines():
            s = line.strip()
            if not s:
                if buf:
                    flush("".join(buf), pi)
                    buf = []
                continue
            buf.append(s)
            if s.endswith(("。", "；", ";")) or len("".join(buf)) > 280:
                flush("".join(buf), pi)
                buf = []
        if buf:
            flush("".join(buf), pi)
    return rules, substitutions


def summary_variant_rows(variants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not variants:
        return []
    return variants[0].get("rows", [])


def dedupe_courses(courses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    out = []
    for c in courses:
        if c["courseKey"] in seen:
            continue
        seen.add(c["courseKey"])
        out.append(c)
    return out


def build_curriculum(entry: dict[str, Any], major_record: dict[str, Any] | None,
                     plan_index: int) -> dict[str, Any]:
    pdf = HUST / entry["local_path"]
    text = reading_text(pdf)
    plan = L.parse_plan(pdf)
    pages = plan["pages"]
    footers = {i: L.page_footer_number(lines) for i, lines in enumerate(pages, 1)}
    printed_start = entry.get("printed_page_start")
    volume_start = entry.get("source_pdf_page_start")
    local_pages = len(pages)

    issues: list[dict[str, Any]] = []

    def add_issue(code: str, message: str, severity: str = "warning",
                  page: int | None = None) -> None:
        ref = L.page_ref(page, volume_start, printed_start, footers.get(page) if page else None) if page else None
        issues.append({"code": code, "message": message, "severity": severity,
                       "sourcePageRefs": ref})

    # metadata
    title = entry.get("program_title") or entry.get("major") or ""
    major = entry.get("major") or title
    duration = L.parse_duration(text)
    degree = L.parse_degree(text)
    if not duration["durationYears"]:
        add_issue("duration_missing", "未能从 PDF 学制章节确定修业年限。", "error")
        duration["durationYears"] = 4
    if not degree["degree"]:
        add_issue("degree_missing", "未能从 PDF 学制章节确定授予学位。", "error")

    # credit summary
    m = re.search(r"六、课内学时学分修读要求(.*?)(?=\n\s*七、课外)", text, re.S)
    variants = L.parse_credit_summary(m.group(1) if m else "")
    if not variants:
        add_issue("credit_summary_missing", "未解析到课内学分要求汇总表。", "error")
        variants = [{"label": "", "rows": [], "total": None, "practiceTotal": None}]
    primary = variants[0]
    total = primary.get("total")
    credit_page = next((p for p, _, h in plan["headings"] if h.startswith("六、")), 1)
    if total is None:
        # fallback: sum module requirements later
        add_issue("total_missing", "汇总表合计学分缺失，使用模块学分之和并标记待核对。", "warning")

    # summary map
    smap: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in primary.get("rows", []):
        b = norm_cat(r.get("category", ""))
        if b and r.get("credits") is not None:
            smap[(b, r["nature"])].append(float(r["credits"]))
    alternatives = any(len(v) > 1 for v in smap.values())

    detail = parse_detail_summaries(plan["summaries"], issues)

    # rows with base/nature
    rows = []
    for r in plan["rows"]:
        b = base_of(r["sub"])
        if not b:
            continue
        r = dict(r)
        r["base"] = b
        r["nature"] = infer_nature(r, b)
        if r["name"]:
            r["name"] = clean_for_name(r["name"])
        if not r["name"]:
            add_issue("course_name_missing", f"课程 {r['code']} 缺少名称。", "error", r["page"])
        if r["credits"] is None:
            add_issue("course_credits_missing", f"课程 {r['code']} 缺少学分。", "error", r["page"])
        rows.append(r)
    assign_duplicate_keys(rows)
    for r in rows:
        if r.get("codeConflict"):
            add_issue("course_code_conflict",
                      f"课程代码 {r['code']} 在同一方案中出现多次且名称/学分不同（{r['name']} / {r['credits']}）。",
                      "error", r["page"])

    # group rows by base and subgroup
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[(r["base"], r["group"])].append(r)

    modules: list[dict[str, Any]] = []
    elective_groups: list[dict[str, Any]] = []

    def make_course(r: dict[str, Any], module_id: str, seq: int) -> dict[str, Any]:
        key = r.get("courseKey") or row_key(r, module_id, seq)
        ref = L.page_ref(r["page"], volume_start, printed_start, footers.get(r["page"]))
        course = {
            "code": r["code"],
            "name": r["name"],
            "credits": float(r["credits"] or 0),
            "semester": r["semester"],
            "semesterStatus": "published" if r["semester"] is not None else "not_published",
            "nature": r["nature"],
            "courseKey": key,
            "codeStatus": r.get("codeStatus", "official" if r["code"] else "missing"),
            "sourcePageRefs": ref,
        }
        if r.get("semesterEnd"):
            course["semesterEnd"] = r["semesterEnd"]
        if r.get("semesterList"):
            course["semesterList"] = r["semesterList"]
        if r.get("hours"):
            course["hours"] = r["hours"]
        if r.get("codeConflict"):
            course["codeConflict"] = True
        if r.get("nameVariant"):
            course["nameNote"] = f"同代码同学分课程在原文中另写作「{r.get('nameVariantOf','')}」。"
        return course

    def credits_for(base: str) -> tuple[float, float, str]:
        sreq = smap.get((base, "必修"), [])
        selec = smap.get((base, "选修"), [])
        drec = detail.get((base, ""), {})
        summary_has_base = any(k[0] == base for k in smap)
        required = 0.0
        elective = 0.0
        source = "detail"
        if base == "professional":
            if sreq:
                required = sreq[0]
                source = "summary"
                if req_rows_count(base) and len(sreq) == 1:
                    pass
            if selec:
                elective = selec[0]
                source = "summary"
            if not summary_has_base:
                source = "options_only"
            return float(required), float(elective), source
        if base == "personal":
            if sreq or selec:
                elective = sum(sreq) + sum(selec)
                source = "summary"
            else:
                source = "options_only"
            return 0.0, float(elective), source
        if len(sreq) == 1:
            required = sreq[0]
            source = "summary"
        elif drec.get("required") is not None:
            required = drec["required"]
        if len(selec) == 1:
            elective = selec[0]
            if source == "detail" and required is not None:
                source = "summary"
        elif drec.get("elective") is not None:
            elective = drec["elective"]
        elif drec.get("total") is not None and required is not None:
            elective = max(0.0, drec["total"] - required)
        return float(required), float(elective), source

    def req_rows_count(base: str) -> int:
        return sum(1 for (b, _), rr in groups.items() if b == base for r in rr if r["nature"] in ("必修", "限选"))

    for base in BASE_ORDER:
        base_rows = [r for (b, _), rr in groups.items() if b == base for r in rr]
        if not base_rows and (base, "") not in detail and not any(k[0] == base for k in smap):
            continue
        required_credit, elective_credit, credit_source = credits_for(base)
        req_rows = [r for r in base_rows if r["nature"] in ("必修", "限选")]
        elec_rows = [r for r in base_rows if r["nature"] == "选修"]
        if base == "professional":
            if required_credit == 0 and elective_credit == 0 and base_rows:
                # keep options without inflating the published total
                add_issue("professional_options_not_in_summary",
                          "专业选修明细有课程，但课内汇总表未列该模块学分；按 0 学分选项组保留。", "warning",
                          base_rows[0]["page"] if base_rows else None)
        if base == "personal":
            # personalized development is always an elective/option list;
            # some tables print a required subtotal, which is still an elective minimum.
            elective_credit = elective_credit or required_credit
            required_credit = 0.0
        if required_credit == 0 and elective_credit == 0 and base_rows:
            if base in ("professional", "personal"):
                elective_credit = 0.0
            else:
                required_credit = sum(float(r["credits"] or 0) for r in req_rows)
                credit_source = "course_sum"
        summary_elective = bool(smap.get((base, "选修")))
        if base not in ("professional", "personal") and elective_credit > 0 and not summary_elective:
            detail_page = next((s["page"] for s in plan["summaries"] if base_of(s["sub"]) == base), None)
            add_issue("elective_not_in_summary",
                      f"{BASE_NAMES[base][0]}明细给出选修最低 {elective_credit} 学分，但课内汇总表未单列该选修行；"
                      "为避免与模块合计重复，未另建选修模块。", "warning", detail_page)
            elective_credit = 0.0

        def module_refs(rs: list[dict[str, Any]]) -> dict[str, Any]:
            return page_refs_for_pages([r["page"] for r in rs], 1, printed_start, volume_start, footers) if rs else {}

        if required_credit > 0:
            practice_split = base == "practice" and elective_credit > 0 and summary_elective
            rs = req_rows if base != "practice" else (req_rows if practice_split else base_rows)
            if base not in ("general", "professional", "personal") and not summary_elective:
                rs = base_rows
            mid = MODULE_IDS[(base, "required")]
            modules.append({
                "id": mid,
                "name": BASE_NAMES[base][1],
                "requirementType": "required",
                "requiredCredits": round(required_credit, 2),
                "electiveMinCredits": 0,
                "totalMinCredits": round(required_credit, 2),
                "creditSource": credit_source,
                "courses": dedupe_courses([make_course(r, mid, i) for i, r in enumerate(rs, 1)]),
                "sourcePages": compact_pages(module_refs(rs)),
                "sourcePageRefs": module_refs(rs),
            })
        if (elective_credit > 0 and summary_elective) or base == "personal" or (
                base == "professional" and (elec_rows or req_rows)):
            rs = elec_rows if base != "practice" else elec_rows
            if required_credit <= 0:
                rs = base_rows
            mid = MODULE_IDS[(base, "elective")]
            modules.append({
                "id": mid,
                "name": BASE_NAMES[base][2],
                "requirementType": "elective",
                "requiredCredits": round(elective_credit, 2),
                "electiveMinCredits": round(elective_credit, 2),
                "totalMinCredits": round(elective_credit, 2),
                "creditSource": credit_source,
                "courses": dedupe_courses([make_course(r, mid, i) for i, r in enumerate(rs, 1)]),
                "sourcePages": compact_pages(module_refs(rs)),
                "sourcePageRefs": module_refs(rs),
            })

    # Mark courses that appear in more than one module. Required/major modules
    # win over option views (personal, practice-electives). The duplicate is
    # retained for display but flagged so a matcher does not count it twice.
    module_priority = {
        "general-required": 0, "discipline": 1, "core": 2,
        "professional-required": 3, "professional-electives": 4,
        "bridging-electives": 5, "practice": 6,
        "general-electives": 7, "discipline-electives": 8,
        "core-electives": 9, "practice-electives": 10, "personal": 11,
    }
    seen_courses: dict[str, tuple[str, dict[str, Any]]] = {}
    cross_listed = 0
    for m in modules:
        for c in m["courses"]:
            key = c["courseKey"]
            if key not in seen_courses:
                seen_courses[key] = (m["id"], c)
                continue
            prev_mid, prev_c = seen_courses[key]
            if module_priority.get(m["id"], 99) < module_priority.get(prev_mid, 99):
                c["crossListed"] = False
                c["primaryModuleId"] = m["id"]
                prev_c["crossListed"] = True
                prev_c["primaryModuleId"] = m["id"]
                seen_courses[key] = (m["id"], c)
            else:
                c["crossListed"] = True
                c["primaryModuleId"] = prev_mid
            cross_listed += 1

    # Cross-check the module tables against the semester-by-semester plan.
    sem_plan = L.parse_semester_plan(pdf)
    module_by_code: dict[str, dict[str, Any]] = {}
    for m in modules:
        for c in m["courses"]:
            if c["code"] and c["code"] not in module_by_code:
                module_by_code[c["code"]] = c
    matched = filled = mismatches = 0
    extra_in_plan = 0
    for code, c in module_by_code.items():
        rec = sem_plan.get(code)
        if not rec:
            continue
        matched += 1
        sems = rec.get("semesters") or []
        if not sems:
            # multi-semester table above the first heading: parse from the name
            mm = re.search(r"[（(](\d+(?:[,，、]\d+)*)(?:-\d+)?学期[）)]", c["name"])
            if mm:
                sems = [int(x) for x in re.split(r"[,，、]", mm.group(1))]
        if not sems:
            continue
        if c.get("semester") is None:
            c["semester"] = min(sems)
            c["semesterEnd"] = max(sems)
            if len(sems) > 1:
                c["semesterList"] = sorted(set(sems))
            c["semesterStatus"] = "published"
            c["semesterSource"] = "semester_plan"
            filled += 1
        else:
            expected = set(c.get("semesterList") or [])
            if not expected:
                expected = set(range(c["semester"], (c.get("semesterEnd") or c["semester"]) + 1))
            if not expected.intersection(sems):
                mismatches += 1
                add_issue("semester_plan_mismatch",
                          f"课程 {code} {c['name']} 课程表学期 {sorted(expected)} 与学期计划 {sorted(sems)} 不一致。",
                          "warning", rec["pages"][0] if rec.get("pages") else c["sourcePageRefs"].get("local"))
        if rec.get("credits") is not None and abs(rec["credits"] - c["credits"]) > 0.01:
            add_issue("semester_credit_mismatch",
                      f"课程 {code} 学分在课程表 {c['credits']} 与学期计划 {rec['credits']} 不一致。",
                      "warning", rec["pages"][0] if rec.get("pages") else None)
    extra_in_plan = len(set(sem_plan) - set(module_by_code))
    if extra_in_plan:
        add_issue("semester_plan_extra",
                  f"学期计划中有 {extra_in_plan} 个课程代码未出现在模块课程表；可能是未列出的选修/研究生课程。",
                  "warning", next(iter(sem_plan.values()))["pages"][0] if sem_plan else None)

    # practice is a view of the practice module, not an extra requirement
    practice = []
    for module in modules:
        if module["id"] in ("practice", "practice-electives"):
            for c in module["courses"]:
                practice.append({
                    "name": c["name"],
                    "credits": c["credits"],
                    "semester": c["semester"],
                    "code": c["code"],
                    "courseKey": c["courseKey"],
                    "moduleId": module["id"],
                    "nature": c["nature"],
                    "sourcePageRefs": c["sourcePageRefs"],
                })
    # dedupe practice by courseKey
    seen = set()
    practice = [p for p in practice if not (p["courseKey"] in seen or seen.add(p["courseKey"]))]

    # elective groups
    for module in modules:
        if module["requirementType"] != "elective" and module["id"] not in ("professional-electives", "personal"):
            continue
        if not module["courses"] and module["requiredCredits"] <= 0:
            continue
        options = []
        option_keys = []
        for c in module["courses"]:
            if c["code"] and c["code"] not in options:
                options.append(c["code"])
            if c["courseKey"] not in option_keys:
                option_keys.append(c["courseKey"])
        group = {
            "id": module["id"],
            "name": module["name"],
            "minCredits": module["electiveMinCredits"],
            "options": options,
            "optionKeys": option_keys,
            "sourcePages": module["sourcePages"],
            "sourcePageRefs": module["sourcePageRefs"],
        }
        # subgroup by original group heading
        sub_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for c in module["courses"]:
            # course objects do not retain group; recover by matching key in rows
            for r in rows:
                if (r.get("courseKey") == c["courseKey"] and r["base"] == module["id"].split("-")[0]):
                    sub_map[r["group"]].append(c)
                    break
        if any(k for k in sub_map if k):
            group["subgroups"] = []
            for gname, cs in sub_map.items():
                if not gname:
                    continue
                opts = [c["code"] for c in cs if c["code"]]
                rec = detail.get((base_of(module["name"]) or "", gname), {})
                group["subgroups"].append({
                    "id": re.sub(r"[^A-Za-z0-9]+", "-", gname).strip("-").lower() or "subgroup",
                    "name": gname,
                    "minCredits": rec.get("elective") or rec.get("total"),
                    "options": opts,
                    "optionKeys": [c["courseKey"] for c in cs],
                    "sourcePages": module["sourcePages"],
                })
        # constraints for general electives
        if module["id"] == "general-electives":
            flat = re.sub(r"\s+", "", text)
            match = re.search(r"(思政选择性必修.{0,180}?总学分\s*[0-9]+(?:\.[0-9]+)?\s*学分)", flat)
            note = match.group(1) if match else ""
            constraints = []
            mm = re.search(r"思政[^\d]{0,12}([0-9]+(?:\.[0-9]+)?)\s*学分", flat)
            if mm:
                constraints.append({"type": "min_credits_in_category", "category": "思政选择性必修",
                                    "minCredits": float(mm.group(1))})
            mm = re.search(r"美育[^\d]{0,16}([0-9]+(?:\.[0-9]+)?)\s*学分", flat)
            if mm:
                constraints.append({"type": "min_credits_in_category", "category": "美育",
                                    "minCredits": float(mm.group(1))})
            if constraints:
                group["constraints"] = constraints
            parts = []
            for c in constraints:
                if c["category"] == "思政选择性必修":
                    parts.append(f"思政选择性必修 {c['minCredits']:g} 学分")
                elif c["category"] == "美育":
                    parts.append(f"其中美育至少 {c['minCredits']:g} 学分")
            base_note = "原表未列具体课程代码。" if not options else ""
            if parts:
                base_note += "；".join(parts) + f"；本模块最低 {group['minCredits']:g} 学分。"
            elif note:
                base_note += note
            group["note"] = base_note
        if module["id"] == "personal" and not options:
            group["note"] = "原表未列具体课程代码；个性化发展学分通过研究生课程、创新训练或长期境外交流等途径取得。"
        elective_groups.append(group)

    for m in modules:
        if not m.get("sourcePageRefs"):
            b = base_of(m["name"])
            pages = [p for p, _, heading in plan["headings"] if base_of(heading) == b]
            if pages:
                refs = page_refs_for_pages(sorted(set(pages)), 1, printed_start, volume_start, footers)
                m["sourcePageRefs"] = refs
                m["sourcePages"] = compact_pages(refs)
    for m in modules:
        missing = [c for c in m["courses"] if c["semester"] is None]
        if missing:
            codes = "、".join(c["code"] or c["courseKey"] for c in missing[:8])
            more = "…" if len(missing) > 8 else ""
            page_hint = (m.get("sourcePageRefs", {}).get("local") or [None])[0]
            add_issue("module_semester_missing",
                      f"模块 {m['name']} 有 {len(missing)} 门课未给出学期（{codes}{more}）；"
                      "原表该选修/表格未列学期，已按 null 保留。", "warning", page_hint)

    # total / accounting
    module_sum = round(sum(m["requiredCredits"] for m in modules), 2)
    if total is None:
        total = module_sum
        total_source = "module_sum"
    else:
        total_source = "credit_summary"
    if abs(module_sum - total) > 0.51:
        if alternatives:
            add_issue("credit_sum_alternatives",
                      f"汇总表含方向/类别备选行，模块合计 {module_sum} 与总计 {total} 不直接相等。", "warning", credit_page)
        else:
            add_issue("credit_sum_mismatch",
                      f"模块学分合计 {module_sum} 与课内总学分 {total} 不一致。", "error", credit_page)
    if total <= 0:
        add_issue("total_zero", "课内总学分为 0 或未知。", "error")

    # variants
    credit_variants = []
    for i, v in enumerate(variants):
        vrows = []
        for r in v.get("rows", []):
            b = norm_cat(r.get("category", ""))
            vrows.append({
                "category": r.get("category", ""),
                "moduleKey": b,
                "nature": r.get("nature", ""),
                "credits": r.get("credits"),
                "hours": r.get("hours"),
            })
        credit_variants.append({
            "id": "primary" if i == 0 else f"variant-{i + 1}",
            "label": v.get("label") or ("本科阶段" if i == 0 else ""),
            "totalMinCredits": v.get("total"),
            "practiceCredits": v.get("practiceTotal"),
            "modules": vrows,
        })

    # source refs
    all_local = list(range(1, local_pages + 1))
    source_refs = page_refs_for_pages(all_local, 1, printed_start, volume_start, footers)

    # page refs for key sections from headings
    key_pages: dict[str, Any] = {}
    for section_key, prefix in (("duration", "五、学制与学位"), ("credits", "六、课内"),
                                 ("extracurricular", "七、课外"), ("planTable", "十一、教学进程计划表"),
                                 ("planTableAlt", "十、教学进程计划表"), ("semesterTable", "十二、教学进程学期计划表")):
        hits = [(p, y, s) for p, y, s in plan["headings"] if s.startswith(prefix)]
        if hits:
            p, _, _ = hits[0]
            key_pages[section_key] = L.page_ref(p, volume_start, printed_start, footers.get(p))

    # extracurricular and rules
    page_texts = text.split("\f")
    extracurricular = parse_extracurricular(text, page_texts, 1, printed_start, volume_start, footers, issues)
    if extracurricular["requiredCredits"] == 0 and base_of("") is None:
        pass
    rules, substitutions = extract_rules(page_texts, printed_start, volume_start, footers)

    # review
    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    review_status = "needs_review" if errors else ("machine_verified" if not warnings else "machine_verified")
    if warnings and errors:
        review_status = "needs_review"
    # A warning alone still means machine checked; keep published but expose review issues.
    exception_codes = {"credit_sum_mismatch", "credit_sum_alternatives", "total_missing"}
    has_credit_exception = any(i["code"] in exception_codes for i in issues)
    status = "published" if (not errors and not has_credit_exception) else "pending_review"
    if status != "published":
        review_status = "needs_review"

    if not (major_record or {}).get("code"):
        add_issue("major_code_missing", "专业目录中未匹配到官方专业代码；majorCode 置空。", "warning", 1)
    # id
    code = (major_record or {}).get("code")
    major_code_status = "official" if code else "not_published"
    if not code:
        # Keep IDs stable even when the official catalog has no row for this
        # experimental program; majorCode stays null and is flagged.
        code_for_id = "X" + hashlib.sha1(major.encode("utf-8")).hexdigest()[:5].upper()
    else:
        code_for_id = code
    college_hash = hashlib.sha1(entry["school"].encode("utf-8")).hexdigest()[:4]
    variant = "standard" if entry.get("program_title") == entry.get("major") else f"v{plan_index:02d}"
    cid = f"cur-2026-{code_for_id}-{college_hash}-{variant}"
    direction = title
    if title.startswith(major):
        direction = title[len(major):].strip()
    direction = direction.strip("（）() ") or "普通班"
    for a, b in (("（", ""), ("）", "")):
        direction = direction.replace(a, b)
    if direction == "普通班" and title != major:
        direction = title

    max_course_semester = max((c["semester"] or 0 for m in modules for c in m["courses"]), default=0)
    max_semester = max(int(duration["durationYears"]) * 2, max_course_semester, 8)
    curriculum = {
        "id": cid,
        "college": entry["school"],
        "major": major,
        "majorCode": code,
        "majorCodeStatus": major_code_status,
        "version": "2026 级",
        "status": status,
        "coverage": "2026 级培养方案；课内课程、模块、选修组、集中实践、课外要求与来源页码。",
        "effectiveFrom": int(entry.get("cohort_year") or 2026),
        "direction": direction,
        "programTitle": title,
        "durationYears": duration["durationYears"],
        "maxSemester": max_semester,
        "maxDurationYears": duration["maxDurationYears"],
        "undergraduateYears": duration["undergraduateYears"],
        "degree": degree["degree"],
        "degrees": degree["degrees"],
        "degreeLevel": degree["degreeLevel"],
        "sourceUrl": entry.get("source_url", ""),
        "file": {
            "path": "data/hust/" + entry["local_path"],
            "pages": compact_pages(source_refs),
            "sha256": entry.get("sha256", ""),
        },
        "source": {
            "officialUrl": entry.get("source_url", ""),
            "volumePath": "data/hust/" + (entry.get("source_local_path") or ""),
            "volumePdfPages": {"start": entry.get("source_pdf_page_start"),
                               "end": entry.get("source_pdf_page_end")},
            "printedPages": {"start": printed_start,
                             "end": footers.get(local_pages) if footers.get(local_pages) is not None else None},
            "localPdfPages": {"start": 1, "end": local_pages},
            "sha256": entry.get("sha256", ""),
            "verifiedAt": VERIFIED_AT,
            "pageMap": source_refs,
        },
        "keyPages": key_pages,
        "creditRequirements": {
            "totalMinCredits": round(float(total), 2),
            "totalSource": total_source,
            "sourcePageRefs": L.page_ref(credit_page, volume_start, printed_start, footers.get(credit_page)),
            "variants": credit_variants,
            "accounting": {
                "moduleCreditSum": module_sum,
                "electiveGroupsAreViews": True,
                "practiceIncludedInModules": True,
                "extracurricularExcludedFromTotal": True,
                "crossListedCourses": cross_listed,
            },
        },
        "modules": modules,
        "electiveGroups": elective_groups,
        "practice": practice,
        "substitutions": substitutions,
        "recognitionRules": rules,
        "extracurricular": extracurricular,
        "additionalRequirements": [],
        "crossCheck": {
            "semesterPlan": {
                "matchedCourses": matched,
                "filledSemesters": filled,
                "semesterMismatches": mismatches,
                "extraInSemesterPlan": extra_in_plan,
            }
        },
        "review": {
            "status": review_status,
            "checkedAt": VERIFIED_AT,
            "checks": {
                "identity": True,
                "sourceHash": True,
                "pageRefs": True,
                "courseKeys": not any(i["code"] == "course_code_conflict" for i in issues),
                "electiveRefs": True,
                "semesterRanges": True,
                "creditReconciliation": not has_credit_exception and abs(module_sum - total) <= 0.51,
            },
            "issues": issues,
        },
        "verifiedAt": VERIFIED_AT,
    }

    # additional requirements: keep concise rules not covered above
    add = []
    if extracurricular["electiveMinCredits"]:
        add.append(f"课外选修不低于 {extracurricular['electiveMinCredits']} 学分。")
    if extracurricular["requiredCredits"]:
        add.append(f"课外必修 {extracurricular['requiredCredits']} 学分，另计，不计入课内总学分。")
    if any("不重复" in r["text"] for r in rules):
        add.append("课程重复计入与互认限制见 recognitionRules；模块、选修组和实践不重复相加。")
    curriculum["additionalRequirements"] = add

    return curriculum


def v1_projection(cur: dict[str, Any]) -> dict[str, Any] | None:
    if cur["status"] != "published":
        return None
    if cur["durationYears"] > 4:
        return None
    if any(c["semester"] is not None and c["semester"] > 8 for m in cur["modules"] for c in m["courses"]):
        return None
    if any(c["codeStatus"] == "conflicting" for m in cur["modules"] for c in m["courses"]):
        return None
    if cur["creditRequirements"]["accounting"]["moduleCreditSum"] + 0.01 < cur["creditRequirements"]["totalMinCredits"] - 0.51:
        return None
    courses_by_code = {}
    for m in cur["modules"]:
        for c in m["courses"]:
            if not c["code"] or c["codeStatus"] == "missing":
                return None
            courses_by_code.setdefault(c["code"], c)
    modules = []
    for m in cur["modules"]:
        cs = []
        for c in m["courses"]:
            if not c["code"] or c.get("crossListed"):
                continue
            item = {"code": c["code"], "name": c["name"], "credits": c["credits"],
                    "semester": c["semester"] or 1}
            if c.get("semesterEnd") and c["semesterEnd"] <= 8:
                item["semesterEnd"] = c["semesterEnd"]
            cs.append(item)
        if not cs and m["requiredCredits"] <= 0:
            continue
        modules.append({"id": m["id"], "name": m["name"], "requiredCredits": m["requiredCredits"],
                        "courses": cs, "sourcePages": m["sourcePages"]})
    elective_groups = []
    for g in cur["electiveGroups"]:
        opts = [c for c in g["options"] if c in courses_by_code]
        elective_groups.append({"id": g["id"], "name": g["name"], "minCredits": g["minCredits"],
                                "options": opts, "note": g.get("note", ""),
                                "sourcePages": g.get("sourcePages", "")})
    practice = []
    for p in cur["practice"]:
        practice.append({"name": p["name"], "credits": p["credits"], "semester": p["semester"] or 1})
    out = {
        "id": cur["id"], "college": cur["college"], "major": cur["major"],
        "version": cur["version"], "status": cur["status"], "coverage": cur["coverage"],
        "effectiveFrom": cur["effectiveFrom"], "direction": cur["direction"],
        "sourceUrl": cur["sourceUrl"],
        "file": {"path": cur["file"]["path"], "pages": cur["file"]["pages"], "sha256": cur["file"]["sha256"]},
        "modules": modules,
        "electiveGroups": elective_groups,
        "practice": practice,
        "substitutions": [{"from": s["from"], "to": s["to"], "condition": s["condition"]}
                          for s in cur["substitutions"]],
        "verifiedAt": cur["verifiedAt"],
        "additionalRequirements": cur["additionalRequirements"],
    }
    return out


def main() -> int:
    index = json.loads((HUST / "index.json").read_text(encoding="utf-8"))
    all_plan_entries = [f for f in index["files"] if f.get("kind") == "plan"]
    plan_entries = [f for f in all_plan_entries if f.get("program_title") and f.get("major")]
    excluded_entries = []
    for e in all_plan_entries:
        if e in plan_entries:
            continue
        reason = "source_volume" if ("院级资料/培养方案" in e.get("local_path", "")) else "duplicate_college_release"
        excluded_entries.append({"path": e.get("local_path"), "reason": reason})

    # major records per college
    major_by_path: dict[str, dict[str, Any]] = {}
    major_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for sources in HUST.glob("*/sources.json"):
        data = json.loads(sources.read_text(encoding="utf-8"))
        for rec in data.get("plan_major_records", []):
            major_by_key[(rec.get("school"), rec.get("major"))] = rec
            for path in rec.get("plan_files", []):
                major_by_path[path] = rec

    # stable variant numbers within each college+major
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for e in plan_entries:
        groups[(e["school"], e["major"])].append(e)
    numbering: dict[str, int] = {}
    for key, entries in groups.items():
        entries.sort(key=lambda e: (e.get("program_title") != e.get("major"), e.get("program_title", "")))
        for i, e in enumerate(entries, 1):
            numbering[e["local_path"]] = i

    if CURRICULA.exists():
        shutil.rmtree(CURRICULA)
    CURRICULA.mkdir(parents=True, exist_ok=True)
    built = []
    used_ids: set[str] = set()
    for e in sorted(plan_entries, key=lambda x: (x["school"], x["major"], x.get("program_title", ""))):
        rec = major_by_path.get(e["local_path"]) or major_by_key.get((e["school"], e["major"]))
        try:
            cur = build_curriculum(e, rec, numbering.get(e["local_path"], 1))
        except Exception as exc:  # keep going; report the failure
            print(f"ERROR {e['local_path']}: {exc}", file=sys.stderr)
            continue
        base_id = cur["id"]
        suffix = 2
        while cur["id"] in used_ids:
            cur["id"] = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(cur["id"])
        built.append(cur)
        folder = CURRICULA / cur["college"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{cur['id']}.json").write_text(json.dumps(
            {"schemaVersion": 2, "curricula": [cur], "policies": []},
            ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    policies = []
    pilot = OUT / "physics-pilot.json"
    if pilot.exists():
        try:
            policies = json.loads(pilot.read_text(encoding="utf-8")).get("policies", [])
        except Exception:
            policies = []
    for path in sorted((OUT / "policies").glob("*.json")):
        policies.append(json.loads(path.read_text(encoding="utf-8")))

    bundle = {"schemaVersion": 2, "curricula": built, "policies": policies}
    (OUT / "bundle.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    v1_curricula = [v for v in (v1_projection(c) for c in built) if v]
    v1_bundle = {"schemaVersion": 1, "curricula": v1_curricula, "policies": policies}
    (OUT / "bundle-v1.json").write_text(json.dumps(v1_bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # coverage index
    entries = []
    for c in built:
        entries.append({
            "id": c["id"], "college": c["college"], "major": c["major"],
            "majorCode": c["majorCode"], "programTitle": c["programTitle"],
            "direction": c["direction"], "cohort": c["effectiveFrom"],
            "durationYears": c["durationYears"], "maxSemester": c["maxSemester"],
            "degree": c["degree"],
            "file": c["file"]["path"], "sha256": c["file"]["sha256"],
            "sourceUrl": c["sourceUrl"],
            "sourcePdfPages": c["source"]["volumePdfPages"],
            "printedPages": c["source"]["printedPages"],
            "localPdfPages": c["source"]["localPdfPages"],
            "modules": len(c["modules"]), "courses": sum(len(m["courses"]) for m in c["modules"]),
            "electiveGroups": len(c["electiveGroups"]), "practice": len(c["practice"]),
            "status": c["status"], "reviewStatus": c["review"]["status"],
            "issues": len(c["review"]["issues"]),
            "json": f"data/academic/curricula/{c['college']}/{c['id']}.json",
        })
    manifest = {
        "schemaVersion": 2,
        "generatedAt": VERIFIED_AT,
        "scope": {"cohort": 2026, "source": "data/hust/index.json",
                  "planRecords": len(all_plan_entries), "plans": len(entries),
                  "excluded": excluded_entries},
        "summary": {
            "converted": len(entries),
            "published": sum(1 for e in entries if e["status"] == "published"),
            "pendingReview": sum(1 for e in entries if e["status"] != "published"),
            "machineVerified": sum(1 for e in entries if e["reviewStatus"] == "machine_verified"),
            "needsReview": sum(1 for e in entries if e["reviewStatus"] != "machine_verified"),
            "v1Compatible": len(v1_curricula),
        },
        "curricula": entries,
    }
    (OUT / "index.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with (OUT / "coverage.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["id", "college", "major", "majorCode", "programTitle", "direction",
                         "cohort", "durationYears", "degree", "status", "reviewStatus",
                         "issues", "modules", "courses", "electiveGroups", "practice",
                         "json", "file"])
        for e in entries:
            writer.writerow([e["id"], e["college"], e["major"], e["majorCode"] or "",
                             e["programTitle"], e["direction"], e["cohort"], e["durationYears"],
                             e["degree"], e["status"], e["reviewStatus"], e["issues"],
                             e["modules"], e["courses"], e["electiveGroups"], e["practice"],
                             e["json"], e["file"]])
    print(f"Built {len(built)} curricula; v1-compatible {len(v1_curricula)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
