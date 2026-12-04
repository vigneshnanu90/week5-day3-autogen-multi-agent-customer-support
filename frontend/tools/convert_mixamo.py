"""Convert the Mixamo FBX files in assets-src/mixamo/ into small web-ready glTF files.

Characters -> public/assets/people/<name>.json  (glTF JSON, buffer embedded) + public/assets/people/tex/*.jpg|png (1024 px)
Animations -> public/assets/anims/<state>.json  (skeleton + animation only, no mesh)
Then writes public/assets/people/manifest.json, which tells the page to use realistic people.

Mixamo's own file names are mapped below. Run from the frontend folder:
    python tools/convert_mixamo.py                       # everything in assets-src/mixamo/
    python tools/convert_mixamo.py --anims a.fbx b.fbx   # only these animations, added to the manifest
"""
import base64, json, pathlib, shutil, struct, subprocess, sys, tempfile
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXE = ROOT / 'tools/fbx2gltf/FBX2glTF-windows-x86_64/FBX2glTF-windows-x86_64.exe'
SRC = ROOT / 'assets-src/mixamo'  # raw Mixamo FBX downloads (not committed)
TEX = 1024

# Mixamo file name -> animation state used by the page
ANIMS = {
    'Start Walking': 'walk', 'Walking': 'walk',
    'Standing W_Briefcase Idle': 'idle', 'Idle': 'idle',
    'Talking': 'talk', 'Pointing Forward': 'give',
    'Typing': 'sit_typing', 'Sitting': 'sit_idle', 'Sitting Talking': 'sit_talk',
    'Stand To Sit': 'stand_to_sit', 'Sit To Stand': 'sit_to_stand',
    'Male Sitting Pose': 'sit_idle',                       # agents and manager waiting at their desks
    'Talking On A Cell Phone': 'phone', 'Talking Phone Pacing': 'phone_pace',  # manager on his mobile
    'Texting And Walking': 'text_walk',                    # manager reading a new query on his phone
    'Sitting Clap': 'sit_clap', 'Fist Pump': 'fist_pump',  # an agent finishing a job
    'Drinking': 'drink', 'Sitting Drinking': 'sit_drink',  # coffee at the pantry, sips at the desk
    'Arm Stretching': 'stretch', 'Sitting Laughing': 'sit_laugh',
    'Texting While Standing': 'text_stand', 'Texting': 'texting', 'Walking While Texting': 'walk_text',
    'Waving': 'wave', 'Waving Gesture': 'wave2',
}

def fbx2gltf(src, work):
    stem = work / src.stem.replace(' ', '_')
    r = subprocess.run([str(EXE), '-i', str(src), '-o', str(stem)], capture_output=True, text=True)
    for c in [stem.with_suffix('.gltf'), stem / (stem.name + '.gltf'), stem.parent / (stem.name + '_out') / (stem.name + '.gltf')]:
        if c.exists():
            return c
    sys.exit('FBX2glTF failed on ' + src.name + '\n' + r.stdout[-400:] + r.stderr[-400:])

def load(gltf_path):
    g = json.loads(gltf_path.read_text())
    bins = [(gltf_path.parent / b['uri']).read_bytes() for b in g['buffers']]
    return g, bins

def compact(g, bins, keep_acc):
    """Rebuild one buffer holding only the accessors in keep_acc; returns (g, bytes)."""
    out, views, accs, remap = bytearray(), [], [], {}
    for old in sorted(keep_acc):
        a = dict(g['accessors'][old]); bv = g['bufferViews'][a['bufferView']]
        data = bins[bv.get('buffer', 0)][bv.get('byteOffset', 0): bv.get('byteOffset', 0) + bv['byteLength']]
        while len(out) % 4: out += b'\0'
        v = {'buffer': 0, 'byteOffset': len(out), 'byteLength': len(data)}
        for k in ('byteStride', 'target'):
            if k in bv: v[k] = bv[k]
        out += data; views.append(v)
        a['bufferView'] = len(views) - 1
        remap[old] = len(accs); accs.append(a)
    g['accessors'], g['bufferViews'] = accs, views
    return remap, bytes(out)

def finish(g, data, dst):
    g['buffers'] = [{'byteLength': len(data), 'uri': 'data:application/octet-stream;base64,' + base64.b64encode(data).decode()}]
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(g, separators=(',', ':')))
    return dst.stat().st_size

def main_anim(g):
    an = max(g.get('animations', []), key=lambda a: len(a['channels']), default=None)
    if not an or not an['channels']:
        return None
    an['name'] = 'mixamo'
    return an

def convert_anim(src, state, work):
    g, bins = load(fbx2gltf(src, work))
    an = main_anim(g)
    if not an:
        print('FAIL  ' + src.name + ' has no animation'); return False
    keep = {s['input'] for s in an['samplers']} | {s['output'] for s in an['samplers']}
    remap, data = compact(g, bins, keep)
    for s in an['samplers']:
        s['input'], s['output'] = remap[s['input']], remap[s['output']]
    for n in g['nodes']:
        for k in ('mesh', 'skin', 'camera'): n.pop(k, None)
    for k in ('meshes', 'skins', 'materials', 'textures', 'images', 'samplers'): g.pop(k, None)
    g['animations'] = [an]
    size = finish(g, data, ROOT / f'public/assets/anims/{state}.json')
    print(f'ok    {src.name:32s} -> anims/{state}.json  ({size/1e6:.1f} MB)')
    return True

