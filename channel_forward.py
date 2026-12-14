"""
공개 텔레그램 채널의 새 글 중 키워드가 든 것을 봇(@beomjun_consumer_bot)으로 전달한다 (2026-11-26 사용자 요청: 다올 박종현 @alexppark 의 아마존·틱톡 글).

- 봇은 그 채널의 구성원이 아니라 텔레그램이 forwardMessage 를 막는다("message to forward not found", 2026-11-26 확인).
  그래서 글 링크(t.me/<채널>/<번호>)를 미리보기가 펼쳐지게 보낸다 — 텔레그램이 원글을 카드로 보여 주고, 누르면 채널의 그 글로 간다.
  원문을 옮겨 적지 않는다(첫 줄 제목만 알림용으로).
- keywords 가 "watch" 면 관심 종목 이름·업종 낱말(DOC_POOL 속보와 같은 기준)이 든 글만 (2026-12-07 김명주·권우정·한유정 채널).
- 새 글은 공개 웹 미리보기 https://t.me/s/<채널> 에서 읽는다(로그인·텔레그램 세션 없음). 채널·키워드는 channel_watch.json.
- 처음 돌릴 때는 지금까지의 글을 본 것으로 표시만 한다. 그 뒤로 새 글만, 오래된 순서로. max_age_hours 보다 오래된 글은 보내지 않는다.
- 범스보드 live.py --slow 가 10분마다, run_daily.py 가 하루 세 번 부른다. 봇이 꺼져 있으면(CONSUMER_TG_ENABLED) 미리보기만 찍고 4.

  python3 channel_forward.py            # 새 글 확인 → 보내기
  python3 channel_forward.py --dry      # 보내지 않고 무엇을 보낼지만 (표시도 안 함)
  python3 channel_forward.py --reset    # 지금 글까지 본 것으로 다시 표시
"""
import html
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

import bot
from consumer_bot import connect

ROOT = Path(__file__).resolve().parent
CFG = ROOT / 'channel_watch.json'
UA = {'User-Agent': 'Mozilla/5.0'}
KST = timezone(timedelta(hours=9))


def fetch(username: str, before: int | None = None, q: str | None = None) -> list:
    """공개 미리보기 한 쪽(약 20개) → [{id, dt, text, fwd, photo}] 번호 오름차순. q 를 주면 그 말이 든 글만(채널 안 검색)"""
    t = requests.get(f'https://t.me/s/{username}', params={k: v for k, v in (('before', before), ('q', q)) if v}, headers=UA, timeout=20).text
    out = []
    for m in re.finditer(rf'data-post="{re.escape(username)}/(\d+)"(.*?)(?=data-post="{re.escape(username)}/|\Z)', t, re.S):
        body = m.group(2)
        txt = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', body, re.S)
        tm = re.search(r'<time datetime="([^"]+)"', body)
        fwd = re.search(r'tgme_widget_message_forwarded_from_name"[^>]*>(?:<span[^>]*>)?([^<]+)', body)
        text = html.unescape(re.sub(r'<[^>]+>', '', re.sub(r'<br\s*/?>', '\n', txt.group(1)))).strip() if txt else ''
        out.append({'id': int(m.group(1)), 'dt': tm.group(1) if tm else None, 'text': text,
                    'fwd': html.unescape(fwd.group(1)).strip() if fwd else None, 'photo': 'tgme_widget_message_photo' in body})
    seen, uniq = set(), []
    for p in sorted(out, key=lambda p: p['id']):
        if p['id'] not in seen:
            seen.add(p['id'])
            uniq.append(p)
    return uniq


def new_posts(username: str, last: int, pages: int = 4) -> list:
    """last 보다 큰 번호의 글 (최대 pages 쪽까지 거슬러 읽는다)"""
    got, before = {}, None
    for _ in range(pages):
        ps = fetch(username, before)
        if not ps:
            break
        got.update({p['id']: p for p in ps if p['id'] > last})
        if ps[0]['id'] <= last:
            break
        before = ps[0]['id']
    return [got[k] for k in sorted(got)]


def hit(p: dict, keywords: list, strip=()) -> list:
    low = p['text']
    for w in strip:
        low = low.replace(w, ' ')
    low = low.lower()
    return [k for k in keywords if k.lower() in low]


