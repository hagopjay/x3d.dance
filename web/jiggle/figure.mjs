// A dancer on the stage: the skin is computed here in 64 bits each frame, then handed to three.js to draw.
import * as THREE from 'three';
import { ALL } from './spring.mjs';

const loader = new THREE.TextureLoader(), cache = new Map();
function texture(name, colour) {
  if (!cache.has(name)) {
    const t = loader.load('./tex/' + name); t.anisotropy = 8; t.wrapS = t.wrapT = THREE.RepeatWrapping;
    if (colour) t.colorSpace = THREE.SRGBColorSpace;
    cache.set(name, t);
  }
  return cache.get(name);
}
function material(m) {
  const o = { map: texture(m.color, true), vertexColors: true, roughness: 0.8, side: THREE.DoubleSide };
  if (m.normal) o.normalMap = texture(m.normal);
  if (m.kind === 'body') Object.assign(o, { roughness: 0.52 });
  else if (m.kind === 'eyes') o.roughness = 0.08;
  else if (m.kind === 'teeth') o.roughness = 0.2;
  else if (m.name.includes('shoes')) o.roughness = 0.4;
  if (m.alpha) Object.assign(o, { alphaTest: m.kind === 'hair' ? 0.35 : 0.2, roughness: 0.6 });
  return new THREE.MeshStandardMaterial(o);
}

