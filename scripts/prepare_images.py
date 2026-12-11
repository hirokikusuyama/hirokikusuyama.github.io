#!/usr/bin/env python3
"""素材フォルダの元画像から Web 用画像を作ります（assets/img/SOURCES.yaml に従う）。

    python scripts/prepare_images.py              # 素材フォルダ = data/
    python scripts/prepare_images.py --src 旧HP素材 --force

元ファイルはその場で変更しません。source が null の項目は飛ばします。
adjust があれば色調を補正します。css_filter（CSS の saturate / contrast と同じ計算）、\ntone（輝度と彩度を分けて補正・白飛び防止）など。
他に autocontrast / contrast / color / brightness / sharpness（1.0 = そのまま）。
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import yaml
from PIL import Image, ImageEnhance, ImageOps

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "assets"


def tone_curve(im, gamma=1.0, contrast=1.0, knee=0.8, shadows=0.0, saturation=1.0, white=0.985):
    """輝度（Y）と色（Cb/Cr）を分けて補正する。明部は knee から上をなめらかに圧縮して白飛びを防ぐ。

    gamma > 1 で中間調を暗く、contrast は中間調のメリハリ、shadows は暗部の持ち上げ、
    saturation は彩度（1.0 = そのまま）、white は最大輝度（純白に張り付かせない）。
    """
    def y_curve(v):
        y = (v / 255.0) ** gamma
        s = 0.5 + (y - 0.5) * contrast
        if y < 0.5:  # 暗部はつぶさない
            s = y + (s - y) * min(y / 0.25, 1.0)
        s = s + shadows * (1 - s) * math.exp(-(s / 0.18) ** 2)
        if s > knee:
            top = 1 - knee
            s = knee + top * (1 - math.exp(-(s - knee) / top * 1.6)) / (1 - math.exp(-1.6))
        return round(min(max(s, 0.0), white) * 255)

    y, cb, cr = im.convert("YCbCr").split()
    y = y.point([y_curve(v) for v in range(256)])
    chroma = [max(0, min(255, round((v - 128) * saturation + 128))) for v in range(256)]
    return Image.merge("YCbCr", (y, cb.point(chroma), cr.point(chroma))).convert("RGB")


def css_filter(im, saturate=1.0, contrast=1.0):
    """CSS の filter: saturate() contrast() と同じ計算を画像に適用する（Filter Effects 仕様の式、sRGB）。"""
    sv = saturate
    matrix = (0.213 + 0.787 * sv, 0.715 - 0.715 * sv, 0.072 - 0.072 * sv, 0,
              0.213 - 0.213 * sv, 0.715 + 0.285 * sv, 0.072 - 0.072 * sv, 0,
              0.213 - 0.213 * sv, 0.715 - 0.715 * sv, 0.072 + 0.928 * sv, 0)
    out = im.convert("RGB").convert("RGB", matrix) if sv != 1.0 else im.convert("RGB")
    if contrast != 1.0:
        lut = [max(0, min(255, round((v / 255 - 0.5) * contrast * 255 + 127.5))) for v in range(256)]
        out = out.point(lut * 3)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(ROOT / "data"), help="素材フォルダ")
    ap.add_argument("--force", action="store_true", help="既存の画像も作り直す")
    a = ap.parse_args()
    src_dir = Path(a.src)
    entries = yaml.safe_load((IMG / "img" / "SOURCES.yaml").read_text(encoding="utf-8"))
    for e in entries:
        target = IMG / e["target"]
        if not e.get("source"):
            print(f"-   {e['target']}: 元ファイル未提供（{'暫定画像あり' if target.exists() else '仮枠表示'}）")
            continue
        src = src_dir / e["source"]
        if not src.exists() and (ROOT / e["source"]).exists():
            src = ROOT / e["source"]  # 素材フォルダ以外（例: review/source-images/）に置いた元画像
        if not src.exists():
            print(f"!   {e['target']}: {src} が見つかりません", file=sys.stderr)
            continue
        if target.exists() and not a.force and target.stat().st_mtime >= src.stat().st_mtime:
            print(f"ok  {e['target']}（最新）")
            continue
        im = Image.open(src)
        im.load()
        has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
        im = im.convert("RGBA" if has_alpha else "RGB")
        adj = e.get("adjust") or {}
        if adj:
            rgb = im.convert("RGB")
            if adj.get("css_filter"):
                rgb = css_filter(rgb, **adj["css_filter"])
            if adj.get("tone"):
                rgb = tone_curve(rgb, **adj["tone"])
            if adj.get("autocontrast"):
                rgb = ImageOps.autocontrast(rgb, cutoff=adj["autocontrast"], preserve_tone=True)
            for key, cls in (("contrast", ImageEnhance.Contrast), ("color", ImageEnhance.Color),
                             ("brightness", ImageEnhance.Brightness), ("sharpness", ImageEnhance.Sharpness)):
                if adj.get(key):
                    rgb = cls(rgb).enhance(adj[key])
            im = rgb.convert(im.mode) if im.mode == "RGBA" else rgb
        mw = e.get("max_width")
        if mw and im.width > mw:
            im = im.resize((mw, round(im.height * mw / im.width)), Image.LANCZOS)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix == ".webp":
            im.save(target, "WEBP", quality=90, method=6)
        elif target.suffix in (".jpg", ".jpeg"):
            im.convert("RGB").save(target, "JPEG", quality=95, optimize=True, progressive=True, subsampling=0)
        else:
            im.save(target)
        print(f"new {e['target']}  ← {e['source']}  {im.width}x{im.height}")


if __name__ == "__main__":
    main()
