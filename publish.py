#!/usr/bin/env python3
"""Beom's Consumer 를 암호로 잠가 배포한다: GitHub 저장소 beoms-consumer 의 gh-pages → https://kimbob0604-cmyk.github.io/beoms-consumer/

- 암호는 CONSUMER_PASS (이 폴더 .env — 본인이 직접 적는다). 지금은 .env 의 CONSUMER_PASS_FROM=STUDY_PASS 로 Study 사이트와 같은 암호를 쓴다. 없으면 아무것도 올리지 않고 0 으로 끝난다(잠그지 않은 데이터는 밖에 올리지 않는다).
- 올리는 것: 탭 다섯 장, css(consumer.css + 범스보드 app.css), js(consumer.js/lock.js + 범스보드 util/plot/dartfmt/fund/stock),
  잠근 데이터 data/<이름>.enc + data/lock.json — consumer.json, consumer_calls.json(공개용 사본: 1:1 제외, 공개 채널은 제목/링크만),
  trends.json, naver_trends.json, news.json, ratios.json. altdata.json(newsbot 집계)은 올리지 않는다(범스보드 시절과 같은 원칙).
- 종목 패널 데이터는 올리지 않는다 — 배포본의 lock.js 가 범스보드 공개 사이트(../beoms-dashboard/data/…)에서 읽는다.
- 잠금: 파일마다 AES-256-GCM, 열쇠 = PBKDF2-SHA256(암호, salt, 25만 번). salt 는 lock_salt.txt(비밀 아님 — 바뀌면 화면에서 암호를 다시 넣는다).
  IV 는 HMAC(열쇠, 경로 + 내용 해시) — 같은 내용이면 같은 암호문이라 바뀐 파일만 올라간다.
- 범스보드 publish.py 와 같은 방식: gh-pages 를 커밋 하나짜리로 새로 만들어 강제 푸시(히스토리 안 쌓임). 바뀐 게 없으면 건너뛴다.
  run_daily.py 끝과 범스보드 live.py(컨콜/뉴스가 바뀌었을 때)가 부른다. 혼자 돌려도 된다:

  python3 publish.py            # 배포
  python3 publish.py --check    # 암호가 있는지, 올릴 파일만 확인
  python3 publish.py --stage DIR  # DIR 에 배포본만 만든다(푸시 없음, 시험용)
- 배포 전 검사: 범스보드 util.js 의 timeLabel 이 서울 시각 고정이 아니면(옛 브랜치 등) 아무것도 쓰거나 올리지 않고 실패한다(check_util_js).
"""
import base64
import fcntl
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import dash

ROOT = dash.ROOT
PUBLIC = ROOT / 'public'
DATA = PUBLIC / 'data'
REPO = ROOT / '.publish'                     # 배포용 작업 저장소 (gitignore)
SITE_REPO = 'beoms-consumer'
BRANCH = 'gh-pages'
URL = f'https://kimbob0604-cmyk.github.io/{SITE_REPO}/'
SALT = ROOT / 'lock_salt.txt'
ITER = 250_000
CHECK = b'beoms-consumer-ok'
OWN_ASSETS = ('css/consumer.css', 'css/beauty.css', 'css/ui.css', 'css/theme.css', 'css/home.css', 'css/cover.css', 'js/consumer.js', 'js/beauty.js', 'js/home.js', 'js/industry.js', 'js/only.js', 'js/turn.js', 'js/rail.js', 'js/stage.js', 'js/dots.js', 'js/ui.js', 'js/lock.js', 'js/cover.js', 'css/beauty-pilot.css', 'js/beauty-pilot.js')
DASH_ASSETS = ('css/app.css', 'js/util.js', 'js/plot.js', 'js/dartfmt.js', 'js/fund.js', 'js/stock.js')
# 이 폴더 data → 배포본 이름 (잠가서 <이름>.enc)
FILES = {'consumer.json': 'consumer.json', 'consumer_calls_pub.json': 'consumer_calls.json', 'trends.json': 'trends.json',
         'naver_trends.json': 'naver_trends.json', 'news.json': 'news.json', 'ratios.json': 'ratios.json',
         'beauty.json': 'beauty.json', 'cuts.json': 'cuts.json', 'product_rankings.json': 'product_rankings.json', 'rankings.json': 'rankings.json', 'rankings-status.json': 'rankings-status.json',
         'rank_moves.json': 'rank_moves.json', 'signal_check.json': 'signal_check.json', 'industry.json': 'industry.json'}


