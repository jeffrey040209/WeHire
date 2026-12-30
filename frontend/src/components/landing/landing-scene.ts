import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

/*
 * The landing page's 3D world. Every applicant is a small resume card; scrolling moves the same
 * cards from one formation to the next (pool → screening → scores → shortlist → pipeline → hired),
 * while one peach card — the person who is hired — is followed the whole way.
 */

export const SCENE_COUNT = 6;
const CARDS = 160;
const SCORE_COUNTS = [26, 43, 46, 30, 15];
export const LANES = [
  { name: "Applied", count: 112 },
  { name: "Screened", count: 36 },
  { name: "Interview", count: 9 },
  { name: "Offer", count: 2 },
  { name: "Hired", count: 1 },
];
export const LABELS = [
  ...SCORE_COUNTS.map((count, index) => ({ scene: 2, title: `Score ${index + 1}`, detail: `${count}` })),
  ...LANES.map(lane => ({ scene: 4, title: lane.name, detail: `${lane.count}` })),
];

const REAR: [number, number][] = [[12.5, 9], [16.1, 9], [19.5, 18.15], [22.9, 9], [26.5, 9], [21.3, 23], [17.7, 23]];
const FRONT: [number, number][] = [[5.5, 9], [9.1, 9], [12.5, 18.15], [15.9, 9], [19.5, 9], [14.3, 23], [10.7, 23]];

const UP = new THREE.Vector3(0, 1, 0);
const ORIGIN = new THREE.Vector3();
const FLAT = new THREE.Quaternion().setFromEuler(new THREE.Euler(-Math.PI / 2, 0, 0));

function random(seed: number) {
  return () => {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const clamp = (value: number, min = 0, max = 1) => Math.min(max, Math.max(min, value));
const ease = (t: number) => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
/** How present scene k is at scroll position p: 1 on the scene, 0 half a scene away. */
export const presence = (p: number, k: number) => clamp(1 - Math.abs(p - k) * 2.2);

type Card = { r: number[]; score: number; rank: number; inScore: number; lane: number; inLane: number; cell: number; stagger: number };
type Pose = { p: THREE.Vector3; q: THREE.Quaternion; s: number; c: THREE.Color };
const pose = (): Pose => ({ p: new THREE.Vector3(), q: new THREE.Quaternion(), s: 1, c: new THREE.Color() });

/** Who each card is: its score, its place in the ranking, its pipeline lane and its grid cell. */
function cast(): Card[] {
  const rand = random(20261230);
  const cards: Card[] = Array.from({ length: CARDS }, () => ({ r: [rand(), rand(), rand(), rand()], score: 1, rank: 0, inScore: 0, lane: 0, inLane: 0, cell: 0, stagger: rand() }));
  // Scores: the hired card (index 0) is a 5, the rest follow the distribution.
  const pool = cards.slice(1).map((_, index) => index + 1).sort(() => rand() - 0.5);
  let cursor = 0;
  [...SCORE_COUNTS].reverse().forEach((count, offset) => {
    const score = 5 - offset;
    for (let n = 0; n < count - (score === 5 ? 1 : 0); n++) cards[pool[cursor++]].score = score;
  });
  cards[0].score = 5;
  const ranked = cards.map((_, index) => index).sort((a, b) => a === 0 ? -1 : b === 0 ? 1 : cards[b].score - cards[a].score || cards[a].r[3] - cards[b].r[3]);
  const seen = [0, 0, 0, 0, 0, 0];
  ranked.forEach((index, rank) => { cards[index].rank = rank; cards[index].inScore = seen[cards[index].score]++; });
  // Lanes by rank: 1 hired, 2 offers, 9 interviewing, 36 screened, everyone else applied.
  const bounds = [1, 3, 12, 48];
  const laneSeen = [0, 0, 0, 0, 0];
  ranked.forEach((index, rank) => {
    const step = bounds.findIndex(bound => rank < bound);
    const lane = step === -1 ? 0 : 4 - step;
    cards[index].lane = lane; cards[index].inLane = laneSeen[lane]++;
  });
  const cells = cards.map((_, index) => index).sort(() => rand() - 0.5);
  cells.forEach((index, cell) => { cards[index].cell = cell; });
  return cards;
}

/** A resume face: photo, name bar and lines of text, tinted per card by its instance colour. */
function resumeTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = 192; canvas.height = 256;
  const g = canvas.getContext("2d")!;
  g.fillStyle = "#ffffff"; g.fillRect(0, 0, 192, 256);
  g.fillStyle = "#cfc6e8";
  g.beginPath(); g.arc(40, 42, 18, 0, Math.PI * 2); g.fill();
  g.fillStyle = "#b5a9dc"; g.fillRect(68, 30, 92, 11); g.fillRect(68, 48, 58, 7);
  g.fillStyle = "#ddd6f0";
  [[84, 140], [100, 124], [116, 150], [140, 110], [156, 146], [172, 132], [196, 120], [212, 150], [228, 96]].forEach(([y, w]) => g.fillRect(22, y, w, 6));
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

function chevron(points: [number, number][]) {
  const shape = new THREE.Shape(points.map(([x, y]) => new THREE.Vector2((x - 16) * 0.2, (16 - y) * 0.2)));
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: 0.55, bevelEnabled: true, bevelThickness: 0.12, bevelSize: 0.07, bevelSegments: 5, curveSegments: 4 });
  geometry.translate(0, 0, -0.275);
  return geometry;
}

function glowTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = 4; canvas.height = 128;
  const g = canvas.getContext("2d")!;
  const gradient = g.createLinearGradient(0, 0, 0, 128);
  gradient.addColorStop(0, "rgba(139,92,246,0)");
  gradient.addColorStop(0.5, "rgba(196,181,253,1)");
  gradient.addColorStop(1, "rgba(139,92,246,0)");
  g.fillStyle = gradient; g.fillRect(0, 0, 4, 128);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

const C = (hex: string) => new THREE.Color(hex);
const SCORE_TINT = ["#3b2d63", "#4f3f86", "#6a58a8", "#9584d6", "#ddd2ff"].map(C);
const LANE_TINT = ["#4a3b7c", "#7a66b8", "#b3a2f0", "#e4dcff", "#f6d9c8"].map(C);
const POOL_A = C("#5b4a94"), POOL_B = C("#c1b2f7"), SHEET = C("#8a7acb"), LIT = C("#f1ecff"), SHORT = C("#e4dcff"), REST = C("#2a2047"), FINAL_A = C("#6a58a8"), FINAL_B = C("#d6caff");

type Key = { pos: [number, number, number]; look: [number, number, number] };
const CAMERA: Key[] = [
  { pos: [0, 0.6, 15], look: [0, 0, 0] },
  { pos: [0, 9, 12.5], look: [0, -1, 0] },
  { pos: [5.2, 3.4, 12.5], look: [0, 0, 0] },
  { pos: [0, 1.4, 14.5], look: [0, 0.1, 0] },
  { pos: [0.6, 4.2, 14.5], look: [0, -0.3, 0] },
  { pos: [0, 0.4, 16.5], look: [0, 0, 0] },
];
const MARK: { pos: [number, number, number]; scale: number; spin: number }[] = [
  { pos: [0, 0.1, 0], scale: 0.88, spin: 0 },
  // Between the first and last scenes the W steps back and out of the way of the cards.
  { pos: [0, 5.5, -6], scale: 0.001, spin: 1 },
  { pos: [0, 5.5, -6], scale: 0.001, spin: 2 },
  { pos: [0, 5.5, -6], scale: 0.001, spin: 3 },
  { pos: [0, 5.5, -6], scale: 0.001, spin: 4 },
  { pos: [0, 0, 0], scale: 0.95, spin: 2 * Math.PI },
];

export type LandingScene = { dispose: () => void };

