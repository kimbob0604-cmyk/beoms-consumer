"""
NH투자증권 리서치 '국가별 아마존 Top 100'(Skin Care) PDF → db/amazon.db → 사이트 화면용 dict (2026-11-30).

- PDF 1쪽에 나라 블록 6개(US·UK·DE / ES·FR·IT)가 2줄×3칸으로 놓여 있다. 글자 좌표(x·y)로 블록·열을 나눠 읽는다
  (순위 | 기업 | 브랜드 | 제품 | 가격(달러) | offer). 블록 머리의 '브랜드 개수'(Top 100 안 그 브랜드 제품 수)는 표에서 센 값과 맞춰 보고,
  안 맞으면 경고만 남긴다(억지로 맞추지 않음). 제품명 띄어쓰기는 PDF 그대로.
- 저장: db/amazon.db — report(보고서 1건) · item(한국 제품, 순위순) · header(블록 머리 브랜드 개수).
  같은 asof+category 를 다시 넣으면 바꿔 쓰고, 같은 파일(sha1)은 건너뛴다.
- build(conn) → consumer.json 의 'amazon' 키. 직전 보고서(같은 category)와 비교해 prev_rank·new·prev_n 을 붙인다.
  상장사 코드는 public/data/consumer.json 'stocks' 이름과 같은 기업만 붙인다(추측 매핑 없음).
- run_daily.py 가 --scan 을 부른다(~/Downloads 와 research/amazon/ 에서 파일명에 아마존·Top·100 이 든 PDF 중 새 것만).
  새 것이 없으면 조용히 0, 읽기 실패면 1.

  python3 amazon_top100.py ingest <pdf>...   # 직접 넣기
  python3 amazon_top100.py --scan            # 새 PDF 찾아 넣기
  python3 amazon_top100.py --status          # 쌓인 보고서 목록
"""
import hashlib
import json
import logging
import re
import sqlite3
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "db" / "amazon.db"
CONSUMER_JSON = ROOT / "public" / "data" / "consumer.json"
SCAN_DIRS = [Path.home() / "Downloads", ROOT / "research" / "amazon"]
CC_ORDER = ["US", "UK", "DE", "ES", "FR", "IT"]
CC_NAME = {"US": "미국", "UK": "영국", "DE": "독일", "ES": "스페인", "FR": "프랑스", "IT": "이탈리아"}
DEFAULT_SOURCE = "NH투자증권 리서치"

log = logging.getLogger("amazon_top100")

SCHEMA = """
CREATE TABLE IF NOT EXISTS report(
  id INTEGER PRIMARY KEY, asof TEXT, source TEXT, category TEXT, file TEXT,
  sha1 TEXT UNIQUE, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS item(
  report_id INTEGER, cc TEXT, rank INT, company TEXT, brand TEXT, product TEXT, price REAL, offer INT);
CREATE TABLE IF NOT EXISTS header(report_id INTEGER, cc TEXT, brand TEXT, n INT);
CREATE INDEX IF NOT EXISTS item_rep ON item(report_id, cc);
CREATE INDEX IF NOT EXISTS hdr_rep ON header(report_id, cc);
"""


def connect(path=None):
    p = Path(path) if path else DB_PATH
    if str(p) != ":memory:":
        p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.executescript(SCHEMA)
    return conn


# ---------------------------------------------------------------- 파싱

def _lines(words):
    """같은 줄(y 가까운) 단어끼리 묶어 x순으로."""
    out = []
    for w in sorted(words, key=lambda w: (w[1], w[0])):
        if out and abs(out[-1][0] - w[1]) < 1.5:
            out[-1][1].append(w)
        else:
            out.append([w[1], [w]])
    return [sorted(ws, key=lambda w: w[0]) for _, ws in out]