def watch_words() -> tuple[list, list]:
    """keywords 가 "watch" 인 채널용 (2026-12-07 사용자 '관심 종목·업종 글만'): DOC_POOL 속보와 같은 기준 —
    관심 종목 이름(consumer.json stocks) + docpool_watch.json 업종 낱말, strip 의 말('경기관련소비재' 등)은 먼저 지운다"""
    from consumer_bot import load
    names = [s['n'] for s in (load('consumer.json') or {}).get('stocks', []) if len(s.get('n', '')) >= 2]
    dp = json.loads((ROOT / 'docpool_watch.json').read_text(encoding='utf-8'))
    words = [w for ws in dp['sectors'].values() for w in ws]
    extra = ['아마존', 'Amazon', '틱톡', 'TikTok', '올리브영']     # 박종현 채널과 같은 해외 채널 글
    return list(dict.fromkeys(names + words + extra)), dp.get('strip', [])


def message(ch: dict, p: dict, kws: list) -> str:
    title = next((ln.strip() for ln in p['text'].split('\n') if ln.strip()), '(사진)')[:80]
    when = datetime.fromisoformat(p['dt']).astimezone(KST).strftime('%m/%d %H:%M') if p['dt'] else ''
    via = f' · {html.escape(p["fwd"])} 전달 글' if p['fwd'] else ''
    return (f'📮 <b>{html.escape(ch["label"])}</b> {when}{via}\n{html.escape(title)}\n'
            f'<i>{", ".join(html.escape(k) for k in kws)}</i>\nhttps://t.me/{ch["username"]}/{p["id"]}')


def run(dry: bool = False, reset: bool = False, log=print) -> int:
    cfg = json.loads(CFG.read_text(encoding='utf-8'))
    c = connect()
    c.execute('CREATE TABLE IF NOT EXISTS chan (u TEXT PRIMARY KEY, last INTEGER, at TEXT)')
    token, chat, enabled = bot.tg_target()
    code = 0
    for ch in cfg['channels']:
        u = ch['username']
        row = c.execute('SELECT last FROM chan WHERE u=?', (u,)).fetchone()
        if row is None or reset:
            top = fetch(u)
            last = top[-1]['id'] if top else 0
            if not dry:
                c.execute('INSERT OR REPLACE INTO chan VALUES (?, ?, ?)', (u, last, datetime.now().isoformat(timespec='seconds')))
                c.commit()
            log(f'@{u}: 처음 — {last}번 글까지 본 것으로 표시 (다음부터 새 글만)')
            continue
        last = row[0]
        try:
            posts = new_posts(u, last)
        except requests.RequestException as e:
            log(f'@{u}: 미리보기 받기 실패 {e}')
            code = max(code, 1)
            continue
        cutoff = datetime.now(timezone.utc) - timedelta(hours=cfg.get('max_age_hours', 48))
        kws, strip = (watch_words() if ch['keywords'] == 'watch' else (ch['keywords'], []))
        todo = [(p, hit(p, kws, strip)[:4]) for p in posts]
        todo = [(p, k) for p, k in todo if k and (not p['dt'] or datetime.fromisoformat(p['dt']) >= cutoff)]
        if dry or not (enabled and token and chat):
            for p, k in todo:
                log(message(ch, p, k) + '\n')
            log(f'@{u}: 새 글 {len(posts)}개 중 키워드 {len(todo)}개 미리보기' + ('' if dry else ' (봇 꺼짐 — CONSUMER_TG_ENABLED)'))
            code = max(code, 0 if dry else 4)
            continue
        sent = 0
        for p, k in todo:
            try:
                bot.send(message(ch, p, k), token, chat, preview=True)
            except (requests.RequestException, RuntimeError) as e:
                log(f'@{u} {p["id"]}: 보내기 실패 {e}')
                code = 1
                break
            last = p['id']
            sent += 1
            c.execute('INSERT OR REPLACE INTO chan VALUES (?, ?, ?)', (u, last, datetime.now().isoformat(timespec='seconds')))
            c.commit()
        else:
            if posts:                                    # 키워드 없는 새 글까지 본 것으로
                c.execute('INSERT OR REPLACE INTO chan VALUES (?, ?, ?)', (u, posts[-1]['id'], datetime.now().isoformat(timespec='seconds')))
                c.commit()
        log(f'@{u}: 새 글 {len(posts)}개, 키워드 {len(todo)}개 중 {sent}개 보냄')
    return code


if __name__ == '__main__':
    sys.exit(run(dry='--dry' in sys.argv, reset='--reset' in sys.argv))
