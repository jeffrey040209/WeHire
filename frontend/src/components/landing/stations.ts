import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import * as T from "@/components/landing/textures";

/*
 * The stations along the landing road. Each is built facing +z (the engine turns it toward its camera) on a glass
 * platform, and reacts to being looked at (focus) and to the pointer (hover, and the exact part under it).
 */

export type Frame = {
  t: number; dt: number;
  /** 0 to 1, eased: the pointer is over this station. */
  hover: number;
  /** 0 to 1: how much the camera is at this station. */
  focus: number;
  /** Pointer position in normalised device coordinates. */
  pointer: THREE.Vector2;
  /** What the pointer is over in this station, if anything. */
  hit: THREE.Intersection | null;
  camera: THREE.Camera;
};
export type Station = { group: THREE.Group; update: (frame: Frame) => void };

const damp = (from: number, to: number, rate: number, dt: number) => from + (to - from) * (1 - Math.exp(-rate * dt));
const ease = (t: number) => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const clamp = (value: number, min = 0, max = 1) => Math.min(max, Math.max(min, value));
const X = new THREE.Vector3(1, 0, 0), Y = new THREE.Vector3(0, 1, 0);
const FLAT = new THREE.Quaternion().setFromAxisAngle(X, -Math.PI / 2);

/** Shared textures and materials for every station. */
export function makeKit(painter: T.Painter) {
  return {
    painter,
    shadow: T.radialTexture(painter, "rgba(0,0,0,0.55)", "rgba(0,0,0,0)"),
    glow: T.radialTexture(painter, "rgba(196,181,253,0.85)", "rgba(139,92,246,0)"),
    peach: T.radialTexture(painter, "rgba(255,196,160,0.9)", "rgba(255,160,120,0)"),
    paper: new THREE.MeshPhysicalMaterial({ color: "#fbfaff", roughness: 0.75, clearcoat: 0.15 }),
    glass: new THREE.MeshPhysicalMaterial({ color: "#150d2e", roughness: 0.4, metalness: 0.3, clearcoat: 0.5, clearcoatRoughness: 0.3, envMapIntensity: 0.18 }),
    aluminium: new THREE.MeshPhysicalMaterial({ color: "#d9d4e6", metalness: 0.85, roughness: 0.32, clearcoat: 0.4 }),
    rim: new THREE.MeshBasicMaterial({ color: "#a78bfa", toneMapped: false, transparent: true, opacity: 0.8 }),
    card: new RoundedBoxGeometry(0.42, 0.56, 0.016, 2, 0.008),
  };
}
export type Kit = ReturnType<typeof makeKit>;

/** Decoration the pointer passes through. */
function inert<O extends THREE.Object3D>(object: O) {
  object.raycast = () => {};
  return object;
}

function printed(texture: THREE.Texture, transparent = false, glow = 0.3) {
  return new THREE.MeshStandardMaterial({ map: texture, roughness: 0.62, emissive: new THREE.Color("#ffffff"), emissiveMap: texture,
    emissiveIntensity: glow, transparent, alphaTest: transparent ? 0.02 : 0 });
}
/** Cards tinted per instance: a faint glow only, since the glow ignores the tint. */
const tinted = (texture: THREE.Texture) => printed(texture, false, 0.06);

const screen = (texture: THREE.Texture, transparent = false) => new THREE.MeshBasicMaterial({ map: texture, toneMapped: false, transparent });
const plane = (w: number, h: number, material: THREE.Material) => new THREE.Mesh(new THREE.PlaneGeometry(w, h), material);
const glowSprite = (texture: THREE.Texture, size: number, opacity: number) => inert(plane(size, size,
  new THREE.MeshBasicMaterial({ map: texture, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity })));

