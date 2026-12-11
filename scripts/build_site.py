#!/usr/bin/env python3
"""データ → HP。content/*.yaml と templates/ から静的サイトを _site/ に出力します。

使い方:
    python scripts/build_site.py                 # ルート直下に置く場合（https://<user>.github.io/）
    python scripts/build_site.py --base-url /homepage/   # プロジェクトサイト（/<repo>/ 配下）
    python scripts/build_site.py --out _site --cv path/to/cv.pdf

CV は --cv で指定した PDF を _site/cv.pdf にコピーします。省略時は
cv/build/cv.pdf（build_cv.py の出力）→ assets/cv/cv.pdf の順に探します。
"""
from __future__ import annotations

import argparse
import html
import shutil
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (LANGS, ROOT, YM, DataError, die, index, inline_html, join_authors,  # noqa: E402
                    load_all, localize, period, plain, ym)

ASSETS = ROOT / "assets"
TEMPLATES = ROOT / "templates"

FONTS_SRC = ROOT / "fonts"

# 業績の区分の表示順（見出しの文言は site.yaml の labels.pub_sections）
PUB_SECTIONS = ["journal", "international", "domestic", "invited", "misc", "other"]

# 言語ごとの出力先（base URL からの相対）
LANG_PREFIX = {"en": "", "ja": "ja/"}

# ページ（出力パス, テンプレート, ページ名）。パスは各言語の基点からの相対
PAGES = [
    ("", "home.html", "home"),
    ("1/", "home.html", "home1"),
    ("2/", "profile.html", "profile"),
    ("3/", "projects.html", "projects"),
    ("4/", "publications.html", "publications"),
]
TITLE_KEY = {"home": "home", "home1": "home", "profile": "profile", "projects": "projects",
             "publications": "publications", "notfound": "home"}


# --------------------------------------------------------------------------
# 業績の HP 表記
# --------------------------------------------------------------------------
def hp_authors(names, me, use_and):
    parts = []
    for n in names:
        bare = n.rstrip("*")
        esc = html.escape(n, quote=False)
        parts.append(f"<u>{html.escape(bare, quote=False)}</u>{n[len(bare):]}" if bare in me else esc)
    return join_authors(parts, use_and)


def hp_citation(p, site):
    if p["kind"] == "other":
        text = html.escape(p["text"], quote=False)
        return Markup(f'<a href="{html.escape(p["url"])}" target="_blank" rel="noopener">{text}</a>'
                      if p.get("url") else text)
    fmt = site["citation_formats"][p["kind"]]
    use_and = p.get("hp_and", p["kind"] != "domestic")
    vals = {
        "authors": hp_authors(p["authors"], set(site["me"]), use_and),
        "title": html.escape(p["title"], quote=False),
        "venue": html.escape(p["venue"], quote=False),
        "details": html.escape(p.get("details", ""), quote=False),
        "date": YM(p["date"]).dotted(),
    }
    out = html.escape(fmt, quote=False)
    for k, v in vals.items():
        out = out.replace("{" + k + "}", v)
    if p.get("url") and p.get("hp_link", p["kind"] == "journal"):
        out += f' [<a href="{html.escape(p["url"])}" target="_blank" rel="noopener">link</a>]'
    return Markup(out)


def pub_sections(data):
    site = data["site"]
    out = []
    labels = site["labels"]["pub_sections"]
    for kind in PUB_SECTIONS:
        items = [p for p in data["publications"] if p["kind"] == kind and p.get("hp", True)]
        if items:
            out.append({"kind": kind, "label": labels[kind],
                        "items": [{"id": p["id"], "html": hp_citation(p, site)} for p in items]})
    return out


# --------------------------------------------------------------------------
# 受賞・助成・経歴
# --------------------------------------------------------------------------
def awards(data, lang="en"):
    pubs = index(data["publications"])
    out = []
    for a in data["awards"]:
        if a.get("hp", True) is False:
            continue
        d = YM(a["date"])
        body = a.get("hp_body")
        if body is None and a.get("paper"):
            p = pubs[a["paper"]]
            body = f'{join_authors(p["authors"])}, “{p["title"]},” {p["venue"]}, {d.year}.'
        when = f'（{d.ja()}）' if lang == "ja" else f' ({YM.long(d).replace(" ", ", ")})'
        out.append({"id": a["id"], "heading": a["title"] + when,
                    "body": Markup(inline_html(body or ""))})
    return out