def _env_file() -> dict:
    env, out = ROOT / '.env', {}
    if env.exists():
        for line in env.read_text(encoding='utf-8').splitlines():
            k, _, v = line.strip().partition('=')
            if k and not k.startswith('#'):
                out[k.strip()] = v.strip().strip('"\'')
    return out


def password() -> str:
    """CONSUMER_PASS (이 폴더 .env 또는 환경변수). 없고 .env 에 CONSUMER_PASS_FROM=STUDY_PASS 처럼 적혀 있으면
    그 이름의 값을 범스보드 .env(dash → config)에서 읽는다 — 2026-11-26 사용자가 'Study 와 같은 암호'를 골랐다"""
    e = _env_file()
    pw = e.get('CONSUMER_PASS') or os.environ.get('CONSUMER_PASS', '')
    if not pw and e.get('CONSUMER_PASS_FROM'):
        import config  # noqa: F401  (범스보드 .env → 환경변수)
        pw = os.environ.get(e['CONSUMER_PASS_FROM'], '')
    return pw.strip()


def key_of(pw: str):
    if not SALT.exists():
        SALT.write_text(os.urandom(16).hex())
    salt = bytes.fromhex(SALT.read_text().strip())
    return hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, ITER, dklen=32), salt


def seal(key: bytes, rel: str, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = hmac.new(key, rel.encode() + hashlib.sha256(data).digest(), hashlib.sha256).digest()[:12]
    return iv + AESGCM(key).encrypt(iv, data, None)


def time_label_body(js: str):
    """util.js 의 U.timeLabel 함수 몸통(주석 제외). 정의가 없거나 둘 이상이거나 괄호가 안 닫히면 None"""
    found = list(re.finditer(r'^[ \t]*timeLabel\s*\([^)\n]*\)\s*\{', js, re.M))
    if len(found) != 1:
        return None
    depth, start = 1, found[0].end()
    for i in range(start, len(js)):
        depth += {'{': 1, '}': -1}.get(js[i], 0)
        if depth == 0:
            return re.sub(r'/\*.*?\*/|//[^\n]*', '', js[start:i], flags=re.S)
    return None


def check_util_js(path: Path = None):
    """범스보드 util.js 가 정리 시각을 서울 시각으로 고정한 판인지 본다. 아니면 배포를 멈춘다.

    범스보드 작업 폴더의 파일을 그대로 올리므로, 그 폴더가 옛 브랜치로 바뀌어 있으면 정리 시각이 보는 사람 시간대를 따르게 된다(2026-12-17).
    """
    path = path or dash.DASH_PUBLIC / 'js' / 'util.js'
    stop = 'publish: 배포 중단. {0}: {1}. 범스보드 폴더의 브랜치를 확인한다(서울 시각 고정은 feat/study, main 에 있다)'
    if not path.is_file():
        raise SystemExit(stop.format(path, '파일이 없다'))
    body = time_label_body(path.read_text(encoding='utf-8'))
    if body is None:
        raise SystemExit(stop.format(path, 'timeLabel 함수를 하나로 찾지 못했다'))
    if not re.search(r'9\s*\*\s*36e5', body) or not re.search(r'\.getUTCHours\(', body):
        raise SystemExit(stop.format(path, 'timeLabel 안에 서울(UTC+9) 고정 코드가 없다'))
    if re.search(r'\.get(FullYear|Month|Date|Day|Hours|Minutes)\(|\.toLocale', body):
        raise SystemExit(stop.format(path, 'timeLabel 이 보는 사람의 시간대를 쓰는 옛 코드다'))


def stage(out: Path, pw: str) -> int:
    check_util_js()   # 아무것도 쓰기 전에
    out.mkdir(parents=True, exist_ok=True)
    for page in PUBLIC.glob('*.html'):
        shutil.copy2(page, out / page.name)
    for rel in OWN_ASSETS:
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PUBLIC / rel, out / rel)
    for rel in DASH_ASSETS:
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dash.DASH_PUBLIC / rel, out / rel)
    for name in ('beauty-pilot', 'containers'):       # 밸류체인 앞부분 그림, 상표 없는 용기 그림(make_containers.py)
        assets_src = PUBLIC / 'assets' / name
        if assets_src.exists():
            shutil.copytree(assets_src, out / 'assets' / name, dirs_exist_ok=True)
    lock_js = out / 'js' / 'lock.js'
    js = lock_js.read_text(encoding='utf-8')
    if js.count('const LOCKED = false;') != 1:
        raise SystemExit('publish: lock.js 에서 잠금 표시를 찾지 못했다 — 잠그지 않은 채 올리지 않는다')
    lock_js.write_text(js.replace('const LOCKED = false;', 'const LOCKED = true;'), encoding='utf-8')
    key, salt = key_of(pw)
    (out / 'data').mkdir(exist_ok=True)
    n = size = 0
    for src, dst in FILES.items():
        if not (DATA / src).exists():
            continue
        blob = seal(key, dst, (DATA / src).read_bytes())
        (out / 'data' / f'{dst}.enc').write_bytes(blob)
        n, size = n + 1, size + len(blob)
    civ = hmac.new(key, b'lock-check', hashlib.sha256).digest()[:12]
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    (out / 'data' / 'lock.json').write_text(json.dumps({'v': 1, 'kdf': 'PBKDF2-SHA256', 'iter': ITER, 'salt': b64(salt),
                                                        'check': b64(civ + AESGCM(key).encrypt(civ, CHECK, None))}))
    # js/css 주소에 내용 해시(?v=…) — Pages 가 10분 캐시해서 배포 직후 옛 스크립트와 새 데이터가 섞이는 것을 막는다
    def ver(m):
        f = out / m.group(2)
        return f'{m.group(1)}{m.group(2)}?v={hashlib.sha1(f.read_bytes()).hexdigest()[:8]}"' if f.exists() else m.group(0)
    for page in out.glob('*.html'):
        page.write_text(re.sub(r'((?:src|href)=")((?:js|css)/[^"?]+)"', ver, page.read_text(encoding='utf-8')), encoding='utf-8')
    (out / '.nojekyll').touch()
    (out / 'robots.txt').write_text('User-agent: *\nDisallow: /\n')
    print(f'배포본: 잠근 데이터 {n}개 ({size / 1e6:.1f}MB)')
    return n