/** A sheet of paper with a printed face. */
function sheet(kit: Kit, w: number, h: number, texture: THREE.Texture) {
  const group = new THREE.Group();
  group.add(new THREE.Mesh(new RoundedBoxGeometry(w, h, 0.014, 2, 0.006), kit.paper));
  const face = plane(w, h, printed(texture));
  face.position.z = 0.0075;
  group.add(face);
  return group;
}

/** The glass disc every station stands on, with a lilac rim and a soft shadow. */
function platform(kit: Kit, radius = 2.35) {
  const group = new THREE.Group();
  const shadow = inert(plane(radius * 3, radius * 3, new THREE.MeshBasicMaterial({ map: kit.shadow, transparent: true, depthWrite: false })));
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = 0.012;
  const disc = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius + 0.08, 0.14, 80), kit.glass);
  disc.position.y = 0.07;
  const ring = inert(new THREE.Mesh(new THREE.TorusGeometry(radius + 0.02, 0.02, 8, 140), kit.rim));
  ring.rotation.x = Math.PI / 2;
  ring.position.y = 0.142;
  group.add(shadow, disc, ring);
  return group;
}

/** A soft shadow on the platform under something floating. */
function contact(kit: Kit, w: number, d: number, y = 0.146) {
  const mesh = inert(plane(w, d, new THREE.MeshBasicMaterial({ map: kit.shadow, transparent: true, depthWrite: false, opacity: 0.8 })));
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = y;
  return mesh;
}

/* ---------- 0. The start: the WeHire W ---------- */

const REAR: [number, number][] = [[12.5, 9], [16.1, 9], [19.5, 18.15], [22.9, 9], [26.5, 9], [21.3, 23], [17.7, 23]];
const FRONT: [number, number][] = [[5.5, 9], [9.1, 9], [12.5, 18.15], [15.9, 9], [19.5, 9], [14.3, 23], [10.7, 23]];

function chevron(points: [number, number][]) {
  const shape = new THREE.Shape(points.map(([x, y]) => new THREE.Vector2((x - 16) * 0.2, (16 - y) * 0.2)));
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: 0.55, bevelEnabled: true, bevelThickness: 0.12, bevelSize: 0.07, bevelSegments: 5, curveSegments: 4 });
  geometry.translate(0, 0, -0.275);
  return geometry;
}

export function monument(kit: Kit): Station {
  const group = new THREE.Group();
  group.add(platform(kit, 2.7));
  const mark = new THREE.Group();
  const front = new THREE.Mesh(chevron(FRONT), new THREE.MeshPhysicalMaterial({ color: "#8b5cf6", metalness: 0.15, roughness: 0.2, clearcoat: 1, clearcoatRoughness: 0.06, iridescence: 0.4, iridescenceIOR: 1.6 }));
  // Frosted lilac glass: lit from within rather than refracting the dark scene behind it.
  const rear = new THREE.Mesh(chevron(REAR), new THREE.MeshPhysicalMaterial({ color: "#d9ceff", emissive: new THREE.Color("#7c5cf0"), emissiveIntensity: 0.35, roughness: 0.18, metalness: 0.05, clearcoat: 1, transparent: true, opacity: 0.82 }));
  front.position.z = 0.32; rear.position.z = -0.32;
  mark.add(rear, front);
  mark.scale.setScalar(0.88);
  const halo = glowSprite(kit.glow, 7.5, 0.32);
  halo.position.set(0, 1.75, -1);
  group.add(mark, halo, contact(kit, 4.6, 2.2));
  return {
    group,
    update({ t, hover, pointer }) {
      mark.position.y = 1.75 + Math.sin(t * 0.9) * 0.06 + hover * 0.16;
      mark.rotation.y = Math.sin(t * 0.35) * 0.22 + pointer.x * 0.5 * hover;
      mark.rotation.x = -pointer.y * 0.2 * hover;
      (halo.material as THREE.MeshBasicMaterial).opacity = 0.28 + hover * 0.35;
    },
  };
}

/* ---------- 1. The approved vacancy proposal ---------- */