export class Figure {
  constructor(body) {
    this.body = body; const n = body.V.length / 3, c = body.at.length, g = new THREE.BufferGeometry();
    this.p = new Float64Array(3 * n); this.nor = new Float64Array(3 * n); this.M = new Float64Array(12 * body.joints.length);
    const attr = (k, a, s) => { const b = new THREE.BufferAttribute(a, s); b.setUsage(THREE.DynamicDrawUsage); g.setAttribute(k, b); return b; };
    this.pos = attr('position', new Float32Array(3 * c), 3); this.norm = attr('normal', new Float32Array(3 * c), 3); this.col = attr('color', new Float32Array(3 * c).fill(1), 3);
    g.setAttribute('uv', new THREE.BufferAttribute(body.uv, 2)); g.setIndex(new THREE.BufferAttribute(body.tri, 1));
    this.tri = body.tri.map((i) => body.at[i]);
    let o = 0; body.parts.forEach((k, i) => { if (k) g.addGroup(o, k, i); o += k; });
    this.mesh = new THREE.Mesh(g, body.mats.map(material)); this.mesh.castShadow = this.mesh.receiveShadow = true; this.mesh.frustumCulled = false;
    this.soft = []; for (let i = 0; i < n; i++) if (body.soft[4 * i] || body.soft[4 * i + 1] || body.soft[4 * i + 2] || body.soft[4 * i + 3]) this.soft.push(i);
    this.warm = false;
  }
  // The skin part way (a, 0 to 1) from frame i0 to i1.  Y0, Y1: slides, or null for no jiggle.  heat: colour by slide / scale.
  draw({ R, P, at }, i0, i1, a, Y0, Y1, heat, scale) {
    const { body, p, nor, M, tri } = this, { V, J, W, soft, tip, centres } = body, b = 1 - a;
    for (let j = 0; j < centres.length; j++) {
      const r0 = R[i0][j], r1 = R[i1][j], p0 = P[i0][j], p1 = P[i1][j], c = centres[j], o = 12 * j;
      for (let k = 0; k < 3; k++) {
        const x = M[o + 4 * k] = r0[3 * k] * b + r1[3 * k] * a, y = M[o + 4 * k + 1] = r0[3 * k + 1] * b + r1[3 * k + 1] * a, z = M[o + 4 * k + 2] = r0[3 * k + 2] * b + r1[3 * k + 2] * a;
        M[o + 4 * k + 3] = p0[k] * b + p1[k] * a - (x * c[0] + y * c[1] + z * c[2]);
      }
    }
    for (let i = 0, n = V.length / 3; i < n; i++) {
      const x = V[3 * i], y = V[3 * i + 1], z = V[3 * i + 2]; let px = 0, py = 0, pz = 0;
      for (let k = 4 * i; k < 4 * i + 4; k++) {
        const w = W[k]; if (!w) continue; const o = 12 * J[k];
        px += w * (M[o] * x + M[o + 1] * y + M[o + 2] * z + M[o + 3]); py += w * (M[o + 4] * x + M[o + 5] * y + M[o + 6] * z + M[o + 7]); pz += w * (M[o + 8] * x + M[o + 9] * y + M[o + 10] * z + M[o + 11]);
      }
      p[3 * i] = px; p[3 * i + 1] = py; p[3 * i + 2] = pz;
    }
    const warm = heat && Y0, tint = this.col.array, { at: corner } = body;
    let hot = null;
    if (Y0) {
      const off = ALL.map((r) => {
        const an = at[body.regions[r.replace('_tip', '')].anchor], r0 = R[i0][an], r1 = R[i1][an], u = Y0[r], v = Y1[r], o = [0, 0, 0];
        for (let k = 0; k < 3; k++) o[k] = (r0[3 * k] * u[0] + r0[3 * k + 1] * u[1] + r0[3 * k + 2] * u[2]) * b + (r1[3 * k] * v[0] + r1[3 * k + 1] * v[1] + r1[3 * k + 2] * v[2]) * a;
        return o;
      });
      if (warm) hot = this.hot ??= new Float32Array(V.length / 3);
      for (const i of this.soft) {
        let dx = 0, dy = 0, dz = 0;
        for (let r = 0; r < 8; r++) { const w = r < 4 ? soft[4 * i + r] : tip[4 * i + r - 4]; if (w) { dx += w * off[r][0]; dy += w * off[r][1]; dz += w * off[r][2]; } }
        p[3 * i] += dx; p[3 * i + 1] += dy; p[3 * i + 2] += dz;
        if (hot) hot[i] = Math.min(1, Math.sqrt(dx * dx + dy * dy + dz * dz) / scale);
      }
    }
    nor.fill(0);
    for (let t = 0; t < tri.length; t += 3) {
      const A = 3 * tri[t], B = 3 * tri[t + 1], C = 3 * tri[t + 2], ax = p[A], ay = p[A + 1], az = p[A + 2];
      const ux = p[B] - ax, uy = p[B + 1] - ay, uz = p[B + 2] - az, vx = p[C] - ax, vy = p[C + 1] - ay, vz = p[C + 2] - az, nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
      nor[A] += nx; nor[A + 1] += ny; nor[A + 2] += nz; nor[B] += nx; nor[B + 1] += ny; nor[B + 2] += nz; nor[C] += nx; nor[C + 1] += ny; nor[C + 2] += nz;
    }
    const q = this.pos.array, m = this.norm.array;
    for (let i = 0; i < corner.length; i++) {
      const s = 3 * corner[i], d = 3 * i, l = 1 / (Math.sqrt(nor[s] * nor[s] + nor[s + 1] * nor[s + 1] + nor[s + 2] * nor[s + 2]) || 1);
      q[d] = p[s]; q[d + 1] = p[s + 1]; q[d + 2] = p[s + 2]; m[d] = nor[s] * l; m[d + 1] = nor[s + 1] * l; m[d + 2] = nor[s + 2] * l;
      if (hot) { const h = hot[corner[i]]; tint[d] = 1 + 5 * h; tint[d + 1] = 1 - 0.8 * h; tint[d + 2] = 1 - 0.95 * h; }
    }
    this.pos.needsUpdate = this.norm.needsUpdate = true;
    if (hot) { this.warm = true; this.col.needsUpdate = true; } else if (this.warm) { this.warm = false; tint.fill(1); this.col.needsUpdate = true; }
  }
  dispose() { this.mesh.geometry.dispose(); for (const m of this.mesh.material) m.dispose(); }
}
