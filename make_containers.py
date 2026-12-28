"""
상표 없는 용기 그림 여덟 종을 Blender 로 그린다 → public/assets/containers/<이름>.webp (투명 배경).

제품 사진이 없는 회사(원료, 용기, ODM, 유통)도 홈 무대와 라인업에 설 수 있게 하는 그림이다. 실제 제품이 아니고 상표, 글자, 무늬가 없다.
흰 무광 몸통에 은색 마감 한 가지로 그려서 화면이 그 회사 단계의 색면 위에 올려도 어울린다. 바닥 그림자는 그리지 않는다(화면이 그린다).

  blender -b -P make_containers.py              # 여덟 종 모두, PNG 로 그린 뒤 cwebp 로 줄인다
  blender -b -P make_containers.py -- jar tube  # 고른 것만

이름: dropper(스포이트 병), pump(펌프 병), tube(튜브), jar(크림 단지), compact(쿠션 팩트), carton(배송 상자), lip(립스틱), pouch(마스크팩 봉지).
필요한 것: Blender 4 이상, cwebp(brew install webp). 그림 크기와 조명은 여덟 종이 같다.
"""

import math
import subprocess
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

OUT = Path(__file__).resolve().parent / 'public' / 'assets' / 'containers'
SIZE = (640, 800)
SAMPLES = 128
SEGMENTS = 96

WHITE = dict(color=(0.86, 0.855, 0.84), rough=0.42, metal=0.0, coat=0.25)
SILVER = dict(color=(0.78, 0.78, 0.79), rough=0.28, metal=1.0, coat=0.0)
SOFT = dict(color=(0.74, 0.735, 0.72), rough=0.7, metal=0.0, coat=0.0)        # 고무, 종이처럼 빛이 덜 나는 면
KRAFT = dict(color=(0.80, 0.79, 0.77), rough=0.82, metal=0.0, coat=0.0)


def material(name, color, rough, metal, coat):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get('Principled BSDF')

    def put(names, value):
        for n in names:
            if n in b.inputs:
                b.inputs[n].default_value = value
                return

    put(['Base Color'], (*color, 1))
    put(['Roughness'], rough)
    put(['Metallic'], metal)
    put(['Coat Weight', 'Clearcoat'], coat)
    put(['Coat Roughness', 'Clearcoat Roughness'], 0.2)
    return m


def finish(obj, mat, smooth=True, bevel=0.0):
    obj.data.materials.append(mat)
    if smooth:
        for p in obj.data.polygons:
            p.use_smooth = True
    if bevel:
        mod = obj.modifiers.new('bevel', 'BEVEL')
        mod.width, mod.segments, mod.limit_method = bevel, 4, 'ANGLE'
    return obj


def lathe(name, profile, mat, z=0.0):
    """profile = [(반지름, 높이)] 를 세로축 둘레로 돌린 몸통. 반지름 0 으로 시작하고 끝내면 막힌다."""
    bm = bmesh.new()
    verts = [bm.verts.new((r, 0, h + z)) for r, h in profile]
    edges = [bm.edges.new((a, b)) for a, b in zip(verts, verts[1:])]
    bmesh.ops.spin(bm, geom=verts + edges, cent=(0, 0, 0), axis=(0, 0, 1), angle=math.tau, steps=SEGMENTS, use_duplicate=False)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return finish(obj, mat)


def box(name, size, at, mat, bevel=0.0, smooth=False):
    bpy.ops.mesh.primitive_cube_add(size=1, location=at)
    obj = bpy.context.object
    obj.name, obj.scale = name, size
    bpy.ops.object.transform_apply(scale=True)
    return finish(obj, mat, smooth=smooth, bevel=bevel)


def rounded(r, h, edge):
    """옆에서 본 둥근 모서리 원기둥의 윤곽: 바닥 가운데에서 위 가운데까지."""
    arc = lambda cx, cz, a0, a1: [(cx + edge * math.cos(a0 + (a1 - a0) * k / 6), cz + edge * math.sin(a0 + (a1 - a0) * k / 6)) for k in range(7)]
    return [(0, 0)] + arc(r - edge, edge, -math.pi / 2, 0) + arc(r - edge, h - edge, 0, math.pi / 2) + [(0, h)]


# ---------- 여덟 종 ----------
def dropper(m):
    lathe('body', [(0, 0), (0.30, 0), (0.34, 0.03), (0.34, 0.78), (0.31, 0.87), (0.17, 0.95), (0.15, 0.97), (0.15, 1.04), (0, 1.04)], m['white'])
    lathe('collar', [(0, 1.02), (0.175, 1.02), (0.185, 1.03), (0.185, 1.21), (0.175, 1.22), (0, 1.22)], m['silver'])
    lathe('bulb', [(0, 1.22), (0.12, 1.22), (0.135, 1.27), (0.14, 1.40), (0.125, 1.50), (0.085, 1.565), (0, 1.58)], m['soft'])