def grants(data, lang="en"):
    fmt = "ja" if lang == "ja" else "long"
    out = []
    for g in data["grants"]:
        if g.get("hp", True) is False:
            continue
        lines = []
        own = period(g.get("start"), g.get("end"), fmt)
        for pr in g.get("projects", []) or []:
            label = f'“{pr["title"]}”' + (f', {pr["number"]}' if pr.get("number") else "")
            if pr.get("start"):
                label += f', {g["org"]}, ({pr["role"] + ", " if pr.get("role") else ""}{period(pr["start"], pr.get("end"), fmt)})'
            lines.append({"text": label, "url": pr.get("url")})
        if not any((pr.get("start") for pr in g.get("projects", []) or [])):
            lines.append({"text": f'{g["org"]}, ({own})' if own else g["org"], "url": None})
        out.append({"id": g["id"], "name": g["name"], "lines": lines})
    return out


def experience(data, lang="en"):
    fmt = "ja" if lang == "ja" else "abbr"
    return [{"period": period(e["start"], e.get("end"), fmt), "label": e["label"]}
            for e in data["experience"] if e.get("hp", True)]


def news(data):
    items = [{"date": YM(n["date"]).dotted(), "html": Markup(inline_html(n["text"]))}
             for n in data["news"]["items"]]
    k = data["news"].get("initial_count", 7)
    return items[:k], items[k:]


# --------------------------------------------------------------------------
# 画像
# --------------------------------------------------------------------------
def image(spec, base):
    """assets 内の画像。無ければ同じ比率の仮枠を出す。"""
    if not spec:
        return None
    src = spec["src"]
    exists = (ASSETS / src).exists()
    return {"url": f"{base}assets/{src}", "w": spec["w"], "h": spec["h"], "exists": exists,
            "path": f"assets/{src}", "border": spec.get("border", False), "alt": spec.get("alt", "")}


def projects(data, base):
    site = data["site"]
    me = set(site["me"])
    items = []
    for pr in data["projects"]["items"]:
        items.append({
            "id": pr["id"],
            "title": pr["title"],
            "authors": Markup(", ".join(
                f"<u>{html.escape(a)}</u>" if a in me else html.escape(a) for a in pr["authors"])),
            "venue": Markup(inline_html(pr["venue"])),
            "links": pr.get("links", []),
            "image": image(pr.get("image"), base),
            "description": pr["description"],
            "carousel": {**pr["carousel"], "image": image(pr["carousel"]["image"], base)},
        })
    by_id = {p["id"]: p for p in items}
    carousel = [by_id[i] for i in data["projects"].get("carousel_order", [])]
    return items, carousel


# --------------------------------------------------------------------------
# 日本語フォント（Zen Kaku Gothic New）: ページで使う文字だけに絞った woff2 を作る
# フォントを替えるときは、ここと assets/css/site.css の @font-face・--lato などを書き換えます
# --------------------------------------------------------------------------
JA_FONTS = [  # (fonts/ 内の元ファイル, 出力名, weight)
    ("zen-kaku-gothic-new/ZenKakuGothicNew-Regular.ttf", "zen-kaku-gothic-new-400.woff2", 400),
    ("zen-kaku-gothic-new/ZenKakuGothicNew-Bold.ttf", "zen-kaku-gothic-new-700.woff2", 700),
]


def subset_fonts(texts, out_dir: Path):
    """texts に現れる ASCII 以外の文字だけを収めた woff2 を out_dir に書く。書いたファイルを返す。"""
    try:
        from fontTools import subset as ft_subset
        import brotli  # noqa: F401  woff2 の圧縮に必要
    except ImportError:
        print("警告: fonttools / brotli が無いため日本語フォントを作れません（端末のフォントで表示されます）。"
              " pip install -r requirements.txt を実行してください", file=sys.stderr)
        return []
    chars = sorted({c for t in texts for c in t if ord(c) > 0x7E and not c.isspace()})
    # 後から少し文章を直しても崩れにくいよう、よく使う記号・かな・数字類を足しておく
    extra = "、。，．・「」『』（）［］【】〜ー－：；！？…‥〈〉《》“”‘’　"
    extra += "".join(chr(c) for c in range(0x3041, 0x3097))  # ひらがな
    extra += "".join(chr(c) for c in range(0x30A1, 0x30FB))  # カタカナ
    extra += "".join(chr(c) for c in range(0xFF01, 0xFF5F))  # 全角英数・記号
    text = "".join(sorted(set(chars) | set(extra)))
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for src, name, _w in JA_FONTS:
        src_path = FONTS_SRC / src
        if not src_path.exists():
            print(f"警告: フォントがありません: {src_path.relative_to(ROOT)}", file=sys.stderr)
            continue
        opts = ft_subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["*"]
        opts.name_IDs = ["*"]
        opts.notdef_outline = True
        font = ft_subset.load_font(str(src_path), opts)
        sub = ft_subset.Subsetter(opts)
        sub.populate(text=text)
        sub.subset(font)
        dst = out_dir / name
        ft_subset.save_font(font, str(dst), opts)
        written.append(dst)
    if written:
        kb = sum(f.stat().st_size for f in written) / 1024
        print(f"日本語フォント: {len(text)} 文字に絞って作成（計 {kb:.0f} KB）")
    return written