export function vacancy(kit: Kit): Station {
  const p = kit.painter;
  const group = new THREE.Group();
  group.add(platform(kit), contact(kit, 3.4, 1.8));
  const stack = new THREE.Group();
  const back = sheet(kit, 1.5, 1.94, T.descriptionTexture(p));
  back.position.set(-0.3, 0.03, -0.16);
  const front = sheet(kit, 1.5, 1.94, T.proposalTexture(p));
  front.position.set(0.12, 0, 0.02);
  const stamp = plane(0.56, 0.56, printed(T.stampTexture(p), true));
  stamp.position.set(0.42, -0.6, 0.012);
  front.add(stamp);
  stack.add(back, front);
  const salary = plane(1.04, 0.32, printed(T.chipTexture(p, "Researched salary range", "RM 9,000 – 12,000"), true));
  const level = plane(0.74, 0.31, printed(T.chipTexture(p, "Level", "Senior", 220), true));
  group.add(stack, salary, level);
  return {
    group,
    update({ t, hover, pointer }) {
      stack.position.y = 1.42 + Math.sin(t * 0.8) * 0.04 + hover * 0.12;
      stack.rotation.set(-0.1 - pointer.y * 0.12 * hover, Math.sin(t * 0.4) * 0.04 + pointer.x * 0.28 * hover, 0);
      // The job description fans out from behind the proposal; the stamp lifts off the page.
      back.position.x = -0.3 - hover * 0.42;
      back.rotation.set(0, hover * 0.2, 0.09 + hover * 0.17);
      stamp.position.z = 0.012 + hover * 0.22;
      stamp.rotation.z = -0.25 + hover * 0.2;
      salary.position.set(1.32 + hover * 0.25, 2.3 + Math.sin(t * 1.1) * 0.06, 0.45);
      level.position.set(-1.28 - hover * 0.25, 0.92 + Math.sin(t * 1.3 + 1) * 0.06, 0.5);
    },
  };
}

/* ---------- 2. Screening: resumes on a light table, read line by line ---------- */

export function screening(kit: Kit): Station {
  const p = kit.painter;
  const group = new THREE.Group();
  group.add(platform(kit), contact(kit, 3.6, 2.4));
  const table = new THREE.Group();
  table.position.set(0, 0.66, 0.1);
  group.add(table);
  const board = new THREE.Mesh(new RoundedBoxGeometry(3.3, 0.08, 2.4, 3, 0.04), kit.glass);
  const edge = inert(new THREE.Mesh(new THREE.BoxGeometry(3.32, 0.012, 2.42), kit.rim));
  edge.position.y = 0.04;
  table.add(board, edge);
  const resume = T.resumeTexture(p);
  const cards = new THREE.InstancedMesh(kit.card, tinted(resume), 24);
  cards.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(24 * 3), 3);
  table.add(cards);
  const quoted = new Set([4, 9, 15]);
  const lifts = new Array(24).fill(0);
  const scanMaterial = new THREE.MeshBasicMaterial({ map: T.scanTexture(p), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false });
  const scan = inert(plane(3.3, 0.55, scanMaterial));
  scan.quaternion.copy(FLAT);
  scan.position.y = 0.1;
  table.add(scan);
  const callout = plane(1.62, 0.62, printed(T.evidenceTexture(p), true));
  group.add(callout);
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), tilt = new THREE.Quaternion(), v = new THREE.Vector3(), s = new THREE.Vector3(), c = new THREE.Color();
  const base = new THREE.Color("#ffffff"), lavender = new THREE.Color("#e2d8ff"), lit = new THREE.Color("#ffffff");
  return {
    group,
    update({ t, dt, hover, focus, hit, pointer }) {
      table.rotation.set(0.5 - pointer.y * 0.08 * hover, 0, pointer.x * 0.05 * hover);
      const scanZ = -1.25 + ((t * 0.32) % 1) * 2.5;
      scan.position.z = scanZ;
      scanMaterial.opacity = 0.3 + 0.6 * focus;
      const under = hit && hit.object === cards ? hit.instanceId ?? -1 : -1;
      for (let i = 0; i < 24; i++) {
        const col = i % 6, row = Math.floor(i / 6);
        const z = (row - 1.5) * 0.58;
        lifts[i] = damp(lifts[i], i === under ? 1 : 0, 10, dt);
        const read = Math.exp(-((z - scanZ) ** 2) / 0.03);
        v.set((col - 2.5) * 0.52, 0.06 + read * 0.06 + lifts[i] * 0.34, z);
        q.copy(FLAT).premultiply(tilt.setFromAxisAngle(X, lifts[i] * 0.95 + read * 0.12));
        m.compose(v, q, s.setScalar(1 + lifts[i] * 0.3));
        cards.setMatrixAt(i, m);
        c.copy(quoted.has(i) ? lavender : base).lerp(lit, read * 0.5);
        cards.setColorAt(i, c);
      }
      cards.instanceMatrix.needsUpdate = true;
      if (cards.instanceColor) cards.instanceColor.needsUpdate = true;
      callout.position.set(0.55, 2.45 + Math.sin(t * 0.9) * 0.05 + hover * 0.12, 0.35 + hover * 0.15);
    },
  };
}