def pump(m):
    lathe('body', rounded(0.30, 1.18, 0.05), m['white'])
    lathe('shoulder', [(0, 1.17), (0.30, 1.17), (0.30, 1.20), (0.20, 1.27), (0.14, 1.29), (0, 1.29)], m['white'])
    lathe('collar', [(0, 1.28), (0.15, 1.28), (0.155, 1.29), (0.155, 1.40), (0.15, 1.41), (0, 1.41)], m['silver'])
    lathe('stem', [(0, 1.40), (0.05, 1.40), (0.05, 1.50), (0, 1.50)], m['silver'])
    lathe('head', rounded(0.13, 0.11, 0.03), m['white'], z=1.49)
    box('nozzle', (0.20, 0.07, 0.06), (0.17, 0, 1.55), m['white'], bevel=0.02, smooth=True)


def tube(m):
    """뚜껑으로 서 있는 튜브: 아래 뚜껑의 원에서 위쪽 납작한 끝까지 이어 붙인다."""
    lathe('cap', rounded(0.25, 0.30, 0.035), m['silver'])
    lathe('neck', [(0, 0.29), (0.255, 0.29), (0.27, 0.33), (0, 0.33)], m['white'])
    bm = bmesh.new()
    rings, n, steps, r, top = [], SEGMENTS, 40, 0.27, 1.62
    for s in range(steps + 1):
        t = s / steps
        flat = t ** 1.8                                   # 위로 갈수록 납작해진다
        wide = r * (1 + 0.42 * flat)                      # 납작해지는 만큼 옆으로 넓어진다
        deep = r * (1 - flat) + 0.012 * flat
        h = 0.33 + (top - 0.33) * t
        rings.append([bm.verts.new((wide * math.cos(math.tau * k / n), deep * math.sin(math.tau * k / n), h)) for k in range(n)])
    for a, b in zip(rings, rings[1:]):
        for k in range(n):
            bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new('body')
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new('body', mesh)
    bpy.context.collection.objects.link(obj)
    finish(obj, m['white'])
    box('seal', (0.80, 0.03, 0.10), (0, 0, top + 0.03), m['white'], bevel=0.006)


def jar(m):
    lathe('body', rounded(0.50, 0.44, 0.07), m['white'])
    lathe('lid', rounded(0.515, 0.26, 0.04), m['silver'], z=0.45)


def compact(m):
    """세워 둔 쿠션 팩트: 둥근 원판 둘을 포개고 사이에 가는 은색 띠."""
    for name, z, mat in (('base', 0.0, 'white'), ('band', 0.085, 'silver'), ('lid', 0.10, 'white')):
        h, r = (0.085, 0.50) if name != 'band' else (0.015, 0.505)
        lathe(name, rounded(r, h, min(0.035, h / 2.2)), m[mat], z=z)
    box('clasp', (0.10, 0.04, 0.05), (0, -0.505, 0.095), m['silver'], bevel=0.01, smooth=True)
    for obj in list(bpy.context.collection.objects):
        if obj.type == 'MESH':
            obj.matrix_world = Matrix.Translation((0, 0, 0.52)) @ Matrix.Rotation(math.radians(-30), 4, 'Z') @ Matrix.Rotation(math.radians(72), 4, 'X') @ obj.matrix_world


def carton(m):
    box('box', (1.05, 0.78, 0.66), (0, 0, 0.33), m['kraft'], bevel=0.012)
    box('tape', (1.056, 0.14, 0.004), (0, 0, 0.662), m['white'])
    box('tape-front', (0.004, 0.14, 0.20), (0.527, 0, 0.56), m['white'])
    box('tape-back', (0.004, 0.14, 0.20), (-0.527, 0, 0.56), m['white'])
    box('seam', (1.052, 0.006, 0.002), (0, 0.0, 0.6645), m['soft'])


def lip(m):
    """돌려 올린 립스틱: 흰 몸통, 은색 속통, 비스듬히 깎인 심."""
    lathe('base', rounded(0.20, 0.74, 0.03), m['white'])
    lathe('sleeve', [(0, 0.73), (0.165, 0.73), (0.17, 0.74), (0.17, 1.06), (0.165, 1.07), (0, 1.07)], m['silver'])
    bm = bmesh.new()
    n, steps, r, low = SEGMENTS, 24, 0.135, 1.06
    rings = []
    for s in range(steps + 1):
        t = s / steps
        rings.append([bm.verts.new((r * math.cos(math.tau * k / n), r * math.sin(math.tau * k / n),
                                    low + t * (0.36 + 0.20 * math.cos(math.tau * k / n))))        # 한쪽이 더 높은 비스듬한 끝
                      for k in range(n)])
    for a, b in zip(rings, rings[1:]):
        for k in range(n):
            bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new('bullet')
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new('bullet', mesh)
    bpy.context.collection.objects.link(obj)
    finish(obj, m['soft'], bevel=0.012)


