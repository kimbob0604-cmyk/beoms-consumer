"""이 컴퓨터에서만 보는 서버.  python3 serve.py [포트]   → http://127.0.0.1:8790

public/ 에 없는 파일은 범스보드 public/ 에서 그대로 내준다(읽기만):
공용 스크립트·스타일(util.js·plot.js·stock.js·fund.js·dartfmt.js·app.css)과 종목 패널 데이터
(data/chart·stocks·etf·dart·fund, quotes.json·names.json). 그래서 종목 이름을 누르면 범스보드와 같은 패널이 열린다.
"""
import http.server
import os
import sys
from pathlib import Path

import dash

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get('PORT', 8790))
PUBLIC = (Path(__file__).resolve().parent / 'public').resolve()
FALLBACK = dash.DASH_PUBLIC.resolve()


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, '.js': 'text/javascript'}

    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(PUBLIC), **k)

    def translate_path(self, path):
        own = super().translate_path(path)
        if os.path.exists(own):
            return own
        rel = Path(own).resolve().relative_to(PUBLIC) if Path(own).resolve().is_relative_to(PUBLIC) else None
        if rel is not None:
            other = (FALLBACK / rel).resolve()
            if other.is_relative_to(FALLBACK) and other.exists():
                return str(other)
        return own

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def log_request(self, code='-', size='-'):      # 1분마다 받는 데이터 요청으로 터미널이 차지 않게 4xx·5xx 만
        if str(getattr(code, 'value', code))[:1] in '45':
            super().log_request(code, size)


if __name__ == '__main__':
    with http.server.ThreadingHTTPServer(('127.0.0.1', PORT), Handler) as s:
        print(f'http://127.0.0.1:{PORT}', flush=True)
        s.serve_forever()
