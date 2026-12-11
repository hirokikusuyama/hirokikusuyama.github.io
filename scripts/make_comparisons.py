#!/usr/bin/env python3
"""現行サイトの画面（review/current/）と同じ幅・スクロール位置・状態で試作を撮影し、
左右に並べた比較画像を review/compare/ に作ります。

必要: pip install playwright pillow  （Chrome があれば --channel chrome）

    python scripts/make_comparisons.py --channel chrome

現行サイトの画面は 2026-12-10 にブラウザで取得したもので、1440px の画像は
スクロールバー幅（15px）を含むため、試作は 1425px で描画して揃えています。
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
REVIEW = ROOT / "review"
PAGE_PATH = {"home": "1/", "profile": "2/", "projects": "3/", "publications": "4/"}
SCROLLBAR = 15


def serve(directory: Path, port: int):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k):
            pass
    handler = functools.partial(Quiet, directory=str(directory))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def font(size):
    for f in ("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
              "C:/Windows/Fonts/meiryob.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def label(im, text):
    bar = 30
    out = Image.new("RGB", (im.width, im.height + bar), "#222")
    out.paste(im, (0, bar))
    ImageDraw.Draw(out).text((8, 5), text, fill="#fff", font=font(16))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=str(ROOT / "_site"))
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--channel", default=None)
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright

    entries = json.loads((REVIEW / "current" / "index.json").read_text(encoding="utf-8"))
    (REVIEW / "compare").mkdir(parents=True, exist_ok=True)
    (REVIEW / "prototype").mkdir(parents=True, exist_ok=True)
    httpd = serve(Path(a.site), a.port)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=a.channel) if a.channel else p.chromium.launch()
        for e in entries:
            w, y, state = e["width"], e["scroll"], e["state"]
            cur = Image.open(REVIEW / "current" / f'{e["name"]}.jpg').convert("RGB")
            mobile = w < 768
            vw = w if mobile else w - SCROLLBAR
            vh = round(cur.height * w / cur.width)
            ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=1,
                                      is_mobile=mobile, has_touch=mobile)
            page = ctx.new_page()
            page.goto(f"http://127.0.0.1:{a.port}/" + PAGE_PATH[e["name"].split("-")[0]], wait_until="networkidle")
            page.wait_for_timeout(300)
            if state == "menu":
                page.click(".nav-toggle")
            if state == "more":
                page.click(".news-more-btn")
                page.wait_for_timeout(500)
            page.evaluate(f"window.scrollTo(0, {y})")
            page.wait_for_timeout(250)
            shot = REVIEW / "prototype" / f'{e["name"]}.png'
            page.screenshot(path=str(shot))
            ctx.close()
            proto = Image.open(shot).convert("RGB")
            scale = cur.width / w
            proto = proto.resize((round(vw * scale), round(vh * scale)), Image.LANCZOS)
            canvas = Image.new("RGB", cur.size, "#e5e5e5")
            canvas.paste(proto, (0, 0))
            left = label(cur, f"現行 Studio  {w}px  scroll {y}{'  ' + state if state else ''}")
            right = label(canvas, f"試作  {w}px  scroll {y}{'  ' + state if state else ''}")
            gap = 12
            pair = Image.new("RGB", (left.width + right.width + gap, left.height), "#fff")
            pair.paste(left, (0, 0))
            pair.paste(right, (left.width + gap, 0))
            pair.save(REVIEW / "compare" / f'{e["name"]}.jpg', quality=88)
            print("compare/", e["name"])
        browser.close()
    httpd.shutdown()


if __name__ == "__main__":
    main()
