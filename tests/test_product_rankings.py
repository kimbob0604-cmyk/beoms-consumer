import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from collect_product_rankings import clean_items, normalize_name, parse_rankings


def test_bundle_variants_merge():
    items = clean_items([
        "아토베리어365 크림 80ml 3개",
        "아토베리어365 크림 80ml 4개",
        "아토베리어365 크림 80ml 2개",
        "에센셜 마스크 팩",
    ])
    assert [i["name"] for i in items] == ["아토베리어365 크림 80ml 3개", "에센셜 마스크 팩"]
    assert items[0]["note"] == "묶음 3종 합침"


def test_irrelevant_removed():
    items = clean_items([
        "헤어 드라이기", "판고데기", "테이크핏 단백질 음료",
        "레이지 선데이 EDT 30ml", "록시땅 핸드크림", "베이비 페이스앤바디 로션",
        "달바 퍼플 톤업 선크림 50ml",
    ])
    assert [i["name"] for i in items] == ["달바 퍼플 톤업 선크림 50ml"]


def test_normalize_promo():
    assert normalize_name("[어워즈] 메디힐 에센셜 마스크팩 + 증정") == "메디힐 에센셜 마스크팩"


def test_parse_rankings():
    html = """<html><body><h2>상품 랭킹</h2>
    <h3>올리브영</h3><p>TOP 10</p><p>달바 퍼플 톤업 선크림 50ml</p><p>메디힐 에센셜 마스크팩</p>
    <h3>무신사</h3><p>TOP 10</p><p>아토베리어365 크림 80ml 3개</p><p>아토베리어365 크림 80ml 2개</p><p>헤어 드라이기</p>
    </body></html>"""
    result = parse_rankings(html)
    assert result["올리브영"]["count"] == 2
    assert result["무신사"]["count"] == 1
