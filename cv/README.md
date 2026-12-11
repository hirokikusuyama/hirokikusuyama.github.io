# CV（通常版）

- `main.tex` … 通常版 CV の本体。`data/CVs/main.tex`（Overleaf の原稿、2026-12-10 受領）から、
  共通5節を `\input{generated/…}` に置き換え、右上の「Last updated in …」を自動にした以外は元のままです。
- `generated/*.tex` … `scripts/build_cv.py` が `content/*.yaml` から生成（手で編集しない）。
- `stubs/` … fontawesome5 / academicons が無い環境で組版を確かめるための代用品（`--stub-icons` のときだけ使用）。
- `build/` … コンパイル結果（Git 対象外）。`cv.pdf` が HP の `/cv.pdf` になります。

## 元の main.tex との照合（2026-12-11）

同じ環境（アイコンのみ代用）で元の main.tex と新しい main.tex をコンパイルして比較：

- ページ数 6 で同じ。各ページの最初と最後の項目も同じ（改ページ位置が一致）
- 本文の差は次の点のみ
  - Stanford の期間 `Sep.2026` → `Sep. 2026`
  - Augmented Humans 2件の著者の最後の `and` を削除（他の項目に合わせた）
  - 中島ほか2件の著者の手動改行（`\\`）を削除（自動で折り返し）
  - 受賞説明の引用符 `”…”` → `“…”`
  - 項目間の余白がわずかに異なる（3ページ目で最大 9pt 程度）
