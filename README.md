# 個人HP （Hiroki Kusuyama / 楠山弘基）

<https://hirokikusuyama.github.io/> の内容・操作を、`content/*.yaml` のデータから生成する静的サイトです。論文・受賞・経歴などは HP と CV が同じデータを参照します。
英語版（`/`）と日本語版（`/ja/`）を同じデータから作り、ヘッダーの **JA / EN** で同じページの他言語版に移れます。

## 構成

```
content/            ← 普段編集するのはここ（YAML）
  site.yaml           プロフィール・自己紹介・研究関心・趣味・学術貢献・表示書式
  news.yaml           News
  publications.yaml   論文・発表（HP の Publications と CV の Publications の正本）
  awards.yaml         受賞（受賞対象の論文を id で参照）
  grants.yaml         助成・奨学金
  experience.yaml     経歴（HP の表と CV の Education / Working Experience）
  projects.yaml       研究プロジェクト（/3 と HOME のカルーセル）
templates/          HTML の雛形（Jinja2）
assets/             CSS・JS・フォント・画像・暫定 CV（cv/cv.pdf）
fonts/zen-kaku-gothic-new/  日本語フォントの元ファイル（ビルド時に使う文字だけの woff2 を作ります）
  img/SOURCES.yaml    画像の対応表（元ファイル・使用箇所・未提供の有無）
scripts/
  build_site.py       データ → HP（_site/ に出力）
  build_cv.py         データ → CV（cv/generated/*.tex → cv/build/cv.pdf。単独で実行可）
  admin.py            管理画面（追加・編集・削除 → HP と CV を作り直し）
  validate.py         データと生成物の検証・外部リンク一覧
  serve.py            ローカル確認用サーバ（比較ページも配信）
  prepare_images.py   素材フォルダの元画像 → Web 用画像
  make_comparisons.py 現行サイトとの比較画像を作成（任意）
admin/index.html    管理画面（ローカル専用）
review/compare.html 現行サイトと試作を同じ幅で並べる比較ページ
.github/workflows/  GitHub Pages への自動公開
data/               旧HP素材（Git の追跡対象外）
```

## はじめて動かす（Mac / Windows 共通）

Python 3.10 以上が必要です。

```bash
cd homepage
python3 -m venv .venv
source .venv/bin/activate          # Windows (PowerShell): .venv\Scripts\Activate.ps1
pip install -r requirements.txt

python scripts/build_site.py       # _site/ に HP を生成
python scripts/serve.py            # http://localhost:8000/ で確認
```

- 試作: <http://localhost:8000/>（`/1/` `/2/` `/3/` `/4/` も直接開けます）
- 比較: <http://localhost:8000/review/compare.html> … 390 / 768 / 1440px を切り替え、現行と試作を並べて表示
- スマートフォン実機で見る: `python scripts/serve.py --host 0.0.0.0` として、同じ Wi-Fi の端末から `http://<Macのアドレス>:8000/`

## 業績・受賞・News などを追加／編集／削除する

HP と CV は同じデータ（`content/*.yaml`）から作られるので、1か所を直せば両方に反映されます。

### 管理画面（おすすめ）

```bash
python scripts/admin.py            # ブラウザで http://localhost:8001/admin/ が開きます
```

- タブ：業績（論文・発表）／受賞／News／助成・奨学金／経歴
- 「＋ 新規追加」→ 入力 →「保存して HP・CV に反映」。入力中は HP と CV（LaTeX）での表示をプレビューします
- **一時保存**：入力中の内容はこのブラウザに自動で一時保存されます（「一時保存」ボタンでも可）。他の項目やタブを開いて確認してから戻ると続きから編集でき、画面を閉じても残ります。一覧とタブには「編集中」「下書き」の印が付きます。`content/*.yaml` は「保存して HP・CV に反映」を押すまで変わりません。不要になった下書きは「下書きを破棄して元に戻す」で消せます
- 保存すると `content/*.yaml` を書き換え（コメント・並びは保持、新しい項目は日付順の位置に入る）、HP と CV を作り直します
- 保存前に id の重複・参照切れ・日付を確認し、問題があれば保存しません。他から参照されている項目（受賞の対象論文など）は削除できません
- 書き換え前のファイルは `.admin-backup/` に残ります（Git 対象外）。この画面は自分の PC の中だけで動き、公開サイトには含まれません
- TeX がある PC では CV の PDF も更新、無い PC では CV の `.tex` だけ更新（PDF は GitHub Actions が作成）

