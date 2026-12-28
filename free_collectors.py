#!/usr/bin/env python3
"""무료 공개 경로 역설계 수집기. 저빈도 1회 실행, 실패 시 중단 기록.
채널: 화해 SSR, 무신사 랭킹 JSON, 아마존 제3자 관찰 표, 카카오선물하기 랭킹 JSON, 올리브영 글로벌 주문 순위 JSON,
틱톡 Creative Center 해시태그(제3자 표), 틱톡샵 미국 뷰티 판매수량 순위(제3자 추정 표).
쿠키와 토큰은 쓰지 않는다. 로그인이나 봇 확인이 걸린 주소는 부르지 않는다.

2026-12-29 원천 확인
- 카카오선물하기: 순위 화면(gift.kakao.com/ranking/category/2)이 로그인 없이 부르는 조회 주소가 그대로 열린다. 그전에는 화면 껍데기만 받아 '자료 없음'으로 적었다.
- 올리브영 글로벌: Best Sellers 화면의 두 탭 가운데 Top Orders(글로벌몰 주문 순위)는 같은 사이트의 공개 주소로 받는다.
  Top in Korea(국내 판매 순위)는 별도 서버가 브라우저가 아닌 접근을 막는다(403). 돌아가지 않고 맥북 Chrome 화면 읽기로만 받는다(채널 oliveyoung).
- 틱톡샵: 받아만 두고 화면에 잇지 않았던 Deviantly 공개 표를 채널 tiktok_shop_us 로 싣는다.
"""
import json, re, sys, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from html import unescape
from pathlib import Path

KST = timezone(timedelta(hours=9))
BASE = Path(__file__).parent
OUT = BASE / "free-collection"
UA = {"User-Agent": "Mozilla/5.0", "Accept-Language": "ko-KR,ko;q=0.9"}
ORAL_HASHTAGS = {"#toothache", "#yellowteethcheck"}

def now():
    return datetime.now(KST).isoformat(timespec="seconds")