/* ---------- 3. Scoring: every application stacked by its rubric score ---------- */

export const SCORE_COUNTS = [7, 12, 16, 10, 5];

export function scoring(kit: Kit): Station {
  const p = kit.painter;
  const group = new THREE.Group();
  group.add(platform(kit), contact(kit, 3.8, 1.6));
  const total = SCORE_COUNTS.reduce((sum, n) => sum + n, 0);
  const cards = new THREE.InstancedMesh(kit.card, tinted(T.resumeTexture(p)), total);
  cards.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(total * 3), 3);
  group.add(cards);
  const scoreOf: number[] = [], levelOf: number[] = [], yaw: number[] = [];
  SCORE_COUNTS.forEach((count, index) => { for (let n = 0; n < count; n++) { scoreOf.push(index); levelOf.push(n); yaw.push(Math.sin(n * 12.9898 + index * 4.1) * 0.22); } });
  const plates = SCORE_COUNTS.map((count, index) => {
    const mesh = plane(0.52, 0.22, printed(T.plateTexture(p, index + 1, count), true));
    mesh.position.set((index - 2) * 0.64, 0.33, 0.78);
    mesh.rotation.x = -0.45;
    group.add(mesh);
    return mesh;
  });
  const badge = plane(1.08, 0.28, printed(T.shortlistTexture(p), true));
  group.add(badge);
  const lifts = [0, 0, 0, 0, 0];
  const tints = ["#5a4a98", "#6f5db8", "#8f7dd6", "#b6a6f2", "#ffffff"].map(hex => new THREE.Color(hex));
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), turn = new THREE.Quaternion(), v = new THREE.Vector3(), s = new THREE.Vector3(1, 1, 1), c = new THREE.Color(), white = new THREE.Color("#ffffff");
  let grow = 0;
  return {
    group,
    update({ t, dt, hover, focus, hit }) {
      grow = damp(grow, 0.35 + 0.65 * focus, 3, dt);
      const under = hit && hit.object === cards && hit.instanceId !== undefined ? scoreOf[hit.instanceId]
        : hit ? plates.findIndex(plate => plate === hit.object) : -1;
      lifts.forEach((lift, index) => { lifts[index] = damp(lift, index === under ? 1 : 0, 9, dt); });
      for (let i = 0; i < total; i++) {
        const score = scoreOf[i];
        v.set((score - 2) * 0.64, 0.2 + levelOf[i] * 0.09 * grow + lifts[score] * (0.22 + levelOf[i] * 0.012), Math.sin(i * 7.3) * 0.02);
        q.copy(FLAT).premultiply(turn.setFromAxisAngle(Y, yaw[i] + lifts[score] * Math.sin(t * 3 + levelOf[i] * 0.5) * 0.08));
        m.compose(v, q, s);
        cards.setMatrixAt(i, m);
        cards.setColorAt(i, c.copy(tints[score]).lerp(white, lifts[score] * 0.35));
      }
      cards.instanceMatrix.needsUpdate = true;
      if (cards.instanceColor) cards.instanceColor.needsUpdate = true;
      plates.forEach((plate, index) => { plate.position.y = 0.33 + lifts[index] * 0.08; });
      badge.position.set(1.28, 0.2 + 5 * 0.09 * grow + 0.62 + lifts[4] * 0.25 + Math.sin(t * 1.2) * 0.05, 0.12);
      badge.scale.setScalar(1 + hover * 0.06);
    },
  };
}

