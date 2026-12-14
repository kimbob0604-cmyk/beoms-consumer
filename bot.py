"""텔레그램 봇 @beomjun_consumer_bot 으로 보내기 — 컨슈머 알림은 전부 이 봇 하나로 나간다 (2026-11-26).

- 설정은 CONSUMER_TG_TOKEN · CONSUMER_TG_CHAT · CONSUMER_TG_ENABLED 만 본다. 환경변수가 있으면 그것, 없으면 이 폴더 .env.
  옛 대시보드 봇(TELEGRAM_BOT_TOKEN·TELEGRAM_CHAT_ID·EXPORT_TG_ENABLED)으로는 일부러 넘어가지 않는다 — 비어 있으면 안 보낸다.
- 쓰는 곳: export_watch.py(월간 수출 확정치 — 차트 사진 + 표 글), medical_alert.py(월간 의료관광 — 차트 두 장 묶음 + 글), consumer_bot.py(데일리 브리프·뉴스 모음·주간 모멘텀),
  channel_forward.py(다올 박종현 채널의 아마존·틱톡 글 링크),
  범스보드 earn_alert.py(실적 공시 속보 — 범스보드 tg_notify.py 가 이 폴더 .env 의 같은 값을 읽는다).
- 처음 설정: python3 consumer_bot.py setup (토큰 확인, 봇에게 /start 를 보낸 대화 번호를 찾아 .env 에 적는다)
"""
import html
import os
import re
from pathlib import Path

import requests

ENV = Path(__file__).resolve().with_name('.env')
LIMIT = 3900                      # 텔레그램 한 통 4,096자 — HTML 태그 여유를 두고 자른다


def _file() -> dict:
    out = {}
    if ENV.exists():
        for line in ENV.read_text(encoding='utf-8').splitlines():
            k, _, v = line.strip().partition('=')
            if k and not k.startswith('#'):
                out[k.strip()] = v.strip().strip('"\'')
    return out


def setting(name: str) -> str:
    return (os.environ.get(name) or _file().get(name) or '').strip()


def tg_target():
    """(토큰, 방, 켜짐)"""
    return setting('CONSUMER_TG_TOKEN'), setting('CONSUMER_TG_CHAT'), setting('CONSUMER_TG_ENABLED') == '1'


def chunks(text: str, limit: int = LIMIT) -> list:
    """줄 단위로 limit 안에 들어가게 나눈다 (한 줄이 limit 보다 길면 그 줄만 자른다)"""
    out, cur = [], ''
    for line in text.split('\n'):
        while len(line) > limit:
            if cur:
                out.append(cur)
                cur = ''
            out.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) + 1 > limit:
            out.append(cur)
            cur = line
        else:
            cur = f'{cur}\n{line}' if cur else line
    if cur:
        out.append(cur)
    return out


def send(text: str, token: str, chat: str, preview: bool = False) -> None:
    """preview=True: 글 속 첫 링크의 미리보기를 펼친다 (channel_forward.py — 채널 글 카드)"""
    for part in chunks(text):
        r = requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                          data={'chat_id': chat, 'text': part, 'parse_mode': 'HTML', 'disable_web_page_preview': 'false' if preview else 'true'},
                          timeout=20)
        if r.status_code != 200 or not r.json().get('ok'):
            raise RuntimeError(f'텔레그램 전송 실패 HTTP {r.status_code}: {r.text[:200]}')


CAPTION_MAX = 1024          # 사진 설명 한도. 텔레그램은 HTML 태그를 뺀 글자로 센다


def caption_len(text: str) -> int:
    """태그를 빼고 &amp; 같은 표기를 푼 글자 수 (텔레그램과 같은 UTF-16 단위)"""
    return len(html.unescape(re.sub(r'<[^>]+>', '', text)).encode('utf-16-le')) // 2


def send_photo(path, caption: str, token: str, chat: str, silent: bool = False) -> None:
    """그림 한 장 + 설명(HTML, 태그 빼고 1,024자까지). silent=True 는 알림 소리 없이. export_watch.py(월간 수출 확정치)"""
    if caption_len(caption) > CAPTION_MAX:
        caption = caption[:1020]
    with open(path, 'rb') as f:
        r = requests.post(f'https://api.telegram.org/bot{token}/sendPhoto',
                          data={'chat_id': chat, 'caption': caption, 'parse_mode': 'HTML', 'disable_notification': 'true' if silent else 'false'},
                          files={'photo': (Path(path).name, f, 'image/png')}, timeout=60)
    if r.status_code != 200 or not r.json().get('ok'):
        raise RuntimeError(f'텔레그램 사진 전송 실패 HTTP {r.status_code}: {r.text[:200]}')


def send_album(paths: list, caption: str, token: str, chat: str) -> None:
    """그림 여러 장을 한 묶음으로 + 첫 장 아래 설명(HTML, 1,024자까지). medical_alert.py — 다올식 차트 두 장 + 숫자 글"""
    import json
    media = [{'type': 'photo', 'media': f'attach://p{i}'} for i in range(len(paths))]
    media[0].update(caption=caption[:1020], parse_mode='HTML')
    files = {f'p{i}': (Path(p).name, open(p, 'rb'), 'image/png') for i, p in enumerate(paths)}
    try:
        r = requests.post(f'https://api.telegram.org/bot{token}/sendMediaGroup',
                          data={'chat_id': chat, 'media': json.dumps(media, ensure_ascii=False)}, files=files, timeout=90)
    finally:
        for _, f, _ in files.values():
            f.close()
    if r.status_code != 200 or not r.json().get('ok'):
        raise RuntimeError(f'텔레그램 묶음 사진 전송 실패 HTTP {r.status_code}: {r.text[:200]}')


def api(token: str, method: str, **params) -> dict:
    r = requests.get(f'https://api.telegram.org/bot{token}/{method}', params=params, timeout=20)
    j = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
    if not j.get('ok'):
        raise RuntimeError(f'{method} 실패 HTTP {r.status_code}: {str(j.get("description") or r.text)[:200]}')
    return j['result']


def set_env(name: str, value: str) -> None:
    """.env 의 name= 줄을 바꾼다 (없으면 끝에 더한다). 다른 줄·주석은 그대로"""
    lines = ENV.read_text(encoding='utf-8').splitlines() if ENV.exists() else []
    for i, line in enumerate(lines):
        if line.strip().startswith(f'{name}='):
            lines[i] = f'{name}={value}'
            break
    else:
        lines.append(f'{name}={value}')
    ENV.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    ENV.chmod(0o600)
