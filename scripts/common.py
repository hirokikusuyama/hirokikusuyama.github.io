"""HP と CV の両方が使うデータ読込・検証・整形の共通処理。

content/*.yaml を読み込み、id の重複や参照切れを確認したうえで、
扱いやすい辞書にまとめて返します。
"""
from __future__ import annotations

import datetime as _dt
import html
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
MONTHS_ABBR = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.", "Jul.",
               "Aug.", "Sep.", "Oct.", "Nov.", "Dec."]
# CV（RenderCV 版）は May にもピリオドを付けていたため別表
MONTHS_ABBR_CV = ["Jan.", "Feb.", "Mar.", "Apr.", "May.", "Jun.", "Jul.",
                  "Aug.", "Sep.", "Oct.", "Nov.", "Dec."]

PUB_KINDS = ["journal", "international", "domestic", "invited", "other", "misc"]


class DataError(Exception):
    pass


# --------------------------------------------------------------------------
# 日付
# --------------------------------------------------------------------------
class YM:
    """年-月（日付があっても可）。'present' も表せる。"""

    def __init__(self, value):
        self.present = False
        self.day = None
        if isinstance(value, str) and value.strip().lower() == "present":
            self.present = True
            self.year = 9999
            self.month = 12
            return
        if isinstance(value, (_dt.date, _dt.datetime)):
            self.year, self.month, self.day = value.year, value.month, value.day
            return
        m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", str(value).strip())
        if not m:
            raise DataError(f"日付は YYYY-MM 形式で書いてください: {value!r}")
        self.year, self.month = int(m.group(1)), int(m.group(2))
        self.day = int(m.group(3)) if m.group(3) else None
        if not 1 <= self.month <= 12:
            raise DataError(f"月が不正です: {value!r}")

    @property
    def key(self):
        return (self.year, self.month, self.day or 0)

    def dotted(self):  # 2026.3 / 2026.4.1
        if self.day:
            return f"{self.year}.{self.month}.{self.day}"
        return f"{self.year}.{self.month}"

    def long(self):  # March 2026
        return "Present" if self.present else f"{MONTHS[self.month-1]} {self.year}"

    def abbr(self):  # Mar. 2026
        return "Present" if self.present else f"{MONTHS_ABBR[self.month-1]} {self.year}"

    def cv(self):
        return "Present" if self.present else f"{MONTHS_ABBR_CV[self.month-1]} {self.year}"

    def ja(self):  # 2026年3月
        return "現在" if self.present else f"{self.year}年{self.month}月"

    def iso(self):
        return "present" if self.present else f"{self.year:04d}-{self.month:02d}"


def ym(value):
    return None if value is None else YM(value)


def period(start, end, fmt="long", sep=" - "):
    s, e = ym(start), ym(end)
    f = {"long": YM.long, "abbr": YM.abbr, "cv": YM.cv, "ja": YM.ja}[fmt]
    if s is None:
        return ""
    if e is None or (not e.present and e.key == s.key):
        return f(s)
    return f"{f(s)}{sep}{f(e)}"


# --------------------------------------------------------------------------
# 簡易インライン記法：[文字](URL) と **太字**
# --------------------------------------------------------------------------
_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")


def inline_html(text: str, *, link_attrs: str = ' target="_blank" rel="noopener"') -> str:
    """エスケープしてからリンクと太字を HTML にする。"""
    if text is None:
        return ""
    out, pos = [], 0
    for m in _LINK.finditer(text):
        out.append(_bold(html.escape(text[pos:m.start()], quote=False)))
        label, url = m.group(1), m.group(2)
        attrs = link_attrs if re.match(r"https?://", url) else ""
        out.append(f'<a href="{html.escape(url)}"{attrs}>{_bold(html.escape(label, quote=False))}</a>')
        pos = m.end()
    out.append(_bold(html.escape(text[pos:], quote=False)))
    return "".join(out)


def _bold(s: str) -> str:
    return _BOLD.sub(r"<strong>\1</strong>", s)


def plain(text: str) -> str:
    """インライン記法を外した文字列。"""
    if text is None:
        return ""
    return _BOLD.sub(r"\1", _LINK.sub(r"\1", text))


# --------------------------------------------------------------------------
# 読込
# --------------------------------------------------------------------------
def _load(name):
    path = CONTENT / name
    if not path.exists():
        raise DataError(f"{path} がありません")
    with path.open(encoding="utf-8") as f:
        try:
            return yaml.safe_load(f) or {}
        except yaml.YAMLError as e:
            raise DataError(f"{name} の YAML を読めません:\n{e}") from e


def load_publications():
    """publications.yaml（区分ごとのリスト）を、kind 付きの1つのリストにする。"""
    raw = _load("publications.yaml")
    unknown = [k for k in raw if k not in PUB_KINDS]
    if unknown:
        raise DataError(f"publications.yaml に不明な区分があります: {unknown}（使える区分: {PUB_KINDS}）")
    items = []
    for kind in PUB_KINDS:
        for p in raw.get(kind) or []:
            if not isinstance(p, dict):
                raise DataError(f"publications.yaml の {kind} に項目でないものがあります: {p!r}")
            items.append({**p, "kind": kind})
    return items


def load_all():
    site = _load("site.yaml")
    data = {
        "site": site,
        "news": _load("news.yaml"),
        "publications": load_publications(),
        "awards": _load("awards.yaml").get("items", []),
        "grants": _load("grants.yaml").get("items", []),
        "experience": _load("experience.yaml").get("items", []),
        "projects": _load("projects.yaml"),
    }
    errors = validate(data)
    if errors:
        raise DataError("データに問題があります:\n  - " + "\n  - ".join(errors))
    return data


