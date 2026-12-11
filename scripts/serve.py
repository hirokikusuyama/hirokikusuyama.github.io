#!/usr/bin/env python3
"""ローカル確認用サーバ。_site/ を基点 URL で配信し、比較ページ review/ も同じ場所に出します。

    python scripts/serve.py                     # http://localhost:8000/
    python scripts/serve.py --base-url /homepage/   # build_site.py と同じ基点で確認
    python scripts/serve.py --port 8080 --host 0.0.0.0   # 同じネットワークのスマートフォンから確認

開くページ:
    試作      http://localhost:8000/
    比較      http://localhost:8000/review/compare.html
"""
from __future__ import annotations

import argparse
import http.server
import posixpath
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def make_handler(site: Path, review: Path, base: str):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            path = urllib.parse.unquote(urllib.parse.urlsplit(path).path)
            if not path.startswith(base):
                return str(site / "__outside_base__")
            rel = path[len(base):]
            root = site
            if rel == "review" or rel.startswith("review/"):
                root, rel = review, rel[len("review"):]
            parts = [p for p in posixpath.normpath("/" + rel).split("/") if p not in ("", ".", "..")]
            target = root.joinpath(*parts)
            if path.endswith("/") or rel == "":
                return str(target) + "/"
            return str(target)

        def send_error(self, code, message=None, explain=None):
            if code == 404 and (site / "404.html").exists():
                body = (site / "404.html").read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().send_error(code, message, explain)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, fmt, *args):
            pass

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=str(ROOT / "_site"))
    ap.add_argument("--base-url", default="/")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    base = a.base_url if a.base_url.endswith("/") else a.base_url + "/"
    site = Path(a.site)
    if not (site / "index.html").exists():
        raise SystemExit("_site がありません。先に python scripts/build_site.py を実行してください。")
    handler = make_handler(site, ROOT / "review", base)
    httpd = http.server.ThreadingHTTPServer((a.host, a.port), handler)
    host = "localhost" if a.host in ("127.0.0.1", "0.0.0.0") else a.host
    print(f"試作: http://{host}:{a.port}{base}")
    print(f"比較: http://{host}:{a.port}{base}review/compare.html")
    print("終了するには Ctrl+C")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