def fetch(url, referer=None, body=None):
    h = dict(UA)
    if referer: h["Referer"] = referer
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h.update({"Content-Type": "application/json", "Accept": "application/json"})
    req = urllib.request.Request(url, headers=h, data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.read().decode("utf-8", "replace")

def row(channel, market, category, rank, name, brand, price, currency, source, url, ts, note=""):
    return {"channel": channel, "market": market, "category": category, "rank": rank,
            "product_name": name, "brand": brand or "", "price": price, "currency": currency or "",
            "source_name": source, "source_url": url, "collected_at": ts,
            "last_success_at": ts, "status": "ok", "note": note}

def collect_hwahae(ts):
    url = "https://www.hwahae.co.kr/rankings"
    _, b = fetch(url)
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', b, re.S)
    if not m: raise RuntimeError("NEXT_DATA 없음, 구조 변경 신호")
    pp = json.loads(m.group(1))["props"]["pageProps"]
    details = pp["rankingProducts"]["data"]["details"]
    updated = pp["rankingProducts"]["data"]["meta"]["last_updated_at"]
    rows = []
    for i, d in enumerate(details[:20], 1):
        g = d.get("goods") or {}
        price = g.get("discount_price") or g.get("price")
        rows.append(row("hwahae", "KR", "beauty_trending", i, g.get("name") or (d.get("product") or {}).get("name", ""),
                        (d.get("brand") or {}).get("name", ""), price, "KRW",
                        "화해 공개 랭킹 SSR", url, ts, f"원천 업데이트 {updated}, 급상승 전체"))
    if len(rows) < 10: raise RuntimeError(f"행 수 부족 {len(rows)}")
    return rows, {"source_updated_at": updated}

def collect_musinsa(ts):
    url = "https://api.musinsa.com/api2/hm/v5/pans/ranking/sections/199?storeCode=musinsa&categoryCode=104000&contentsId="
    _, b = fetch(url, "https://www.musinsa.com/main/musinsa/ranking")
    d = json.loads(b)
    items = []
    for mod in d["data"]["modules"]:
        for it in mod.get("items") or []:
            info, img = it.get("info") or {}, it.get("image") or {}
            if info.get("productName") and img.get("rank"):
                items.append((img["rank"], info))
    items.sort(key=lambda x: x[0])
    rows = [row("musinsa", "KR", "beauty", r, info["productName"], info.get("brandName", ""),
                info.get("finalPrice"), "KRW", "무신사 공개 랭킹 JSON",
                "https://www.musinsa.com/main/musinsa/ranking", ts,
                "뷰티 전체 실시간, section 199 category 104000") for r, info in items[:30]]
    if len(rows) < 10: raise RuntimeError(f"행 수 부족 {len(rows)}, 빈 배열 신호")
    return rows, {}

def collect_amazon(ts):
    url = "https://www.webotee.com/amazon-best-sellers/us/beauty-personal-care/"
    _, b = fetch(url)
    # 표 행: Rank N 제품 $가격 날짜
    text = re.sub(r"<script.*?</script>", " ", b, flags=re.S)
    rows = []
    for m in re.finditer(r"Rank\s*</span>(\d+)</th>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>\s*\$([\d.]+).*?<time dateTime=\"([\d-]+)\"", text, re.S):
        name = unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
        name = re.sub(r"\s+", " ", name).strip()
        rows.append(row("amazon_us", "US", "beauty_personal_care", int(m.group(1)), name,
                        "", float(m.group(3)), "USD", "공개 제3자 관찰 표 경유 아마존 Best Sellers",
                        url, ts, f"가격 관찰일 {m.group(4)}"))
    rows = rows[:30]
    if len(rows) < 10: raise RuntimeError(f"표 행 부족 {len(rows)}, 구조 변경 신호")
    return rows, {}

def parse_compact(v):
    v=v.strip().replace(",","")
    mult={"K":1e3,"M":1e6,"B":1e9}
    return float(v[:-1])*mult[v[-1]] if v and v[-1] in mult else float(v)

def collect_tiktok_hashtags(ts):
    url="https://slashloop.dev/tools/tiktok-trends/beauty-personal-care/"
    _,b=fetch(url)
    rows=[]
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>",b,re.S):
        cells=[unescape(re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",c))).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>",r,re.S)]
        if len(cells)>=5 and cells[0].isdigit() and cells[1].startswith("#") and cells[1].lower() not in ORAL_HASHTAGS:
            rows.append({"channel":"tiktok_us","market":"US","category":"beauty_personal_care",
             "product_name":cells[1],"brand":"","trend_metric":"hashtag_views",
             "trend_value":parse_compact(cells[4]),"trend_period":"7d",
             "source_name":"Slashloop 공개 표 경유 TikTok Creative Center 상위 3개","source_url":url,
             "collected_at":ts,"last_success_at":ts,"status":"ok",
             "note":f"콘텐츠 트렌드, 판매 순위 아님. 게시물 {cells[2]}, 성장 {cells[3]}. 구강 주제 해시태그 제외"})
    if not rows: raise RuntimeError("해시태그 행 없음")
    return rows,{}

TIKTOK_SHOP_URL = "https://deviantly.ai/trending/products/beauty"
KAKAO_URL = "https://gift.kakao.com/ranking/category/2"
KAKAO_API = "https://gift.kakao.com/a/rank/v1/gift-rank/ranking-tab/category-tab/search"
OLIVEYOUNG_URL = "https://global.oliveyoung.com/display/page/best-seller"
OLIVEYOUNG_API = "https://global.oliveyoung.com/display/product/best-seller/order-best?ctgrNo=&langCode=en&dispPageTypeCode=30&isGlobal=true&showSoldoutProduct=true"

def text_of(cell):
    return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", cell))).strip()

def tiktok_shop_items(page):
    """Deviantly 공개 표의 한 줄: 순위, 제품(이름과 '상점 · 분류'), 30일 판매수량, 추정 매출, 평균가, 평점(리뷰 수)."""
    items = []
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        raw = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)
        cells = [text_of(c) for c in raw]
        if len(cells) >= 6 and cells[0].isdigit() and cells[1]:          # 무료로 공개하는 20위 아래는 이름이 가려져 온다: 싣지 않는다
            name = re.search(r'<(a|button)[^>]*class="pn[a-z]*\b[^"]*"[^>]*>(.*?)</\1>', raw[1], re.S)   # 무료 줄은 링크, 나머지는 단추
            sub = re.search(r'<span[^>]*class="[^"]*\bsub\b[^"]*"[^>]*>(.*?)</span>', raw[1], re.S)
            shop = text_of(sub.group(1)).split(" · ")[0] if sub else ""
            items.append({"rank": int(cells[0]), "product": cells[1], "name": text_of(name.group(2)) if name else (cells[1][:-len(text_of(sub.group(1)))].strip() if sub else cells[1]), "shop": shop,
                          "units_sold_30d": cells[2], "est_revenue": cells[3], "avg_price": cells[4], "rating_reviews": cells[5]})
    return items

