#!/usr/bin/env python3
"""業績データの管理画面（ローカル専用）。

ブラウザから 業績・受賞・News・助成・経歴 を追加／編集／削除できます。保存すると
content/*.yaml を書き換え（コメントや並びは保ったまま）、HP と CV を作り直します。

    python scripts/admin.py            # http://localhost:8001/admin/ を開く
    python scripts/admin.py --port 8010 --no-browser

- 保存前に id の重複・参照切れ・日付の書式を確認し、問題があれば保存しません
- 他の項目から参照されている項目（例：受賞の対象論文）は削除できません
- 書き換える前のファイルは .admin-backup/ に保存します（直近 50 件）
- この画面は 127.0.0.1 でだけ待ち受け、画面に埋め込んだ合言葉の無い書き込みは拒否します
"""
from __future__ import annotations

import argparse
import datetime as dt
import http.server
import io
import json
import re
import secrets
import shutil
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import CONTENT, PUB_KINDS, ROOT, YM, DataError  # noqa: E402

try:
    from ruamel.yaml import YAML
    from ruamel.yaml.comments import CommentedMap, CommentedSeq
except ImportError:  # pragma: no cover
    sys.exit("ruamel.yaml が必要です:  pip install -r requirements.txt")

SITE = ROOT / "_site"
ADMIN_HTML = ROOT / "admin" / "index.html"
BACKUP = ROOT / ".admin-backup"
TOKEN = secrets.token_urlsafe(24)
LOCK = threading.Lock()

COLLECTIONS = {
    "publications": {"file": "publications.yaml"},
    "awards": {"file": "awards.yaml", "cv_order": True},
    "grants": {"file": "grants.yaml", "cv_order": True},
    "experience": {"file": "experience.yaml"},
    "news": {"file": "news.yaml"},
}

# 保存時のキーの並び（ここに無いキーは後ろにそのまま）
KEY_ORDER = {
    "publications": ["id", "hp", "date", "authors", "hp_and", "title", "venue", "details", "text", "url", "hp_link",
                     "doi", "presented_at", "related", "cv"],
    "awards": ["id", "title", "date", "paper", "hp", "hp_body", "cv"],
    "grants": ["id", "name", "org", "start", "end", "projects", "cv"],
    "experience": ["id", "hp", "label", "start", "end", "grant", "cv"],
    "news": ["date", "text", "award", "publication", "grant"],
    "cv": ["section", "title", "position", "company", "institution", "degree", "location", "authors", "venue",
           "org", "name", "date", "end", "note", "award", "amount", "summary", "description", "highlights"],
}
FLOW_LISTS = {"authors", "related"}


# --------------------------------------------------------------------------
# YAML（コメントを保ったまま読み書き）
# --------------------------------------------------------------------------
def rt_yaml():
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def load_rt(name):
    return rt_yaml().load((CONTENT / name).read_text(encoding="utf-8"))