**テストで追加して確かめる：** 業績タブで「＋ 新規追加」→「テスト用の値を入れる」→ 保存 → 結果欄のリンク
（HOME の Publications／Publication ページ／CV）で表示を確認 → 一覧からその項目を開いて「削除」。

### YAML を直接編集する

`content/publications.yaml` は区分（`journal` / `international` / `domestic` / `invited` / `misc` / `other`）ごとのリストです。

```yaml
international:   # International Conference
  - id: kusuyama2027-example          # 一意の名前（英小文字・数字・ハイフン）
    date: 2027-03
    authors: [Hiroki Kusuyama, Tomoya Nakamura, Daisuke Iwai]
    title: Example title of the paper
    venue: IEEE Conference on Virtual Reality and 3D User Interfaces (IEEE VR)
    cv:
      note: "[Oral, Referred]"        # CV だけに出す補足
```

```bash
python scripts/validate.py         # id の重複・参照切れ・日付の書式を確認
python scripts/build_site.py       # HOME と /4 の Publications に反映
python scripts/build_cv.py         # CV の Publications にも反映（PDF は TeX がある環境か GitHub Actions で）
```

- 本人名（`site.yaml` の `me`）には自動で下線が付きます。同等貢献は `Yoshihiro Yokoyama*` のように名前の後ろに `*`。
- 受賞は `awards.yaml` に追加し、`paper:` に対象論文の `id` を書きます。CV での並びは `cv_order`。
- 国内発表は `title` / `venue` / `authors` を日本語、`cv:` に英語の題名・発表先・著者を書きます。

## 日本語版（/ja/）

- 各項目に `ja:` を書くと、日本語版ではその値に置き換わります（書かない項目は英語のまま表示）。
  ```yaml
  - id: miru2025-interactive
    title: MIRU Interactive Presentation Award
    ja:
      title: "MIRUインタラクティブ発表賞"
      hp_body: "楠山弘基, 中村友哉, 岩井大輔, “…”, 画像の認識・理解シンポジウム (MIRU2025), 2025."
  ```
- News は `ja: {text: "…"}`、助成は `ja: {name, org, projects: [{title}, …]}`（projects は英語版と同じ順）、
  経歴は `ja: {label: …}`、Projects は `ja: {description: …}`。見出しやボタンの文言・自己紹介などは `site.yaml` の末尾の `ja:` にあります。
- 英語の論文・英語の機関名・定訳のない専門用語は英語のままにしています。
- 管理画面にも「日本語版（/ja/）」の欄があり、プレビューで日本語版の表示も確認できます。
- 日本語の文字は Zen Kaku Gothic New（英字は従来どおり Lato など）。ビルド時にサイトで使っている文字だけを集めた
  woff2（2 ウェイトで約 190 KB）を `_site/assets/fonts/` に作るため、`fonttools` と `brotli` が必要です（`requirements.txt` に含めています）。

## アクセス解析（Umami Cloud）

- `content/site.yaml` の `analytics:` に Umami の Website ID を書くと、全ページ（英語版・日本語版・404）に計測コードが入ります。`website_id` を空にすると入りません。
- `domains: hirokikusuyama.github.io` により、公開サイトで開いたときだけ数えます（手元のプレビューや管理画面の閲覧は数えません）。独自ドメインに移ったら、ここをそのドメインに変えてください。
- 日別の閲覧数・人気ページ・流入元は Umami の Overview、ページ遷移は Reports → Journey で見られます。