def git(*args, cwd=REPO, env=None) -> str:
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True, env=env).stdout.strip()


PUSH_TIMEOUT = 600   # 초. 2026-12-09 맥이 잠들며 연결이 끊긴 push 가 22시간 멈춰 범스보드 daily.py 까지 막혔다
GH_TIMEOUT = 60
# 1KB/s 아래로 60초 이어지면 git 이 스스로 끊는다 (timeout 보다 먼저 걸리는 안전장치)
LOW_SPEED = {'GIT_HTTP_LOW_SPEED_LIMIT': '1000', 'GIT_HTTP_LOW_SPEED_TIME': '60'}


def gh_env() -> dict:
    """범스보드 .env 의 GITHUB_TOKEN 은 범스보드 저장소 전용이라, 빼고 본인 gh 로그인(keyring)을 쓴다"""
    env = {k: v for k, v in os.environ.items() if k not in ('GITHUB_TOKEN', 'GH_TOKEN')}
    return {**env, **LOW_SPEED}


def remote_url() -> str:
    origin = git('remote', 'get-url', 'origin', cwd=dash.DASH)
    return re.sub(r'[^/:]+?(\.git)?$', SITE_REPO + '.git', origin)


def ensure_pages(remote: str):
    """첫 배포 뒤 GitHub Pages 를 gh-pages 브랜치로 켠다 (이미 켜져 있으면 그대로)"""
    m = re.search(r'github\.com[:/]([^/]+/[^/.]+)', remote)
    if not m:
        return
    repo = m.group(1)
    try:
        if subprocess.run(['gh', 'api', f'repos/{repo}/pages'], capture_output=True, env=gh_env(),
                          timeout=GH_TIMEOUT).returncode == 0:
            return
        r = subprocess.run(['gh', 'api', '-X', 'POST', f'repos/{repo}/pages', '-f', f'source[branch]={BRANCH}', '-f', 'source[path]=/'],
                           capture_output=True, text=True, env=gh_env(), timeout=GH_TIMEOUT)
    except subprocess.TimeoutExpired:
        print(f'GitHub Pages 확인 시간 초과({GH_TIMEOUT}초), 다음 배포 때 다시 확인')
        return
    print('GitHub Pages 켬' if r.returncode == 0 else f'GitHub Pages 켜기 실패: {r.stderr.strip()[:200]}')