def validate(d):
    errors = []
    ids = {}

    def reg(kind, item, i):
        iid = item.get("id")
        if not iid:
            errors.append(f"{kind} の {i+1} 件目に id がありません")
            return
        if not re.fullmatch(r"[a-z0-9][a-z0-9\-]*", str(iid)):
            errors.append(f"{kind}: id は英小文字・数字・ハイフンで書いてください: {iid}")
        if iid in ids:
            errors.append(f"id が重複しています: {iid}（{ids[iid]} と {kind}）")
        ids[iid] = kind

    for i, p in enumerate(d["publications"]):
        reg("publications", p, i)
        if p.get("kind") not in PUB_KINDS:
            errors.append(f"publications/{p.get('id')}: kind は {PUB_KINDS} のいずれか")
        if p.get("kind") == "other":
            if not p.get("text"):
                errors.append(f"publications/{p.get('id')}: other には text が必要です")
        else:
            for k in ("authors", "title", "venue", "date"):
                if not p.get(k):
                    errors.append(f"publications/{p.get('id')}: {k} がありません")
        if p.get("kind") == "journal" and p.get("hp", True) and not p.get("details"):
            errors.append(f"publications/{p.get('id')}: journal には details（巻号など）が必要です")
    for i, a in enumerate(d["awards"]):
        reg("awards", a, i)
        for k in ("title", "date"):
            if not a.get(k):
                errors.append(f"awards/{a.get('id')}: {k} がありません")
    for i, g in enumerate(d["grants"]):
        reg("grants", g, i)
    for i, e in enumerate(d["experience"]):
        reg("experience", e, i)
        if e.get("hp", True) and not e.get("label"):
            errors.append(f"experience/{e.get('id')}: label がありません")
    for i, pr in enumerate(d["projects"].get("items", [])):
        reg("projects", pr, i)

    # 日付の形式
    def chk_date(where, v):
        if v is None:
            return
        try:
            YM(v)
        except DataError as e:
            errors.append(f"{where}: {e}")

    for p in d["publications"]:
        chk_date(f"publications/{p.get('id')}", p.get("date"))
        if isinstance(p.get("cv"), dict):
            chk_date(f"publications/{p.get('id')}/cv", p["cv"].get("date"))
    for a in d["awards"]:
        chk_date(f"awards/{a.get('id')}", a.get("date"))
    for e in d["experience"] + d["grants"]:
        chk_date(f"{e.get('id')}", e.get("start"))
        chk_date(f"{e.get('id')}", e.get("end"))
    for n in d["news"].get("items", []):
        chk_date("news", n.get("date"))

    # 参照
    def ref(where, key, target):
        if key and key not in ids:
            errors.append(f"{where}: 参照先 {key} が見つかりません")
        elif key and target and ids[key] != target:
            errors.append(f"{where}: {key} は {target} ではありません（{ids[key]}）")

    for p in d["publications"]:
        for r in p.get("related", []) or []:
            ref(f"publications/{p['id']}.related", r, "publications")
    for a in d["awards"]:
        ref(f"awards/{a['id']}.paper", a.get("paper"), "publications")
    for e in d["experience"]:
        ref(f"experience/{e['id']}.grant", e.get("grant"), "grants")
    for pr in d["projects"].get("items", []):
        for r in pr.get("publications", []) or []:
            ref(f"projects/{pr['id']}.publications", r, "publications")
    for cid in d["projects"].get("carousel_order", []):
        ref("projects.carousel_order", cid, "projects")
    for n in d["news"].get("items", []):
        ref("news.award", n.get("award"), "awards")
        ref("news.publication", n.get("publication"), "publications")
        ref("news.grant", n.get("grant"), "grants")
    return errors


# --------------------------------------------------------------------------
# 言語（日本語版）
# --------------------------------------------------------------------------
LANGS = ["en", "ja"]


def _merge(base, over):
    """ja: の上書きを重ねる。辞書は再帰的に、辞書のリスト同士は同じ位置どうしで重ねる。"""
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _merge(base.get(k), v)
        return out
    if (isinstance(base, list) and isinstance(over, list) and over
            and all(isinstance(x, dict) for x in base + over)):
        return [_merge(base[i] if i < len(base) else {}, over[i]) if i < len(over) else base[i]
                for i in range(max(len(base), len(over)))]
    return over


def localize(x, lang):
    """データ全体から言語別の版を作る。

    各項目に ja: {...} があれば、日本語版ではその中の値で上書きします（無い項目は英語のまま）。
    英語版では ja: は取り除くだけです。
    """
    if isinstance(x, dict):
        out = {k: localize(v, lang) for k, v in x.items() if k != "ja"}
        if lang == "ja" and isinstance(x.get("ja"), dict):
            out = _merge(out, localize(x["ja"], lang))
        return out
    if isinstance(x, list):
        return [localize(v, lang) for v in x]
    return x


def index(items):
    return {x["id"]: x for x in items}


# --------------------------------------------------------------------------
# 著者
# --------------------------------------------------------------------------
def join_authors(names, use_and=True):
    names = list(names)
    if use_and and len(names) >= 2:
        if len(names) == 2:
            return f"{names[0]} and {names[1]}"
        return ", ".join(names[:-1]) + ", and " + names[-1]
    return ", ".join(names)


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)