## 図版・写真の差し替え

`assets/img/SOURCES.yaml` が「使用箇所 ↔ 元ファイル ↔ サイト内パス」の対応表です。

- 同じパス・同じ縦横比の画像を置けば差し替わります（例: `assets/img/profile/home.jpg`）。
- 元ファイルから作る場合は `SOURCES.yaml` の `source` にファイル名を書き、
  `python scripts/prepare_images.py --src <素材フォルダ>` を実行します（元ファイルは変更しません）。
- 画像が無いときは同じ比率の仮枠（「画像未提供」）が表示されます。

## CV（通常版）

`cv/main.tex` が通常版 CV です（Overleaf で編集していた main.tex を引き継ぎ。pdfLaTeX）。
Education / Working Experience / Publications / Awards / Grants の5節は `content/*.yaml` から
`cv/generated/*.tex` を生成して `\input` しています。Statement・Certifications・Skills・ヘッダーは `cv/main.tex` を直接編集します。

```bash
python scripts/build_cv.py              # .tex を生成し、TeX があれば cv/build/cv.pdf を作成（HP とは独立）
python scripts/build_cv.py --tex-only   # TeX の無い PC：.tex だけ生成（PDF は GitHub Actions が作成）
```

- 必要な TeX パッケージ：fontawesome5, academicons, paracol, titlesec, enumitem, eso-pic, lastpage, changepage,
  needspace, ulem, lmodern など（TeX Live の full か、`texlive-latex-extra` と `texlive-fonts-extra`）。
- fontawesome5 / academicons が無い環境で組版だけ確かめるときは `--stub-icons`（アイコンを四角で代用。
  `cv/build/cv-preview-stub-icons.pdf` に出力し、HP には使われません）。
- CV だけの並び順は `awards.yaml` / `grants.yaml` の `cv_order`、CV だけの表記は各項目の `cv:` で指定します。
- HP の CV リンクは常に固定パス `cv.pdf`。`cv/build/cv.pdf` があればそれを、無ければ `assets/cv/cv.pdf`（2026年7月の公開 PDF）を使います。
- Overleaf で引き続き編集したい場合は、`cv/` フォルダ（`generated/` を含む）をそのまま Overleaf にアップロードすればコンパイルできます。

## GitHub Pages で公開する（移行方法が決まってから）

1. GitHub にリポジトリを作り、このフォルダを push（`data/` などは `.gitignore` で除外済み）
2. リポジトリの **Settings → Pages → Source** を **GitHub Actions** にする
3. `main` に push するたびに `.github/workflows/pages.yml` が「検証 → CV → HP → 検証」を行い、成功したときだけ公開
   - ユーザーサイト（`<user>.github.io`）でもプロジェクトサイト（`<user>.github.io/<repo>/`）でも、基点 URL は自動設定されます
   - 手元で同じ基点を試す: `python scripts/build_site.py --base-url /<repo>/` → `python scripts/serve.py --base-url /<repo>/`
4. Windows など TeX の無い PC でも、データを編集して push すれば CV の PDF は GitHub Actions（TeX Live）で作られ、HP の `cv.pdf` に入ります

「Studio を継続して CV だけ自動配信」の場合も同じ手順で公開し、Studio のメニューの CV を
`https://<公開先>/cv.pdf` に一度だけ差し替えれば以後は自動で最新になります。

## 比較画像を作り直す（任意）

```bash
pip install -r requirements-dev.txt
python scripts/make_comparisons.py --channel chrome   # review/compare/ に左右並びの画像
```

`review/current/` は現行サイトを 2026-12-10 にブラウザで撮影した画面です（公開しないため Git 対象外）。

## ライセンス表記

- フォント: Lato / Roboto / Open Sans / Zen Kaku Gothic New（SIL Open Font License 1.1、`assets/fonts/LICENSE-*.txt`）
- アイコン: Material Icons（Apache License 2.0）、Font Awesome Free brands（CC BY 4.0）
