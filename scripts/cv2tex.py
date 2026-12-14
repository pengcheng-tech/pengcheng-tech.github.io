#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cv2tex.py — Generate a LaTeX CV and compile it to PDF from _data/cv.json
(+ publications.bib).

Data flow (single source):
  _data/cv.json            — biography, experience, education, projects,
                             awards, service, supervision, activities,
                             publications (with `bib_key` where applicable)
  publications.bib         — authoritative metadata (DOI, pages) for papers
                             referenced by `bib_key`
  _data/patents.yml        — granted patents (included by default; granted
                             patents are public information). Disable with
                             --no-patents.
        |
        v
  LaTeX -> pdflatex -> <out>.pdf   (default: <repo>/build/CV_Peng_Cheng.pdf)

Usage:
  python3 scripts/cv2tex.py --dry-run            # write the .tex only, no compile
  python3 scripts/cv2tex.py                      # compile to build/CV_Peng_Cheng.pdf
  python3 scripts/cv2tex.py --out files/CV_Peng_Cheng.pdf   # final PDF into files/
  python3 scripts/cv2tex.py --funding            # include per-project funding amounts
  python3 scripts/cv2tex.py --no-patents         # omit the Granted Patents section
  python3 scripts/cv2tex.py --keep-tex           # keep the generated .tex next to the PDF
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CV = ROOT / "_data" / "cv.json"
DEFAULT_BIB = ROOT / "publications.bib"
DEFAULT_OUT = ROOT / "files" / "CV_Peng_Cheng.pdf"
PATENTS_YML = ROOT / "_data" / "patents.yml"

TEX_PREAMBLE = r"""\documentclass[10pt,letterpaper]{article}
\usepackage[letterpaper,margin=2cm,top=1.3cm,bottom=1.3cm]{geometry}
\usepackage{fontspec}
\setmainfont{Times New Roman}
\usepackage{xeCJK}
\setCJKmainfont{PingFang SC}
\usepackage{textcomp}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}
\usepackage{titlesec}
\usepackage{xcolor}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlength{\parskip}{0pt}
\titleformat{\section}{\large\bfseries}{}{0em}{}[\vspace{-7pt}\rule{\textwidth}{1pt}]
\titlespacing*{\section}{0pt}{12pt}{4pt}
\newcommand{\cvname}[1]{{\LARGE\bfseries #1}}
\newcommand{\cvcontact}[1]{{\small #1}}
\newcommand{\entryrule}{\par\vspace{4pt}{\color{black!25}\hrule height 0.4pt}\vspace{5pt}}
\begin{document}
"""

TEX_END = r"""\end{document}
"""


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def latex_escape(text):
    """Escape text for LaTeX, mapping common unicode to macros."""
    text = str(text)
    mapping = {
        "\\": r"\textbackslash{}",
        "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "#": r"\#",
        "%": r"\%", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
        "’": "'", "‘": "`", "“": "``", "”": "''",
        "–": "--", "—": "---", "£": r"\pounds{}", "€": r"\texteuro{}",
        "•": r"\textbullet{}",
        "ã": r"\~a", "á": r"\'a", "é": r"\'e", "í": r"\'i", "ó": r"\'o", "ú": r"\'u",
        "ç": r"\c{c}", "ñ": r"\~n", "ü": r"\"u", "ö": r"\"o", "ä": r"\"a",
    }
    out = []
    for ch in text:
        out.append(mapping.get(ch, ch))
    return "".join(out)