/* ---------- 4. Interview: HR's email invite lands on a video call ---------- */

export function interview(kit: Kit): Station {
  const p = kit.painter;
  const group = new THREE.Group();
  group.add(platform(kit, 2.5), contact(kit, 3, 2));
  const laptop = new THREE.Group();
  laptop.position.set(0.45, 0.15, 0.05);
  laptop.rotation.y = -0.22;
  const base = new THREE.Mesh(new RoundedBoxGeometry(2.1, 0.07, 1.45, 3, 0.03), kit.aluminium);
  base.position.y = 0.035;
  const keys = plane(1.98, 1.32, printed(T.keyboardTexture(p)));
  keys.rotation.x = -Math.PI / 2;
  keys.position.y = 0.0705;
  const hinge = new THREE.Group();
  hinge.position.set(0, 0.07, -0.7);
  const lid = new THREE.Mesh(new RoundedBoxGeometry(2.1, 1.38, 0.045, 3, 0.03), kit.aluminium);
  lid.position.y = 0.69;
  const bezel = plane(2.03, 1.31, new THREE.MeshBasicMaterial({ color: "#0b0814" }));
  bezel.position.set(0, 0.69, 0.0235);
  const display = screen(T.meetTexture(p));
  const glass = plane(1.94, 1.2125, display);
  glass.position.set(0, 0.7, 0.024);
  hinge.add(lid, bezel, glass);
  laptop.add(base, keys, hinge);
  const email = plane(1.56, 1.17, printed(T.emailTexture(p), true));
  const calendar = new THREE.Group();
  const block = new THREE.Mesh(new RoundedBoxGeometry(0.5, 0.55, 0.08, 3, 0.05), kit.paper);
  const face = plane(0.5, 0.55, printed(T.calendarTexture(p), true));
  face.position.z = 0.041;
  calendar.add(block, face);
  const envelope = inert(plane(0.36, 0.25, printed(T.envelopeTexture(p), true)));
  const trail = glowSprite(kit.glow, 0.9, 0.6);
  group.add(laptop, email, calendar, envelope, trail);
  const from = new THREE.Vector3(-1.25, 1.55, 0.7), to = new THREE.Vector3(0.32, 0.92, -0.62), via = new THREE.Vector3(-0.3, 2.7, 0.4);
  const curve = new THREE.QuadraticBezierCurve3(from, via, to);
  const point = new THREE.Vector3();
  let flash = 0, spin = 0;
  return {
    group,
    update({ t, dt, hover, focus, camera }) {
      hinge.rotation.x = -0.3 - hover * 0.18;
      // The invitation flies from HR's email to the call, and the screen lights up when it lands.
      const cycle = (t % 3.4) / 3.4;
      const travel = clamp(cycle / 0.55);
      if (travel >= 1 && flash < 0.05 && cycle < 0.6) flash = 1;
      flash = damp(flash, 0, 2.5, dt);
      curve.getPoint(ease(travel), point);
      const visible = travel < 1 ? Math.sin(Math.PI * travel) * clamp(focus * 1.6) : 0;
      envelope.position.copy(point);
      envelope.quaternion.copy(camera.quaternion);
      envelope.scale.setScalar(Math.max(0.001, visible));
      trail.position.copy(point);
      trail.quaternion.copy(camera.quaternion);
      trail.scale.setScalar(Math.max(0.001, visible));
      display.color.setScalar(0.92 + flash * 0.3 + hover * 0.08);
      email.position.set(-1.38, 1.5 + Math.sin(t * 0.9) * 0.05 + hover * 0.14, 0.55);
      email.rotation.set(0, 0.34 - hover * 0.24, 0);
      spin = damp(spin, hover, 4, dt);
      calendar.position.set(1.62, 1.95 + Math.sin(t * 1.1 + 2) * 0.06, 0.22);
      calendar.rotation.set(0, -0.32 + spin * Math.PI * 2, 0);
    },
  };
}

