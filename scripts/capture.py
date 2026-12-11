#!/usr/bin/env python3
"""試作の画面を 390 / 768 / 1440 px で撮影します（比較用・任意）。

必要: pip install playwright && python -m playwright install chromium
（Chrome がインストール済みなら --channel chrome で追加ダウンロード不要）

    python scripts/capture.py                     # _site を一時サーバで配信して撮影
    python scripts/capture.py --out review/prototype --channel chrome
"""
from __future__ import annotations

import argparse
import functools
import http.server
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PAGES = [("home", "1/"), ("profile", "2/"), ("projects", "3/"), ("publications", "4/")]
WIDTHS = {390: 844, 768: 1024, 1440: 900}


def serve(directory: Path, port: int):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k):
            pass
    handler = functools.partial(Quiet, directory=str(directory))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=str(ROOT / "_site"))
    ap.add_argument("--out", default=str(ROOT / "review" / "prototype"))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--channel", default=None, help="chrome を指定するとインストール済み Chrome を使用")
    ap.add_argument("--full", action="store_true", help="ページ全体を撮影（既定は先頭画面と主要な状態）")
    a = ap.parse_args()

    from playwright.sync_api import sync_playwright

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    httpd = serve(Path(a.site), a.port)
    base = f"http://127.0.0.1:{a.port}/"
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=a.channel) if a.channel else p.chromium.launch()
        for w, h in WIDTHS.items():
            mobile = w < 768
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if mobile else 1,
                                      is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
            page = ctx.new_page()
            for name, path in PAGES:
                page.goto(base + path, wait_until="networkidle")
                page.wait_for_timeout(300)
                page.screenshot(path=str(out / f"{name}-{w}.png"), full_page=a.full)
                if a.full:
                    continue
            # 状態つきの画面
            page.goto(base + "1/", wait_until="networkidle")
            page.click(".nav-toggle")
            page.wait_for_timeout(200)
            page.screenshot(path=str(out / f"home-{w}-menu.png"))
            page.keyboard.press("Escape")
            page.evaluate("document.querySelector('.sec-projects').scrollIntoView()")
            page.wait_for_timeout(300)
            page.screenshot(path=str(out / f"home-{w}-projects.png"))
            ctx.close()
        browser.close()
    httpd.shutdown()
    print(f"保存しました: {out}")


if __name__ == "__main__":
    main()