def parse_pdf(path):
    """PDF → {'asof','source','category','blocks':{cc:{'header':{brand:n},'items':[...]}}, 'warnings':[...]}"""
    import pymupdf
    doc = pymupdf.open(str(path))
    try:
        words = doc[0].get_text("words")
    finally:
        doc.close()
    top = " ".join(w[4] for w in words if w[1] < 74)
    m = re.search(r"(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})", top)
    if not m:
        raise ValueError("날짜 줄을 못 찾음")
    asof = f"{m.group(1)}T{m.group(2)}"
    lines = {}
    for ln in _lines([w for w in words if w[1] < 74]):
        t = [w[4] for w in ln]
        if t and t[0] in ("날짜", "주", "범위"):
            lines[t[0]] = " ".join(t[1:])
    category = lines.get("범위", "")
    source = lines.get("주", DEFAULT_SOURCE)
    fm = re.match(r"NH([가-힣]{2,4})_", Path(path).name)
    if fm and "(" not in source:
        source = f"{source}({fm.group(1)})"

    titles = [w for w in words if re.fullmatch(r"[가-힣]+\(([A-Z]{2})\)", w[4])]
    heads = [w for w in words if w[4] == "순위"]
    if not titles or len(heads) != len(titles):
        raise ValueError(f"블록 머리 {len(titles)}개·표 머리 {len(heads)}개 — 모양이 다름")
    warnings = []
    blocks = {}
    for t in titles:
        cc = re.search(r"\(([A-Z]{2})\)", t[4]).group(1)
        # 이 블록의 표 머리: 제목 바로 아래 같은 x 근처의 '순위'
        h = min((h for h in heads if h[1] > t[1] and abs(h[0] - t[0]) < 12), key=lambda h: h[1])
        bx = h[0]
        hy = h[1]
        # 열 머리 x
        cols = {}
        for w in words:
            if abs(w[1] - hy) < 1.5 and bx - 1 <= w[0] < bx + 170 and w[4] in ("기업", "브랜드", "제품", "가격(달러)"):
                cols[w[4]] = w[0]
        if len(cols) != 4:
            raise ValueError(f"{cc} 열 머리를 못 찾음: {sorted(cols)}")
        x_comp = bx + 14.5            # 순위 | 기업
        x_brand = bx + 37.5           # 기업 | 브랜드
        x_prod = bx + 60              # 브랜드 | 제품
        x_price = cols["가격(달러)"] - 8   # 제품 | 가격
        x_end = bx + 157
        # 블록 아래 끝: 같은 x 대역에서 다음 제목(아래 줄)이 있으면 그 위까지
        below = [o[1] for o in titles if o[1] > t[1] + 5 and abs(o[0] - t[0]) < 12]
        y_end = min(below) - 2 if below else 1e9
        ty = t[1]
        # 머리 브랜드 개수: 제목~표 머리 사이, 제목 단어를 뺀 줄
        header = {}
        hw = [w for w in words if ty - 1 < w[1] < hy - 1 and bx - 6 <= w[0] < x_end and w is not t]
        for ln in _lines(hw):
            toks = [w[4] for w in ln if w[0] > bx + 5 or w[4] != t[4]]
            toks = [x for x in toks if x != t[4]]
            if len(toks) >= 2 and toks[-1].isdigit():
                header[" ".join(toks[:-1])] = int(toks[-1])
        # 행: 순위 열 숫자 단어
        body = [w for w in words if hy + 2 < w[1] < y_end and bx - 6 <= w[0] < x_end]
        ranks = [w for w in body if w[0] < x_comp and w[4].isdigit()]
        rows = {id(r): [] for r in ranks}
        for w in body:
            if w in ranks:
                continue
            r = min(ranks, key=lambda r: abs(r[1] - w[1]), default=None)
            if r is not None and abs(r[1] - w[1]) < 2.2:
                rows[id(r)].append(w)
        items = []
        for r in sorted(ranks, key=lambda r: r[1]):
            ws = sorted(rows[id(r)], key=lambda w: w[0])
            comp, brand, prod, price, offer = [], [], [], None, False
            for w in ws:
                x, s = w[0], w[4]
                if x >= x_price and s == "offer":
                    offer = True
                elif x >= x_price and re.fullmatch(r"[\d,]+\.\d+", s):
                    price = float(s.replace(",", ""))
                elif x < x_brand:
                    comp.append(s)
                elif x < x_prod:
                    brand.append(s)
                else:
                    prod.append(s)
            if not (comp and brand and prod) or price is None:
                warnings.append(f"{cc} {r[4]}위 행 읽기 불완전: {' '.join(w[4] for w in ws)}")
            items.append({"rank": int(r[4]), "company": " ".join(comp), "brand": " ".join(brand),
                          "product": " ".join(prod), "price": price, "offer": offer})
        # 머리 개수 대조: 머리는 몇 개 브랜드·기업만 보여 준다(브랜드명이면 브랜드 수, 기업명이면 기업 수와 비교)
        cnt_b, cnt_c = {}, {}
        for it in items:
            cnt_b[it["brand"]] = cnt_b.get(it["brand"], 0) + 1
            cnt_c[it["company"]] = cnt_c.get(it["company"], 0) + 1
        for k, n in header.items():
            got = cnt_b[k] if k in cnt_b else cnt_c.get(k, 0)
            if got != n:
                warnings.append(f"{cc} 머리 개수 불일치 {k}: 머리 {n} · 표 {got}")
        blocks[cc] = {"header": header, "items": items}
    return {"asof": asof, "source": source, "category": category, "blocks": blocks, "warnings": warnings}


