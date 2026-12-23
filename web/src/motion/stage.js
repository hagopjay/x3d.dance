// The room the lab dances in: light, floor, camera, and a troupe of dancers that
// each play a clip at their own beat offset. It knows nothing about the controls.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { makeFigure } from "./figure.js";
import { at, mix } from "./body.js";

const WALL = 0xb7c4b5, FLOOR = 0xa9b8a8, MARK = 0xc23a17;
const TRAIL = 28, TRAIL_BEATS = 1, FADE_BEATS = 0.6;

export function makeStage(canvas, bodies, skeletons) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(WALL);
  scene.fog = new THREE.Fog(WALL, 9, 22);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x7d8c7b, 1.7));
  const sun = new THREE.DirectionalLight(0xfff2df, 2.6);
  sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.02; sun.shadow.radius = 5;
  scene.add(sun, sun.target);
  const rim = new THREE.DirectionalLight(0xdff0ff, 1.1); rim.position.set(-4, 3, -5); scene.add(rim);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(40, 64), new THREE.MeshStandardMaterial({ color: FLOOR, roughness: 0.95 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
  const lines = new THREE.GridHelper(24, 48, 0x7f9280, 0x9bab9a); lines.position.y = 0.002; scene.add(lines);

  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 60);
  const orbit = new OrbitControls(camera, canvas);
  orbit.enableDamping = true; orbit.minDistance = 1.6; orbit.maxDistance = 14; orbit.maxPolarAngle = Math.PI / 2 - 0.02;

  const markGeometry = new THREE.RingGeometry(0.055, 0.075, 32), troupe = [], show = { trails: false, feet: true };

  function add({ who, clip, x = 0, z = 0, offset = 0, lod = "hi" }) {
    const figure = makeFigure(bodies, who, { lod }), d = { who, clip, offset, figure, x, z, from: null, since: -1e9, marks: {}, trails: {} };
    figure.root.position.set(x, 0, z); scene.add(figure.root);
    for (const s of ["l", "r"]) {
      const ring = new THREE.Mesh(markGeometry, new THREE.MeshBasicMaterial({ color: MARK, transparent: true, depthWrite: false }));
      ring.rotation.x = -Math.PI / 2; ring.position.y = 0.006; figure.root.add(ring); d.marks[s] = ring;
      const line = new Line2(new LineGeometry(), new LineMaterial({ color: s === "l" ? 0x1f5e4b : MARK, linewidth: 3, transparent: true, opacity: 0.85 }));
      line.frustumCulled = false; line.visible = false; figure.root.add(line); d.trails[s] = line;
    }
    troupe.push(d); return d;
  }

  function clear() {
    for (const d of troupe) {
      scene.remove(d.figure.root); d.figure.dispose();
      for (const s of ["l", "r"]) { d.marks[s].material.dispose(); d.trails[s].geometry.dispose(); d.trails[s].material.dispose(); }
    }
    troupe.length = 0;
  }

  /** Where this dancer is at a beat, blending out of the previous clip if one was just swapped. */
  function poseAt(d, beat) {
    const pose = at(d.clip, beat + d.offset), u = (beat - d.since) / FADE_BEATS;
    return d.from && u >= 0 && u < 1 ? mix(at(d.from, beat + d.offset), pose, u * u * (3 - 2 * u)) : pose;
  }

  function swap(d, clip, beat, x = d.x) { d.from = d.clip; d.clip = clip; d.since = beat; d.x = d.figure.root.position.x = x; }

  function draw(beat) {
    for (const d of troupe) {
      const body = skeletons[d.who], F = body.fk(poseAt(d, beat)); d.F = F; d.figure.pose(F);
      for (const s of ["l", "r"]) {
        const ball = F.C[`${s}_toes`], up = ball[1] - body.rest[`${s}_toes`][1], ring = d.marks[s];
        ring.visible = show.feet && up < 0.03; ring.material.opacity = 1 - Math.max(0, up) / 0.03; ring.position.x = ball[0]; ring.position.z = ball[2];
        d.trails[s].visible = show.trails;
        if (show.trails) {
          const points = [];
          for (let i = 0; i < TRAIL; i++) points.push(...body.fk(poseAt(d, beat - TRAIL_BEATS * (1 - i / (TRAIL - 1)))).C[`${s}_radiocarpal`]);
          d.trails[s].geometry.setPositions(points);
        }
      }
    }
    orbit.update();
    renderer.render(scene, camera);
  }

  /** Point the camera at the troupe so that everyone fits, whatever the shape of the canvas. */
  function frame({ width = 2.6, depth = 0, height = 2.25, azimuth = 0.32, rise = 0.16 } = {}) {
    const tan = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)), away = Math.max(height / 2 / tan, width / 2 / (tan * camera.aspect)) + depth / 2 + 0.4;
    orbit.target.set(0, 0.92, 0); orbit.maxDistance = Math.max(14, away * 1.3);
    camera.position.set(Math.sin(azimuth) * away * Math.cos(rise), 0.92 + Math.sin(rise) * away, Math.cos(azimuth) * away * Math.cos(rise));
    const r = Math.max(2.5, width / 2 + 1, depth / 2 + 1.5), c = sun.shadow.camera;
    sun.position.set(3.2 * r / 2.5, 6 * r / 2.5, 4 * r / 2.5); c.left = c.bottom = -r; c.right = c.top = r; c.near = 0.5; c.far = 9 * r; c.updateProjectionMatrix();
    scene.fog.near = away + 3; scene.fog.far = away + 16; orbit.update();
  }

  function resize(w, h, ratio = Math.min(2, window.devicePixelRatio || 1)) {
    renderer.setPixelRatio(ratio); renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  }

  /** Screen position of a point above a dancer's place on the floor, for HTML labels. */
  function project(d, y = 0) {
    const v = new THREE.Vector3(d.x, y, d.z).project(camera);
    return [(v.x + 1) / 2, (1 - v.y) / 2];
  }

  return { add, clear, swap, draw, frame, resize, project, troupe, show, orbit, renderer };
}