def parse_bib(path):
    """Minimal BibTeX parser: key -> fields (reused from sync_orcid style)."""
    text = Path(path).read_text(encoding="utf-8")
    entries = {}
    i, n = 0, len(text)
    while i < n:
        m = re.compile(r"@\s*([A-Za-z]+)\s*\{").search(text, i)
        if not m:
            break
        j = m.end()
        k = text.find(",", j)
        if k < 0:
            break
        key = text[j:k].strip()
        fields = {}
        p = k + 1
        while p < n:
            while p < n and (text[p].isspace() or text[p] == ","):
                p += 1
            if p >= n or text[p] == "}":
                break
            fm = re.compile(r"([A-Za-z0-9_\-]+)\s*=").match(text, p)
            if not fm:
                break
            name = fm.group(1).lower()
            p = fm.end()
            while p < n and text[p].isspace():
                p += 1
            if p < n and text[p] == "{":
                depth = 0
                start = p
                while p < n:
                    if text[p] == "{":
                        depth += 1
                    elif text[p] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    p += 1
                val = text[start + 1:p]
                p += 1
            else:
                m2 = re.compile(r"[^,\s}]+").match(text, p)
                val = m2.group(0) if m2 else ""
                p = m2.end() if m2 else p
            fields[name] = val.strip()
        entries[key] = fields
        depth = 0
        while j < n:
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    j += 1
                    break
            j += 1
        i = j
    return entries


def _dated_desc(items, date_key):
    """稳定倒序：按 date_key 降序；缺值沉底。CV 各节按学术惯例最近在上（docs/update-workflow.md §5）。"""
    def key(it):
        if not isinstance(it, dict):
            return ""
        v = it.get(date_key)
        return str(v) if v else ""
    return sorted(items, key=key, reverse=True)


def _pub_sort_key(p, bib):
    """论文排序键：优先 bib 的 date（YYYY-MM-DD），否则年份默认 01-01。"""
    if isinstance(p, dict) and p.get("bib_key"):
        f = bib.get(p["bib_key"]) or {}
        if f.get("date"):
            return f["date"]
    year = p.get("year") if isinstance(p, dict) else ""
    return (str(year) + "-01-01") if year else ""


def bold_name(authors):
    """Bold the author's own name in an author list."""
    names = [a.strip() for a in authors if a.strip()]
    if not names:
        return ""
    out = []
    for name in names:
        if re.fullmatch(r"Peng\s+Cheng", name):
            out.append(r"\textbf{" + latex_escape(name) + "}")
        else:
            out.append(latex_escape(name))
    return ", ".join(out)


def fmt_pub(pub, bib):
    """Format one publication entry as a LaTeX line."""
    key = pub.get("bib_key")
    f = bib.get(key) or {}
    authors = pub.get("authors") or []
    if f.get("author"):
        authors = [a.strip() for a in f["author"].split(" and ")]
    year = pub.get("year") or f.get("year") or ""
    title = pub.get("name") or f.get("title") or ""
    venue = pub.get("publisher") or f.get("booktitle") or f.get("journal") or ""
    pages = f.get("pages", "")
    extra = f" {pages}" if pages else ""
    line = f"{bold_name(authors)} ({year}). {latex_escape(title)}. "
    if venue:
        line += r"\textit{" + latex_escape(venue) + "}"
    if extra:
        line += "," + latex_escape(extra)
    line += "."
    return line


def find_latex_engine():
    """Prefer xelatex (UTF-8/CJK-capable), fall back to pdflatex."""
    candidates = [
        os.environ.get("LATEX_ENGINE", ""),
        shutil.which("xelatex") or "",
        "/Library/TeX/texbin/xelatex",
        "/usr/local/texlive/2026/bin/universal-darwin/xelatex",
        shutil.which("pdflatex") or "",
        "/Library/TeX/texbin/pdflatex",
        "/usr/local/texlive/2026/bin/universal-darwin/pdflatex",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    return None


# --------------------------------------------------------------------------
# CV rendering
# --------------------------------------------------------------------------

MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _fmt_date(value):
    """'2026-11' -> 'November 2026' (as in the reference CV); leaves 'Present' etc. alone."""
    s = str(value or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})", s)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{MONTH_NAMES[int(m.group(2)) - 1]} {m.group(1)}"
    return s


def _fmt_date_range(start, end):
    return " – ".join(x for x in [_fmt_date(start), _fmt_date(end)] if x)


def _join_parts(parts, sep=" • "):
    """Join only the parts that exist, so dropping a field never leaves a stray separator."""
    return sep.join(p for p in parts if p)


