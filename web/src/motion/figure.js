// Ada or Rex as one skinned three.js mesh, posed straight from Body.fk().
// data/bodies.json holds both bodies (hi and lo) with their skin weights.
import * as THREE from "three";

function bytes(base64, Type) {
  const text = atob(base64), out = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) out[i] = text.charCodeAt(i);
  return new Type(out.buffer);
}

const geometries = new Map(); // shared, so a crowd costs one upload per body

function geometryFor(bodies, who, lod) {
  const key = `${who}/${lod}`;
  if (geometries.has(key)) return geometries.get(key);
  const mesh = bodies.dancers[who][lod], g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(Float32Array.from(bytes(mesh.p, Int16Array), (v) => v / 1e4), 3));
  g.setAttribute("normal", new THREE.BufferAttribute(bytes(mesh.n, Int8Array), 3, true));
  g.setAttribute("color", new THREE.BufferAttribute(Float32Array.from(bytes(mesh.c, Uint8Array), (v) => v / 255), 3));
  g.setAttribute("skinIndex", new THREE.Uint16BufferAttribute(Uint16Array.from(bytes(mesh.j, Uint8Array)), 4));
  g.setAttribute("skinWeight", new THREE.BufferAttribute(bytes(mesh.w, Uint8Array), 4, true));
  g.setIndex(new THREE.BufferAttribute(bytes(mesh.t, Uint16Array), 1));
  geometries.set(key, g);
  return g;
}

export function makeFigure(bodies, who, { lod = "hi" } = {}) {
  const rest = bodies.dancers[who].rest;
  const bones = bodies.joints.map(() => { const b = new THREE.Bone(); b.matrixAutoUpdate = false; return b; });
  const inverse = bodies.joints.map((n) => new THREE.Matrix4().makeTranslation(-rest[n][0], -rest[n][1], -rest[n][2]));
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.66 });
  const mesh = new THREE.SkinnedMesh(geometryFor(bodies, who, lod), material);
  for (const b of bones) mesh.add(b);
  mesh.bind(new THREE.Skeleton(bones, inverse), new THREE.Matrix4());
  mesh.frustumCulled = false; mesh.castShadow = true; mesh.receiveShadow = true;
  const root = new THREE.Group(); root.add(mesh);
  const at = new THREE.Vector3(), turn = new THREE.Quaternion(), one = new THREE.Vector3(1, 1, 1);
  return {
    root, mesh, who,
    /** F is Body.fk(pose): world rotation W and world centre C for every joint. */
    pose(F) { bodies.joints.forEach((n, i) => bones[i].matrix.compose(at.set(...F.C[n]), turn.set(...F.W[n]), one)); },
    dispose() { mesh.skeleton.dispose(); material.dispose(); },
  };
}
