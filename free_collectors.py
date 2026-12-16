#!/usr/bin/env python3
"""무료 공개 경로 역설계 수집기. 저빈도 1회 실행, 실패 시 중단 기록.
채널: 화해 SSR, 무신사 랭킹 JSON, 아마존 제3자 관찰 표, 올리브영 글로벌 랭킹 JSON 시도, 카카오선물하기 공개 셸 확인, 틱톡 Creative Center 공개 셸 확인.
쿠키와 토큰은 쓰지 않는다.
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

def fetch(url, referer=None):
    h = dict(UA)
    if referer: h["Referer"] = referer
    req = urllib.request.Request(url, headers=h)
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

def collect_tiktok_shop(ts):
    url="https://deviantly.ai/trending/products/beauty"
    _,b=fetch(url)
    items=[]
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>",b,re.S):
        cells=[unescape(re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",c))).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>",r,re.S)]
        if len(cells)>=6 and cells[0].isdigit():
            items.append({"rank":int(cells[0]),"product":cells[1],"units_sold_30d":cells[2],
                          "est_revenue":cells[3],"avg_price":cells[4],"rating_reviews":cells[5]})
    if len(items)<10: raise RuntimeError(f"틱톡샵 행 부족 {len(items)}")
    return items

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
    for name, fn in [("hwahae", collect_hwahae), ("musinsa", collect_musinsa), ("amazon_us", collect_amazon), ("tiktok_us", collect_tiktok_hashtags)]:
        try:
            rows, meta = fn(ts)
            results[name] = {"ok": True, "rows": len(rows), "last_success_at": ts, **meta,
                             "top3": [f"{r.get('rank','')}위 {r.get('brand','')} {r['product_name']}".strip() for r in rows[:3]]}
            all_rows += rows
        except Exception as e:
            results[name] = {"ok": False, "signal": f"{type(e).__name__}: {e}", "attempt_at": ts}
    results["oliveyoung"] = probe_blocked(
        "oliveyoung",
        "https://product-ranking-service.oliveyoung.com/v1/pages/ranking/sales/products?region=KR&language-code=ko&margin-country-code=KR&delivery-country-code=KR",
        "https://global.oliveyoung.com/display/page/best-seller")
    results["oliveyoung"]["next"] = "맥북 브라우저 세션에서 같은 엔드포인트 1회 확인, 국내몰 HTML은 데이터센터 IP 403"
    results["kakao_gift"] = probe_blocked("kakao_gift", "https://gift.kakao.com/ranking")
    results["kakao_gift"]["next"] = "공식 API 없음, 맥북 로그인 브라우저 화면 읽기 구조 필요"
    try:
        shop_items = collect_tiktok_shop(ts)
        (OUT / "tiktok-shop-beauty.json").write_text(json.dumps(
            {"source":"Deviantly 공개 표, TikTok Shop Beauty 최근 30일 판매수량 순위 추정",
             "source_url":"https://deviantly.ai/trending/products/beauty",
             "collected_at":ts,"last_success_at":ts,"items":shop_items},ensure_ascii=False,indent=2))
        results["tiktok_shop_us"]={"ok":True,"rows":len(shop_items),"last_success_at":ts,
            "top3":[f"{i['rank']}위 {i['product']}" for i in shop_items[:3]],
            "note":"판매 추정 별도 층, 콘텐츠 트렌드와 합치지 않음"}
    except Exception as e:
        results["tiktok_shop_us"]={"ok":False,"signal":f"{type(e).__name__}: {e}","attempt_at":ts}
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
