"""Shared PDF/JSON helpers for the HUST academic-plan extractor.

Only the Python standard library and poppler's pdftotext are required.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

NS = "{http://www.w3.org/1999/xhtml}"
CODE_RE = re.compile(r"^(?:[A-Z]{2,6}\d{3,6}[A-Z]?|\d{7,10})$")
FLOAT_RE = re.compile(r"^\d+(?:\.\d+)?$")
SEM_RE = re.compile(r"^(\d{1,2})(?:-(\d{1,2}))?$")
SEM_LIST_RE = re.compile(r"^(\d{1,2}(?:[,，、]\d{1,2})+)$")
TOP_RE = re.compile(r"^([一二三四五六七八九十]+)、\s*(.*)$")
SUB_RE = re.compile(r"^（([一二三四五六七八九十]+)）\s*(.*)$")
CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
             "六": 6, "七": 7, "八": 8, "九": 9}


def run_text(pdf: Path) -> str:
    return subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"], text=True)


def cn_number(text: str) -> int | None:
    text = text.strip()
    if text.isdigit():
        return int(text)
    if text in CN_DIGITS:
        return CN_DIGITS[text]
    if text.startswith("十"):
        rest = text[1:]
        return 10 + (CN_DIGITS.get(rest, 0) if rest else 0)
    if "十" in text:
        left, _, right = text.partition("十")
        return CN_DIGITS.get(left, 1) * 10 + (CN_DIGITS.get(right, 0) if right else 0)
    return None


def word_lines(page: ET.Element) -> list[dict[str, Any]]:
    words = []
    for w in page.iter(NS + "word"):
        words.append({
            "x0": float(w.get("xMin")), "x1": float(w.get("xMax")),
            "y0": float(w.get("yMin")), "y1": float(w.get("yMax")),
            "t": w.text or "",
        })
    words.sort(key=lambda w: (w["y0"], w["x0"]))
    lines = []
    for w in words:
        yc = (w["y0"] + w["y1"]) / 2
        for ln in lines:
            if abs(ln["yc"] - yc) <= 3.2:
                ln["w"].append(w)
                ln["yc"] = (ln["yc"] * ln["n"] + yc) / (ln["n"] + 1)
                ln["n"] += 1
                break
        else:
            lines.append({"yc": yc, "n": 1, "w": [w]})
    for ln in lines:
        ln["w"].sort(key=lambda w: w["x0"])
    lines.sort(key=lambda l: l["yc"])
    return lines


def load_pages(pdf: Path) -> list[list[dict[str, Any]]]:
    xml = subprocess.check_output(["pdftotext", "-bbox-layout", str(pdf), "-"])
    root = ET.fromstring(xml)
    return [word_lines(page) for page in root.iter(NS + "page")]


def ltext(ln: dict[str, Any]) -> str:
    return "".join(w["t"] for w in ln["w"]).strip()


def ltext_sp(ln: dict[str, Any]) -> str:
    out = ""
    prev = None
    for w in ln["w"]:
        if prev is not None and w["x0"] - prev["x1"] > 1.5:
            out += " "
        out += w["t"]
        prev = w
    return out.strip()


def header_cols(lines: list[dict[str, Any]], code_y: float) -> dict[str, float] | None:
    band = []
    for ln in reversed([l for l in lines if l["yc"] < code_y - 2]):
        if ln["yc"] < code_y - 700:
            break
        s = ltext(ln).replace(" ", "")
        if any(k in s for k in ("合计", "总计", "小计")) or TOP_RE.match(s) or SUB_RE.match(s):
            break
        band.append(ln)
    if not band:
        return None
    ws = [w for ln in band for w in ln["w"]]
    texts = [w["t"] for w in ws]
    if not any(t in ("学分", "总学分", "学时", "总学时", "学期", "课程性质", "性质") or t.startswith("总学")
               for t in texts):
        return None

    def xof(*names: str) -> float | None:
        for n in names:
            for w in ws:
                if w["t"] == n:
                    return w["x0"]
        return None

    cols: dict[str, float] = {}
    if (x := xof("课程名称")) is not None:
        cols["name"] = x
    if (x := xof("课程代码", "代码")) is not None:
        cols["code"] = x
    if (x := xof("课程性质", "性质")) is not None:
        cols["nature"] = x
    credits = xof("总学分", "学分")
    if credits is None:
        for w in ws:
            if w["t"] == "总学":
                for w2 in ws:
                    if w2["t"] == "分" and abs(w2["x0"] - w["x0"]) < 8:
                        credits = w2["x0"]
                        break
            if credits is not None:
                break
    hours = xof("总学时", "学时")
    if hours is None:
        for w in ws:
            if w["t"] == "总学":
                for w2 in ws:
                    if w2["t"] == "时" and abs(w2["x0"] - w["x0"]) < 8:
                        hours = w2["x0"]
                        break
            if hours is not None:
                break
    if credits is not None:
        cols["credits"] = credits
    if hours is not None:
        cols["hours"] = hours
    if (x := xof("学期")) is not None:
        cols["semester"] = x
    if not any(k in cols for k in ("credits", "hours", "semester")):
        return None
    return cols


def clean_course_name(name: str) -> str:
    name = re.sub(r"\s+", "", name)
    for junk in ("（学士学位、", "（学士学位", "学位）博士", "（博士学位）", "（博士）",
                 "（学士、", "博士必修）", "（学士", "必修", "选修（限选）", "（限选）",
                 "限选", "任选", "RestrictedElective", "(RestrictedElective"):
        name = name.replace(junk, "")
    name = re.sub(r"（(?:学士|博士|学位)[^）]*）?", "", name)
    name = re.sub(r"(?:学士|博士|学位)[^）]*$", "", name)
    name = re.sub(r"\(RestrictedElective.*$", "", name)
    return name.strip()


def parse_plan(pdf: Path) -> dict[str, Any]:
    pages = load_pages(pdf)
    section = ""
    sub = ""
    group = ""
    rows: list[dict[str, Any]] = []
    headings: list[tuple[int, float, str]] = []
    summaries: list[dict[str, Any]] = []
    last_cols: dict[str, float] | None = None

    for pi, lines in enumerate(pages, 1):
        events = []
        for ln in lines:
            s = ltext(ln).replace(" ", "")
            y = ln["yc"]
            m = TOP_RE.match(s)
            if m and len(m.group(2)) < 30:
                events.append((y, "top", s, ln))
                continue
            m = SUB_RE.match(s)
            if m:
                events.append((y, "sub", s, ln))
                continue
            if len(s) <= 32 and re.match(r"^[A-ZＡ-Ｚ]组|^[（(]?[A-Za-z]组|^实验课程$|^集中实践课程$|^理论课程$|^专业方向", s):
                events.append((y, "group", s, ln))
                continue
            if any(k in s for k in ("必修要求合计", "选修最低要求建议", "选修最低要求合计",
                                     "修读要求总计", "小计", "总计", "合计", "Total", "Subtotal")) and re.search(r"\d", s):
                events.append((y, "summary", s, ln))
                continue
            for w in ln["w"]:
                if CODE_RE.match(w["t"]):
                    events.append((y, "code", w, ln))
        events.sort(key=lambda e: (e[0], {"top": 0, "sub": 1, "group": 2, "summary": 3, "code": 4}[e[1]]))
        if not any(e[1] == "code" for e in events):
            last_cols = None
        for y, kind, data, ln in events:
            if kind == "top":
                section = data
                sub = ""
                group = ""
                last_cols = None
                headings.append((pi, round(y, 1), section))
            elif kind == "sub":
                if section.startswith(("十一、教学进程计划表", "十、教学进程计划表")):
                    sub = data
                    group = ""
                    last_cols = None
                    headings.append((pi, round(y, 1), sub))
            elif kind == "group":
                if section.startswith(("十一、教学进程计划表", "十、教学进程计划表")) and sub:
                    group = data
                    last_cols = None
            elif kind == "summary":
                if section.startswith(("十一、教学进程计划表", "十、教学进程计划表")) and sub:
                    summaries.append({
                        "page": pi, "section": section, "sub": sub, "group": group,
                        "text": ltext_sp(ln), "y": round(y, 1),
                    })
            else:
                w = data
                if not (section.startswith(("十一、教学进程计划表", "十、教学进程计划表")) and sub):
                    continue
                cols = header_cols(lines, y)
                if cols:
                    last_cols = cols
                cols = cols or last_cols or {}
                cy = (w["y0"] + w["y1"]) / 2
                ws = []
                for ln2 in lines:
                    for w2 in ln2["w"]:
                        yc = (w2["y0"] + w2["y1"]) / 2
                        if abs(yc - cy) <= 11:
                            ws.append(w2)
                ws.sort(key=lambda w2: (w2["y0"], w2["x0"]))
                reversed_name = bool(cols.get("name") and cols.get("code") and cols["name"] > cols["code"])
                if reversed_name:
                    right_limit = min([x for k, x in cols.items()
                                       if k not in ("name", "code") and x > w["x0"]] or [w["x0"] + 240])
                    namews = [w2 for w2 in ws if w["x0"] + 15 < w2["x0"] < right_limit - 3]
                else:
                    namews = [w2 for w2 in ws if w2["x0"] < w["x0"] - 2]
                    namews = [w2 for w2 in namews
                              if not (re.fullmatch(r"\d+", w2["t"]) and w2["x0"] < w["x0"] - 40)]
                raw_name = clean_course_name("".join(w2["t"] for w2 in namews))
                tail = [w2 for w2 in ws if w2["x0"] > w["x0"] + 15]
                tail.sort(key=lambda w2: (w2["x0"], w2["y0"]))

                def at(key: str, tol: float = 18) -> list[dict[str, Any]]:
                    if key not in cols:
                        return []
                    hits = [w2 for w2 in tail if abs(w2["x0"] - cols[key]) <= tol]
                    hits.sort(key=lambda w2: abs(w2["x0"] - cols[key]))
                    return hits

                nature = ""
                for w2 in tail:
                    t = w2["t"]
                    if t in ("必修", "选修", "限选", "任选"):
                        nature = t
                        break
                    if t.startswith("选修"):
                        nature = "选修"
                        break
                    if t.startswith("必修"):
                        nature = "必修"
                        break
                if not nature and "nature" in cols:
                    nature = "".join(w2["t"] for w2 in at("nature", 30))

                cr = [w2 for w2 in at("credits") if FLOAT_RE.match(w2["t"])]
                credits = float(cr[0]["t"]) if cr else None
                hours = [w2["t"] for w2 in at("hours")]
                if credits is not None:
                    hours = [t for t in hours if t not in (str(credits), f"{credits:g}")]
                sem = semend = None
                semlist = None
                for w2 in at("semester", 26):
                    ml = SEM_LIST_RE.match(w2["t"])
                    if ml:
                        nums = [int(x) for x in re.split(r"[,，、]", ml.group(1))]
                        if all(1 <= x <= 20 for x in nums):
                            semlist = nums
                            sem, semend = min(nums), max(nums)
                            break
                    m = SEM_RE.match(w2["t"])
                    if m and 1 <= int(m.group(1)) <= 20:
                        sem = int(m.group(1))
                        semend = int(m.group(2)) if m.group(2) else None
                        break
                if credits is None:
                    floats = [w2 for w2 in tail if FLOAT_RE.match(w2["t"])]
                    if floats:
                        credits = float(floats[0]["t"])
                rows.append({
                    "code": w["t"], "name": raw_name, "nature": nature,
                    "credits": credits, "hours": hours,
                    "semester": sem, "semesterEnd": semend, "semesterList": semlist,
                    "page": pi, "section": section, "sub": sub, "group": group,
                })
    return {"pages": pages, "rows": rows, "headings": headings, "summaries": summaries}


def parse_credit_summary(text: str) -> list[dict[str, Any]]:
    lines = [l.strip() for l in text.splitlines()]
    variants: list[dict[str, Any]] = []
    cur = {"label": "", "rows": [], "total": None, "practiceTotal": None}
    pending = ""
    credit_first = True

    i = 0
    while i < len(lines):
        raw = lines[i]
        i += 1
        if not raw:
            continue
        compact = re.sub(r"\s+", "", raw)
        # Some bilingual/merged tables put the numeric row on the next line.
        if (not re.search(r"[0-9]", raw)
                and re.search(r"(必修|选修|Required|Elective|合计|Total)", raw)
                and i < len(lines)):
            nxt = lines[i]
            if re.search(r"[0-9]", nxt) and not re.match(r"^[一二三四五六七八九十]+、", nxt.strip()):
                raw = raw + " " + nxt
                compact = re.sub(r"\s+", "", raw)
                i += 1
        if re.match(r"^（[一二三四五六七八九十]+）", compact) and any(
                k in compact for k in ("申请", "学位", "本科", "博士")):
            if cur["rows"] or cur["total"] is not None:
                variants.append(cur)
            cur = {"label": compact, "rows": [], "total": None, "practiceTotal": None}
            pending = ""
            continue
        toks = raw.split()
        if "课程类别" in compact and "课程性质" in compact:
            try:
                ci = next(i for i, t in enumerate(toks) if "学分" in t)
                hi = next(i for i, t in enumerate(toks) if "学时" in t)
                credit_first = ci < hi
            except StopIteration:
                pass
            continue
        if "其中" in compact and "实验实践" in compact:
            m = re.search(r"占比\s*([0-9]+(?:\.[0-9]+)?)", raw)
            if m:
                cur["practiceTotal"] = float(m.group(1))
            continue
        if compact.startswith(("合计", "Total")):
            nums = [t for t in toks if re.fullmatch(r"\d+(?:\.\d+)?", t)]
            if nums:
                cand = [float(x) for x in nums if float(x) <= 400]
                if cand:
                    cur["total"] = cand[1] if (not credit_first and len(cand) > 1) else cand[0]
                else:
                    cur["total"] = float(nums[0])
            continue
        ni = next((j for j, t in enumerate(toks) if t in ("必修", "选修", "Required", "Elective")), None)
        if ni is not None:
            cat = "".join(toks[:ni])
            if not cat:
                cat = pending
            nature = toks[ni]
            if nature == "Required":
                nature = "必修"
            elif nature == "Elective":
                nature = "选修"
            rest = toks[ni + 1:]
            vals = []
            for t in rest:
                m = re.fullmatch(r"(\d+(?:\.\d+)?)(%?)", t)
                if m and m.group(2) != "%":
                    vals.append(float(m.group(1)))
            credits = hours = None
            if len(vals) >= 2:
                if credit_first:
                    credits, hours = vals[0], vals[1]
                else:
                    hours, credits = vals[0], vals[1]
            elif len(vals) == 1:
                credits = vals[0]
            if cat in ("专业", "课程", "专业课程") and cur["rows"]:
                cat = cur["rows"][-1]["category"]
            cur["rows"].append({"category": cat, "nature": nature, "credits": credits, "hours": hours})
            pending = ""
            continue
        if not re.search(r"[0-9]", compact) and len(compact) <= 20 and not compact.startswith("华中科技大学"):
            pending = compact
    if cur["rows"] or cur["total"] is not None:
        variants.append(cur)
    for v in variants:
        rows = v["rows"]
        for i, r in enumerate(rows):
            if not r["category"]:
                if i + 1 < len(rows) and rows[i + 1]["category"]:
                    r["category"] = rows[i + 1]["category"]
                elif i > 0 and rows[i - 1]["category"]:
                    r["category"] = rows[i - 1]["category"]
    return variants


DURATION_PATTERNS = [
    r"修业年限[：:]\s*(?:基本为)?([一二三四五六七八九十0-9]+)\s*年",
    r"学制[：:]\s*(?:基本为)?([一二三四五六七八九十0-9]+)\s*年",
    r"本科阶段\s*(?:为)?\s*([一二三四五六七八九十0-9]+)\s*年",
    r"基本为([一二三四五六七八九十0-9]+)\s*年",
]


def parse_duration(text: str) -> dict[str, Any]:
    section = ""
    m = re.search(r"[五六]、学制与学位(.*?)(?=\n\s*[六七八九]、)", text, re.S)
    if m:
        section = m.group(1)
    else:
        m = re.search(r"Program Length and Degree(.*?)(?=\n\s*[六七八九]、)", text, re.S)
        if m:
            section = m.group(1)
    years = None
    for pat in DURATION_PATTERNS:
        mm = re.search(pat, section)
        if mm:
            years = cn_number(mm.group(1))
            if years:
                break
    if years is None:
        for pat in DURATION_PATTERNS:
            mm = re.search(pat, text)
            if mm:
                years = cn_number(mm.group(1))
                if years:
                    break
    max_years = None
    mm = re.search(r"最长(?:修业|学习)年限(?:为)?\s*([一二三四五六七八九十0-9]+)\s*年", section or text)
    if mm:
        max_years = cn_number(mm.group(1))
    undergrad = years
    mm = re.search(r"本科阶段(?:为)?\s*([一二三四五六七八九十0-9]+)\s*年", section or text)
    if mm:
        undergrad = cn_number(mm.group(1))
    return {"durationYears": years, "maxDurationYears": max_years,
            "undergraduateYears": undergrad, "durationText": re.sub(r"\s+", " ", section)[:300]}


def parse_degree(text: str) -> dict[str, Any]:
    section = ""
    m = re.search(r"[五六]、学制与学位(.*?)(?=\n\s*[六七八九]、)", text, re.S)
    if m:
        section = m.group(1)
    else:
        m = re.search(r"Program Length and Degree(.*?)(?=\n\s*[六七八九]、)", text, re.S)
        if m:
            section = m.group(1)
    degree_text = ""
    mm = re.search(r"授予学位[：:]\s*(.*)", section or text, re.S)
    if mm:
        degree_text = mm.group(1).strip()
    degrees = []
    for mm in re.finditer(r"([\u4e00-\u9fff]{2,14}?(?:学士|硕士|博士)(?:专业学位)?)", re.sub(r"\s+", "", degree_text)):
        d = mm.group(1).split("授予")[-1]
        d = re.sub(r"^(?:达到要求者|达到标准者|合格者|者)", "", d)
        if len(d) >= 4 and d not in degrees:
            degrees.append(d)
    if not degrees and degree_text:
        degrees = [degree_text.split("。")[0][:60]]
    level = "学士"
    if any("博士" in d for d in degrees):
        level = "博士"
    elif any("硕士" in d for d in degrees):
        level = "硕士"
    return {"degree": "、".join(degrees), "degrees": degrees,
            "degreeLevel": level, "degreeText": re.sub(r"\s+", " ", degree_text)[:300]}


def page_footer_number(lines: list[dict[str, Any]]) -> int | None:
    for ln in reversed(lines):
        s = ltext(ln)
        m = re.search(r"[·•]\s*(\d+)\s*[·•]", s)
        if m:
            return int(m.group(1))
    return None


def page_ref(local: int, volume_start: int | None, printed_start: int | None,
             footer: int | None = None) -> dict[str, Any]:
    printed = footer if footer is not None else (printed_start + local - 1 if printed_start else None)
    volume = volume_start + local - 1 if volume_start else None
    return {"local": local, "printed": printed, "volume": volume}


SEM_HEADING_RE = re.compile(r"第([一二三四五六七八九十0-9]+)学年(秋季|春季)学期")


def parse_semester_plan(pdf: Path) -> dict[str, dict[str, Any]]:
    """Parse the semester-by-semester plan (section 12) as a cross-check map.

    The module table remains authoritative; this map is used to fill a missing
    semester and to report contradictions, not to add new courses.
    """
    pages = load_pages(pdf)
    result: dict[str, dict[str, Any]] = {}
    section = ""
    semester = None
    last_cols = None
    for pi, lines in enumerate(pages, 1):
        for ln in lines:
            s = ltext(ln).replace(" ", "")
            m = TOP_RE.match(s)
            if m and len(m.group(2)) < 30:
                section = s
                if "教学进程学期计划表" not in s:
                    semester = None
                continue
            if "教学进程学期计划表" not in section:
                continue
            mh = SEM_HEADING_RE.search(s)
            if mh:
                y = cn_number(mh.group(1))
                if y:
                    semester = (y - 1) * 2 + (1 if mh.group(2) == "秋季" else 2)
            for w in ln["w"]:
                if not CODE_RE.match(w["t"]):
                    continue
                cy = (w["y0"] + w["y1"]) / 2
                cols = header_cols(lines, cy)
                if cols:
                    last_cols = cols
                cols = cols or last_cols or {}
                ws = []
                for ln2 in lines:
                    for w2 in ln2["w"]:
                        yc = (w2["y0"] + w2["y1"]) / 2
                        if abs(yc - cy) <= 11:
                            ws.append(w2)
                ws.sort(key=lambda w2: (w2["y0"], w2["x0"]))
                reversed_name = bool(cols.get("name") and cols.get("code") and cols["name"] > cols["code"])
                if reversed_name:
                    right_limit = min([x for k, x in cols.items()
                                       if k not in ("name", "code") and x > w["x0"]] or [w["x0"] + 240])
                    namews = [w2 for w2 in ws if w["x0"] + 15 < w2["x0"] < right_limit - 3]
                else:
                    namews = [w2 for w2 in ws if w2["x0"] < w["x0"] - 2]
                    namews = [w2 for w2 in namews
                              if not (re.fullmatch(r"\d+", w2["t"]) and w2["x0"] < w["x0"] - 40)]
                name = clean_course_name("".join(w2["t"] for w2 in namews))
                tail = [w2 for w2 in ws if w2["x0"] > w["x0"] + 15]
                tail.sort(key=lambda w2: (w2["x0"], w2["y0"]))
                credits = None
                if "credits" in cols:
                    cr = [w2 for w2 in tail if abs(w2["x0"] - cols["credits"]) <= 18 and FLOAT_RE.match(w2["t"])]
                    cr.sort(key=lambda w2: abs(w2["x0"] - cols["credits"]))
                    if cr:
                        credits = float(cr[0]["t"])
                if credits is None:
                    floats = [w2 for w2 in tail if FLOAT_RE.match(w2["t"])]
                    credits = float(floats[0]["t"]) if floats else None
                rec = result.setdefault(w["t"], {"code": w["t"], "name": name, "credits": credits,
                                                  "semesters": set(), "pages": set()})
                if name and not rec["name"]:
                    rec["name"] = name
                if credits is not None:
                    rec["credits"] = credits
                if semester:
                    rec["semesters"].add(semester)
                rec["pages"].add(pi)
    for rec in result.values():
        rec["semesters"] = sorted(rec["semesters"])
        rec["pages"] = sorted(rec["pages"])
    return result