def tiktok_shop_rows(items, ts):
    """판매 추정 순위 행. 상점 이름에서 'US Store', 'Official' 같은 꼬리를 떼어 브랜드 칸에 적는다. 가격을 가린 줄(—†)은 가격을 비운다."""
    rows = []
    for it in items:
        price = re.fullmatch(r"\$([\d,.]+)", it["avg_price"])
        brand = re.sub(r"\s*\b(US Store|US Shop|Official Store|Official Shop|Official|Store|Shop|US|USA)\b\.?\s*$", "", it.get("shop", ""), flags=re.I).strip()
        rate = re.match(r"([\d.]+)", it["rating_reviews"])
        r = row("tiktok_shop_us", "US", "beauty", it["rank"], it.get("name") or it["product"], brand,
                float(price.group(1).replace(",", "")) if price else None, "USD" if price else "",
                "Deviantly 공개 표, 틱톡샵 미국 뷰티 최근 30일 판매수량 순위(추정)", TIKTOK_SHOP_URL, ts,
                f"최근 30일 판매수량 {it['units_sold_30d']}개, 추정 매출 {it['est_revenue'].replace('— †', '가림').replace('—†', '가림')}. 제3자 추정이며 틱톡 공식 순위가 아님")
        if rate: r["rating"] = float(rate.group(1))
        rows.append(r)
    return rows

def collect_tiktok_shop(ts):
    _, b = fetch(TIKTOK_SHOP_URL)
    items = tiktok_shop_items(b)
    if len(items) < 10: raise RuntimeError(f"틱톡샵 행 부족 {len(items)}")
    (OUT / "tiktok-shop-beauty.json").write_text(json.dumps(
        {"source": "Deviantly 공개 표, TikTok Shop Beauty 최근 30일 판매수량 순위 추정", "source_url": TIKTOK_SHOP_URL,
         "collected_at": ts, "last_success_at": ts, "items": items}, ensure_ascii=False, indent=2))
    return tiktok_shop_rows(items, ts), {}

def kakao_rows(payload, ts):
    """카카오선물하기 랭킹 뷰티 전체. 응답의 products 순서가 순위다."""
    updated = payload.get("updatedAt") or ""
    rows = []
    for i, p in enumerate(payload.get("products") or [], 1):
        price = (p.get("price") or {}).get("sellingPrice")
        mid = next((v.get("mdisplayCategoryName") for v in p.get("displayCategoryViews") or [] if v.get("mdisplayCategoryName")), "")
        rows.append(row("kakao_gift", "KR", "beauty", i, p.get("name") or "", (p.get("brand") or {}).get("name", ""),
                        price, "KRW" if price is not None else "", "카카오선물하기 공개 랭킹 JSON, 뷰티 전체", KAKAO_URL, ts,
                        ", ".join(x for x in (f"원천 기준 {updated}" if updated else "", mid) if x)))
    return rows

def collect_kakao(ts):
    _, b = fetch(KAKAO_API, KAKAO_URL, {"navId": 2, "page": 0, "size": 20, "subNavId": 11100, "filters": {"searchFilters": []}})
    rows = kakao_rows(json.loads(b), ts)
    if len(rows) < 10: raise RuntimeError(f"행 수 부족 {len(rows)}")
    return rows, {}

