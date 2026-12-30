import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { feedback, interview, makeKit, monument, offer, scoring, screening, vacancy, type Station } from "@/components/landing/stations";
import { PLACE, STOPS } from "@/components/landing/stops";
import { beamTexture, groundTexture, Painter, roadTextures, scanTexture } from "@/components/landing/textures";

/*
 * The landing page's world: a glowing road with a station for each stage of a hire. Scrolling (or the arrow keys)
 * drives the camera along the road from station to station, then up to an overview of the whole road.
 * Applicants flow along the road as points of light and leave it at each stage, until one reaches the end.
 */

/** Stops with a station on the road (all but the overview). */
const STATIONS = 7;
/** A label floats above every station: the start, then one per stage. */
export const MILESTONES = STOPS.slice(0, STATIONS);

const ROAD: [number, number][] = [[0, 10], [0, 2], [-3, -6], [1, -14], [7, -21], [6, -30], [0, -36], [-6, -44], [-4, -53], [2, -60], [6, -68], [4, -78]];
const AT = [0.07, 0.2, 0.33, 0.46, 0.59, 0.72, 0.85];
/** Which side of the road each station stands on (1 = right, travelling forward). */
const SIDE = [0, -1, 1, -1, 1, -1, 1];
/** Applicants leave the road at these stops: most at screening, fewer at each stage after. */
const LEAVE = [[2, 34], [3, 18], [4, 10], [5, 5], [6, 2]] as const;
const PULSES = 70;

const clamp = (value: number, min = 0, max = 1) => Math.min(max, Math.max(min, value));
const ease = (t: number) => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const damp = (from: number, to: number, rate: number, dt: number) => from + (to - from) * (1 - Math.exp(-rate * dt));
export const presence = (p: number, k: number) => clamp(1 - Math.abs(p - k) * 1.6);
const UP = new THREE.Vector3(0, 1, 0);

export type LandingScene = { dispose: () => void };
type Options = {
  progress: () => number; still: boolean; labels: HTMLElement[];
  /** A station was clicked. */
  onSelect: (stop: number) => void;
  /** The camera arrived at a stop (its copy can show), or left it (null). */
  onStop: (stop: number | null) => void;
};