def dump_rt(doc, name):
    buf = io.StringIO()
    rt_yaml().dump(doc, buf)
    text = buf.getvalue()
    if name != "news.yaml":  # 項目の間・区分の前に空行を1つ
        lines = text.split("\n")
        out = []
        for ln in lines:
            if out and out[-1].strip() and (ln.startswith("  - id: ") and not re.match(r"^\S.*:\s*(#.*)?$", out[-1])
                                             or re.match(r"^[a-z_]+:", ln) and not out[-1].startswith("#")):
                out.append("")
            out.append(ln)
        text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def plain(o):
    if isinstance(o, dict):
        return {str(k): plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [plain(v) for v in o]
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()[:10]
    if isinstance(o, str):
        return str(o)
    return o


def to_rt(value, key=None, coll=None):
    """画面から来た値を ruamel の型にする（キー順・著者リストのフロー表記・空値の除去）。"""
    if isinstance(value, dict):
        order = KEY_ORDER.get("cv" if key == "cv" else coll or "", [])
        keys = [k for k in order if k in value] + [k for k in value if k not in order]
        m = CommentedMap()
        for k in keys:
            v = value[k]
            if v is None or v == "" or v == [] or (isinstance(v, dict) and not v):
                continue
            m[k] = to_rt(v, k, coll)
        return m
    if isinstance(value, list):
        s = CommentedSeq([to_rt(v, None, coll) for v in value])
        if key in FLOW_LISTS:
            s.fa.set_flow_style()
        return s
    return value


def ym_key(v):
    try:
        return YM(v).key
    except Exception:
        return (0, 0, 0)


def item_date(coll, item):
    return item.get("date") or item.get("start")


# --------------------------------------------------------------------------
# データの読み出し（画面用）
# --------------------------------------------------------------------------
def read_all():
    out = {}
    pubs = load_rt("publications.yaml")
    out["publications"] = [{**plain(p), "kind": k} for k in PUB_KINDS for p in (pubs.get(k) or [])]
    for c in ("awards", "grants", "experience"):
        out[c] = [plain(x) for x in (load_rt(COLLECTIONS[c]["file"]).get("items") or [])]
    news = load_rt("news.yaml")
    out["news"] = [{**plain(n), "_index": i} for i, n in enumerate(news.get("items") or [])]
    out["meta"] = {
        "kinds": PUB_KINDS,
        "me": common._load("site.yaml").get("me", []),
        "tex": bool(shutil.which("latexmk") or shutil.which("pdflatex")),
        "cv_pdf": (ROOT / "cv" / "build" / "cv.pdf").exists(),
    }
    return out


# --------------------------------------------------------------------------
# 変更の適用
# --------------------------------------------------------------------------
class Edit:
    """読み込んだ YAML に変更を加え、検証してから書き出す。"""

    def __init__(self):
        self.docs = {c: load_rt(v["file"]) for c, v in COLLECTIONS.items()}

    # ---- 参照 ----
    def references(self, coll, iid):
        refs = []
        d = self.docs
        if coll == "publications":
            for a in d["awards"].get("items") or []:
                if a.get("paper") == iid:
                    refs.append(f"受賞「{a.get('title')}」の対象論文")
            for n in d["news"].get("items") or []:
                if n.get("publication") == iid:
                    refs.append(f"News {plain(n.get('date'))}")
            for k in PUB_KINDS:
                for p in d["publications"].get(k) or []:
                    if iid in (p.get("related") or []):
                        refs.append(f"業績 {p.get('id')} の related")
            for pr in (common._load("projects.yaml").get("items") or []):
                if iid in (pr.get("publications") or []):
                    refs.append(f"Projects「{pr.get('title')}」")
        if coll == "awards":
            for n in d["news"].get("items") or []:
                if n.get("award") == iid:
                    refs.append(f"News {plain(n.get('date'))}")
        if coll == "grants":
            for n in d["news"].get("items") or []:
                if n.get("grant") == iid:
                    refs.append(f"News {plain(n.get('date'))}")
            for e in d["experience"].get("items") or []:
                if e.get("grant") == iid:
                    refs.append(f"経歴 {e.get('id')}")
        return refs

    def _seq(self, coll, kind=None):
        doc = self.docs[coll]
        if coll == "publications":
            if doc.get(kind) is None:
                doc[kind] = CommentedSeq()
            return doc[kind]
        if doc.get("items") is None:
            doc["items"] = CommentedSeq()
        return doc["items"]

    def _find(self, coll, iid=None, index=None):
        if coll == "publications":
            for k in PUB_KINDS:
                seq = self.docs[coll].get(k) or []
                for i, p in enumerate(seq):
                    if p.get("id") == iid:
                        return k, seq, i
            return None, None, None
        seq = self.docs[coll].get("items") or []
        if coll == "news":
            return (None, seq, index) if index is not None and 0 <= index < len(seq) else (None, None, None)
        for i, x in enumerate(seq):
            if x.get("id") == iid:
                return None, seq, i
        return None, None, None

    def _insert_by_date(self, seq, item, date_of):
        new = ym_key(date_of(item))
        for i, x in enumerate(seq):
            if ym_key(date_of(x)) <= new:
                seq.insert(i, item)
                return
        seq.append(item)

    def _cv_order_insert(self, coll, iid, date):
        doc = self.docs[coll]
        order = doc.get("cv_order")
        if order is None:
            return
        items = {x.get("id"): x for x in doc.get("items") or []}
        new = ym_key(date)
        for i, oid in enumerate(order):
            if oid in items and ym_key(item_date(coll, items[oid])) < new:
                order.insert(i, iid)
                return
        order.append(iid)

    def save(self, coll, item, original_id=None, original_index=None):
        item = {k: v for k, v in item.items() if not k.startswith("_")}
        kind = item.pop("kind", None) if coll == "publications" else None
        if coll == "publications" and kind not in PUB_KINDS:
            raise DataError(f"区分を選んでください（{PUB_KINDS}）")
        iid = item.get("id")
        if coll != "news":
            if not iid:
                raise DataError("id を入力してください")
            if original_id and iid != original_id and self.references(coll, original_id):
                raise DataError("この項目は他から参照されているため id は変更できません: "
                                + "、".join(self.references(coll, original_id)))
        rt = to_rt(item, coll=coll)
        if coll == "news":
            if isinstance(rt.get("date"), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", rt["date"]):
                rt["date"] = dt.date.fromisoformat(rt["date"])
            rt.fa.set_flow_style()
        date_of = (lambda x: plain(x.get("date") or x.get("start")))

        if original_id is not None or original_index is not None:
            old_kind, seq, i = self._find(coll, original_id, original_index)
            if seq is None:
                raise DataError("編集元の項目が見つかりません（ほかで変更された可能性があります。再読み込みしてください）")
            old = seq[i]
            same_place = (coll != "publications" or old_kind == kind) and plain(date_of(old)) == plain(date_of(rt))
            if same_place:
                # 既存の項目を置き換え（項目に付いたコメント・空行は残す）
                for k in list(old.keys()):
                    if k not in rt:
                        del old[k]
                for k, v in rt.items():
                    old[k] = v
                if list(old.keys()) != list(rt.keys()):  # キー順を揃える
                    for k in list(rt.keys()):
                        old.move_to_end(k)
            else:
                del seq[i]
                self._insert_by_date(self._seq(coll, kind), rt, date_of)
            if original_id and iid != original_id:
                order = self.docs[coll].get("cv_order")
                if order is not None and original_id in order:
                    order[order.index(original_id)] = iid
        else:
            if coll != "news" and self._exists(iid):
                raise DataError(f"id「{iid}」は既に使われています")
            self._insert_by_date(self._seq(coll, kind), rt, date_of)
            if COLLECTIONS[coll].get("cv_order") and (item.get("cv") is not False):
                self._cv_order_insert(coll, iid, date_of(rt))

    def delete(self, coll, iid=None, index=None):
        _, seq, i = self._find(coll, iid, index)
        if seq is None:
            raise DataError("削除する項目が見つかりません")
        if coll != "news":
            refs = self.references(coll, iid)
            if refs:
                raise DataError("ほかから参照されているため削除できません: " + "、".join(refs)
                                + "（参照側を先に変更してください）")
        del seq[i]
        order = self.docs[coll].get("cv_order")
        if order is not None and iid in order:
            order.remove(iid)

    def _exists(self, iid):
        for c in ("awards", "grants", "experience"):
            if any(x.get("id") == iid for x in self.docs[c].get("items") or []):
                return True
        return any(p.get("id") == iid for k in PUB_KINDS for p in self.docs["publications"].get(k) or [])

    def commit(self):
        """検証して問題が無ければ書き出す。"""
        texts = {c: dump_rt(self.docs[c], v["file"]) for c, v in COLLECTIONS.items()}
        data = {
            "site": common._load("site.yaml"),
            "projects": common._load("projects.yaml"),
            "news": plain(rt_yaml().load(texts["news"])),
        }
        pubs_doc = plain(rt_yaml().load(texts["publications"]))
        data["publications"] = [{**p, "kind": k} for k in PUB_KINDS for p in (pubs_doc.get(k) or [])]
        for c in ("awards", "grants", "experience"):
            data[c] = plain(rt_yaml().load(texts[c])).get("items") or []
        errors = common.validate(data)
        for c in ("awards", "grants"):
            order = plain(rt_yaml().load(texts[c])).get("cv_order") or []
            ids = {x["id"] for x in data[c]}
            errors += [f"{c}.yaml の cv_order に存在しない id: {o}" for o in order if o not in ids]
        if errors:
            raise DataError("保存できません:\n- " + "\n- ".join(errors))
        BACKUP.mkdir(exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        for c, v in COLLECTIONS.items():
            path = CONTENT / v["file"]
            if path.read_text(encoding="utf-8") != texts[c]:
                shutil.copyfile(path, BACKUP / f"{v['file']}.{stamp}")
                path.write_text(texts[c], encoding="utf-8", newline="\n")
        for old in sorted(BACKUP.glob("*.yaml.*"))[:-50]:
            old.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# プレビュー・ビルド
# --------------------------------------------------------------------------
def preview(coll, item):
    import build_cv
    import build_site
    raw_site = common._load("site.yaml")
    site, site_ja = common.localize(raw_site, "en"), common.localize(raw_site, "ja")
    try:
        if coll == "publications":
            p = common.localize({**item}, "en")
            if p.get("hp", True) is False:
                hp = hp_ja = "（HP には出しません）"
            else:
                hp = str(build_site.hp_citation(p, site))
                hp_ja = str(build_site.hp_citation(common.localize({**item}, "ja"), site_ja))
            if p.get("cv") is False or p.get("kind") == "other":
                cv = "（CV には出しません）"
            else:
                data = {"site": site, "publications": [p]}
                cv = build_cv.publications(data)
            return {"hp": hp, "hp_ja": hp_ja, "cv": cv}
        if coll == "news":
            ja = common.localize(item, "ja")
            return {"hp": common.inline_html(item.get("text", "")), "hp_ja": common.inline_html(ja.get("text", ""))}
        if coll == "awards":
            ja = common.localize(item, "ja")
            return {"hp": common.inline_html(item.get("hp_body") or "（受賞対象の業績から自動で作ります）"),
                    "hp_ja": common.inline_html((ja.get("title") or "") + "\n" + (ja.get("hp_body") or "（英語版と同じ）"))}
    except Exception as e:  # 入力途中のエラーはそのまま表示
        return {"error": str(e)}
    return {}


def run_build():
    """HP と CV の .tex を作り直して検証。TeX があれば CV の PDF も作る（PDF の失敗は警告扱い）。"""
    py = sys.executable
    steps = [[py, "scripts/build_cv.py", "--tex-only"],
             [py, "scripts/build_site.py"],
             [py, "scripts/validate.py", "--site", "_site"]]
    log, ok = [], True
    for cmd in steps:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        log.append(f"$ {' '.join(Path(c).name if i == 0 else c for i, c in enumerate(cmd))}\n{r.stdout}{r.stderr}".rstrip())
        if r.returncode != 0:
            ok = False
            break
    pdf_ok, warning = None, ""
    if ok and (shutil.which("latexmk") or shutil.which("pdflatex")):
        r = subprocess.run([py, "scripts/build_cv.py"], cwd=ROOT, capture_output=True, text=True)
        pdf_ok = r.returncode == 0
        log.append(f"$ build_cv.py（PDF）\n{r.stdout}{r.stderr[-1500:]}".rstrip())
        if pdf_ok:
            r2 = subprocess.run([py, "scripts/build_site.py"], cwd=ROOT, capture_output=True, text=True)  # 新しい cv.pdf を HP に入れる
            log.append(f"$ build_site.py\n{r2.stdout}{r2.stderr}".rstrip())
        else:
            warning = ("CV の PDF は作れませんでした（TeX のパッケージ不足など。記録を参照）。"
                       "CV の .tex と HP は更新済みで、PDF は GitHub Actions でも作られます。")
    return {"ok": ok, "pdf_ok": pdf_ok, "warning": warning, "log": "\n\n".join(log),
            "cv_pdf": (ROOT / "cv" / "build" / "cv.pdf").exists()}


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(SITE), **k)

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, ctype):
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/admin", "/admin/"):
            body = ADMIN_HTML.read_text(encoding="utf-8").replace("__ADMIN_TOKEN__", TOKEN).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/admin/api/data":
            try:
                return self._json(read_all())
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if path == "/admin/cv.pdf":
            pdf = ROOT / "cv" / "build" / "cv.pdf"
            return self._file(pdf, "application/pdf") if pdf.exists() else self._json({"error": "CV の PDF はまだありません"}, 404)
        if path == "/admin/cv-publications.tex":
            return self._file(ROOT / "cv" / "generated" / "publications.tex", "text/plain; charset=utf-8")
        if path.startswith("/review/"):
            target = (ROOT / path.lstrip("/")).resolve()
            if ROOT / "review" in target.parents and target.is_file():
                ctype = {".html": "text/html; charset=utf-8", ".json": "application/json", ".jpg": "image/jpeg",
                         ".md": "text/plain; charset=utf-8"}.get(target.suffix, "application/octet-stream")
                return self._file(target, ctype)
        return super().do_GET()

    def do_POST(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost") or self.headers.get("X-Admin-Token") != TOKEN:
            return self._json({"error": "許可されていない要求です"}, 403)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "JSON を読めません"}, 400)
        path = urllib.parse.urlsplit(self.path).path
        try:
            if path == "/admin/api/preview":
                return self._json(preview(req["collection"], req["item"]))
            if path == "/admin/api/to-yaml":
                buf = io.StringIO()
                rt_yaml().dump(to_rt(req["item"], coll=req.get("collection")), buf)
                return self._json({"yaml": buf.getvalue()})
            if path == "/admin/api/from-yaml":
                obj = rt_yaml().load(req["yaml"])
                if not isinstance(obj, dict):
                    raise DataError("項目（キー: 値 の形）として読めません")
                return self._json({"item": plain(obj)})
            if path == "/admin/api/build":
                with LOCK:
                    return self._json(run_build())
            if path in ("/admin/api/save", "/admin/api/delete"):
                with LOCK:
                    e = Edit()
                    if path.endswith("save"):
                        e.save(req["collection"], req["item"], req.get("original_id"), req.get("original_index"))
                    else:
                        e.delete(req["collection"], req.get("id"), req.get("index"))
                    e.commit()
                    result = run_build()
                return self._json({"saved": True, **result})
        except DataError as err:
            return self._json({"error": str(err)}, 400)
        except Exception as err:  # 想定外
            return self._json({"error": f"{type(err).__name__}: {err}"}, 500)
        return self._json({"error": "不明な要求"}, 404)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if not (SITE / "index.html").exists():
        print("初回のビルドをしています…")
        print(run_build()["log"])
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://localhost:{a.port}/admin/"
    print(f"管理画面: {url}\nプレビュー: http://localhost:{a.port}/\n終了するには Ctrl+C")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
