import unittest
from pathlib import Path

import collect_beauty_dart as B
import collect_trade as T

UNIT = '<TABLE><TR><TD>(단위 : 천개)</TD></TR></TABLE>'
CAPA_COL = ('<TABLE><TR><TH>사업부문</TH><TH>품목</TH><TH>사업소</TH><TH>생산가능수량</TH><TH>생산수량</TH><TH>평균가동률(%)</TH></TR>'
            '<TR><TD ROWSPAN="2">화장품</TD><TD ROWSPAN="2">기초</TD><TD>한국콜마㈜</TD><TD>573,962</TD><TD>470,556</TD><TD>82.0</TD></TR>'
            '<TR><TD>HK Kolmar USA</TD><TD>221,850</TD><TD>17,981</TD><TD>8.1</TD></TR></TABLE>')
CAPA_ROW = ('<TABLE><TR><TH ROWSPAN="2">품목</TH><TH ROWSPAN="2">구분</TH><TH>2026년</TH><TH>2025년</TH></TR><TR><TH>수량</TH><TH>수량</TH></TR>'
            '<TR><TD ROWSPAN="3">화장품용기 외</TD><TD>생산능력</TD><TD>642</TD><TD>768</TD></TR>'
            '<TR><TD>생산실적</TD><TD>548</TD><TD>627</TD></TR><TR><TD>가 동 률</TD><TD>85.4%</TD><TD>81.6%</TD></TR></TABLE>')
ROUTE = ('<TABLE><TR><TH>구분</TH><TH>판매경로</TH><TH>매출비중</TH></TR>'
         '<TR><TD>수출</TD><TD>회사 → Sales Partner → 제조판매업자</TD><TD>10.8%</TD></TR>'
         '<TR><TD>내수</TD><TD>회사 → 제조판매업자</TD><TD>40.1%</TD></TR></TABLE>')
SECOND = ('<TABLE><TR><TH>사업부문</TH><TH>품목</TH><TH>사업소</TH><TH>생산가능수량</TH><TH>생산수량</TH><TH>평균가동률(%)</TH></TR>'
          '<TR><TD>화장품</TD><TD>기초</TD><TD>중국</TD><TD>100</TD><TD>50</TD><TD>50.0</TD></TR></TABLE>')
DOC = ('<TITLE>I. 회사의 개요</TITLE><P>가동률 문단은 무시</P>'
       '<TITLE>II. 사업의 내용</TITLE><P>평균가동시간 기준으로 산출하였습니다. 2) 당해 사업연도의 가동률</P>' + UNIT + CAPA_COL +
       '<P>(나) 중국</P>' + UNIT + SECOND +
       '<P>설비는 별도로 갖추고 있지 않아 가동률은 생략합니다. 라. 생산 능력 및 생산 실적 (단위 : 백만개)</P>' + CAPA_ROW +
       '<P>주요 매출처 등 (2) 판매경로</P>' + ROUTE +
       '<P>주요 매출처로는 구다이글로벌, 애터미, 씨제이올리브영 등이 있으며 상위 5개사가 차지하는 비중은 41.2%입니다. '
       '주요 고객사는 북미 소재의 Sales Partner 및 글로벌 브랜드이며, 지역은 미국, 유럽 순입니다.</P>'
       '<TITLE>III. 재무에 관한 사항</TITLE>' + ROUTE)


class BeautyDartTest(unittest.TestCase):
    def test_tables_topics_titles_units(self):
        tbs = B.tables(DOC)
        self.assertEqual([t['topic'] for t in tbs], ['capa', 'capa', 'capa', 'route'])         # III. 뒤의 표는 안 본다
        self.assertEqual(tbs[0]['unit'], '천개')
        self.assertIn('(나) 중국', tbs[1]['title'])                                             # 머리말 같은 이어지는 표
        self.assertEqual(tbs[0]['rows'][1]['label'], '화장품 · 기초 · HK Kolmar USA')           # ROWSPAN 펼침
        self.assertEqual(tbs[2]['cols'], ['2026년 수량', '2025년 수량'])
        self.assertEqual(tbs[3]['rows'][0]['cells'], ['10.8%'])

    def test_utilization_column_and_row(self):
        tbs = B.tables(DOC)
        self.assertEqual(B.utilization(tbs[0]), [('화장품 · 기초 · 한국콜마㈜', '평균가동률(%)', 82.0),
                                                ('화장품 · 기초 · HK Kolmar USA', '평균가동률(%)', 8.1)])
        self.assertEqual(B.utilization(tbs[2]), [('화장품용기 외 · 가 동 률', '2026년 수량', 85.4),
                                                ('화장품용기 외 · 가 동 률', '2025년 수량', 81.6)])

    def test_buyer_notes(self):
        n = B.buyer_notes(B.text(B.section(DOC)))
        self.assertEqual(len(n), 1)                       # 회사 나열 + 비중 문장만, '북미 소재…' 설명은 뺀다
        self.assertEqual(n[0][1], 41.2)
        self.assertTrue(n[0][0].startswith('주요 매출처로는 구다이글로벌'))

    def test_title_takes_table_intro_sentence(self):
        self.assertIn('주요 매출처', B.title_of('끝입니다. 라. 주요 매출처 당사의 매출처는 채널별 매출 비중은 다음과 같습니다. (단위 : 백만원, %)'))
        self.assertEqual(B.title_of('갖추고 있지 않아 생략합니다. 라. 생산설비에 관한 사항'), '라. 생산설비에 관한 사항')

    def test_num_and_period(self):
        self.assertEqual(B.num('85.4%'), 85.4)
        self.assertEqual(B.num('(1,234)'), -1234.0)
        self.assertIsNone(B.num('구다이'))
        self.assertEqual(B.period_of('분기보고서 (2026.09)'), '2026-09')

    def test_save_roundtrip(self):
        conn = T.connect(Path(':memory:'))
        conn.executescript(B.SCHEMA)
        B.save(conn, '161890', 'r1', '분기보고서 (2026.09)', B.tables(DOC), [('주요 매출처로는 A, B 등이 있으며 41.2%입니다.', 41.2)])
        self.assertEqual(conn.execute("SELECT v FROM dart_util WHERE label LIKE '%한국콜마%'").fetchone()[0], 82.0)
        self.assertEqual(conn.execute('SELECT period, pct FROM dart_note').fetchone(), ('2026-09', 41.2))
        B.save(conn, '161890', 'r1', '분기보고서 (2026.09)', [], [])                   # 다시 받으면 덮어쓴다
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM dart_util').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