/** A flat ribbon following the road, `width` wide, with texture repeating every `stretch` world units along it. */
function ribbon(curve: THREE.Curve<THREE.Vector3>, width: number, y: number, stretch: number, across = false) {
  const samples = 700, length = curve.getLength();
  const positions: number[] = [], uvs: number[] = [], index: number[] = [];
  const point = new THREE.Vector3(), tangent = new THREE.Vector3(), side = new THREE.Vector3();
  for (let i = 0; i < samples; i++) {
    const u = i / (samples - 1);
    curve.getPointAt(u, point);
    curve.getTangentAt(u, tangent);
    side.crossVectors(tangent, UP).normalize().multiplyScalar(width / 2);
    positions.push(point.x - side.x, y, point.z - side.z, point.x + side.x, y, point.z + side.z);
    const v = (u * length) / stretch;
    if (across) uvs.push(v, 0, v, 1); else uvs.push(0, v, 1, v);
    if (i < samples - 1) { const a = i * 2; index.push(a, a + 2, a + 1, a + 1, a + 2, a + 3); }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

export function createLandingScene(canvas: HTMLCanvasElement, options: Options): LandingScene {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  const fog = new THREE.Fog("#0d0820", 12, 46);
  scene.fog = fog;
  const pmrem = new THREE.PMREMGenerator(renderer);
  const environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environment = environment;
  scene.environmentIntensity = 0.5;
  const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 700);

  scene.add(new THREE.HemisphereLight("#bfaeff", "#120a26", 0.6));
  const key = new THREE.DirectionalLight("#ffe3d2", 1.9);
  key.position.set(10, 16, 8);
  const follow = new THREE.PointLight("#b9a6ff", 14, 16, 1.6);
  scene.add(key, follow);

  const painter = new Painter(Math.min(8, renderer.capabilities.getMaxAnisotropy()));
  let disposed = false;
  void document.fonts?.ready.then(() => { if (!disposed) painter.repaint(); });

  // Ground: a dark plane with a faint dot grid that fades into the fog.
  const dots = groundTexture(painter);
  dots.repeat.set(160, 160);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(320, 320), new THREE.MeshStandardMaterial({ map: dots, roughness: 1 }));
  ground.rotation.x = -Math.PI / 2;
  ground.position.set(0, 0, -34);
  ground.raycast = () => {};
  scene.add(ground);

  // The road, its glow and its flowing centre line.
  const road = new THREE.CatmullRomCurve3(ROAD.map(([x, z]) => new THREE.Vector3(x, 0, z)), false, "centripetal");
  const length = road.getLength();
  const lanes = roadTextures(painter);
  const roadMaterial = new THREE.MeshStandardMaterial({ map: lanes.map, emissiveMap: lanes.glow, emissive: new THREE.Color("#ffffff"), emissiveIntensity: 1.1, roughness: 0.35, metalness: 0.2 });
  const roadMesh = new THREE.Mesh(ribbon(road, 1.5, 0.02, 3), roadMaterial);
  const glowMaterial = new THREE.MeshBasicMaterial({ map: scanTexture(painter), transparent: true, opacity: 0.28, blending: THREE.AdditiveBlending, depthWrite: false });
  const glowMesh = new THREE.Mesh(ribbon(road, 5, 0.012, 10, true), glowMaterial);
  roadMesh.raycast = () => {};
  glowMesh.raycast = () => {};
  scene.add(glowMesh, roadMesh);

  const point = new THREE.Vector3(), tangent = new THREE.Vector3(), side = new THREE.Vector3();
  const frameAt = (u: number) => {
    road.getPointAt(clamp(u), point);
    road.getTangentAt(clamp(u), tangent);
    side.crossVectors(tangent, UP).normalize();
    return { point: point.clone(), tangent: tangent.clone(), side: side.clone() };
  };

  // Stations, and where the camera stands to look at each.
  const kit = makeKit(painter);
  const builders = [monument, vacancy, screening, scoring, interview, feedback, offer];
  const stations: Station[] = builders.map(build => build(kit));
  const cameraKeys: THREE.Vector3[] = [], lookKeys: THREE.Vector3[] = [], labelTops: THREE.Vector3[] = [];
  const back = 6.6 / length;
  stations.forEach((station, index) => {
    const here = frameAt(AT[index]);
    const spot = here.point.clone().addScaledVector(here.side, SIDE[index] * 3.1);
    station.group.position.copy(spot);
    station.group.userData.stop = index;
    let eye: THREE.Vector3, look: THREE.Vector3;
    if (index === 0) {
      eye = here.point.clone().addScaledVector(here.tangent, -11.5).addScaledVector(UP, 2.6);
      look = here.point.clone().addScaledVector(here.tangent, 2).addScaledVector(UP, 1.7);
    } else {
      // Look in from the road, a little behind the station: the same distance and height at every station,
      // whichever way the road bends there.
      const behind = frameAt(AT[index] - back);
      const from = behind.point.clone().addScaledVector(behind.side, -SIDE[index] * 1.3).sub(spot).setY(0).normalize();
      eye = spot.clone().addScaledVector(from, 7.6).addScaledVector(UP, 3.6);
      look = spot.clone().addScaledVector(UP, 1.2);
    }
    station.group.lookAt(eye.x, spot.y, eye.z);
    labelTops.push(spot.clone().setY(index === 0 ? 4.4 : 3.9));
    cameraKeys.push(eye);
    lookKeys.push(look);
    scene.add(station.group);
  });
  // The overview looks down on the whole road, start to offer; resize() sets how far back it stands so it all fits.
  const middle = stations.reduce((sum, station) => sum.add(station.group.position), new THREE.Vector3()).divideScalar(STATIONS);
  const overviewFrom = new THREE.Vector3(30, 52, 40).normalize();
  // What must be on screen in the overview: each platform's rim and the label above it.
  const overviewBounds = stations.flatMap((station, index) => {
    const at = station.group.position;
    return [[-2.8, 0, 0], [2.8, 0, 0], [0, 0, -2.8], [0, 0, 2.8]].map(([x, y, z]) => at.clone().add(new THREE.Vector3(x, y, z))).concat(labelTops[index].clone().setY(labelTops[index].y + 1.6));
  });
  cameraKeys.push(middle.clone().addScaledVector(overviewFrom, 90));
  lookKeys.push(middle.clone());
  const cameraPath = new THREE.CatmullRomCurve3(cameraKeys, false, "centripetal");
  const lookPath = new THREE.CatmullRomCurve3(lookKeys, false, "centripetal");

  // Milestones: a ring on the road and a beam of light at every station after the start.
  const beam = beamTexture(painter);
  const rings: THREE.Mesh[] = [];
  const beams: THREE.Mesh[] = [];
  for (let index = 1; index < STATIONS; index++) {
    const here = frameAt(AT[index]);
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.5, 0.66, 56), new THREE.MeshBasicMaterial({ color: "#c4b5fd", transparent: true, opacity: 0.7, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
    ring.rotation.x = -Math.PI / 2;
    ring.position.copy(here.point).setY(0.035);
    const light = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 4.6, 12, 1, true), new THREE.MeshBasicMaterial({ map: beam, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
    light.position.copy(here.point).setY(2.3);
    ring.raycast = () => {};
    light.raycast = () => {};
    scene.add(ring, light);
    rings.push(ring);
    beams.push(light);
  }

  // The route, drawn as a glowing line so it reads from high above in the overview.
  const route = new THREE.Mesh(new THREE.TubeGeometry(road, 600, 0.16, 8), new THREE.MeshBasicMaterial({ color: "#c4b5fd", transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
  route.position.y = 0.06;
  route.raycast = () => {};
  route.visible = false;
  scene.add(route);

  // Applicants: points of light travelling the road; each leaves at its stage, one reaches the end.
  const pulses = new THREE.InstancedMesh(new THREE.SphereGeometry(0.06, 12, 8), new THREE.MeshBasicMaterial({ toneMapped: false }), PULSES);
  pulses.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(PULSES * 3), 3);
  pulses.raycast = () => {};
  pulses.frustumCulled = false;
  const pulseState = Array.from({ length: PULSES }, (_, i) => {
    let stop = 7, seen = 0;
    for (const [at, count] of LEAVE) { if (i < seen + count) { stop = at; break; } seen += count; }
    return { s: ((i * 0.618) % 1) * 0.9, speed: 0.016 + ((i * 0.37) % 1) * 0.01, lane: (((i * 0.731) % 1) - 0.5) * 0.9, leave: stop < 7 ? AT[stop] + 0.004 : 0.985 };
  });
  const lilac = new THREE.Color("#ddd3ff"), peachColor = new THREE.Color("#ffc4a3");
  pulseState.forEach((_, i) => pulses.setColorAt(i, i === PULSES - 1 ? peachColor : lilac));
  scene.add(pulses);

  // Dust in the air.
  const dust = new Float32Array(600 * 3);
  for (let i = 0; i < 600; i++) {
    dust[i * 3] = Math.sin(i * 12.9898) * 17;
    dust[i * 3 + 1] = 0.4 + ((i * 0.7548) % 1) * 9;
    dust[i * 3 + 2] = 12 - ((i * 0.5698) % 1) * 96;
  }
  const dustGeometry = new THREE.BufferGeometry();
  dustGeometry.setAttribute("position", new THREE.BufferAttribute(dust, 3));
  const motes = new THREE.Points(dustGeometry, new THREE.PointsMaterial({ color: "#b9a6ff", size: 0.06, transparent: true, opacity: 0.55, depthWrite: false }));
  motes.raycast = () => {};
  scene.add(motes);

  // Sizing: the picture's centre moves beside the copy (wide) or above it (tall).
  let width = 1, height = 1, wide = true, reach = 1;
  let progress = clamp(options.progress(), 0, STOPS.length - 1);
  let clock = 0, last = performance.now(), awake = performance.now() + 1500, frame = 0;
  function resize() {
    const box = canvas.parentElement?.getBoundingClientRect();
    width = Math.max(1, box?.width ?? window.innerWidth);
    height = Math.max(1, box?.height ?? window.innerHeight);
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    wide = camera.aspect >= 1.05;
    reach = wide ? Math.max(1, 1.75 / camera.aspect) : Math.max(1.15, 1.25 / camera.aspect);
    fitOverview();
    awake = performance.now() + 500;
  }
  /** Moves the overview camera back until the whole road, start to offer, sits in the space beside (or above) its copy. */
  const fitter = new THREE.PerspectiveCamera(35, 1, 0.1, 400), probe = new THREE.Vector3();
  let overviewDistance = 90;
  function fitOverview() {
    const last = STOPS.length - 1, [sx, sy] = shiftFor(last), left = PLACE[last] === "left";
    fitter.aspect = camera.aspect;
    fitter.setViewOffset(width, height, -sx * width, sy * height, width, height);
    // The screen area the road may use (NDC): clear of the copy, the header and the rail.
    const [minX, maxX, minY, maxY] = wide ? (left ? [-0.12, 0.84, -0.86, 0.74] : [-0.86, 0.12, -0.86, 0.74]) : [-0.94, 0.94, 0.1, 0.8];
    const fits = (distance: number) => {
      fitter.position.copy(middle).addScaledVector(overviewFrom, distance);
      fitter.lookAt(middle);
      fitter.updateMatrixWorld();
      fitter.updateProjectionMatrix();
      return overviewBounds.every(bound => {
        probe.copy(bound).project(fitter);
        return probe.x >= minX && probe.x <= maxX && probe.y >= minY && probe.y <= maxY;
      });
    };
    let near = 20, far = 360;
    for (let i = 0; i < 24; i++) { const mid = (near + far) / 2; if (fits(mid)) far = mid; else near = mid; }
    // The journey scales every camera's distance by reach; undo that here so the overview lands exactly.
    cameraPath.points[last].copy(middle).addScaledVector(overviewFrom, far / reach);
    overviewDistance = far;
  }
  const shiftFor = (stop: number): [number, number] => {
    if (!wide) return [0, 0.17];
    const place = PLACE[stop];
    return place === "left" ? [0.21, 0] : [-0.24, 0];
  };

  // Pointer and hover.
  const pointer = new THREE.Vector2(), raycaster = new THREE.Raycaster();
  let pointerInside = false, hovered = -1, hit: THREE.Intersection | null = null;
  // Orbit: the pointer swings the camera around what it is looking at (left and right, high and low);
  // dragging spins it all the way round, easing back once released.
  const orbit = new THREE.Vector2(), spherical = new THREE.Spherical(), offset = new THREE.Vector3();
  let spin = 0, dragFrom: { x: number; spin: number } | null = null, dragged = false, reported: number | null | undefined;
  const hovers = new Array(STATIONS).fill(0);
  const targets = stations.map(station => station.group);
  const stopOf = (object: THREE.Object3D | null) => {
    while (object) { if (typeof object.userData.stop === "number") return object.userData.stop as number; object = object.parent; }
    return -1;
  };
  const aim = (clientX: number, clientY: number) => {
    const rect = canvas.getBoundingClientRect();
    pointer.set(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
  };
  function move(event: PointerEvent) {
    if (event.pointerType !== "mouse") return;
    pointerInside = true;
    aim(event.clientX, event.clientY);
    awake = performance.now() + 1500;
  }
  function leave() { pointerInside = false; }
  function press(event: PointerEvent) {
    if (event.pointerType !== "mouse" || event.button !== 0) return;
    dragFrom = { x: event.clientX, spin };
    dragged = false;
  }
  function drag(event: PointerEvent) {
    if (!dragFrom) return;
    const dx = event.clientX - dragFrom.x;
    if (Math.abs(dx) > 5) dragged = true;
    spin = dragFrom.spin + dx * 0.009;
    awake = performance.now() + 1500;
  }
  function release() { dragFrom = null; }
  function click(event: MouseEvent) {
    if (dragged) { dragged = false; return; }
    aim(event.clientX, event.clientY);
    raycaster.setFromCamera(pointer, camera);
    const found = raycaster.intersectObjects(targets, true)[0];
    const stop = found ? stopOf(found.object) : -1;
    if (stop >= 0) options.onSelect(stop);
  }

  const pos = new THREE.Vector3(), look = new THREE.Vector3(), projected = new THREE.Vector3(), toPoint = new THREE.Vector3(), forward = new THREE.Vector3();
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), size = new THREE.Vector3();

  function render(now: number) {
    frame = requestAnimationFrame(render);
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const target = clamp(options.progress(), 0, STOPS.length - 1);
    if (Math.abs(target - progress) > 0.0005) awake = now + 1200;
    if (options.still && now > awake) return;
    if (options.still) progress = target;
    else {
      clock += dt;
      progress = Math.abs(target - progress) < 0.0005 ? target : damp(progress, target, 3.2, dt);
    }
    const t = clock;

    // Camera along the journey.
    const k = Math.min(STOPS.length - 2, Math.floor(progress));
    const g = ease(progress - k);
    const along = progress / (STOPS.length - 1);
    cameraPath.getPoint(along, pos);
    lookPath.getPoint(along, look);
    pos.sub(look).multiplyScalar(reach).add(look);
    // Pointer right swings round to the right; pointer up rises to look down, pointer down drops low to look up.
    const follows = pointerInside && !options.still;
    // Gentler over the overview, so the whole road stays in frame.
    const sway = 1 - presence(progress, STOPS.length - 1) * 0.7;
    orbit.x = damp(orbit.x, follows ? pointer.x * 0.55 * sway : 0, 1.6, dt);
    orbit.y = damp(orbit.y, follows ? pointer.y * 0.36 * sway : 0, 1.6, dt);
    if (!dragFrom) spin = damp(spin, 0, 1.4, dt);
    offset.copy(pos).sub(look);
    spherical.setFromVector3(offset);
    spherical.theta += orbit.x + spin;
    spherical.phi = clamp(spherical.phi - orbit.y, 0.22, 1.8);
    pos.copy(look).add(offset.setFromSpherical(spherical));
    pos.y = Math.max(pos.y, 0.3);
    camera.position.copy(pos);
    camera.lookAt(look);
    const [ax, ay] = shiftFor(k), [bx, by] = shiftFor(k + 1);
    camera.setViewOffset(width, height, -THREE.MathUtils.lerp(ax, bx, g) * width, THREE.MathUtils.lerp(ay, by, g) * height, width, height);
    camera.updateMatrixWorld();
    camera.getWorldDirection(forward);
    follow.position.copy(look).addScaledVector(UP, 3.5).addScaledVector(forward, -2);
    const overview = presence(progress, STOPS.length - 1);
    // Fog follows the camera's distance, so the overview stays clear however far back it has to stand.
    fog.near = THREE.MathUtils.lerp(12 * reach, overviewDistance * 0.85, overview);
    fog.far = THREE.MathUtils.lerp(46 * reach, overviewDistance * 2, overview);

    // Hover.
    hit = null; hovered = -1;
    if (pointerInside) {
      raycaster.setFromCamera(pointer, camera);
      hit = raycaster.intersectObjects(targets, true)[0] ?? null;
      hovered = hit ? stopOf(hit.object) : -1;
    }
    canvas.style.cursor = dragFrom && dragged ? "grabbing" : hovered >= 0 ? "pointer" : "grab";

    // Copy shows once the camera has arrived at a stop, so it never sits over the station it is leaving.
    const nearest = Math.round(progress);
    const arrived = Math.abs(progress - nearest) < 0.14 ? nearest : null;
    if (arrived !== reported) { reported = arrived; options.onStop(arrived); }

    stations.forEach((station, index) => {
      hovers[index] = damp(hovers[index], index === hovered ? 1 : 0, 7, dt);
      station.update({ t, dt, hover: hovers[index], focus: presence(progress, index), pointer, hit: index === hovered ? hit : null, camera });
    });

    // The road flows toward the end.
    lanes.map.offset.y = lanes.glow.offset.y = -t * 0.35;
    // From high above the road needs more light to read as a route.
    roadMaterial.emissiveIntensity = 1.1 + overview * 1.6;
    glowMaterial.opacity = 0.28 + overview * 0.6;
    route.visible = overview > 0.01;
    (route.material as THREE.MeshBasicMaterial).opacity = overview * 0.85;
    rings.forEach((ring, index) => {
      const here = presence(progress, index + 1);
      ring.scale.setScalar(1 + here * 0.25 + Math.sin(t * 2 + index) * 0.03);
      // Rings and beams right beside the camera would fill the view, so near ones fade out.
      const near = clamp((ring.position.distanceTo(camera.position) - 8) / 6);
      (ring.material as THREE.MeshBasicMaterial).opacity = (0.45 + here * 0.5) * near;
      (beams[index].material as THREE.MeshBasicMaterial).opacity = clamp((beams[index].position.distanceTo(camera.position) - 9) / 10);
    });

    pulseState.forEach((pulse, i) => {
      if (!options.still) pulse.s += pulse.speed * dt * 0.5;
      if (pulse.s > pulse.leave + 0.008) pulse.s = 0;
      const here = frameAt(Math.min(pulse.s, 1));
      here.point.addScaledVector(here.side, pulse.lane).setY(0.14);
      const fade = clamp((pulse.leave - pulse.s) / 0.012) * clamp(pulse.s / 0.02) * clamp((here.point.distanceTo(camera.position) - 6) / 6);
      m.compose(here.point, q, size.setScalar(Math.max(0.001, fade * (i === PULSES - 1 ? 1.8 : 1))));
      pulses.setMatrixAt(i, m);
    });
    pulses.instanceMatrix.needsUpdate = true;

    // Labels over the stations ahead; all of them, the start included, in the overview.
    options.labels.forEach((element, index) => {
      const top = labelTops[index];
      toPoint.copy(top).sub(camera.position);
      const distance = toPoint.length();
      const ahead = toPoint.dot(forward) > 0;
      const weight = !ahead ? 0 : index === 0 ? overview : Math.max(overview, (1 - presence(progress, index) * 1.4) * clamp((40 - distance) / 12));
      if (weight < 0.02) { element.style.opacity = "0"; element.style.pointerEvents = "none"; return; }
      projected.copy(top).project(camera);
      element.style.opacity = String(clamp(weight));
      element.style.pointerEvents = weight > 0.4 ? "auto" : "none";
      element.style.transform = `translate3d(${((projected.x + 1) / 2) * width}px, ${((1 - projected.y) / 2) * height}px, 0) translate(-50%, -100%)`;
    });

    renderer.render(scene, camera);
  }

  resize();
  const observer = new ResizeObserver(resize);
  if (canvas.parentElement) observer.observe(canvas.parentElement);
  window.addEventListener("pointermove", move);
  window.addEventListener("pointermove", drag);
  window.addEventListener("pointerup", release);
  canvas.addEventListener("pointerdown", press);
  document.documentElement.addEventListener("pointerleave", leave);
  canvas.addEventListener("click", click);
  frame = requestAnimationFrame(render);

  return {
    dispose() {
      disposed = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointermove", drag);
      window.removeEventListener("pointerup", release);
      canvas.removeEventListener("pointerdown", press);
      document.documentElement.removeEventListener("pointerleave", leave);
      canvas.removeEventListener("click", click);
      const textures = new Set<THREE.Texture>();
      scene.traverse(object => {
        const mesh = object as THREE.Mesh;
        mesh.geometry?.dispose();
        const materials = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : [];
        materials.forEach(material => {
          Object.values(material).forEach(value => { if (value instanceof THREE.Texture) textures.add(value); });
          material.dispose();
        });
      });
      textures.forEach(texture => texture.dispose());
      kit.card.dispose();
      environment.dispose();
      pmrem.dispose();
      renderer.dispose();
    },
  };
}
