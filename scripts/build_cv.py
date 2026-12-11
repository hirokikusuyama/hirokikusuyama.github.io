#!/usr/bin/env python3
"""データ → CV（通常版）。HP と単独で実行できます。

cv/main.tex は Overleaf で編集していた通常版 CV（RenderCV 由来の LaTeX）を引き継いだものです。
Education / Working Experience / Publications / Awards / Grants の5節だけを
content/*.yaml から cv/generated/*.tex に書き出し、main.tex がそれを \\input します。
Statement・Certifications・Skills・ヘッダーなどは main.tex を直接編集してください。

    python scripts/build_cv.py                 # .tex を生成し、pdflatex があれば cv/build/cv.pdf まで作る
    python scripts/build_cv.py --tex-only      # .tex の生成のみ（TeX の無い PC 向け。PDF は GitHub Actions で作成）
    python scripts/build_cv.py --updated "December 2026"   # 右上の「Last updated in …」を指定（既定は今月）

コンパイラは pdfLaTeX（現行 PDF と同じ pdfTeX）。必要な TeX パッケージは README を参照。
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import MONTHS, ROOT, YM, DataError, die, index, load_all  # noqa: E402

CV = ROOT / "cv"
GEN = CV / "generated"
BUILD = CV / "build"

PUB_SUBSECTIONS = [
    ("journal", "Journal paper"),
    ("international", "International conference"),
    ("domestic", "Domestic conference"),
    ("invited", "Invited talk"),
    ("misc", "Miscellaneous"),
]

# --------------------------------------------------------------------------
# LaTeX への変換
# --------------------------------------------------------------------------
_ESC = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "%": r"\%",
        "#": r"\#", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
        "×": r"$\times$", "|": r"$|$"}
_CJK = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]")


def tex(s, where=""):
    """プレーンテキスト（**太字** 可）を LaTeX にする。"""
    if s is None:
        return ""
    s = str(s)
    if _CJK.search(s):
        raise DataError(f"CV（pdfLaTeX）に日本語は使えません: {where}: {s}\n"
                        "  → content の cv: に英語の title / venue / authors を書いてください")
    out = "".join(_ESC.get(ch, ch) for ch in s)
    return re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", out)


def cvdate(v):
    return YM(v).cv()


def cvperiod(start, end):
    s = YM(start).cv()
    if end is None:
        return s
    e = YM(end)
    if not e.present and e.key == YM(start).key:
        return s
    return f"{s} – {e.cv()}"


def authors_tex(names, me, *, bold_me):
    parts = []
    for n in names:
        bare = n.rstrip("*")
        if bare in me:
            inner = rf"\uline{{{tex(bare)}}}" + n[len(bare):]
            parts.append(rf"\mbox{{\textbf{{{inner}}}}}" if bold_me else rf"\mbox{{{inner}}}")
        else:
            parts.append(rf"\mbox{{{tex(n)}}}")
    return ", ".join(parts)


def _cv(item):
    c = item.get("cv", {})
    return None if c is False else (c or {})


def _ordered(items, order, what):
    if not order:
        return items
    by = {x["id"]: x for x in items}
    missing = [i for i in order if i not in by]
    if missing:
        raise DataError(f"{what}.yaml の cv_order に存在しない id があります: {missing}")
    rest = [x for x in items if x["id"] not in order]
    return [by[i] for i in order] + rest


# --------------------------------------------------------------------------
# 各節
# --------------------------------------------------------------------------
def education(data):
    blocks = []
    for e in data["experience"]:
        c = _cv(e)
        if not c or c.get("section") != "education":
            continue
        hl = "\n".join(rf"            \item {tex(h, e['id'])}" for h in c.get("highlights", []))
        blocks.append(
            "    \\Needspace{5\\baselineskip}\n"
            "    \\begin{twocolentry}{\n"
            f"    \\textit{{{cvperiod(e['start'], c.get('end', e.get('end')))}}}}}\n"
            f"        \\textbf{{{tex(c['institution'])}}}\n\n"
            f"        \\textit{{{tex(c['degree'])}}}\n"
            "        \\vspace{0.10 cm}\n"
            + ("        \\begin{highlights}\n" + hl + "\n        \\end{highlights}\n" if hl else "")
            + "    \\end{twocolentry}\n")
    return "\n    \\vspace{0.20 cm}\n\n".join(blocks)


def experience(data):
    rows = [e for e in data["experience"] if _cv(e) and _cv(e).get("section") == "work"]
    rows.sort(key=lambda e: YM(e["start"]).key, reverse=True)  # 同じ開始月は記載順
    blocks = []
    for e in rows:
        c = _cv(e)
        summary = ("\n        \\vspace{0.10 cm}\n\n"
                   f"        {tex(c['summary'], e['id'])}\n") if c.get("summary") else ""
        blocks.append(
            "    \\Needspace{3\\baselineskip}\n"
            "    \\begin{twocolentry}{\n"
            f"    \\textit{{{tex(c.get('location', ''))}}}\n\n"
            f"    \\textit{{{cvperiod(e['start'], c.get('end', e.get('end')))}}}}}\n"
            f"        \\textbf{{{tex(c['position'])}}}\n\n"
            f"        \\textit{{{tex(c['company'])}}}\n"
            + summary +
            "    \\end{twocolentry}\n")
    return "\n    \\vspace{0.2 cm}\n\n".join(blocks)


def publications(data):
    me = set(data["site"]["me"])
    out = ["    \\vspace{0.10 cm}\n"]
    for kind, title in PUB_SUBSECTIONS:
        items = [p for p in data["publications"] if p["kind"] == kind and _cv(p) is not None]
        if not items:
            continue
        out.append(f"    \\Needspace{{5\\baselineskip}}\n    \\subsection{{{title}}}\n")
        blocks = []
        for i, p in enumerate(items, 1):
            c = _cv(p)
            venue = tex(c.get("venue", p.get("venue")), p["id"])
            if c.get("note"):
                venue += " " + tex(c["note"])
            award = (f"\n\n            \\vspace{{0.10 cm}}\n\n            \\textbf{{{tex(c['award'])}}}"
                     if c.get("award") else "")
            doi = "\n        \\vspace{0.10 cm}\n"  # DOI 行が無い項目も元の CV と同じ余白に
            if p.get("doi"):
                d = p["doi"]
                doi = ("\n        \\vspace{0.10 cm}\n\n"
                       "        \\begin{onecolentry}\n"
                       f"            \\href{{https://doi.org/{d}}}{{{tex(d)}}}\n"
                       "        \\end{onecolentry}\n")
            blocks.append(
                "    \\Needspace{5\\baselineskip}\n"
                f"        \\begin{{twocolentry}}{{\\textit{{{cvdate(c.get('date', p['date']))}}}}}\n"
                f"            \\textbf{{{i}. {tex(c.get('title', p['title']), p['id'])}}}\n\n"
                "            \\vspace{0.10 cm}\n\n"
                f"            {authors_tex(c.get('authors', p['authors']), me, bold_me=True)}\n\n"
                "            \\vspace{0.10 cm}\n\n"
                f"            {venue}{award}\n"
                "        \\end{twocolentry}\n" + doi)
        out.append("\n    \\vspace{0.20 cm}\n\n".join(blocks))
        out.append("\n")
    return "\n".join(out)


def awards(data):
    me = set(data["site"]["me"])
    pubs = index(data["publications"])
    items = [a for a in data["awards"] if _cv(a) is not None]
    items = _ordered(items, data.get("awards_cv_order"), "awards")
    blocks = []
    for a in items:
        c = _cv(a)
        paper = pubs.get(a.get("paper")) if a.get("paper") else None
        pc = (_cv(paper) or {}) if paper else {}
        names = c.get("authors") or (pc.get("authors") or paper["authors"] if paper else None)
        desc = c.get("description")
        if desc is None and paper:
            desc = f"Awarded for the exceptional research paper titled “{pc.get('title', paper['title'])}”."
        parts = [f"    \\textbf{{{tex(c.get('title', a['title']), a['id'])}}}"]
        if names:
            parts.append("    " + authors_tex(names, me, bold_me=False))
        if c.get("org"):
            parts.append("    " + tex(c["org"]))
        if desc:
            parts.append("    " + tex(desc, a["id"]))
        blocks.append(
            "    \\Needspace{5\\baselineskip}\n"
            f"    \\begin{{twocolentry}}{{\\textit{{{cvdate(c.get('date', a['date']))}}}}}\n"
            + "\n\n    \\vspace{0.10 cm}\n\n".join(parts) + "\n"
            "    \\end{twocolentry}\n")
    return "\n    \\vspace{0.2 cm}\n\n".join(blocks)


def grants(data):
    items = [g for g in data["grants"] if _cv(g) is not None]
    items = _ordered(items, data.get("grants_cv_order"), "grants")
    blocks = []
    for g in items:
        c = _cv(g)
        projects = g.get("projects", []) or []
        rows = []
        if any(pr.get("start") for pr in projects):
            for k, pr in enumerate(projects):
                pc = pr.get("cv", {}) or {}
                rows.append((k == 0, pr.get("start"), pr.get("end"), pc.get("amount"),
                             pc.get("title", pr["title"])))
        else:
            title = c.get("title")
            if title is None and projects:
                title = projects[0]["title"]
            rows.append((True, g.get("start"), g.get("end"), c.get("amount"), title or None))
        for show_name, start, end, amount, title in rows:
            right = f"    \\textit{{{cvperiod(start, end)}}}" if start else ""
            if amount:
                right += f"\n\n    \\vspace{{0.10 cm}}\n\n    {tex(amount)}"
            parts = []
            if show_name:
                parts.append(f"        \\textbf{{{tex(c.get('name', g['name']))}}}")
            if title:
                parts.append(f"        Title: {tex(title, g['id'])}")
            parts.append("        " + tex(c.get("org", g["org"])))
            blocks.append(
                "    \\Needspace{5\\baselineskip}\n"
                "    \\begin{twocolentry}{\n" + right + "\n    }\n"
                + "\n\n        \\vspace{0.10 cm}\n\n".join(parts) + "\n"
                "    \\end{twocolentry}\n")
    return "\n    \\vspace{0.20 cm}\n\n".join(blocks)


# --------------------------------------------------------------------------
def write_fragments(updated: str):
    data = load_all()
    from common import _load  # cv_order は items 以外のキーなので直接読む
    data["awards_cv_order"] = _load("awards.yaml").get("cv_order")
    data["grants_cv_order"] = _load("grants.yaml").get("cv_order")
    header = "% 自動生成: scripts/build_cv.py（content/*.yaml から）。このファイルは編集しないでください。\n"
    files = {
        "meta.tex": f"\\newcommand{{\\CVLastUpdated}}{{{tex(updated)}}}\n",
        "education.tex": education(data),
        "experience.tex": experience(data),
        "publications.tex": publications(data),
        "awards.tex": awards(data),
        "grants.tex": grants(data),
    }
    GEN.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (GEN / name).write_text(header + body + "\n", encoding="utf-8", newline="\n")
    counts = {k: sum(1 for p in data["publications"] if p["kind"] == k and _cv(p) is not None)
              for k, _ in PUB_SUBSECTIONS}
    print("CV 共通項目を生成:", ", ".join(f"{t} {counts[k]}件" for k, t in PUB_SUBSECTIONS),
          f"/ Awards {sum(1 for a in data['awards'] if _cv(a) is not None)}件")


def compile_pdf(stub_icons: bool) -> Path | None:
    engine = shutil.which("latexmk") or shutil.which("pdflatex")
    if not engine:
        print("pdflatex が見つからないため PDF は作っていません（--tex-only と同じ）。", file=sys.stderr)
        return None
    BUILD.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    if stub_icons:  # アイコン用パッケージが無い環境での確認用（本番には使わない）
        env["TEXINPUTS"] = str(CV / "stubs") + os.pathsep + env.get("TEXINPUTS", "")
    if engine.endswith("latexmk"):
        cmd = [engine, "-pdf", "-interaction=nonstopmode", "-halt-on-error", f"-outdir={BUILD}", "main.tex"]
        runs = [cmd]
    else:
        cmd = [engine, "-interaction=nonstopmode", "-halt-on-error", f"-output-directory={BUILD}", "main.tex"]
        runs = [cmd, cmd]  # LastPage の参照のため2回
    for c in runs:
        r = subprocess.run(c, cwd=CV, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            log = (BUILD / "main.log")
            tail = log.read_text(errors="replace")[-3000:] if log.exists() else r.stdout[-3000:]
            die("LaTeX のコンパイルに失敗しました。\n" + tail)
    pdf = BUILD / "main.pdf"
    target = BUILD / ("cv-preview-stub-icons.pdf" if stub_icons else "cv.pdf")
    shutil.copyfile(pdf, target)
    return target


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tex-only", action="store_true", help=".tex の生成のみ")
    ap.add_argument("--updated", default=None, help='右上の日付（例 "December 2026"。既定は今月）')
    ap.add_argument("--stub-icons", action="store_true",
                    help="fontawesome5 / academicons が無い環境で、アイコンを四角に置き換えて組版だけ確認する")
    a = ap.parse_args()
    today = dt.date.today()
    updated = a.updated or f"{MONTHS[today.month - 1]} {today.year}"
    try:
        write_fragments(updated)
    except DataError as e:
        die(str(e))
    if a.tex_only:
        return
    pdf = compile_pdf(a.stub_icons)
    if pdf:
        print(f"CV を作りました: {pdf.relative_to(ROOT)}"
              + ("（アイコン仮置きの確認用。HP には使われません）" if a.stub_icons else ""))


if __name__ == "__main__":
    main()