def convert_char(src, name, work):
    gp = fbx2gltf(src, work)
    g, bins = load(gp)
    keep = set()
    for m in g['meshes']:
        for p in m['primitives']:
            keep |= set(p['attributes'].values())
            if 'indices' in p: keep.add(p['indices'])
            for t in p.get('targets', []): keep |= set(t.values())
    for s in g.get('skins', []):
        if 'inverseBindMatrices' in s: keep.add(s['inverseBindMatrices'])
    remap, data = compact(g, bins, keep)
    for m in g['meshes']:
        for p in m['primitives']:
            p['attributes'] = {k: remap[v] for k, v in p['attributes'].items()}
            if 'indices' in p: p['indices'] = remap[p['indices']]
            if 'targets' in p: p['targets'] = [{k: remap[v] for k, v in t.items()} for t in p['targets']]
    for s in g.get('skins', []):
        if 'inverseBindMatrices' in s: s['inverseBindMatrices'] = remap[s['inverseBindMatrices']]
    g.pop('animations', None)
    # Materials: keep colour + normal maps, drop the rest; fix Mixamo's invisible hair
    used = set()
    for m in g['materials']:
        pbr = m.setdefault('pbrMetallicRoughness', {})
        pbr.pop('metallicRoughnessTexture', None); m.pop('occlusionTexture', None); m.pop('emissiveTexture', None)
        pbr['metallicFactor'] = 0.0; pbr['roughnessFactor'] = 0.75
        f = pbr.get('baseColorFactor', [1, 1, 1, 1]); pbr['baseColorFactor'] = [1, 1, 1, 1] if 'baseColorTexture' in pbr else f[:3] + [1]
        m['alphaMode'] = 'OPAQUE'; m.pop('alphaCutoff', None)
        if 'baseColorTexture' in pbr: used.add(g['textures'][pbr['baseColorTexture']['index']]['source'])
        if 'normalTexture' in m: used.add(g['textures'][m['normalTexture']['index']]['source'])
    texdir = ROOT / 'public/assets/people/tex'; texdir.mkdir(parents=True, exist_ok=True)
    for i, img in enumerate(g.get('images', [])):
        if i not in used: continue
        im = Image.open(gp.parent / img['uri'])
        im.thumbnail((TEX, TEX), Image.LANCZOS)
        has_alpha = im.mode in ('RGBA', 'LA') and im.getchannel('A').getextrema()[0] < 250
        fn = f'{name}_{i}.' + ('png' if has_alpha else 'jpg')
        if has_alpha: im.save(texdir / fn, optimize=True)
        else: im.convert('RGB').save(texdir / fn, quality=85)
        img['uri'] = 'tex/' + fn; img.pop('mimeType', None)
        if has_alpha:
            for m in g['materials']:
                bt = m['pbrMetallicRoughness'].get('baseColorTexture')
                if bt and g['textures'][bt['index']]['source'] == i:
                    m['alphaMode'] = 'MASK'; m['alphaCutoff'] = 0.4; m['doubleSided'] = True
    size = finish(g, data, ROOT / f'public/assets/people/{name}.json')
    print(f'ok    {src.name:32s} -> people/{name}.json  ({size/1e6:.1f} MB + textures)')
    return True

if not EXE.exists():
    sys.exit('FBX2glTF not found at ' + str(EXE))
work = pathlib.Path(tempfile.mkdtemp(prefix='mixamo_'))
if sys.argv[1:2] == ['--anims']:
    man = ROOT / 'public/assets/people/manifest.json'
    m = json.loads(man.read_text())
    try:
        for f in map(pathlib.Path, sys.argv[2:]):
            if f.stem not in ANIMS: print('SKIP  ' + f.name + ' is not in ANIMS'); continue
            if convert_anim(f, ANIMS[f.stem], work): m['anims'] = sorted(set(m['anims']) | {ANIMS[f.stem]})
    finally:
        shutil.rmtree(work, ignore_errors=True)
    man.write_text(json.dumps(m, indent=1)); print('Manifest updated: ' + ', '.join(m['anims']))
    sys.exit()
try:
    states, chars = set(), []
    for f in sorted(SRC.glob('*.fbx')):
        if f.stem in ANIMS:
            if ANIMS[f.stem] not in states and convert_anim(f, ANIMS[f.stem], work): states.add(ANIMS[f.stem])
        else:
            name = f.stem.lower().replace('_nonpbr', '').replace(' ', '_')
            if convert_char(f, name, work): chars.append(name)
finally:
    shutil.rmtree(work, ignore_errors=True)
if chars and 'walk' in states:
    (ROOT / 'public/assets/people/manifest.json').write_text(json.dumps({'chars': chars, 'anims': sorted(states), 'height': 1.72}, indent=1))
    print(f'Manifest written: {len(chars)} characters, {len(states)} animations.')
else:
    print('Manifest not written: need at least one character and a walk animation.')