def oliveyoung_rows(payload, ts):
    """올리브영 글로벌 Best Sellers 의 Top Orders(글로벌몰 주문 순위). 응답 순서가 순위다. 가격은 할인가(USD)."""
    rows = []
    for i, p in enumerate(payload[:30], 1):
        try: price = float(p.get("saleAmt") or p.get("nrmlAmt"))
        except (TypeError, ValueError): price = None
        r = row("oliveyoung_global", "GLOBAL", "top_orders", i, p.get("prdtName") or "", p.get("brandName") or "",
                price, "USD" if price is not None else "", "올리브영 글로벌 Best Sellers Top Orders 공개 JSON", OLIVEYOUNG_URL, ts,
                "글로벌몰 주문 순위, 국내 매장 판매 순위(Top in Korea)와 다름" + (f", 국문 {p['korPrdtName']}" if p.get("korPrdtName") else ""))
        try:
            r["rating"], r["review_count"] = float(p["avgScore"]), int(p["reviewCnt"])
        except (KeyError, TypeError, ValueError): pass
        rows.append(r)
    return rows

def collect_oliveyoung_global(ts):
    _, b = fetch(OLIVEYOUNG_API, OLIVEYOUNG_URL)
    rows = oliveyoung_rows(json.loads(b), ts)
    if len(rows) < 10: raise RuntimeError(f"행 수 부족 {len(rows)}")
    return rows, {}

def probe_blocked(name, url, referer=None):
    try:
        status, b = fetch(url, referer)
        return {"channel": name, "ok": False, "http": status, "bytes": len(b),
                "signal": "공개 셸만 확인, 순위 데이터 없음"}
    except urllib.error.HTTPError as e:
        return {"channel": name, "ok": False, "http": e.code, "signal": f"HTTP {e.code} 차단"}
    except Exception as e:
        return {"channel": name, "ok": False, "signal": f"{type(e).__name__}: {e}"}

def main():
    ts = now()
    OUT.mkdir(exist_ok=True)
    results, all_rows = {}, []
    for name, fn in [("hwahae", collect_hwahae), ("musinsa", collect_musinsa), ("amazon_us", collect_amazon), ("tiktok_us", collect_tiktok_hashtags),
                     ("kakao_gift", collect_kakao), ("oliveyoung_global", collect_oliveyoung_global), ("tiktok_shop_us", collect_tiktok_shop)]:
        try:
            rows, meta = fn(ts)
            rows = [r for r in rows if r.get("product_name")]       # 이름이 빈 줄 하나가 변환 전체를 막지 않게 여기서 뺀다
            if not rows: raise RuntimeError("이름이 있는 행이 없음")
            results[name] = {"ok": True, "rows": len(rows), "last_success_at": ts, **meta,
                             "top3": [f"{r.get('rank','')}위 {r.get('brand','')} {r['product_name']}".strip() for r in rows[:3]]}
            all_rows += rows
        except Exception as e:
            results[name] = {"ok": False, "signal": f"{type(e).__name__}: {e}", "attempt_at": ts}
    results["oliveyoung"] = probe_blocked(
        "oliveyoung",
        "https://product-ranking-service.oliveyoung.com/v1/pages/ranking/sales/products?region=KR&language-code=ko&margin-country-code=KR&delivery-country-code=KR",
        "https://global.oliveyoung.com/display/page/best-seller")
    results["oliveyoung"]["next"] = "Top in Korea 는 브라우저가 아닌 접근을 막는다. 돌아가지 않고 맥북 Chrome 화면 읽기(free-collection/mac-session-output.json)로만 받는다"
    envelope = {"schema_version": 1, "contract": "collector_output_envelope",
                "run": {"collector_id": "free_reverse_collectors", "attempt_at": ts,
                        "collector_status": "success" if all_rows else "failed",
                        "last_success_at": ts, "consecutive_failures": 0, "error_message": ""},
                "rows": all_rows}
    (OUT / "collector-output.json").write_text(json.dumps(envelope, ensure_ascii=False, indent=2))
    (OUT / "run-log.json").write_text(json.dumps({"run_at": ts, "channels": results}, ensure_ascii=False, indent=2))
    print(json.dumps({"run_at": ts, "channels": results}, ensure_ascii=False, indent=2))
    return 0 if all_rows else 2

if __name__ == "__main__":
    sys.exit(main())