# ---------------------------------------------------------------- 저장

def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ingest(conn, path):
    """PDF 한 건 넣기. 반환: 'new' | 'replaced' | 'dup'. 파싱 실패는 예외."""
    path = Path(path)
    sha = _sha1(path)
    if conn.execute("SELECT 1 FROM report WHERE sha1=?", (sha,)).fetchone():
        return "dup"
    rep = parse_pdf(path)
    for w in rep["warnings"]:
        log.warning("%s: %s", path.name, w)
    if len(rep["blocks"]) != 6:
        raise ValueError(f"나라 블록 {len(rep['blocks'])}개 (6개여야 함): {sorted(rep['blocks'])}")
    old = conn.execute("SELECT id FROM report WHERE asof=? AND category=?", (rep["asof"], rep["category"])).fetchall()
    with conn:
        for (oid,) in old:
            conn.execute("DELETE FROM item WHERE report_id=?", (oid,))
            conn.execute("DELETE FROM header WHERE report_id=?", (oid,))
            conn.execute("DELETE FROM report WHERE id=?", (oid,))
        cur = conn.execute(
            "INSERT INTO report(asof,source,category,file,sha1,ingested_at) VALUES(?,?,?,?,?,?)",
            (rep["asof"], rep["source"], rep["category"], path.name, sha, datetime.now().isoformat(timespec="seconds")))
        rid = cur.lastrowid
        for cc, b in rep["blocks"].items():
            for it in b["items"]:
                conn.execute("INSERT INTO item VALUES(?,?,?,?,?,?,?,?)",
                             (rid, cc, it["rank"], it["company"], it["brand"], it["product"], it["price"], int(it["offer"])))
            for br, n in b["header"].items():
                conn.execute("INSERT INTO header VALUES(?,?,?,?)", (rid, cc, br, n))
    return "replaced" if old else "new"


def scan_files():
    out = []
    for d in SCAN_DIRS:
        if not d.is_dir():
            continue
        for p in d.glob("*.pdf"):
            n = unicodedata.normalize("NFC", p.name).lower()
            if "top" in n and "100" in n and ("아마존" in n or "amazon" in n):
                out.append(p)
    return sorted(out)


def scan(conn):
    """새 PDF 만 넣기. 반환: 종료 코드(0 정상, 1 읽기 실패)."""
    rc = 0
    for p in scan_files():
        try:
            r = ingest(conn, p)
        except Exception as e:  # noqa: BLE001
            log.error("%s 읽기 실패: %s", p.name, e)
            rc = 1
            continue
        if r != "dup":
            print(f"amazon_top100: {p.name} → {r}")
    return rc


# ---------------------------------------------------------------- 화면용 dict

def _codes():
    try:
        st = json.loads(CONSUMER_JSON.read_text(encoding="utf-8")).get("stocks", [])
    except (OSError, ValueError):
        return {}
    return {s["n"]: s["c"] for s in st if s.get("n") and s.get("c")}


def _norm(s):
    return re.sub(r"\s+", "", s or "").lower()


def _load(conn, rid):
    items = {cc: [] for cc in CC_ORDER}
    for cc, rk, co, br, pr, pc, of in conn.execute(
            "SELECT cc,rank,company,brand,product,price,offer FROM item WHERE report_id=? ORDER BY rank", (rid,)):
        items.setdefault(cc, []).append({"rank": rk, "company": co, "brand": br, "product": pr, "price": pc, "offer": bool(of)})
    head = {}
    for cc, br, n in conn.execute("SELECT cc,brand,n FROM header WHERE report_id=? ORDER BY rowid", (rid,)):
        head.setdefault(cc, {})[br] = n
    return items, head


def _fmt_asof(a):
    return a.replace("T", " ")


def _company_counts(items):
    c = {}
    for it in items:
        c[it["company"]] = c.get(it["company"], 0) + 1
    return c