def pouch(m):
    """세워 둔 마스크팩 봉지: 얇고 납작한 몸에 위아래로 눌러 붙인 띠."""
    box('body', (0.96, 0.03, 1.30), (0, 0, 0.65), m['white'], bevel=0.012)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=SEGMENTS, ring_count=32, radius=1, location=(0, 0, 0.65))
    puff = bpy.context.object                         # 가운데가 살짝 부푼 면
    puff.name, puff.scale = 'puff', (0.455, 0.0215, 0.585)
    bpy.ops.object.transform_apply(scale=True)
    finish(puff, m['white'])
    for name, z in (('seal-top', 1.245), ('seal-bottom', 0.055)):
        box(name, (0.962, 0.034, 0.085), (0, 0, z), m['soft'], bevel=0.004)
    for obj in list(bpy.context.collection.objects):
        if obj.type == 'MESH':
            obj.matrix_world = Matrix.Rotation(math.radians(-7), 4, 'X') @ obj.matrix_world


KINDS = {'dropper': dropper, 'pump': pump, 'tube': tube, 'jar': jar, 'compact': compact, 'carton': carton, 'lip': lip, 'pouch': pouch}
TURN = {'pump': 38, 'carton': 34, 'tube': 12, 'lip': -28, 'pouch': 22}        # 정면에서 돌려 놓는 각도(도)


# ---------- 장면 ----------
def clear():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for x in list(block):
            block.remove(x)


def light(name, kind, at, energy, size, toward=(0, 0, 0.7)):
    data = bpy.data.lights.new(name, kind)
    data.energy = energy
    if kind == 'AREA':
        data.size = size
    obj = bpy.data.objects.new(name, data)
    obj.location = at
    obj.rotation_euler = (Vector(toward) - Vector(at)).to_track_quat('-Z', 'Y').to_euler()
    bpy.context.collection.objects.link(obj)


def frame(scene):
    """물체 전체가 같은 여백으로 들어오게 카메라를 놓는다. 모든 그림에서 보는 각도가 같다."""
    pts = [o.matrix_world @ Vector(c) for o in scene.objects if o.type == 'MESH' for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    mid, span = (lo + hi) / 2, (hi - lo)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    cam.data.lens = 85
    scene.collection.objects.link(cam)
    scene.camera = cam
    look = Vector((0, -1, 0.26)).normalized()
    # 세로 화면이라 렌즈의 화각(data.angle)이 세로에 걸린다. 가로 화각은 화면 비율만큼 좁다
    tall = math.tan(cam.data.angle / 2)
    wide = tall * SIZE[0] / SIZE[1]
    dist = max((span.z + 0.30 * span.y) / (2 * tall), (span.x + 0.25 * span.y) / (2 * wide)) * 1.10
    cam.location = mid + look * dist
    cam.rotation_euler = (mid - cam.location).to_track_quat('-Z', 'Y').to_euler()


def setup(scene):
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = SAMPLES
    try:
        scene.cycles.use_denoising = True
    except Exception:
        pass
    scene.render.resolution_x, scene.render.resolution_y = SIZE
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    try:
        scene.view_settings.view_transform = 'Standard'
        scene.view_settings.look = 'None'
    except Exception:
        pass
    world = scene.world or bpy.data.worlds.new('world')
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get('Background')
    if bg:
        bg.inputs[0].default_value = (0.5, 0.5, 0.52, 1)
        bg.inputs[1].default_value = 0.22


def render(kind, out):
    clear()
    scene = bpy.context.scene
    setup(scene)
    mats = {'white': material('white', **WHITE), 'silver': material('silver', **SILVER), 'soft': material('soft', **SOFT), 'kraft': material('kraft', **KRAFT)}
    KINDS[kind](mats)
    turn = Matrix.Rotation(math.radians(TURN.get(kind, 0)), 4, 'Z')
    for obj in scene.objects:
        if obj.type == 'MESH':
            obj.matrix_world = turn @ obj.matrix_world
    bpy.context.view_layer.update()
    light('key', 'AREA', (-2.6, -3.0, 3.6), 235, 2.6)
    light('fill', 'AREA', (3.2, -2.2, 1.6), 46, 3.2)
    light('rim', 'AREA', (1.2, 3.4, 2.8), 170, 1.8)
    frame(scene)
    png = out / f'{kind}.png'
    scene.render.filepath = str(png)
    bpy.ops.render.render(write_still=True)
    return png


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    kinds = [k for k in argv if k in KINDS] or list(KINDS)
    OUT.mkdir(parents=True, exist_ok=True)
    for kind in kinds:
        png = render(kind, OUT)
        webp = png.with_suffix('.webp')
        done = subprocess.run(['cwebp', '-quiet', '-q', '82', '-alpha_q', '92', '-m', '6', str(png), '-o', str(webp)])
        if done.returncode == 0:
            png.unlink()
        print(f'{kind}: {webp.name if done.returncode == 0 else png.name}')


if __name__ == '__main__':
    main()
