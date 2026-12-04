// Simplify the heaviest models so the office runs smoothly on integrated graphics.
// Uses gltfpack (meshoptimizer). Originals are kept in assets-src/original/ and are always the input,
// so running this again with other ratios does not degrade the models further.
//   node tools/optimize_models.mjs
import { execFileSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const PUB = join(ROOT, 'public/assets');
const KEEP = join(ROOT, 'assets-src/original');

// model (relative to public/assets) -> share of triangles to keep
const TARGETS = {
  'polyhaven/models/potted_plant_01/potted_plant_01.json': 0.1, // 176k tris, 9 copies in the office
  'polyhaven/models/desk_lamp_arm_01/desk_lamp_arm_01.json': 0.35,
  'polyhaven/models/binder_notebook/binder_notebook.json': 0.35,
  'polyhaven/models/classic_laptop/classic_laptop.json': 0.5,
  'people/ch07.json': 0.45, 'people/ch12.json': 0.45, 'people/ch23.json': 0.45,
  'people/ch31.json': 0.45, 'people/ch41.json': 0.45, 'people/remy.json': 0.45,
};

const tris = (g) => g.meshes.reduce((t, m) => t + m.primitives.reduce((u, p) =>
  u + g.accessors[p.indices ?? p.attributes.POSITION].count / 3, 0), 0);

for (const [rel, ratio] of Object.entries(TARGETS)) {
  const dst = join(PUB, rel), orig = join(KEEP, rel);
  if (!existsSync(orig)) { mkdirSync(dirname(orig), { recursive: true }); copyFileSync(dst, orig); }
  const dir = dirname(dst), stem = basename(dst, '.json');
  const tmpIn = join(dir, `${stem}.__in.gltf`), tmpOut = join(dir, `${stem}.__out.gltf`), tmpBin = join(dir, `${stem}.__out.bin`);
  copyFileSync(orig, tmpIn);
  try {
    execFileSync(process.execPath, [join(ROOT, 'node_modules/gltfpack/cli.js'),
      '-i', tmpIn, '-o', tmpOut, '-si', String(ratio), '-noq', '-tr', '-kn', '-km'], { stdio: 'pipe' });
    const g = JSON.parse(readFileSync(tmpOut, 'utf8'));
    const bin = readFileSync(tmpBin);
    g.buffers = [{ byteLength: bin.length, uri: 'data:application/octet-stream;base64,' + bin.toString('base64') }];
    const before = tris(JSON.parse(readFileSync(orig, 'utf8')));
    writeFileSync(dst, JSON.stringify(g));
    console.log(`${rel.padEnd(58)} ${Math.round(before / 1000)}k -> ${Math.round(tris(g) / 1000)}k tris, ${(statSync(dst).size / 1e6).toFixed(1)} MB`);
  } finally {
    for (const f of [tmpIn, tmpOut, tmpBin]) rmSync(f, { force: true });
  }
}
