#!/usr/bin/env python3
"""제품 사진에서 배경을 걷어 낸 그림을 만든다: beauty_products.json 의 사진 주소 → public/data/cuts.json

- 배경 분리는 맥에 들어 있는 Vision(matte.swift)이 한다. 새로 설치할 것은 없다.
- 결과는 화면 자료(data/)라 git 에 올라가지 않고, 배포본에서는 다른 자료와 같이 잠긴다. 남의 제품 사진을 공개 저장소에 두지 않기 위해서다.
- 제품 목록이 바뀌었을 때만 돌리면 된다: python3 make_cuts.py
- 받지 못한 사진은 직전 것을 그대로 둔다. 화면은 cuts.json 이 없으면 원래 사진 주소를 쓴다.
"""
import base64
import io
import json
import subprocess
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'public' / 'data' / 'cuts.json'
TALL = 900                                   # 긴 변 (첫 화면에서 560px 로 쓴다)


def fetch(url):
    from PIL import Image
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    im = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=40).read())).convert('RGBA')
    white = Image.new('RGBA', im.size, 'white')
    white.alpha_composite(im)
    return white.convert('RGB')


def crop(im, box):
    """box 밖(사진에 덧붙은 배지 따위)을 모서리 색으로 덮는다. 크기는 그대로다."""
    from PIL import Image
    w, h = im.size
    l, t, r, b = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
    out = Image.new('RGB', im.size, im.getpixel((3, 3)))
    out.paste(im.crop((l, t, r, b)), (l, t))
    return out


def pack(im, q=82):
    im.thumbnail((TALL, TALL))
    buf = io.BytesIO()
    im.save(buf, 'WEBP', quality=q, method=6)
    return {'src': 'data:image/webp;base64,' + base64.b64encode(buf.getvalue()).decode(), 'w': im.width, 'h': im.height}


def build():
    from PIL import Image, ImageFilter
    items = json.loads((ROOT / 'beauty_products.json').read_text(encoding='utf-8'))['items']
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        orig, mask = Path(tmp) / 'orig', Path(tmp) / 'mask'
        orig.mkdir()
        mask.mkdir()
        got = {}
        for i, x in enumerate(items):
            try:
                im = fetch(x['img'])
            except Exception as e:                   # noqa: BLE001  사진 한 장 때문에 멈추지 않는다
                print(f"  받지 못함 {x['brand']} {x['product']}: {type(e).__name__}")
                if x['img'] in old:
                    out[x['img']] = old[x['img']]
                continue
            got[i] = crop(im, x['crop']) if x.get('crop') else im
            if not x.get('photo'):
                got[i].save(orig / f'{i:02d}.png')
        files = [str(p) for p in sorted(orig.glob('*.png'))]
        if files:
            subprocess.run(['swift', str(ROOT / 'matte.swift'), *files], check=True, capture_output=True, timeout=600)
        for i, im in got.items():
            x, m = items[i], mask / f'{i:02d}.png'
            if x.get('photo') or not m.exists():
                out[x['img']] = {**pack(im), 'photo': True}
                continue
            alpha = Image.open(m).convert('L').resize(im.size)
            box = alpha.point(lambda v: 255 if v > 40 else 0).getbbox()
            im, alpha = im.crop(box), alpha.crop(box)
            k = max(1, TALL * 1.6 / max(im.size))       # 작은 사진은 키워서 윤곽을 매끈하게 다듬는다
            size = (round(im.width * k), round(im.height * k))
            im, alpha = im.resize(size, Image.LANCZOS).convert('RGBA'), alpha.resize(size, Image.BICUBIC)
            # 흐리게 한 뒤 안쪽에서 다시 세운다: 계단 자국과 흰 테두리가 같이 없어진다
            alpha = alpha.filter(ImageFilter.GaussianBlur(4)).point(lambda v: max(0, min(255, round((v - 150) * 255 / 70))))
            im.putalpha(alpha)
            out[x['img']] = pack(im.crop(alpha.getbbox()))
    OUT.write_text(json.dumps(out, separators=(',', ':')))
    print(f'제품 그림 {len(out)}장, {OUT.stat().st_size / 1e6:.1f}MB')


if __name__ == '__main__':
    build()