/** Mounts the scene on `canvas`. `progress()` returns the scroll position in scenes (0 … 5). */
export function createLandingScene(canvas: HTMLCanvasElement, options: { progress: () => number; still: boolean; labels: HTMLElement[] }): LandingScene {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  const fog = new THREE.Fog("#0d0820", 16, 36);
  scene.fog = fog;
  const pmrem = new THREE.PMREMGenerator(renderer);
  const environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environment = environment;
  scene.environmentIntensity = 0.55;

  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 80);
  const root = new THREE.Group();
  scene.add(root);

  const key = new THREE.DirectionalLight("#ffe1cf", 2.2);
  key.position.set(6, 9, 8);
  const rim = new THREE.PointLight("#8b5cf6", 60, 30, 1.6);
  rim.position.set(-6, 2, -5);
  const fill = new THREE.PointLight("#c4b5fd", 18, 24, 1.8);
  fill.position.set(4, -3, 6);
  scene.add(key, rim, fill);

  // The W: a lacquered violet front chevron and a glass rear one.
  const mark = new THREE.Group();
  const frontGeometry = chevron(FRONT), rearGeometry = chevron(REAR);
  const frontMaterial = new THREE.MeshPhysicalMaterial({ color: "#8b5cf6", metalness: 0.15, roughness: 0.2, clearcoat: 1, clearcoatRoughness: 0.06, iridescence: 0.4, iridescenceIOR: 1.6 });
  const rearMaterial = new THREE.MeshPhysicalMaterial({ color: "#e9e2ff", metalness: 0, roughness: 0.06, transmission: 1, thickness: 1.1, ior: 1.5, attenuationColor: new THREE.Color("#8b5cf6"), attenuationDistance: 1.6, clearcoat: 1 });
  const front = new THREE.Mesh(frontGeometry, frontMaterial);
  const rear = new THREE.Mesh(rearGeometry, rearMaterial);
  front.position.z = 0.32; rear.position.z = -0.32;
  mark.add(rear, front);
  root.add(mark);

  // The applicants.
  const cards = cast();
  const cardGeometry = new RoundedBoxGeometry(0.36, 0.48, 0.035, 2, 0.03);
  const face = resumeTexture();
  const cardMaterial = new THREE.MeshPhysicalMaterial({ color: "#ffffff", map: face, roughness: 0.42, metalness: 0.02, clearcoat: 0.5, clearcoatRoughness: 0.3 });
  const pool = new THREE.InstancedMesh(cardGeometry, cardMaterial, CARDS - 1);
  pool.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  pool.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array((CARDS - 1) * 3), 3);
  pool.instanceColor.setUsage(THREE.DynamicDrawUsage);
  pool.frustumCulled = false;
  root.add(pool);

  const heroMaterial = new THREE.MeshPhysicalMaterial({ color: "#fff1e8", map: face, emissive: new THREE.Color("#f2a27c"), emissiveIntensity: 0.2, roughness: 0.35, clearcoat: 1 });
  const hero = new THREE.Mesh(cardGeometry, heroMaterial);
  const heroLight = new THREE.PointLight("#ffb48f", 0, 6, 2);
  hero.add(heroLight);
  root.add(hero);

  // Screening: a reading line sweeping the sheet of resumes.
  const glow = glowTexture();
  const scanMaterial = new THREE.MeshBasicMaterial({ map: glow, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0 });
  const scanGeometry = new THREE.PlaneGeometry(8.2, 1);
  const scan = new THREE.Mesh(scanGeometry, scanMaterial);
  scan.quaternion.copy(FLAT);
  root.add(scan);

  // Interviews: hiring managers circling the shortlisted candidate.
  const raterGeometry = new THREE.SphereGeometry(0.11, 24, 16);
  const raterMaterial = new THREE.MeshPhysicalMaterial({ color: "#c4b5fd", emissive: new THREE.Color("#8b5cf6"), emissiveIntensity: 0.9, roughness: 0.2, clearcoat: 1, transparent: true, opacity: 0 });
  const raters = [0, 1, 2].map(() => { const mesh = new THREE.Mesh(raterGeometry, raterMaterial); root.add(mesh); return mesh; });

  const a = pose(), b = pose(), out = pose();
  const m4 = new THREE.Matrix4(), v = new THREE.Vector3(), e = new THREE.Euler(), q = new THREE.Quaternion(), toCamera = new THREE.Vector3(0, 1, 18);
  let scanZ = 0;

  /** Where card i sits in scene k at time t. */
  function place(k: number, i: number, t: number, into: Pose) {
    const card = cards[i];
    const [r0, r1, r2, r3] = card.r;
    into.s = 1;
    if (k === 0) {
      const angle = (i / CARDS) * Math.PI * 2 + r0 * 0.4 + t * (0.05 + r3 * 0.03);
      const radius = 2.9 + r1 * 1.5;
      v.set(Math.cos(angle) * radius, (r2 - 0.5) * 1.1, Math.sin(angle) * radius);
      v.applyEuler(e.set(0.42, 0, -0.2));
      into.p.copy(v);
      into.q.setFromEuler(e.set(r0 * Math.PI + t * 0.2 * (r1 - 0.5), -angle + Math.PI / 2, r2 * 0.6));
      into.c.copy(POOL_A).lerp(POOL_B, r1);
      if (i === 0) into.s = 1.35;
    } else if (k === 1) {
      const col = card.cell % 16, row = Math.floor(card.cell / 16);
      const z = -2.6 + row * 0.58;
      const lift = Math.exp(-((z - scanZ) ** 2) / 0.18);
      into.p.set(-3.3 + col * 0.44, -1 + lift * 0.32, z);
      into.q.copy(FLAT).multiply(q.setFromEuler(e.set(lift * 0.9, 0, 0)));
      into.c.copy(SHEET).lerp(LIT, lift);
    } else if (k === 2) {
      const height = SCORE_COUNTS[card.score - 1] - 1 - card.inScore;
      into.p.set((card.score - 3) * 1.2 + (r0 - 0.5) * 0.06, -1.9 + height * 0.072, (r1 - 0.5) * 0.06);
      into.q.copy(FLAT).premultiply(q.setFromAxisAngle(UP, (r2 - 0.5) * 0.5));
      into.s = 1.3;
      into.c.copy(SCORE_TINT[card.score - 1]);
    } else if (k === 3) {
      if (card.rank === 0) {
        into.p.set(0, 0.05 + Math.sin(t * 0.8) * 0.06, 2.1);
        into.q.setFromEuler(e.set(0, Math.sin(t * 0.5) * 0.18, 0));
        into.s = 2.3;
      } else if (card.rank < 12) {
        const top = card.rank <= 6;
        const slot = top ? card.rank - 1 : card.rank - 7;
        const span = top ? 6 : 5;
        const theta = (slot / (span - 1) - 0.5) * (top ? 1.9 : 1.5);
        into.p.set(Math.sin(theta) * 3.5, top ? 0.85 : -0.6, -1.3 + (1 - Math.cos(theta)) * 1.6);
        m4.lookAt(toCamera, into.p, UP);
        into.q.setFromRotationMatrix(m4);
        into.s = 1.7;
        into.c.copy(SHORT);
      } else {
        into.p.set((r0 - 0.5) * 13, -2.75, -7.5 + r1 * 7.5);
        into.q.copy(FLAT).premultiply(q.setFromAxisAngle(UP, r2 * Math.PI));
        into.s = 0.95;
        into.c.copy(REST);
      }
    } else if (k === 4) {
      const lane = card.lane;
      const x = -3.5 + lane * 1.6;
      if (lane === 4) {
        into.p.set(x, -0.55 + Math.sin(t * 0.9) * 0.06, 0.2);
        into.q.setFromEuler(e.set(-0.12, Math.sin(t * 0.6) * 0.35, 0));
        into.s = 2.1;
      } else {
        const columns = Math.max(1, Math.ceil(LANES[lane].count / 40));
        const column = card.inLane % columns, level = Math.floor(card.inLane / columns);
        into.p.set(x + (column - (columns - 1) / 2) * 0.62 + (r0 - 0.5) * 0.05, -1.75 + level * 0.07, (r1 - 0.5) * 0.06);
        into.q.copy(FLAT).premultiply(q.setFromAxisAngle(UP, (r2 - 0.5) * 0.4));
        into.s = 1.3;
        into.c.copy(LANE_TINT[lane]);
      }
    } else {
      if (i === 0) {
        into.p.set(2.1, -1.05 + Math.sin(t * 0.8) * 0.06, 1.6);
        into.q.setFromEuler(e.set(0, -0.35 + Math.sin(t * 0.5) * 0.12, 0.08));
        into.s = 1.9;
      } else {
        // Evenly spread on a slowly turning sphere, each card facing out.
        const y = 1 - ((i - 0.5) / (CARDS - 1)) * 2;
        const ring = Math.sqrt(1 - y * y);
        const phi = i * Math.PI * (3 - Math.sqrt(5)) + t * 0.06;
        into.p.set(Math.cos(phi) * ring, y, Math.sin(phi) * ring).multiplyScalar(3.6);
        m4.lookAt(into.p, ORIGIN, UP);
        into.q.setFromRotationMatrix(m4);
        into.c.copy(FINAL_A).lerp(FINAL_B, r2);
      }
    }
  }

  let width = 1, height = 1, distance = 1;
  function resize() {
    const box = canvas.parentElement?.getBoundingClientRect();
    width = Math.max(1, box?.width ?? window.innerWidth);
    height = Math.max(1, box?.height ?? window.innerHeight);
    renderer.setSize(width, height, false);
    const aspect = width / height;
    camera.aspect = aspect;
    camera.updateProjectionMatrix();
    const wide = aspect >= 1.05;
    // Fit the formations: beside the copy on wide screens, above it on tall ones.
    distance = wide ? Math.max(1.12, 1.95 / aspect) : Math.max(1, 1.1 / aspect);
    fog.near = 16 * distance; fog.far = 36 * distance;
    // Shift the picture's centre (not the camera's aim): right of the copy, or above it.
    camera.setViewOffset(width, height, wide ? -width * 0.2 : 0, wide ? 0 : height * 0.16, width, height);
    dirty = true;
  }

  const pointer = new THREE.Vector2(), pointerTarget = new THREE.Vector2();
  function follow(event: PointerEvent) {
    if (event.pointerType !== "mouse") return;
    pointerTarget.set((event.clientX / window.innerWidth) * 2 - 1, (event.clientY / window.innerHeight) * 2 - 1);
  }

  const camPos = new THREE.Vector3(), camLook = new THREE.Vector3(), lookA = new THREE.Vector3(), lookB = new THREE.Vector3(), posA = new THREE.Vector3(), posB = new THREE.Vector3();
  const projected = new THREE.Vector3();
  const labelPoints = [
    ...SCORE_COUNTS.map((_, index) => new THREE.Vector3((index - 2) * 1.2, -2.35, 0.5)),
    ...LANES.map((_, lane) => new THREE.Vector3(-3.5 + lane * 1.6, -2.25, 0.6)),
  ];

  let progress = options.progress();
  let last = performance.now();
  let clock = 0;
  let dirty = true;
  let lastTarget = progress;
  let frame = 0;

  function render(now: number) {
    frame = requestAnimationFrame(render);
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const target = clamp(options.progress(), 0, SCENE_COUNT - 1);
    if (options.still) {
      if (!dirty && target === lastTarget) return;
      progress = target;
    } else {
      clock += dt;
      progress += (target - progress) * (1 - Math.exp(-dt * 4.5));
      if (Math.abs(target - progress) < 0.0005) progress = target;
      pointer.lerp(pointerTarget, 1 - Math.exp(-dt * 3));
    }
    lastTarget = target;
    dirty = false;
    const t = clock;

    const k = Math.min(SCENE_COUNT - 2, Math.floor(progress));
    const f = progress - k;
    const g = ease(f);
    scanZ = -3 + ((t * 0.23) % 1) * 6;

    // Camera.
    posA.fromArray(CAMERA[k].pos); posB.fromArray(CAMERA[k + 1].pos);
    lookA.fromArray(CAMERA[k].look); lookB.fromArray(CAMERA[k + 1].look);
    camPos.lerpVectors(posA, posB, g).multiplyScalar(distance);
    camLook.lerpVectors(lookA, lookB, g);
    camera.position.set(camPos.x + pointer.x * 0.7, camPos.y - pointer.y * 0.45, camPos.z);
    camera.lookAt(camLook);

    // The W.
    const ma = MARK[k], mb = MARK[k + 1];
    mark.position.set(...ma.pos).lerp(v.set(...mb.pos), g);
    mark.scale.setScalar(THREE.MathUtils.lerp(ma.scale, mb.scale, g));
    mark.rotation.set(-pointer.y * 0.12 + Math.sin(t * 0.5) * 0.05, THREE.MathUtils.lerp(ma.spin, mb.spin, g) + Math.sin(t * 0.35) * 0.28 + pointer.x * 0.25, 0);

    // The cards, each leaving a little after or before its neighbours.
    for (let i = 0; i < CARDS; i++) {
      const local = ease(clamp((f - cards[i].stagger * 0.3) / 0.7));
      place(k, i, t, a);
      place(k + 1, i, t, b);
      out.p.lerpVectors(a.p, b.p, local);
      out.q.slerpQuaternions(a.q, b.q, local);
      out.s = THREE.MathUtils.lerp(a.s, b.s, local);
      if (i === 0) {
        hero.position.copy(out.p);
        hero.quaternion.copy(out.q);
        hero.scale.setScalar(out.s);
        continue;
      }
      out.c.copy(a.c).lerp(b.c, local);
      m4.compose(out.p, out.q, v.setScalar(out.s));
      pool.setMatrixAt(i - 1, m4);
      pool.setColorAt(i - 1, out.c);
    }
    pool.instanceMatrix.needsUpdate = true;
    if (pool.instanceColor) pool.instanceColor.needsUpdate = true;

    const heroGlow = [0.12, 0.15, 0.35, 0.7, 1, 0.85];
    const glowNow = THREE.MathUtils.lerp(heroGlow[k], heroGlow[k + 1], g);
    heroMaterial.emissiveIntensity = glowNow * 0.55;
    heroLight.intensity = glowNow * 5;

    const screening = presence(progress, 1);
    scanMaterial.opacity = screening * 0.85;
    scan.position.set(0, -0.93, scanZ);
    scan.visible = screening > 0.01;

    const interviewing = presence(progress, 3);
    raterMaterial.opacity = interviewing;
    raters.forEach((rater, index) => {
      const angle = t * 0.7 + (index / 3) * Math.PI * 2;
      rater.position.set(hero.position.x + Math.cos(angle) * 1.05, hero.position.y + Math.sin(angle * 1.3) * 0.25 + 0.15, hero.position.z + Math.sin(angle) * 0.7);
      rater.visible = interviewing > 0.01;
    });

    // Labels under the score columns and the pipeline lanes.
    options.labels.forEach((element, index) => {
      const weight = presence(progress, LABELS[index].scene);
      if (weight < 0.01) { element.style.opacity = "0"; return; }
      projected.copy(labelPoints[index]);
      root.localToWorld(projected).project(camera);
      element.style.opacity = String(weight);
      element.style.transform = `translate3d(${((projected.x + 1) / 2) * width}px, ${((1 - projected.y) / 2) * height}px, 0) translate(-50%, 0)`;
    });

    renderer.render(scene, camera);
  }

  resize();
  const observer = new ResizeObserver(resize);
  if (canvas.parentElement) observer.observe(canvas.parentElement);
  window.addEventListener("pointermove", follow);
  frame = requestAnimationFrame(render);

  return {
    dispose() {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("pointermove", follow);
      [frontGeometry, rearGeometry, cardGeometry, scanGeometry, raterGeometry].forEach(item => item.dispose());
      [frontMaterial, rearMaterial, cardMaterial, heroMaterial, scanMaterial, raterMaterial].forEach(item => item.dispose());
      [face, glow, environment].forEach(item => item.dispose());
      pool.dispose();
      pmrem.dispose();
      renderer.dispose();
    },
  };
}
