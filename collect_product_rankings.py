#!/usr/bin/env python3
"""CatchMoments 공개 프론트에서 몰별 상품 랭킹 TOP 10을 수집한다.

핵심 화장품만 남긴다: 같은 몰 안의 묶음 변형(2개·3개·4개)은 하나로 합치고,
헤어기기·음료·향수·핸드/바디 선물세트·베이비 제품 같은 무관 항목은 뺀다.
제거로 줄어든 개수는 채우지 않고 정리 후 개수를 그대로 기록한다.
수집에 실패하면 예외로 종료해 run_daily가 직전 값을 유지하게 한다.
"""
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

URL = "https://catchmoments.ai/"
OUT = Path(__file__).parent / "public" / "data" / "product_rankings.json"
MALLS = ["올리브영", "화해", "무신사", "카카오선물하기"]
IRRELEVANT = (
    "헤어 드라이기", "드라이기", "판고데기", "고데기", "테이크핏",
    "단백질", "향수", "오드뚜왈렛", "오드퍼퓸", "EDT", "EDP",
    "핸드크림", "바디크림", "코롱", "베이비", "부스팅젤",
)
KST = timezone(timedelta(hours=9))


def normalize_name(name):
    name = re.sub(r"^\[[^\]]*\]\s*", "", name.strip())
    name = re.split(r"\s*\+\s*(증정|기획|사은품)", name)[0]
    name = re.sub(r"\s+", " ", name).strip(" ·-")
    return name


def bundle_key(name):
    key = re.sub(r"\d+\s*(개|세트|입|팩)", "", name)
    key = re.sub(r"\s+", "", key).lower()
    return key


def is_irrelevant(name):
    return any(word in name for word in IRRELEVANT)


def clean_items(names, limit=10):
    items, seen = [], {}
    for raw in names:
        name = normalize_name(raw)
        if not name or len(name) < 3 or is_irrelevant(name):
            continue
        key = bundle_key(name)
        if key in seen:
            seen[key]["variants"] = seen[key].get("variants", 1) + 1
            continue
        item = {"rank": len(items) + 1, "name": name}
        seen[key] = item
        items.append(item)
        if len(items) >= limit:
            break
    for item in items:
        if item.get("variants"):
            item["note"] = f"묶음 {item.pop('variants')}종 합침"
    return items


class TextLines(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if self.skip:
            return
        text = re.sub(r"\s+", " ", data).strip()
        if text:
            self.lines.append(text)


def parse_rankings(html):
    parser = TextLines()
    parser.feed(html)
    lines = parser.lines
    start = next((i for i, l in enumerate(lines) if "상품 랭킹" in l), 0)
    lines = lines[start:]
    positions = {}
    for i, line in enumerate(lines):
        for mall in MALLS:
            if mall not in positions and (line == mall or line.startswith(mall + " ")):
                positions[mall] = i
    ordered = sorted(positions.items(), key=lambda kv: kv[1])
    result = {}
    for idx, (mall, pos) in enumerate(ordered):
        end = ordered[idx + 1][1] if idx + 1 < len(ordered) else min(len(lines), pos + 80)
        candidates = []
        for line in lines[pos + 1:end]:
            if line in ("TOP 10", "전체보기") or "수집" in line or line.isdigit():
                continue
            if len(line) < 4 or len(line) > 90:
                continue
            candidates.append(line)
        items = clean_items(candidates)
        if items:
            result[mall] = {"count": len(items), "items": items}
    return result


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 beoms-consumer"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        html = resp.read().decode("utf-8", "replace")
    malls = parse_rankings(html)
    if len(malls) < 2:
        raise SystemExit(f"상품 랭킹 파싱 실패: 몰 {len(malls)}개만 찾음, 직전 값 유지")
    payload = {
        "source": "CatchMoments 공개 프론트",
        "source_url": URL,
        "collected_at": datetime.now(KST).isoformat(timespec="seconds"),
        "rule": "핵심 화장품만, 묶음 중복 합침, 무관 항목 제거, 정리 후 개수 표기",
        "malls": malls,
    }
    if "--dry-run" in sys.argv:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("product_rankings:", {m: v["count"] for m, v in malls.items()})


if __name__ == "__main__":
    main()