COUNTRY_NAMES = {
    "CN": "China",
    "QA": "Qatar",
    "AE": "United Arab Emirates",
    "US": "United States",
    "GB": "United Kingdom",
    "IE": "Ireland",
    "DE": "Germany",
    "FR": "France",
    "NL": "Netherlands",
    "CH": "Switzerland",
    "SG": "Singapore",
    "HK": "Hong Kong",
    "TW": "Taiwan",
    "JP": "Japan",
    "KR": "Korea",
    "AU": "Australia",
    "CA": "Canada",
}


def _location_line(loc):
    """City, region, country — country code mapped to a name and dropped when it repeats the region.

    e.g. {Doha, Qatar, QA} -> "Doha, Qatar"; {Hangzhou, Zhejiang, CN} -> "Hangzhou, Zhejiang, China".
    """
    code = (loc.get("countryCode") or "").strip()
    country = COUNTRY_NAMES.get(code.upper(), code)
    region = (loc.get("region") or "").strip()
    parts = [loc.get("city", ""), region]
    if country and country.lower() != region.lower():
        parts.append(country)
    return ", ".join(p for p in parts if p)


def render(cv, bib, show_funding=False, show_patents=True):
    L = [TEX_PREAMBLE]

    b = cv.get("basics", {})
    loc = b.get("location", {})
    L.append(r"\begin{center}")
    L.append(r"\cvname{" + latex_escape(str(b.get("name", "")).upper()) + r"}")
    L.append(r"\\[1pt]")
    contact = _join_parts([
        b.get("email", ""),
        b.get("phone", ""),
        b.get("website", ""),
        _location_line(loc),
    ])
    L.append(r"\cvcontact{" + latex_escape(contact) + r"}")
    if b.get("summary"):
        L.append(r"\\[1pt]")
        L.append(r"\cvcontact{" + latex_escape(b["summary"]) + r"}")
    L.append(r"\end{center}")

    def section(title):
        # Headings are uppercase in the reference CV; the source string stays title
        # case so check_consistency can still find the literal \section*{...}.
        L.append(r"\section*{" + latex_escape(title).upper() + r"}")

    def itemize(items):
        if not items:
            return
        L.append(r"\begin{itemize}[leftmargin=1.5em,itemsep=1pt,topsep=1pt,parsep=0pt]")
        for it in items:
            L.append(r"\item " + latex_escape(it))
        L.append(r"\end{itemize}")

    # Professional Experience
    section("Professional Experience")
    work = _dated_desc(cv.get("work", []), "startDate")
    for i, w in enumerate(work):
        dates = _fmt_date_range(w.get("startDate", ""), w.get("endDate", ""))
        head = latex_escape(w.get("position", ""))
        if w.get("organization"):
            head += ", " + latex_escape(w.get("organization", ""))
        lines = [r"\textbf{" + head + r"}"]
        if dates:
            lines.append(r"\textit{" + latex_escape(dates) + r"}")
        if w.get("summary"):
            lines.append(latex_escape(w["summary"]))
        L.append(r"\\".join(lines))
        itemize(w.get("highlights", []))
        if i < len(work) - 1:
            L.append(r"\entryrule")

    # Education
    section("Education")
    edu = _dated_desc(cv.get("education", []), "startDate")
    for i, e in enumerate(edu):
        dates = _fmt_date_range(e.get("startDate", ""), e.get("endDate", ""))
        degree = e.get("degree", "")
        major = e.get("major", "")
        inst = e.get("institution", "")
        loc = e.get("location", "")
        head = latex_escape(degree) + (r", " + latex_escape(inst) if inst else "")
        lines = [r"\textbf{" + head + r"}"]
        if dates:
            lines.append(r"\textit{" + latex_escape(dates) + r"}")
        details = e.get("details", "")
        bullets = []
        if details:
            # Split "School ... . Thesis: ... . Supervisors: ..." into a lead line and bullets.
            chunks = re.split(r"(?<=\.)\s+(?=(?:Thesis|Supervisor|Supervisors):)", details)
            lead = chunks[0].rstrip(".")
            if lead:
                lines.append(latex_escape(lead))
            bullets = chunks[1:]
        if major:
            bullets = ["Major: " + major] + bullets
        L.append(r"\\".join(lines))
        itemize(bullets)
        if i < len(edu) - 1:
            L.append(r"\entryrule")

    # Research Projects (amounts only with --funding; no cross-currency total)
    section("Research Projects")
    by_org = {}
    for p in cv.get("projects", []):
        if "Total Research Funding" in p.get("name", ""):
            continue
        by_org.setdefault(p.get("organization", "Other"), []).append(p)
    for org, plist in by_org.items():
        L.append(r"\textbf{" + latex_escape(org) + r"}")
        L.append(r"\begin{itemize}[leftmargin=1.5em,itemsep=1pt,topsep=1pt,parsep=0pt]")
        for p in plist:
            role = p.get("role", "")
            years = " – ".join(x for x in [_fmt_date(p.get("startDate", "")),
                                           _fmt_date(p.get("endDate", ""))] if x)
            line = ""
            if role:
                line += latex_escape(role) + ": "
            line += "``" + latex_escape(p.get("name", "")) + "''"
            if years:
                line += ", " + latex_escape(years)
            if show_funding and p.get("summary"):
                line += " (" + latex_escape(p["summary"]) + ")"
            L.append(r"\item " + line)
        L.append(r"\end{itemize}")

    # Publications
    section("Publications")
    groups = [
        ("Representative Publications", "representative"),
        ("Other Publications (Reverse Chronological Order)", "other"),
        ("Preprints / Under Review", "preprint"),
        ("Thesis", "thesis"),
    ]
    for heading, g in groups:
        items = sorted(
            (p for p in cv.get("publications", []) if p.get("group") == g),
            key=lambda p: _pub_sort_key(p, bib), reverse=True,
        )
        if not items:
            continue
        L.append(r"\textbf{" + latex_escape(heading) + r"}")
        L.append(r"\begin{itemize}[leftmargin=1.5em,itemsep=1pt,topsep=1pt,parsep=0pt]")
        for p in items:
            L.append(r"\item " + fmt_pub(p, bib))
        L.append(r"\end{itemize}")

    # Supervision
    if cv.get("supervision"):
        section("Student Supervision and Mentorship")
        itemize(cv["supervision"])

    # Honors & Awards
    if cv.get("awards"):
        section("Honors & Awards")
        L.append(r"\begin{itemize}[leftmargin=1.5em,itemsep=1pt,topsep=1pt,parsep=0pt]")
        for a in _dated_desc(cv["awards"], "date"):
            parts = []
            if a.get("title"):
                parts.append(r"\textbf{" + latex_escape(a["title"]) + r"}")
            if a.get("event"):
                parts.append(latex_escape(a["event"]))
            if a.get("date"):
                parts.append(f"({latex_escape(a['date'])})")
            if a.get("role"):
                parts.append(latex_escape(a["role"]))
            if a.get("summary"):
                parts.append(latex_escape(a["summary"]))
            L.append(r"\item " + " | ".join(parts))
        L.append(r"\end{itemize}")

    # Academic Services（service 节为对象数组：date 块按 date_sort 倒序后 join 一行显示；
    # journal_reviewer 保留两组标签，无日期）
    sv = cv.get("service", {})
    if any(sv.values()):
        section("Academic Services")
        blocks = [
            ("Journal Editorial Roles", sv.get("editorial", []), "date"),
            ("Conference Program Committees", sv.get("program_committees", []), "date"),
            ("Conference Reviewer", sv.get("conference_reviewer", []), "date"),
            ("Journal Reviewer Roles", sv.get("journal_reviewer", []), "groups"),
            ("Reviewer Recognition", sv.get("recognition", []), "date"),
        ]
        for heading, items, kind in blocks:
            if not items:
                continue
            L.append(r"\textbf{" + latex_escape(heading) + r"}")
            if kind == "groups":
                lines = [f"{g.get('group','')}: " + ", ".join(
                    it.get("name", "") for it in g.get("items", [])) for g in items]
            else:
                lines = [", ".join(it.get("name", "") for it in _dated_desc(items, "date_sort"))]
            itemize(lines)

    # Granted Patents (granted patents are public info; included by default,
    # disable with --no-patents)
    if show_patents and PATENTS_YML.exists():
        try:
            import yaml
            data = yaml.safe_load(PATENTS_YML.read_text(encoding="utf-8")) or {}
            granted = _dated_desc(
                [p for p in data.get("patents", []) if p.get("status") == "granted"],
                "grant_date",
            )
        except Exception:
            granted = []
        if granted:
            section("Granted Patents")
            L.append(r"\begin{itemize}[leftmargin=1.5em,itemsep=1pt,topsep=1pt,parsep=0pt]")
            for p in granted:
                bits = [p.get("title_en") or p.get("title", "")]
                if p.get("number"):
                    bits.append("Patent No. " + p["number"])
                if p.get("grant_number"):
                    bits.append(p["grant_number"])
                if p.get("grant_date"):
                    bits.append("Granted: " + p["grant_date"])
                if p.get("rank"):
                    bits.append("Rank " + p["rank"])
                L.append(r"\item " + latex_escape(", ".join(bits)))
            L.append(r"\end{itemize}")

    # Other Academic Activities
    if cv.get("activities"):
        section("Other Academic Activities")
        itemize(cv["activities"])

    # Impacts
    imp = cv.get("impacts", {})
    if imp.get("industry") or imp.get("media"):
        section("Impacts")
        if imp.get("industry"):
            L.append(r"\textbf{Industry Contributions}")
            itemize(imp["industry"])
        if imp.get("media"):
            L.append(r"\textbf{Media Recognition}")
            itemize(imp["media"])

    # Google Scholar link (as in the original CV footer)
    scholar = next((p.get("url", "") for p in b.get("profiles", [])
                    if p.get("network", "").lower() == "google scholar"), "")
    if scholar:
        section("Google Scholar")
        L.append(r"\url{" + latex_escape(scholar) + r"}")

    L.append(TEX_END)
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cv", default=str(DEFAULT_CV))
    ap.add_argument("--bib", default=str(DEFAULT_BIB))
    ap.add_argument("--out", default=str(ROOT / "build" / "CV_Peng_Cheng.pdf"),
                    help="output PDF (default: <repo>/build/CV_Peng_Cheng.pdf)")
    ap.add_argument("--tex-out", default="", help="write the .tex to this path")
    ap.add_argument("--dry-run", action="store_true", help="only write/print the .tex, do not compile")
    ap.add_argument("--keep-tex", action="store_true", help="keep the .tex next to the output PDF")
    ap.add_argument("--funding", action="store_true",
                    help="show per-project funding amounts (from cv.json summaries; default: hidden)")
    ap.add_argument("--no-patents", action="store_true",
                    help="omit the Granted Patents section (granted patents are included by default)")
    args = ap.parse_args()

    cv = json.loads(Path(args.cv).read_text(encoding="utf-8"))
    bib = parse_bib(args.bib)
    tex = render(cv, bib, show_funding=args.funding, show_patents=not args.no_patents)

    if args.tex_out:
        Path(args.tex_out).write_text(tex, encoding="utf-8")
        print(f"[tex] {args.tex_out}")

    if args.dry_run:
        print(tex)
        print("[dry-run] 未编译。去掉 --dry-run 编译 PDF。")
        return

    engine = find_latex_engine()
    if not engine:
        print("[error] 未找到 xelatex/pdflatex（可设 LATEX_ENGINE 环境变量或安装 MacTeX）", file=sys.stderr)
        sys.exit(1)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tex_path = Path(tmp) / "cv.tex"
        tex_path.write_text(tex, encoding="utf-8")
        proc = subprocess.run(
            [engine, "-interaction=nonstopmode", "-halt-on-error", "cv.tex"],
            cwd=tmp, capture_output=True, text=True,
        )
        pdf = Path(tmp) / "cv.pdf"
        if not pdf.exists():
            print(proc.stdout[-2000:], file=sys.stderr)
            print("[error] LaTeX 编译失败", file=sys.stderr)
            sys.exit(1)
        shutil.copy(pdf, out)
    print(f"[pdf] {out} ({out.stat().st_size} bytes)")

    if args.keep_tex:
        keep = out.with_suffix(".tex")
        keep.write_text(tex, encoding="utf-8")
        print(f"[tex] {keep}")


if __name__ == "__main__":
    main()