def _publish(pw: str) -> int:
    check_util_js()   # 배포 저장소를 비우거나 받기 전에
    if not (DATA / 'consumer.json').exists():
        print('consumer.json 이 없다 (python3 build_consumer.py 먼저)')
        return 1
    remote = remote_url()
    if not (REPO / '.git').exists():
        REPO.mkdir(exist_ok=True)
        git('init', '-q', '-b', BRANCH)
        git('config', 'core.logAllRefUpdates', 'false')
        git('remote', 'add', 'origin', remote)
    git('remote', 'set-url', 'origin', remote)
    try:
        subprocess.run(['git', 'fetch', '-q', '--depth', '1', 'origin', BRANCH], cwd=REPO, capture_output=True, env=gh_env(),
                       timeout=PUSH_TIMEOUT)
    except subprocess.TimeoutExpired:   # 받기 실패는 원래도 무시한다 (push 가 다 보낼 뿐)
        print(f'fetch 시간 초과({PUSH_TIMEOUT}초), 받지 않고 계속')
    for p in REPO.iterdir():              # .git 만 남기고 비운 뒤 새로 채운다
        if p.name != '.git':
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    stage(REPO, pw)
    git('add', '-A')
    tree = git('write-tree')
    remote_tree = subprocess.run(['git', 'rev-parse', f'refs/remotes/origin/{BRANCH}^{{tree}}'], cwd=REPO,
                                 capture_output=True, text=True).stdout.strip()
    if tree == remote_tree and '--always' not in sys.argv:
        print('바뀐 파일 없음, 배포 건너뜀')
        return 0
    name, email = git('config', 'user.name', cwd=dash.DASH), git('config', 'user.email', cwd=dash.DASH)
    ids = {'GIT_AUTHOR_NAME': name, 'GIT_AUTHOR_EMAIL': email, 'GIT_COMMITTER_NAME': name, 'GIT_COMMITTER_EMAIL': email}
    commit = git('commit-tree', tree, '-m', f'Beom\'s Consumer 갱신 {datetime.now():%Y-%m-%d %H:%M}', env={**os.environ, **ids})
    git('update-ref', f'refs/heads/{BRANCH}', commit)
    for attempt in (1, 2):
        try:
            r = subprocess.run(['git', 'push', '-q', '--force', 'origin', f'{BRANCH}:{BRANCH}'], cwd=REPO,
                               capture_output=True, text=True, env=gh_env(), timeout=PUSH_TIMEOUT)
        except subprocess.TimeoutExpired:   # 연결이 끊긴 것이라 다시 해도 같다 → 실패로 끝내고 다음 실행이 다시 시도
            print(f'푸시 시간 초과({PUSH_TIMEOUT}초), 다음 실행 때 다시 시도')
            return 1
        if r.returncode == 0:
            break
        print(f'푸시 실패({attempt}): {r.stderr.strip()[:200]}')
        if attempt == 2:
            return 1
        time.sleep(10)
    git('update-ref', f'refs/remotes/origin/{BRANCH}', commit)
    subprocess.run(['git', 'prune', '--expire=now'], cwd=REPO, capture_output=True)
    ensure_pages(remote)
    print(f'배포 완료 → {URL}')
    return 0


def main() -> int:
    pw = password()
    if '--check' in sys.argv:
        files = [s for s in FILES if (DATA / s).exists()]
        print(f'CONSUMER_PASS {"있음" if pw else "없음 (.env 에 CONSUMER_PASS=... 를 적어야 배포된다)"}, 올릴 데이터 {len(files)}개')
        return 0
    if not pw:
        print('CONSUMER_PASS 가 없어 배포를 건너뜀 (이 폴더 .env)')
        return 0
    if '--stage' in sys.argv:
        out = Path(sys.argv[sys.argv.index('--stage') + 1]).resolve()
        check_util_js()   # 앞서 만든 배포본을 지우기 전에
        shutil.rmtree(out, ignore_errors=True)
        stage(out, pw)
        print(f'→ {out}')
        return 0
    (ROOT / 'logs').mkdir(exist_ok=True)
    with open(ROOT / 'logs' / 'publish.lock', 'w') as lock:     # run_daily 와 범스보드 live.py 가 둘 다 부른다 → 한 번에 하나
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _publish(pw)


if __name__ == '__main__':
    sys.exit(main())
