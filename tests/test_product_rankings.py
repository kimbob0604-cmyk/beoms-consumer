import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import collect_product_rankings as R  # noqa: E402

NOW = datetime(2026, 12, 14, 21, 0, tzinfo=R.KST)
OLD = {'ok_at': '2026-12-13', 'ok': True, 'malls': [{'name': '올리브영', 'items': [{'rank': 1, 'name': '달바 선크림'}]}]}
PAGE = ('<h2>상품 랭킹</h2><h3>올리브영</h3><p>TOP 10</p><p>달바 퍼플 톤업 선크림 50ml</p><p>헤어 드라이기</p><p>메디힐 에센셜 마스크팩</p>'
        '<h3>무신사</h3><p>아토베리어365 크림 80ml 3개</p><p>아토베리어365 크림 80ml 2개</p><p>[어워즈] 비글로우 파운데이션 + 증정</p><h2>최근 이벤트</h2><p>팝업</p>')


class ProductRankings(unittest.TestCase):
    def test_success_replaces_and_stamps(self):
        d, code = R.collect(OLD, NOW, lambda: PAGE)
        self.assertEqual((code, d['ok'], d['ok_at']), (0, True, '2026-12-14T21:00+09:00'))
        # 무관 항목과 묶음을 빼도 몰의 원래 순위 번호는 그대로
        self.assertEqual([(i['rank'], i['name']) for i in d['malls'][0]['items']], [(1, '달바 퍼플 톤업 선크림 50ml'), (3, '메디힐 에센셜 마스크팩')])
        self.assertEqual([(i['rank'], i['name']) for i in d['malls'][1]['items']], [(1, '아토베리어365 크림 80ml 3개'), (3, '비글로우 파운데이션')])

    def test_empty_page_keeps_old(self):
        """2026-12-14 실제 모양: 제목만 있고 목록이 없다"""
        d, code = R.collect(OLD, NOW, lambda: '<h2>상품 랭킹</h2><p>국내 4개 몰 TOP 10</p><h2>최근 이벤트</h2>')
        self.assertEqual((code, d['ok'], d['why']), (4, False, R.NO_LIST))
        self.assertEqual((d['ok_at'], d['malls']), (OLD['ok_at'], OLD['malls']))
        self.assertEqual(d['tried_at'], '2026-12-14T21:00+09:00')

    def test_network_error_keeps_old(self):
        def boom():
            raise OSError('timeout')
        d, code = R.collect(OLD, NOW, boom)
        self.assertEqual((code, d['why'], d['ok_at'], d['malls']), (1, R.NO_LINK, OLD['ok_at'], OLD['malls']))

    def test_odd_layout_is_not_trusted(self):
        """브랜드, 가격 줄이 섞여 열 줄을 넘으면 받지 않는다"""
        odd = '<h2>상품 랭킹</h2>' + ''.join(f'<h3>{m}</h3>' + '<p>브랜드 이름</p><p>제품 이름</p>' * 10 for m in R.MALLS)
        self.assertEqual(R.parse(odd), [])

    def test_import_rejects_older(self):
        given = {'ok_at': '2026-12-12', 'malls': [{'name': '화해', 'items': [{'rank': 1, 'name': '토너 패드'}]}]}
        with self.assertRaises(SystemExit):
            R.put(OLD, given)
        self.assertEqual(R.put(OLD, {**given, 'ok_at': '2026-12-15'})['ok_at'], '2026-12-15')


if __name__ == '__main__':
    unittest.main()