/* ---------- 5. Feedback: hiring managers rate, HR views ---------- */

export function feedback(kit: Kit): Station {
  const p = kit.painter;
  const group = new THREE.Group();
  group.add(platform(kit), contact(kit, 2.6, 1.6));
  const foot = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.48, 0.06, 48), kit.aluminium);
  foot.position.y = 0.17;
  const arm = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.045, 0.75, 20), kit.aluminium);
  arm.position.y = 0.55;
  const tablet = new THREE.Group();
  const body = new THREE.Mesh(new RoundedBoxGeometry(1.72, 2.12, 0.07, 4, 0.08), new THREE.MeshPhysicalMaterial({ color: "#1d1830", roughness: 0.3, metalness: 0.4, clearcoat: 1 }));
  const display = plane(1.56, 1.95, screen(T.feedbackTexture(p)));
  display.position.z = 0.036;
  tablet.add(body, display);
  group.add(foot, arm, tablet);
  const people: [string, string, string, "check" | "eye"][] = [["AR", "#a78bfa", "#6d28d9", "check"], ["ML", "#818cf8", "#4338ca", "check"], ["HN", "#f0abfc", "#9333ea", "eye"]];
  const avatars = people.map(([letters, from, to, badge]) => {
    const mesh = plane(0.5, 0.5, printed(T.avatarTexture(p, letters, from, to, badge), true));
    group.add(mesh);
    return mesh;
  });
  let phase = 0;
  return {
    group,
    update({ t, dt, hover, pointer, camera }) {
      tablet.position.set(0, 1.58 + Math.sin(t * 0.8) * 0.04 + hover * 0.1, 0);
      tablet.rotation.set(-0.12 - pointer.y * 0.16 * hover, Math.sin(t * 0.4) * 0.05 + pointer.x * 0.38 * hover, 0);
      // The interviewers circle the form; closer and quicker while the pointer is on it.
      phase += dt * (0.45 + hover * 1.1);
      const radius = 1.5 - hover * 0.25;
      avatars.forEach((avatar, index) => {
        const angle = phase + (index / avatars.length) * Math.PI * 2;
        avatar.position.set(Math.cos(angle) * radius, 1.6 + Math.sin(angle * 1.3 + index) * 0.4, Math.sin(angle) * radius * 0.55 + 0.25);
        avatar.quaternion.copy(camera.quaternion);
      });
    },
  };
}

/* ---------- 6. Offer: the letter is signed, and the candidate is hired ---------- */