# --------------------------------------------------------------------------
def make_env():
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True,
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters["inline"] = lambda s: Markup(inline_html(s))
    env.filters["plain"] = plain
    return env


def context(data, lang, base):
    """言語ごとのテンプレート変数。"""
    data = localize(data, lang)
    site = data["site"]
    if lang == "ja":  # 日本語の文章は改行で区切って書いても、つなげて1段落にする
        site["introduction"] = "".join(l.strip() for l in site["introduction"].splitlines())
    first_news, more_news = news(data)
    proj, carousel = projects(data, base)
    return {
        "lang": lang,
        "base": base,                       # 画像・CSS・cv.pdf など言語共通のもの
        "root": base + LANG_PREFIX[lang],   # この言語のページの基点
        "langs": [{"code": l, "label": l.upper(), "root": base + LANG_PREFIX[l]} for l in ("ja", "en")],  # 表示順 JA / EN
        "site": site,
        "ui": site["labels"],
        "home_photo": image(site["images"]["home_photo"], base),
        "profile_photo": image(site["images"]["profile_photo"], base),
        "photos": image(site["images"]["photos"], base),
        "news_first": first_news,
        "news_more": more_news,
        "projects": proj,
        "carousel": carousel,
        "pub_sections": pub_sections(data),
        "awards": awards(data, lang),
        "grants": grants(data, lang),
        "experience": experience(data, lang),
    }


def build(out: Path, base: str, cv_pdf: Path | None):
    try:
        data = load_all()
    except DataError as e:
        die(str(e))
    if not base.endswith("/"):
        base += "/"

    env = make_env()
    out.mkdir(parents=True, exist_ok=True)
    before = {f for f in out.rglob("*") if f.is_file()}
    written = set()
    rendered = []

    def write(rel, text):
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written.add(target)
        rendered.append(text)

    for lang in LANGS:
        ctx = context(data, lang, base)
        site = ctx["site"]
        for path, tpl, page in PAGES:
            html_text = env.get_template(tpl).render(**ctx, page=page, page_path=path,
                                                     title=site["page_titles"][TITLE_KEY[page]])
            write(LANG_PREFIX[lang] + path + "index.html", html_text)
        if lang == "en":
            ctx_en = ctx
    # 404 は1つだけ（GitHub Pages はサイト直下の 404.html を使う）。両言語のトップへのリンクを出す
    write("404.html", env.get_template("notfound.html").render(
        **ctx_en, page="notfound", page_path="", title=ctx_en["site"]["page_titles"]["home"],
        ja_ui=localize(data, "ja")["site"]["labels"]))

    for src in ASSETS.rglob("*"):
        rel = src.relative_to(ASSETS)
        if src.is_dir() or rel.parts[0] == "cv" or any(p.startswith(".") for p in rel.parts) or src.name == "SOURCES.yaml":
            continue
        dst = out / "assets" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        written.add(dst)
    (out / ".nojekyll").write_text("")
    written.add(out / ".nojekyll")

    # 日本語フォント（全ページで使う文字だけ）
    written.update(subset_fonts(rendered, out / "assets" / "fonts"))

    # CV（固定パス cv.pdf）
    candidates = [cv_pdf] if cv_pdf else [ROOT / "cv" / "build" / "cv.pdf", ASSETS / "cv" / "cv.pdf"]
    for c in candidates:
        if c and Path(c).exists():
            shutil.copyfile(c, out / "cv.pdf")
            written.add(out / "cv.pdf")
            print(f"cv.pdf ← {Path(c).relative_to(ROOT) if Path(c).is_relative_to(ROOT) else c}")
            break
    else:
        print("警告: CV の PDF が見つからないため cv.pdf は出力していません", file=sys.stderr)

    # 前回のビルドで作られ、今回は不要になったファイルを削除（削除できない環境では残す）
    for stale in before - written:
        try:
            stale.unlink()
        except OSError:
            print(f"注意: 古いファイルを削除できませんでした: {stale}", file=sys.stderr)

    proj = ctx_en["projects"]
    missing = sorted({i["path"] for i in [ctx_en["home_photo"], ctx_en["profile_photo"], ctx_en["photos"]]
                      + [p["image"] for p in proj] + [p["carousel"]["image"] for p in proj]
                      if i and not i["exists"]})
    for m in missing:
        print(f"画像未提供（仮枠を表示）: {m}", file=sys.stderr)
    print(f"出力しました: {out}  (base URL = {base}、英語版 {base} / 日本語版 {base}ja/)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "_site"))
    ap.add_argument("--base-url", default="/", help="サイトの基点（例: / または /homepage/）")
    ap.add_argument("--cv", default=None, help="cv.pdf として配置する PDF")
    a = ap.parse_args()
    build(Path(a.out), a.base_url, Path(a.cv) if a.cv else None)


if __name__ == "__main__":
    main()
