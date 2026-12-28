#!/usr/bin/env python3
"""저장 버튼(save_button.html)으로 내려받은 페이지를 읽어 감시말(signal_words.txt)을 센다.

~/Downloads/beomsave-*.json 을 research/saved/날짜/ 로 옮기고, 페이지마다 감시말 횟수와
같은 주소의 직전 저장본 대비 증감을 research/saved/latest.txt 에 적는다.
research/ 는 git 에 올리지 않는다. 페이지 글은 남이 쓴 자료라 읽고 세기만 한다. 모델을 쓰지 않는다.

  python3 saved_pages.py                           # 새 파일 처리
  python3 saved_pages.py --clip                    # 버튼 없이: 크롬에서 Cmd+A, Cmd+C 한 뒤 복사한 글을 앞에 뜬 탭 주소로 저장
  python3 saved_pages.py --dir 폴더 --out 폴더      # 시험용
"""
import argparse
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
WORDS = ROOT / 'signal_words.txt'
MAX_BYTES = 3_000_000
TOP = 15


def load_words(path: Path = WORDS) -> list:
    """[(화면 이름, 정규식)]. 영어 별칭은 낱말 경계를 본다"""
    out = []
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        alts = [a.strip() for a in line.split('|') if a.strip()]
        pats = [rf'(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])' if a.isascii() else re.escape(a)
                for a in sorted(alts, key=len, reverse=True)]
        out.append((alts[0], re.compile('|'.join(pats), re.I)))
    return out


def count(text: str, words: list) -> dict:
    # 같은 줄은 한 번만. 복사한 글은 순위 숫자 뒤에 그림 설명으로 제품명이 한 번 더 붙어(01제품명) 앞 숫자를 떼고 비교한다
    text = '\n'.join(dict.fromkeys(re.sub(r'^\d{1,3}', '', x.strip()) for x in text.replace('’', "'").splitlines()))
    return {name: n for name, rx in words if (n := len(rx.findall(text)))}


def read_page(path: Path) -> dict:
    """저장 파일 하나. 모양이 다르면 ValueError"""
    if path.stat().st_size > MAX_BYTES:
        raise ValueError('파일이 너무 큼')
    d = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(d, dict) or d.get('v') != 1 or not all(isinstance(d.get(k), str) for k in ('url', 'title', 'text', 'saved_at')):
        raise ValueError('저장 버튼이 만든 모양이 아님')
    d['at'] = datetime.fromisoformat(d['saved_at'].replace('Z', '+00:00')).astimezone()
    return d


def clip_page(text: str, url: str, title: str) -> dict:
    """복사한 글을 저장 버튼과 같은 모양으로. 엉뚱한 복사 내용은 거절"""
    u = urlsplit(url)
    if u.scheme not in ('http', 'https'):
        raise SystemExit('크롬 맨 앞에 저장할 페이지가 없음')
    if len(text) < 500 or text.startswith('javascript:'):
        raise SystemExit('페이지 글이 복사되지 않음. 페이지에서 Cmd+A, Cmd+C 를 누른 뒤 다시')
    return {'v': 1, 'url': u._replace(fragment='').geturl(), 'title': title, 'text': text[:300_000],
            'saved_at': datetime.now().astimezone().isoformat()}


def save_clip(src: Path) -> None:
    tab = subprocess.run(['osascript', '-e', 'tell application "Google Chrome" to get (URL of active tab of front window) & linefeed & (title of active tab of front window)'],
                         capture_output=True, text=True, check=True).stdout
    url, _, title = tab.strip().partition('\n')
    d = clip_page(subprocess.run(['pbpaste'], capture_output=True, text=True, check=True).stdout, url, title)
    host = urlsplit(url).hostname.removeprefix('www.')
    (src / f'beomsave-{host}-{datetime.now():%Y%m%d-%H%M%S}.json').write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')


def previous(out: Path, page: dict):
    """같은 주소의, 이번보다 먼저 저장한 것 중 가장 최근"""
    old = []
    for p in out.glob('*/beomsave-*.json'):
        try:
            d = read_page(p)
        except (OSError, ValueError):
            continue
        if d['url'] == page['url'] and d['at'] < page['at']:
            old.append(d)
    return max(old, key=lambda d: d['at'], default=None)


def block(page: dict, prev, words: list) -> str:
    now = count(page['title'] + '\n' + page['text'], words)
    before = count(prev['title'] + '\n' + prev['text'], words) if prev else {}
    names = sorted(set(now) | set(before), key=lambda k: (-now.get(k, 0), k))[:TOP]

    def show(k):
        diff = now.get(k, 0) - before.get(k, 0)
        return f'{k} {now.get(k, 0)}' + (f' ({diff:+d})' if prev and diff else '')

    head = f'{page["title"].strip()[:60]}\n  {page["url"]}\n  저장 {page["at"]:%m-%d %H:%M}, 글 {len(page["text"]):,}자' \
        + (f', 직전 {prev["at"]:%m-%d} 대비' if prev else ', 첫 저장')
    return head + '\n  ' + (', '.join(map(show, names)) or '감시말 없음')


def run(src: Path, out: Path, words: list) -> str:
    pages, bad = [], []
    next(src.iterdir(), None)  # glob 은 읽기 권한이 없어도 조용히 빈 목록이라, 막히면 여기서 실패하게
    for p in sorted(src.glob('beomsave-*.json')):
        try:
            pages.append((p, read_page(p)))
        except (OSError, ValueError) as e:
            bad.append(f'건너뜀 {p.name}: {e}')
    blocks = []
    for p, page in sorted(pages, key=lambda x: x[1]['at']):
        day = out / f'{page["at"]:%Y-%m-%d}'
        day.mkdir(parents=True, exist_ok=True)
        dest, i = day / p.name, 1
        while dest.exists():
            dest, i = day / f'{p.stem}-{i}.json', i + 1
        blocks.append(block(page, previous(out, page), words))
        shutil.move(p, dest)
    if not blocks:
        return '\n'.join(bad + ['새로 저장한 페이지 없음'])
    report = '\n\n'.join(blocks)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'latest.txt').write_text(report + '\n', encoding='utf-8')
    return '\n'.join(bad + [report])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', type=Path, default=Path.home() / 'Downloads')
    ap.add_argument('--out', type=Path, default=ROOT / 'research' / 'saved')
    ap.add_argument('--clip', action='store_true')
    a = ap.parse_args()
    if a.clip:
        save_clip(a.dir)
    print(run(a.dir, a.out, load_words()))


if __name__ == '__main__':
    main()