export function offer(kit: Kit): Station {
  const p = kit.painter;
  const group = new THREE.Group();
  group.add(platform(kit), contact(kit, 3.2, 2.4));
  const desk = new THREE.Group();
  desk.position.set(0, 0.58, 0.12);
  const pad = new THREE.Mesh(new RoundedBoxGeometry(2.5, 0.07, 1.9, 3, 0.04), new THREE.MeshPhysicalMaterial({ color: "#2a1d47", roughness: 0.7, clearcoat: 0.35, clearcoatRoughness: 0.4 }));
  const W = 1.42, H = 1.84;
  const page = sheet(kit, W, H, T.offerTexture(p));
  page.quaternion.copy(FLAT).multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), 0.05));
  page.position.y = 0.045;
  desk.add(pad, page);
  // The candidate's signature, drawn on the "Accepted" line stroke by stroke.
  const at = (x: number, y: number) => new THREE.Vector3((x / 510 - 0.5) * W, (0.5 - y / 660) * H, 0.0095);
  const strokes = [[282, 594], [292, 566], [300, 596], [312, 570], [322, 594], [338, 566], [346, 592], [360, 576], [372, 594], [390, 568], [404, 590], [420, 574], [440, 590], [462, 578]];
  const curve = new THREE.CatmullRomCurve3(strokes.map(([x, y]) => at(x, y)));
  const ink = new THREE.TubeGeometry(curve, 220, 0.0048, 6, false);
  const signature = inert(new THREE.Mesh(ink, new THREE.MeshBasicMaterial({ color: "#3b2a8a" })));
  const total = ink.index ? ink.index.count : 0;
  const pen = new THREE.Group();
  const tip = new THREE.Mesh(new THREE.ConeGeometry(0.03, 0.1, 24), new THREE.MeshPhysicalMaterial({ color: "#e8e4f0", metalness: 1, roughness: 0.25 }));
  tip.rotation.x = Math.PI;
  tip.position.y = 0.05;
  const barrel = new THREE.Mesh(new THREE.CylinderGeometry(0.032, 0.03, 0.62, 28), new THREE.MeshPhysicalMaterial({ color: "#6d28d9", metalness: 0.3, roughness: 0.18, clearcoat: 1 }));
  barrel.position.y = 0.41;
  const band = new THREE.Mesh(new THREE.CylinderGeometry(0.034, 0.034, 0.05, 28), new THREE.MeshPhysicalMaterial({ color: "#f1d7a6", metalness: 1, roughness: 0.2 }));
  band.position.y = 0.6;
  pen.add(tip, barrel, band);
  pen.quaternion.setFromUnitVectors(Y, new THREE.Vector3(0.38, -0.42, 0.82).normalize());
  page.add(signature, pen);
  const badge = plane(1.28, 0.41, printed(T.hiredTexture(p), true));
  const halo = glowSprite(kit.peach, 2.4, 0.5);
  group.add(desk, halo, badge);
  const lift = new THREE.Vector3(0.38, -0.42, 0.82).normalize();
  const tipAt = new THREE.Vector3();
  let progress = 1, clock = 0, pop = 0, focused = false;
  return {
    group,
    update({ t, dt, hover, focus }) {
      desk.rotation.x = 0.55;
      desk.position.y = 0.58 + hover * 0.08;
      // Arriving restarts the signing; the pointer hurries it along.
      if (focus > 0.6 && !focused) { clock = 0; progress = 0; }
      focused = focus > 0.6;
      if (focused) {
        clock += dt * (1 + hover * 1.5);
        const before = progress;
        progress = clock < 2.6 ? ease(clamp(clock / 2.6)) : 1;
        if (before < 1 && progress >= 1) pop = 1;
        if (clock > 5.2) clock = 0;
      } else progress = 1;
      ink.setDrawRange(0, Math.floor((total * progress) / 3) * 3);
      curve.getPointAt(clamp(progress), tipAt);
      pen.position.copy(tipAt).addScaledVector(lift, progress >= 1 ? 0.12 : 0);
      pop = damp(pop, 0, 3, dt);
      badge.position.set(0.95, 2.12 + Math.sin(t * 1.1) * 0.06 + hover * 0.12 + pop * 0.15, 0.4);
      badge.scale.setScalar(0.94 + progress * 0.06 + pop * 0.12 + hover * 0.05);
      halo.position.set(0.95, 2.12, 0.2);
      (halo.material as THREE.MeshBasicMaterial).opacity = 0.25 + progress * 0.25 + pop * 0.3;
    },
  };
}
