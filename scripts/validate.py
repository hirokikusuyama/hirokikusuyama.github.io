#!/usr/bin/env python3
"""データと生成物の検証。GitHub Actions でもビルド前後に実行します。

    python scripts/validate.py                 # content/*.yaml の検証のみ
    python scripts/validate.py --site _site    # 生成した HTML の内部リンク・画像も確認
    python scripts/validate.py --site _site --links review/links.md   # 外部リンク一覧を書き出す

確認すること:
  - id の重複、参照切れ（受賞→論文、News→受賞/論文/助成、Projects→論文）、日付の形式
  - 生成 HTML 内の内部リンク・画像・CSS・JS が _site 内に存在すること
  - 外部リンクについて「同じ表示名で別URL」「別の表示名で同じURL」を指摘（--links）
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DataError, load_all  # noqa: E402


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []  # (tag, attr, url, text)
        self._a = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "a" and d.get("href"):
            self._a = (d["href"], d.get("aria-label"))
            self._text = []
        for attr in ("src", "href"):
            if attr in d and tag in ("img", "script", "link"):
                self.refs.append((tag, attr, d[attr], ""))

    def handle_data(self, data):
        if self._a is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            text = " ".join("".join(self._text).split()) or (self._a[1] or "(アイコン)")
            self.refs.append(("a", "href", self._a[0], text))
            self._a = None


def check_site(site: Path, base: str):
    problems, external = [], []
    for page in sorted(site.rglob("*.html")):
        rel_page = "/" + page.relative_to(site).as_posix()
        page_url = base.rstrip("/") + rel_page
        p = Links()
        p.feed(page.read_text(encoding="utf-8"))
        for tag, attr, url, text in p.refs:
            if url.startswith(("http://", "https://")):
                external.append((rel_page, text, url))
                continue
            if url.startswith(("#", "mailto:")):
                continue
            path = urlsplit(urljoin(page_url, url)).path
            if not path.startswith(base):
                problems.append(f"{rel_page}: 基点の外を指しています: {url}")
                continue
            target = site / path[len(base):]
            if path.endswith("/"):
                target = target / "index.html"
            if not target.exists():
                problems.append(f"{rel_page}: 見つかりません: {url}")
    return problems, external


def links_report(external, out: Path):
    by_url, by_text = defaultdict(set), defaultdict(set)
    seen = {}
    for page, text, url in external:
        lang = "日本語版" if page.startswith("/ja/") else "英語版"  # 表示名の食い違いは同じ言語の中だけで比べる
        by_url[(lang, url)].add(text)
        by_text[(lang, text)].add(url)
        seen.setdefault((text, url), set()).add(page)
    lines = ["# 外部リンク一覧（自動生成）", "",
             "`python scripts/validate.py --site _site --links review/links.md` で更新します。", ""]
    warn = []
    for (lang, text), urls in by_text.items():
        if len(urls) > 1 and text not in ("link", "(アイコン)"):
            warn.append(f"- {lang}・同じ表示名で別のURL: **{text}** → " + " / ".join(sorted(urls)))
    for (lang, url), texts in by_url.items():
        texts = {t for t in texts if t not in ("link",)}
        if len(texts) > 1:
            warn.append(f"- {lang}・別の表示名で同じURL: {url} ← " + " / ".join(f"「{t}」" for t in sorted(texts)))
    lines += ["## 要確認", ""] + (warn or ["（なし）"]) + ["", "## 一覧", "", "| 表示 | URL | ページ |", "|---|---|---|"]
    for (text, url), pages in sorted(seen.items(), key=lambda x: (sorted(x[1])[0], x[0][0])):
        lines.append(f"| {text.replace('|', '/')} | {url} | {', '.join(sorted(pages))} |")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return warn


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", default=None)
    ap.add_argument("--base-url", default="/")
    ap.add_argument("--links", default=None)
    a = ap.parse_args()
    try:
        load_all()
    except DataError as e:
        print(e, file=sys.stderr)
        sys.exit(1)
    print("データ: OK")
    if not a.site:
        return
    base = a.base_url if a.base_url.endswith("/") else a.base_url + "/"
    problems, external = check_site(Path(a.site), base)
    for pr in problems:
        print("NG", pr, file=sys.stderr)
    print(f"生成物: 内部リンク {'OK' if not problems else str(len(problems)) + ' 件の問題'}、外部リンク {len(external)} 件")
    if a.links:
        warn = links_report(external, Path(a.links))
        print(f"外部リンク一覧: {a.links}（要確認 {len(warn)} 件）")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