def build(conn, codes=None):
    codes = _codes() if codes is None else codes
    last = conn.execute("SELECT id,asof,source,category FROM report ORDER BY asof DESC, id DESC LIMIT 1").fetchone()
    if not last:
        return {}
    rid, asof, source, category = last
    prev = conn.execute("SELECT id,asof FROM report WHERE category=? AND asof<? ORDER BY asof DESC LIMIT 1",
                        (category, asof)).fetchone()
    items, head = _load(conn, rid)
    pitems = _load(conn, prev[0])[0] if prev else None

    countries = []
    comp = {}
    for cc in CC_ORDER:
        its = items.get(cc, [])
        pmap = {}
        if pitems is not None:
            for it in pitems.get(cc, []):
                pmap.setdefault((cc, it["brand"], _norm(it["product"])), it["rank"])
        out_items = []
        for it in its:
            key = (cc, it["brand"], _norm(it["product"]))
            pr = pmap.get(key)
            out_items.append({**it, "code": codes.get(it["company"]), "prev_rank": pr,
                              "new": pitems is not None and pr is None})
        cnt = _company_counts(its)
        pcnt = _company_counts(pitems.get(cc, [])) if pitems is not None else None
        best = {}
        for it in its:
            best.setdefault(it["company"], it["rank"])
        by_company = [{"company": c, "code": codes.get(c), "n": n,
                       "prev_n": (pcnt.get(c, 0) if pcnt is not None else None), "best": best[c]}
                      for c, n in sorted(cnt.items(), key=lambda kv: (-kv[1], best[kv[0]]))]
        countries.append({"cc": cc, "name": CC_NAME[cc], "n": len(its), "header": head.get(cc, {}),
                          "by_company": by_company, "items": out_items})
        for it in its:
            c = comp.setdefault(it["company"], {"company": it["company"], "code": codes.get(it["company"]),
                                                "total": 0, "by_cc": {}, "prev_total": None, "top10": 0})
            c["total"] += 1
            c["by_cc"][cc] = c["by_cc"].get(cc, 0) + 1
            if it["rank"] <= 10:
                c["top10"] += 1
    if pitems is not None:
        for c in comp.values():
            c["prev_total"] = 0
        for cc, its in pitems.items():
            for it in its:
                if it["company"] in comp:
                    comp[it["company"]]["prev_total"] += 1
    companies = sorted(comp.values(), key=lambda c: (-c["total"], c["company"]))

    # 추이: 최근 30개 보고서, 상장사 + 그 보고서 상위 10개 기업
    history = []
    reps = conn.execute("SELECT id,asof FROM report WHERE category=? ORDER BY asof DESC LIMIT 30", (category,)).fetchall()
    for r_id, r_asof in sorted(reps, key=lambda r: r[1]):
        tot = {}
        for its in _load(conn, r_id)[0].values():
            for c, n in _company_counts(its).items():
                tot[c] = tot.get(c, 0) + n
        top = {c for c, _ in sorted(tot.items(), key=lambda kv: -kv[1])[:10]}
        for c, n in sorted(tot.items(), key=lambda kv: -kv[1]):
            if c in codes or c in top:
                history.append({"asof": _fmt_asof(r_asof), "company": c, "total": n})
    return {"asof": _fmt_asof(asof), "source": source, "category": category,
            "prev_asof": _fmt_asof(prev[1]) if prev else None,
            "countries": countries, "companies": companies, "history": history}


# ---------------------------------------------------------------- CLI

def status(conn):
    rows = conn.execute("SELECT r.id,r.asof,r.category,r.file,(SELECT COUNT(*) FROM item i WHERE i.report_id=r.id) "
                        "FROM report r ORDER BY r.asof").fetchall()
    if not rows:
        print("amazon_top100: 보고서 없음")
    for rid, asof, cat, f, n in rows:
        print(f"#{rid} {_fmt_asof(asof)} {cat} 제품 {n}건 ({f})")


def main(argv):
    logging.basicConfig(level=logging.WARNING, format="amazon_top100: %(levelname)s %(message)s")
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    conn = connect()
    try:
        if argv[0] == "--scan":
            return scan(conn)
        if argv[0] == "--status":
            status(conn)
            return 0
        if argv[0] == "ingest":
            rc = 0
            for p in argv[1:]:
                try:
                    print(f"{Path(p).name} → {ingest(conn, p)}")
                except Exception as e:  # noqa: BLE001
                    log.error("%s 읽기 실패: %s", p, e)
                    rc = 1
            return rc
    finally:
        conn.close()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
