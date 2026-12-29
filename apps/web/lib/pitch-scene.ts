/**
 * The 3D pitch of the match video screen: grass, goals and one figure per tracked player, dressed in the
 * colours read from the video (ml/vision/kits.py). Loaded only when the 3D replay is opened, because the
 * drawing library is large. It draws when something changes and rests otherwise.
 *
 * Measured: where everybody is, how fast they go and which way they run. Not measured, and only a figure:
 * the pose, the build, skin and hair. A stride is matched to the speed so that a sprint looks like one.
 * Pitch metres (x along, y towards the camera side) are the scene's x and z.
 */

import * as THREE from "three";
import { at, type Overlay, type Spot } from "@/components/video-stage";
import { ground, type Field, type Rgb } from "@/lib/field";
import type { ReplayTrack, VideoClothes, VideoKit } from "@/lib/types";

export type View = "side" | "behind" | "goal" | "spot" | "above";
export type Tag = { key: string; x: number; y: number; up: number; text: string; colour: string };
export interface Moment {
  tracks: ReplayTrack[];
  step: number;
  t: number;
  first: Spot | null;
  second: Spot | null;
  overlay: Overlay;
  attacksRight: boolean | null;
  offsideLine: number | null;
  spotlight?: number;
  /** What each team's marks are drawn in, the same as on the video. */
  colours: (team: number) => string;
}

const RED = "#ff2d3a";
const WHITE = "#ffffff";
const YELLOW = "#ffc53d";
/** Larger than life the further away they are, or nobody would see them from the stand. */
const bigger = (far: number) => Math.min(1.75, Math.max(1.1, 0.75 + far / 85));
const AROUND = 9; // metres of grass outside the lines
const SKIN = "#c79a7e";
const HAIR = "#1d1714";
const PLAIN: Record<number, Required<VideoClothes>> = {
  0: { shirt: "#c8202c", shorts: "#f1f1f1", socks: "#c8202c" },
  1: { shirt: "#eceef2", shorts: "#23252b", socks: "#eceef2" },
};

type P2 = [number, number];
type Pose = { x: number; z: number; heading: number; speed: number; phase: number };

/** A limb or body as a smooth turned shape: [height, radius] from the top down. */
function turned(profile: P2[], around = 14): THREE.LatheGeometry {
  const curve = new THREE.SplineCurve(profile.map(([y, r]) => new THREE.Vector2(r, y)));
  return new THREE.LatheGeometry(curve.getPoints(profile.length * 4).map((p) => new THREE.Vector2(Math.max(0.0005, p.x), p.y)).reverse(), around);
}

/** One set of shapes, shared by every figure. Metres, for somebody 1.80 m tall. */
function bodyShapes() {
  const torso = turned([[0.555, 0.0], [0.55, 0.06], [0.525, 0.105], [0.49, 0.158], [0.44, 0.186], [0.34, 0.184], [0.2, 0.166], [0.06, 0.163], [-0.06, 0.174], [-0.115, 0.18], [-0.117, 0.12]], 28);
  torso.scale(1.08, 1, 0.66);
  const hips = turned([[0.05, 0.0], [0.045, 0.14], [-0.04, 0.16], [-0.11, 0.135], [-0.15, 0.06], [-0.16, 0.0]], 24);
  hips.scale(1.08, 1, 0.7);
  const head = new THREE.SphereGeometry(0.105, 28, 22);
  // A jaw: the lower half narrows and comes forward a little.
  const at3 = head.getAttribute("position");
  for (let i = 0; i < at3.count; i += 1) {
    const down = Math.max(0, -at3.getY(i) / 0.105);
    at3.setXYZ(i, at3.getX(i) * (0.88 - 0.24 * down * down), at3.getY(i) * 1.2, at3.getZ(i) * (1 - 0.14 * down * down) + 0.012 * down);
  }
  head.computeVertexNormals();
  const hair = new THREE.SphereGeometry(0.112, 28, 16, 0, Math.PI * 2, 0, Math.PI * 0.47);
  hair.scale(0.93, 1.16, 1.03);
  hair.rotateX(-0.62);
  const ears = [-1, 1].map((k) => new THREE.SphereGeometry(0.02, 8, 8).scale(0.45, 1.25, 0.8).translate(0.092 * k, -0.005, -0.004));
  const nose = new THREE.SphereGeometry(0.015, 8, 8).scale(0.8, 1.5, 1).translate(0, -0.018, 0.104);
  const boot = new THREE.CapsuleGeometry(0.044, 0.17, 6, 12);
  boot.rotateX(Math.PI / 2);
  boot.scale(0.95, 0.8, 1);
  boot.translate(0, 0.0, 0.06);
  return {
    torso, hips, head, hair, boot, nose, leftEar: ears[0], rightEar: ears[1],
    neck: turned([[0.1, 0.048], [0, 0.055]]),
    sleeve: turned([[0.035, 0.0], [0.03, 0.028], [0.0, 0.052], [-0.06, 0.061], [-0.14, 0.063], [-0.215, 0.066], [-0.217, 0.04]]),
    upperArm: turned([[-0.1, 0.044], [-0.2, 0.04], [-0.28, 0.034]]),
    foreArm: turned([[0.02, 0.0], [0.015, 0.03], [-0.06, 0.037], [-0.16, 0.03], [-0.24, 0.022], [-0.25, 0.0]]),
    hand: new THREE.SphereGeometry(0.036, 10, 8).scale(0.75, 1.25, 1) as THREE.BufferGeometry,
    shortsLeg: turned([[0.06, 0.0], [0.055, 0.05], [0.0, 0.088], [-0.1, 0.101], [-0.2, 0.106], [-0.285, 0.112], [-0.287, 0.075]], 18),
    thigh: turned([[0, 0.085], [-0.18, 0.08], [-0.34, 0.06], [-0.44, 0.05]]),
    knee: new THREE.SphereGeometry(0.052, 12, 10) as THREE.BufferGeometry,
    shin: turned([[-0.02, 0.054], [-0.04, 0.056], [-0.1, 0.059], [-0.17, 0.059], [-0.28, 0.043], [-0.38, 0.034], [-0.43, 0.036]]),
  };
}
type Shapes = ReturnType<typeof bodyShapes>;

const THIGH = 0.44;
const SHIN = 0.43;
const SOLE = 0.035;

class Figure {
  readonly root = new THREE.Group();
  private readonly lean = new THREE.Group();
  private readonly legs: { hip: THREE.Group; knee: THREE.Group; foot: THREE.Group }[] = [];
  private readonly arms: { shoulder: THREE.Group; elbow: THREE.Group }[] = [];

  constructor(s: Shapes, cloth: (c: string) => THREE.Material, wear: Required<VideoClothes>) {
    const add = (to: THREE.Object3D, g: THREE.BufferGeometry, colour: string, y = 0, x = 0) => {
      const m = new THREE.Mesh(g, cloth(colour));
      m.castShadow = true;
      m.receiveShadow = true;
      m.position.set(x, y, 0);
      to.add(m);
      return m;
    };
    const [shirt, shorts, socks] = [wear.shirt!, wear.shorts!, wear.socks!];
    this.root.add(this.lean);
    this.lean.position.y = THIGH + SHIN + SOLE;
    add(this.lean, s.hips, shorts, 0.02);
    const chest = new THREE.Group();
    chest.position.y = 0.08;
    this.lean.add(chest);
    add(chest, s.torso, shirt);
    add(chest, s.neck, SKIN, 0.52);
    add(chest, s.head, SKIN, 0.715);
    add(chest, s.hair, HAIR, 0.722);
    for (const g of [s.nose, s.leftEar, s.rightEar]) add(chest, g, SKIN, 0.715);
    for (const side of [-1, 1]) {
      const hip = new THREE.Group();
      hip.position.set(0.088 * side, -0.02, 0);
      this.lean.add(hip);
      add(hip, s.shortsLeg, shorts);
      add(hip, s.thigh, SKIN);
      const knee = new THREE.Group();
      knee.position.y = -THIGH;
      hip.add(knee);
      add(knee, s.knee, SKIN);
      add(knee, s.shin, socks);
      const foot = new THREE.Group();
      foot.position.y = -SHIN;
      knee.add(foot);
      add(foot, s.boot, "#17171a");
      this.legs.push({ hip, knee, foot });

      const shoulder = new THREE.Group();
      shoulder.position.set(0.178 * side, 0.475, 0);
      chest.add(shoulder);
      add(shoulder, s.sleeve, shirt);
      add(shoulder, s.upperArm, SKIN);
      const elbow = new THREE.Group();
      elbow.position.y = -0.28;
      shoulder.add(elbow);
      add(elbow, s.foreArm, SKIN);
      add(elbow, s.hand, SKIN, -0.27);
      this.arms.push({ shoulder, elbow });
    }
  }

  /** Stride from the phase, its size from the speed; then the body is set down on its lower foot. */
  pose({ x, z, heading, speed, phase }: Pose, big: number): void {
    this.root.scale.setScalar(big);
    this.root.position.set(x, 0, z);
    this.root.rotation.y = heading;
    const run = Math.min(1, speed / 7);
    const go = Math.min(1, speed / 0.8);
    const swing = go * (0.22 + 0.62 * run);
    let low = Infinity;
    this.legs.forEach((leg, k) => {
      const a = phase + k * Math.PI;
      const thigh = swing * Math.sin(a) + 0.18 * run;
      const bend = 0.1 + go * (0.35 + 1.35 * run) * Math.max(0, Math.cos(a)) + 0.16 * run;
      // Standing, the feet are a step apart and not side by side like a toy.
      leg.hip.rotation.set(-thigh - (1 - go) * (k ? 0.1 : -0.06), 0, (k ? 1 : -1) * (0.05 + 0.05 * (1 - go)));
      leg.knee.rotation.x = bend;
      leg.foot.rotation.x = thigh - bend + go * 0.55 * run * Math.max(0, -Math.sin(a));
      low = Math.min(low, -THIGH * Math.cos(thigh) - SHIN * Math.cos(thigh - bend));
    });
    this.lean.position.y = -low + SOLE + run * 0.05 * Math.abs(Math.cos(phase));
    this.lean.rotation.x = 0.03 + 0.2 * run;
    this.lean.rotation.y = -0.12 * swing * Math.sin(phase);
    this.arms.forEach((arm, k) => {
      const a = phase + (k ? 0 : Math.PI);
      arm.shoulder.rotation.set(-swing * 0.95 * Math.sin(a) + 0.1 * run, 0, (k ? 1 : -1) * (0.14 + 0.08 * run));
      arm.elbow.rotation.x = -(0.22 + 1.25 * run + 0.15 * go * Math.sin(a));
    });
  }
}

/** Speed, heading and stride along a whole track, worked out once: they depend on what came before. */
class Gait {
  private readonly rows: ({ heading: number; phase: number } | null)[];

  constructor(private readonly track: ReplayTrack, private readonly step: number) {
    let heading = track.team ? -Math.PI / 2 : Math.PI / 2;
    let phase = track.track * 1.7;
    this.rows = track.xy.map((p, i) => {
      if (!p) return null;
      const t = (track.start + i) * step;
      const [vx, vy] = this.velocity(t);
      const v = Math.hypot(vx, vy);
      if (v > 0.6) {
        const turn = Math.atan2(vx, vy) - heading;
        heading += Math.atan2(Math.sin(turn), Math.cos(turn)) * Math.min(1, v / 2.5);
      }
      phase += ((v * step) / (1.3 + 0.42 * Math.min(v, 8))) * Math.PI * 2;
      return { heading, phase };
    });
  }

  private velocity(t: number): P2 {
    const [a, b] = [at(this.track, t - 0.4, this.step), at(this.track, t + 0.4, this.step)];
    const p = at(this.track, t, this.step);
    const [from, to, over] = a && b ? [a, b, 0.8] : a && p ? [a, p, 0.4] : p && b ? [p, b, 0.4] : [null, null, 1];
    return from && to ? [(to[0] - from[0]) / over, (to[1] - from[1]) / over] : [0, 0];
  }

  pose(t: number): Pose | null {
    const p = at(this.track, t, this.step);
    if (!p) return null;
    const i = t / this.step - this.track.start;
    const a = this.rows[Math.floor(i + 1e-6)];
    const b = this.rows[Math.ceil(i - 1e-6)] ?? a;
    if (!a || !b) return null;
    const f = Math.max(0, i - Math.floor(i + 1e-6));
    const [vx, vy] = this.velocity(t);
    return { x: p[0], z: p[1], heading: a.heading + (b.heading - a.heading) * f, phase: a.phase + (b.phase - a.phase) * f, speed: Math.hypot(vx, vy) };
  }
}

/**
 * The ground of the two teams: each in its own colour, darker where it is close, with a bright line where one
 * ends and the other starts. The white lines of the pitch are read from the grass and kept on top.
 */
function groundMaterial(grass: THREE.Texture, L: number, B: number): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: {
      map: { value: null }, grass: { value: grass }, cell: { value: new THREE.Vector2(1, 1) }, size: { value: new THREE.Vector2(L, B) },
      a: { value: new THREE.Color() }, b: { value: new THREE.Color() },
    },
    vertexShader: "varying vec2 at; void main() { at = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
    fragmentShader: `
      uniform sampler2D map, grass;
      uniform vec2 cell, size;
      uniform vec3 a, b;
      varying vec2 at;
      void main() {
        float v = texture2D(map, at).r;
        vec2 slope = vec2(
          texture2D(map, at + vec2(cell.x, 0.0)).r - texture2D(map, at - vec2(cell.x, 0.0)).r,
          texture2D(map, at + vec2(0.0, cell.y)).r - texture2D(map, at - vec2(0.0, cell.y)).r) / (2.0 * cell * size);
        float away = abs(v - 0.5) / max(0.02, length(slope)); // metres to where the other team starts
        float soft = clamp(fwidth(away), 0.02, 0.4);
        float line = 1.0 - smoothstep(0.06, 0.06 + 1.2 * soft, away);
        float sure = smoothstep(0.1, 0.9, abs(2.0 * v - 1.0));
        float near = 1.0 - smoothstep(0.0, 1.3, away);
        vec3 c = (v > 0.5 ? a : b) * (0.3 + 0.3 * sure + 0.5 * near);
        float chalk = smoothstep(0.15, 0.6, texture2D(grass, (at * size + ${AROUND.toFixed(1)}) / (size + ${(2 * AROUND).toFixed(1)})).r);
        c = mix(mix(c, vec3(0.75), chalk * 0.8), vec3(1.0), line);
        gl_FragColor = vec4(c, mix(0.88, 0.95, line));
        #include <colorspace_fragment>
      }`,
  });
}

/** The grass with its mown stripes and every line at its real width, painted once. */
function grass(L: number, B: number, most: number): THREE.CanvasTexture {
  const around = AROUND;
  const scale = Math.min(34, Math.floor(Math.min(4096, most) / (L + 2 * around)));
  const canvas = document.createElement("canvas");
  canvas.width = (L + 2 * around) * scale;
  canvas.height = (B + 2 * around) * scale;
  const c = canvas.getContext("2d")!;
  c.fillStyle = "#1f5230";
  c.fillRect(0, 0, canvas.width, canvas.height);
  c.scale(scale, scale);
  c.translate(around, around);
  const stripes = 18;
  for (let k = 0; k < stripes; k += 1) {
    c.fillStyle = k % 2 ? "#2a6a3c" : "#235c34";
    c.fillRect((k * L) / stripes, 0, L / stripes + 0.02, B);
  }
  // Blades: faint short strokes, so the ground is not a flat colour up close.
  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let k = 0; k < 60000; k += 1) {
    c.fillStyle = random() > 0.5 ? "rgba(255,255,220,0.03)" : "rgba(0,0,0,0.05)";
    c.fillRect(-around + random() * (L + 2 * around), -around + random() * (B + 2 * around), 0.05 + random() * 0.07, 0.06 + random() * 0.12);
  }
  c.strokeStyle = "rgba(255,255,255,0.93)";
  c.fillStyle = "rgba(255,255,255,0.93)";
  c.lineWidth = 0.13;
  const mid = B / 2;
  c.strokeRect(0, 0, L, B);
  c.beginPath();
  c.moveTo(L / 2, 0);
  c.lineTo(L / 2, B);
  c.stroke();
  const arc = (x: number, y: number, r: number, from = 0, to = Math.PI * 2) => {
    c.beginPath();
    c.arc(x, y, r, from, to);
    c.stroke();
  };
  const dot = (x: number, y: number) => {
    c.beginPath();
    c.arc(x, y, 0.13, 0, Math.PI * 2);
    c.fill();
  };
  arc(L / 2, mid, 9.15);
  dot(L / 2, mid);
  for (const [x, way] of [[0, 1], [L, -1]] as P2[]) {
    c.strokeRect(Math.min(x, x + way * 16.5), mid - 20.16, 16.5, 40.32);
    c.strokeRect(Math.min(x, x + way * 5.5), mid - 9.16, 5.5, 18.32);
    dot(x + way * 11, mid);
    const open = Math.acos(5.5 / 9.15);
    arc(x + way * 11, mid, 9.15, way > 0 ? -open : Math.PI - open, way > 0 ? open : Math.PI + open);
    for (const y of [0, B]) {
      const start = x === 0 ? (y === 0 ? 0 : -Math.PI / 2) : y === 0 ? Math.PI / 2 : Math.PI;
      arc(x, y, 1, start, start + Math.PI / 2);
    }
  }
  // The surround sinks into the dark, so the pitch does not end like a slab.
  const edge = (x0: number, y0: number, x1: number, y1: number, x: number, y: number, w: number, h: number) => {
    const g = c.createLinearGradient(x0, y0, x1, y1);
    g.addColorStop(0, "rgba(11,11,13,0)");
    g.addColorStop(1, "rgba(11,11,13,1)");
    c.fillStyle = g;
    c.fillRect(x, y, w, h);
  };
  const [near, end] = [1.5, around];
  edge(0, -near, 0, -end, -around, -around, L + 2 * around, around - near);
  edge(0, B + near, 0, B + end, -around, B + near, L + 2 * around, around - near);
  edge(-near, 0, -end, 0, -around, -around, around - near, B + 2 * around);
  edge(L + near, 0, L + end, 0, L + near, -around, around - near, B + 2 * around);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function goal(x: number, mid: number, way: number): THREE.Group {
  const g = new THREE.Group();
  const post = new THREE.MeshStandardMaterial({ color: "#ffffff", roughness: 0.35 });
  const bar = (a: THREE.Vector3, b: THREE.Vector3, r: number) => {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, a.distanceTo(b), 12), post);
    m.position.copy(a).lerp(b, 0.5);
    m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), b.clone().sub(a).normalize());
    m.castShadow = true;
    g.add(m);
  };
  const v = (dx: number, y: number, z: number) => new THREE.Vector3(x - way * dx, y, mid + z);
  const [half, high, deep, top] = [3.66, 2.44, 2, 0.9];
  bar(v(0, 0, -half), v(0, high, -half), 0.07);
  bar(v(0, 0, half), v(0, high, half), 0.07);
  bar(v(0, high, -half), v(0, high, half), 0.07);
  const net: number[] = [];
  const thread = (a: THREE.Vector3, b: THREE.Vector3) => net.push(...a.toArray(), ...b.toArray());
  const n = 24;
  for (let k = 0; k <= n; k += 1) {
    const z = -half + (2 * half * k) / n;
    thread(v(0, high, z), v(top, high, z));
    thread(v(top, high, z), v(deep, 0, z));
  }
  for (let k = 0; k <= 10; k += 1) {
    const f = k / 10;
    const [dx, y] = [top + (deep - top) * f, high * (1 - f)];
    thread(v(dx, y, -half), v(dx, y, half));
    for (const z of [-half, half]) {
      thread(v(0, y, z), v(dx, y, z));
      thread(v(f * top, high, z), v(f * deep, 0, z));
    }
    if (k < 4) thread(v((top * k) / 4, high, -half), v((top * k) / 4, high, half));
  }
  const lines = new THREE.BufferGeometry();
  lines.setAttribute("position", new THREE.Float32BufferAttribute(net, 3));
  g.add(new THREE.LineSegments(lines, new THREE.LineBasicMaterial({ color: "#ffffff", transparent: true, opacity: 0.3 })));
  return g;
}

/** A flat band on the grass along a path. `fade` starts it clear and ends it solid, the way it was run. */
function band(points: P2[], wide: number, y: number, fade = false): THREE.BufferGeometry {
  const position: number[] = [];
  const alpha: number[] = [];
  const index: number[] = [];
  points.forEach((p, i) => {
    const a = points[Math.max(0, i - 1)];
    const b = points[Math.min(points.length - 1, i + 1)];
    const n = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const f = points.length > 1 ? i / (points.length - 1) : 1;
    const w = (wide / 2) * (fade ? 0.45 + 0.55 * f : 1);
    const [nx, ny] = [(-(b[1] - a[1]) / n) * w, ((b[0] - a[0]) / n) * w];
    position.push(p[0] + nx, y, p[1] + ny, p[0] - nx, y, p[1] - ny);
    const shade = fade ? 0.12 + 0.88 * f : 1;
    alpha.push(1, 1, 1, shade, 1, 1, 1, shade);
    if (i) index.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i - 1, 2 * i + 1, 2 * i);
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(alpha, 4));
  g.setIndex(index);
  return g;
}

/** Straight line from a to b, stopping short of the people at each end. */
function between(a: P2, b: P2, short: number): [P2, P2] | null {
  const n = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (n < 2 * short + 0.4) return null;
  const [ux, uy] = [(b[0] - a[0]) / n, (b[1] - a[1]) / n];
  return [[a[0] + ux * short, a[1] + uy * short], [b[0] - ux * short, b[1] - uy * short]];
}

/** Three passes of a small average, so a run is a smooth curve and not a chain of samples. */
function smooth(points: P2[]): P2[] {
  let out = points;
  for (let n = 0; n < 3; n += 1) {
    out = out.map((p, i) => (i === 0 || i === out.length - 1 ? p : [(out[i - 1][0] + 2 * p[0] + out[i + 1][0]) / 4, (out[i - 1][1] + 2 * p[1] + out[i + 1][1]) / 4]));
  }
  if (out.length < 3) return out;
  return new THREE.SplineCurve(out.map((p) => new THREE.Vector2(...p))).getPoints(out.length * 3).map((v) => [v.x, v.y]);
}

type Camera = { x: number; z: number; far: number; yaw: number; tilt: number; up: number };

export class PitchScene {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(34, 16 / 9, 0.5, 420);
  private readonly sun = new THREE.DirectionalLight("#fff6e6", 2.7);
  private readonly shapes = bodyShapes();
  private readonly cloths = new Map<string, THREE.Material>();
  private readonly paints = new Map<string, THREE.Material>();
  private readonly figures = new Map<number, Figure>();
  private readonly gaits = new Map<number, Gait>();
  private readonly marks = new THREE.Group();
  private readonly ball: THREE.Mesh;
  private readonly floor: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>;
  private tracks: ReplayTrack[] | null = null;
  private kits: VideoKit[] = [];
  private moment: Moment | null = null;
  private view: View = "side";
  private turn = { yaw: 0, tilt: 0, zoom: 1 };
  private now: Camera | null = null;
  private frame = 0;
  private last = 0;
  private size = { w: 1, h: 1 };
  private big = 1.3;
  private spots: { track: ReplayTrack; x: number; z: number }[] = [];

  constructor(canvas: HTMLCanvasElement, private readonly length: number, private readonly width: number, private readonly onTags: (tags: { tag: Tag; left: number; top: number }[]) => void) {
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "low-power" });
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.NeutralToneMapping;
    this.scene.background = new THREE.Color("#0b0b0d");
    this.scene.fog = new THREE.Fog("#0b0b0d", 130, 300);
    this.scene.add(new THREE.HemisphereLight("#eef2ff", "#6d7a6c", 1.7));
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.radius = 4;
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.03;
    const reach = 52;
    Object.assign(this.sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 5, far: 190 });
    const back = new THREE.DirectionalLight("#bcd0ff", 0.9);
    back.position.set(length / 2 + 40, 35, -60);
    this.scene.add(this.sun, this.sun.target, back, this.marks);

    const map = grass(length, width, this.renderer.capabilities.maxTextureSize);
    map.anisotropy = this.renderer.capabilities.getMaxAnisotropy();
    const field = new THREE.Mesh(new THREE.PlaneGeometry(length + 2 * AROUND, width + 2 * AROUND), new THREE.MeshStandardMaterial({ map, roughness: 1 }));
    const outside = new THREE.Mesh(new THREE.CircleGeometry(260, 48), new THREE.MeshStandardMaterial({ color: "#0a0a0c", roughness: 1, depthWrite: false }));
    // Painted first and never in the way: a phone that sorts depth coarsely would draw it over the grass.
    outside.renderOrder = -1;
    for (const [m, y] of [[field, 0], [outside, -0.05]] as [THREE.Mesh, number][]) {
      m.rotation.x = -Math.PI / 2;
      m.position.set(length / 2, y, width / 2);
      m.receiveShadow = true;
      this.scene.add(m);
    }
    this.scene.add(goal(0, width / 2, 1), goal(length, width / 2, -1));
    this.ball = new THREE.Mesh(new THREE.SphereGeometry(0.17, 20, 14), new THREE.MeshStandardMaterial({ color: "#ffffff", roughness: 0.4 }));
    this.ball.castShadow = true;
    this.scene.add(this.ball);
    this.floor = new THREE.Mesh(new THREE.PlaneGeometry(length, width), groundMaterial(map, length, width));
    this.floor.rotation.x = -Math.PI / 2;
    this.floor.position.set(length / 2, 0.012, width / 2);
    this.floor.visible = false;
    this.scene.add(this.floor);
  }

  resize(w: number, h: number): void {
    if (w < 1 || h < 1) return;
    this.size = { w, h };
    this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.ask();
  }

  show(moment: Moment, kits: VideoKit[]): void {
    if (moment.tracks !== this.tracks || kits !== this.kits) {
      this.figures.forEach((f) => this.scene.remove(f.root));
      this.figures.clear();
      this.gaits.clear();
      this.tracks = moment.tracks;
      this.kits = kits;
    }
    this.moment = moment;
    this.big = bigger(this.now?.far ?? this.aim().far);
    this.place();
    this.draw();
    this.ask();
  }

  /** Colour the grass by who would get there first. */
  paintSpace(space: Field | null, colours: (team: number) => string): void {
    this.floor.visible = !!space;
    if (space) {
      const { cols, rows, v } = space;
      const u = this.floor.material.uniforms;
      let map = u.map.value as THREE.DataTexture | null;
      if (map?.image.width !== cols || map.image.height !== rows) {
        map?.dispose();
        map = new THREE.DataTexture(new Uint16Array(cols * rows), cols, rows, THREE.RedFormat, THREE.HalfFloatType);
        map.magFilter = map.minFilter = THREE.LinearFilter;
        u.map.value = map;
        u.cell.value.set(1 / cols, 1 / rows);
      }
      // A texture's first row is at the bottom, which is the near side of the pitch when it lies down.
      const data = map.image.data as Uint16Array;
      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < cols; c += 1) data[(rows - 1 - r) * cols + c] = THREE.DataUtils.toHalfFloat(v[r * cols + c]);
      }
      map.needsUpdate = true;
      [u.a, u.b].forEach((x, k) => x.value.setRGB(...(ground(colours(k)).map((n) => n / 255) as Rgb), THREE.SRGBColorSpace));
    }
    this.ask();
  }

  look(view: View): void {
    this.view = view;
    this.turn = { yaw: 0, tilt: 0, zoom: 1 };
    this.ask();
  }

  spin(yaw: number, tilt: number): void {
    this.turn.yaw += yaw;
    this.turn.tilt += tilt;
    this.ask();
  }

  zoom(by: number): void {
    this.turn.zoom = Math.min(2.2, Math.max(0.35, this.turn.zoom * by));
    this.ask();
  }

  /** The people at a place on the canvas: the closest, and the next one when they stand about as close. */
  pick(px: number, py: number): ReplayTrack[] {
    const near = this.spots.flatMap(({ track, x, z }) => {
      const [low, high] = [this.toScreen(x, 0, z), this.toScreen(x, 1.8 * this.big, z)];
      if (!low || !high) return [];
      const y = Math.min(low.top, Math.max(high.top, py));
      const far = Math.hypot(px - low.left, py - y);
      return far < Math.max(18, (low.top - high.top) * 0.35) ? [{ track, far }] : [];
    }).sort((a, b) => a.far - b.far);
    return near.filter((n) => n.far < near[0].far + 5).slice(0, 2).map((n) => n.track);
  }

  close(): void {
    cancelAnimationFrame(this.frame);
    this.scene.traverse((o) => {
      if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) {
        o.geometry.dispose();
        for (const m of [o.material].flat() as THREE.MeshStandardMaterial[]) {
          m.map?.dispose();
          m.dispose();
        }
      }
    });
    this.paints.forEach((m) => m.dispose());
    this.floor.material.uniforms.map.value?.dispose();
    this.sun.shadow.map?.dispose();
    this.renderer.dispose();
  }

  private cloth = (colour: string): THREE.Material => {
    let m = this.cloths.get(colour);
    if (!m) {
      m = new THREE.MeshStandardMaterial({ color: colour, roughness: 0.78 });
      this.cloths.set(colour, m);
    }
    return m;
  };

  private wears(track: ReplayTrack): Required<VideoClothes> {
    const kit = this.kits.find((k) => k.team === track.team);
    const plain = PLAIN[track.team] ?? PLAIN[1];
    if (track.role === "keeper") {
      const own = kit?.keeper;
      const shirt = own?.shirt ?? "#d9b01c";
      return { shirt, shorts: own?.shorts ?? shirt, socks: own?.socks ?? own?.shorts ?? shirt };
    }
    // One unread part takes the shirt's colour rather than a colour from another kit.
    return kit?.shirt ? { shirt: kit.shirt, shorts: kit.shorts ?? kit.shirt, socks: kit.socks ?? kit.shirt } : plain;
  }

  private place(): void {
    const { tracks, step, t } = this.moment!;
    this.spots = [];
    for (const track of tracks) {
      let gait = this.gaits.get(track.track);
      if (!gait) this.gaits.set(track.track, (gait = new Gait(track, step)));
      const pose = gait.pose(t);
      let figure = this.figures.get(track.track);
      if (!pose) {
        if (figure) figure.root.visible = false;
        continue;
      }
      if (!figure) {
        figure = new Figure(this.shapes, this.cloth, this.wears(track));
        this.figures.set(track.track, figure);
        this.scene.add(figure.root);
      }
      figure.root.visible = true;
      figure.pose(pose, this.big);
      this.spots.push({ track, x: pose.x, z: pose.z });
    }
  }

  /**
   * Shapes are made anew for every picture, their materials are kept. Throwing away the last material of a
   * kind also throws away its program on the graphics chip, and building that again stops the replay.
   */
  private paintOf(colour: string, opacity: number, vertexColors: boolean): THREE.Material {
    const key = `${colour} ${opacity} ${vertexColors}`;
    let m = this.paints.get(key);
    if (!m) {
      m = new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity, depthWrite: false, side: THREE.DoubleSide, vertexColors, toneMapped: false });
      this.paints.set(key, m);
    }
    return m;
  }

  private flat(g: THREE.BufferGeometry, colour: string, opacity: number, order: number): THREE.Mesh {
    const m = new THREE.Mesh(g, this.paintOf(colour, opacity, g.hasAttribute("color")));
    m.renderOrder = order;
    this.marks.add(m);
    return m;
  }

  private ring(x: number, z: number, colour: string, r = 0.95, strong = true): void {
    const edge = new THREE.RingGeometry(r - 0.13, r, 48).rotateX(-Math.PI / 2).translate(x, 0.04, z);
    this.flat(edge, colour, strong ? 1 : 0.55, 6);
    if (strong) this.flat(new THREE.CircleGeometry(r - 0.13, 40).rotateX(-Math.PI / 2).translate(x, 0.035, z), colour, 0.28, 5);
  }

  private arrow(from: P2, to: P2, wide: number, colour: string, opacity: number, order: number): void {
    const n = Math.hypot(to[0] - from[0], to[1] - from[1]);
    const [ux, uy] = [(to[0] - from[0]) / n, (to[1] - from[1]) / n];
    const head = Math.min(n * 0.4, wide * 4.5);
    const neck: P2 = [to[0] - ux * head, to[1] - uy * head];
    this.flat(band([from, neck], wide, 0.045), colour, opacity, order);
    const g = new THREE.BufferGeometry();
    const w = wide * 1.9;
    g.setAttribute("position", new THREE.Float32BufferAttribute([to[0], 0.045, to[1], neck[0] - uy * w, 0.045, neck[1] + ux * w, neck[0] + uy * w, 0.045, neck[1] - ux * w], 3));
    this.flat(g, colour, opacity, order);
  }

  private dashes(from: P2, to: P2, wide: number, dash: number, colour: string, opacity: number, order: number): void {
    const n = Math.hypot(to[0] - from[0], to[1] - from[1]);
    const on = (k: number): P2 => [from[0] + ((to[0] - from[0]) * k) / n, from[1] + ((to[1] - from[1]) * k) / n];
    for (let k = 0; k < n; k += 2 * dash) this.flat(band([on(k), on(Math.min(n, k + dash))], wide, 0.04), colour, opacity, order);
  }

  /** Everything drawn on the grass for this moment. Few and cheap shapes, so they are simply made anew. */
  private draw(): void {
    for (const m of [...this.marks.children] as THREE.Mesh[]) {
      m.geometry.dispose();
      this.marks.remove(m);
    }
    const { t, first, second, overlay, offsideLine, spotlight } = this.moment!;
    const side = this.moment!.colours;
    const cast = new Set([first?.track, second?.track, ...overlay.key]);
    for (const s of this.spots) if (cast.has(s.track.track)) this.ring(s.x, s.z, side(s.track.team));
    const lit = this.spots.find((s) => s.track.track === spotlight);
    if (lit) {
      this.ring(lit.x, lit.z, YELLOW, 1.15);
      const beam = new THREE.ConeGeometry(1.1, 11, 32, 1, true).translate(lit.x, 5.5, lit.z);
      this.flat(beam, "#fff3cf", 0.13, 8);
    }

    for (const s of overlay.shapes) {
      const outline = new THREE.Shape(s.outline.map((p) => new THREE.Vector2(p[0], -p[1])));
      this.flat(new THREE.ShapeGeometry(outline).rotateX(-Math.PI / 2).translate(0, 0.02, 0), side(s.team), 0.16, 1);
      const loop = [...s.outline, s.outline[0]] as P2[];
      this.flat(band(loop, 0.2, 0.03), side(s.team), 0.95, 2);
      // A low wall that fades upwards, so the shape still reads from the stand's low angle.
      const [position, colour, index]: [number[], number[], number[]] = [[], [], []];
      loop.forEach((p, i) => {
        position.push(p[0], 0.02, p[1], p[0], 1.1, p[1]);
        colour.push(1, 1, 1, 0.4, 1, 1, 1, 0);
        if (i) index.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i - 1, 2 * i + 1, 2 * i);
      });
      const wall = new THREE.BufferGeometry();
      wall.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
      wall.setAttribute("color", new THREE.Float32BufferAttribute(colour, 4));
      wall.setIndex(index);
      this.flat(wall, side(s.team), 1, 7);
      if (s.gap) this.dashes(s.gap.from, s.gap.to, 0.32, 0.5, YELLOW, 1, 4);
    }

    for (const l of overlay.lanes) {
      const run = between(l.from, l.to, 1.25);
      if (!run) continue;
      if (l.best) this.arrow(...run, 0.42, RED, 1, 4);
      else if (l.on) this.arrow(...run, 0.17, WHITE, 0.75, 3);
      else this.dashes(...run, 0.13, 0.45, WHITE, 0.32, 3);
    }
    if (overlay.lanes.length && offsideLine !== null) {
      this.flat(band([[offsideLine, 0], [offsideLine, this.width]], 0.16, 0.03), YELLOW, 0.95, 2);
      this.flat(new THREE.PlaneGeometry(this.width, 1.6).rotateY(Math.PI / 2).translate(offsideLine, 0.8, this.width / 2), YELLOW, 0.07, 7);
    }
    for (const l of overlay.trails) {
      const path = smooth(l.points);
      this.flat(band(path, 0.46, 0.05, true), side(l.team), 0.95, 5);
      this.ring(path[0][0], path[0][1], side(l.team), 0.7, false);
    }

    // The ball is drawn on the grass between the two marks: when it was played is known, its height is not.
    this.ball.visible = false;
    if (first && Math.abs(t - first.t) < 0.05 && !second) this.putBall([first.x, first.y], [first.x, first.y], 0);
    if (first && second && t >= first.t - 0.05) {
      const f = Math.min(1, Math.max(0, (t - first.t) / Math.max(0.2, second.t - first.t)));
      const [a, b]: P2[] = [[first.x, first.y], [second.x, second.y]];
      if (first.track !== second.track) {
        const line = between(a, b, 1.1);
        if (line) this.arrow(...line, 0.26, WHITE, f > 0 ? 0.9 : 0.45, 4);
        if (t <= second.t + 0.3) this.putBall(a, b, f);
      } else {
        const who = this.spots.find((s) => s.track.track === first.track);
        if (who && t <= second.t + 0.3) this.putBall([who.x, who.z], [who.x, who.z], 0);
      }
    }
  }

  private putBall(a: P2, b: P2, f: number): void {
    this.ball.visible = true;
    this.ball.position.set(a[0] + (b[0] - a[0]) * f + 0.35, 0.17, a[1] + (b[1] - a[1]) * f + 0.3);
    this.ball.rotation.z = -f * 30;
  }

  private tags(): Tag[] {
    const { t, first, second, overlay, offsideLine, colours } = this.moment!;
    const out: Tag[] = [];
    overlay.lanes.forEach((l) => l.label && out.push({ key: `l${l.key}`, x: l.to[0], y: l.to[1], up: 2.7, text: l.label, colour: l.best ? RED : WHITE }));
    if (overlay.lanes.length && offsideLine !== null) out.push({ key: "off", x: offsideLine, y: 1.5, up: 1.7, text: "Offside line", colour: YELLOW });
    overlay.shapes.forEach((s, k) => {
      const edge = [...s.outline].sort((a, b) => (k ? a[1] - b[1] : b[1] - a[1]))[0];
      out.push({ key: `s${s.team}`, x: edge[0], y: edge[1], up: k ? 3 : -0.6, text: s.label, colour: colours(s.team) });
      if (s.gap) out.push({ key: `g${s.team}`, x: (s.gap.from[0] + s.gap.to[0]) / 2, y: (s.gap.from[1] + s.gap.to[1]) / 2, up: 0.9, text: `${s.gap.metres.toFixed(0)} m`, colour: YELLOW });
    });
    for (const spot of [first, second]) {
      const who = spot && this.spots.find((s) => s.track.track === spot.track);
      if (!who || (second && t < first!.t) || (spot === first && second && first!.track !== second.track && t > first!.t + 0.3)) continue;
      if (spot === second && first!.track === second!.track) continue;
      if (overlay.lanes.some((l) => l.key === String(spot.track) && l.label)) continue;
      const word = spot === first ? "On the ball" : second!.team === first!.team ? "Receiver" : "Won it";
      out.push({ key: spot === first ? "a" : "b", x: who.x, y: who.z, up: 2.75, text: word, colour: colours(spot.team) });
    }
    return out;
  }

  /** Where the camera wants to be for this view and moment. */
  private aim(): Camera {
    const { t, first, second, overlay, attacksRight } = this.moment!;
    const right = attacksRight ?? true;
    const [L, B] = [this.length, this.width];
    // A phone's picture is tall: look down more, so the pitch fills it.
    const tall = this.size.w < this.size.h * 1.2;
    let [x, z, far] = [L / 2, B / 2 + 2, 100];
    if (first) {
      const points: P2[] = [[first.x, first.y], ...(second ? [[second.x, second.y] as P2] : []), ...overlay.lanes.filter((l) => l.label && l.on).map((l) => l.to)];
      const [xs, ys] = [points.map((p) => p[0]), points.map((p) => p[1])];
      const wide = Math.max(Math.max(...xs) - Math.min(...xs), (Math.max(...ys) - Math.min(...ys)) * 1.5);
      [x, z] = [(Math.max(...xs) + Math.min(...xs)) / 2, (Math.max(...ys) + Math.min(...ys)) / 2];
      far = Math.min(74, Math.max(32, wide * 1.35 + 14));
    } else if (this.spots.length) {
      // Follow the crowd a little, the way a camera in the stand does.
      const mean = this.spots.reduce((s, p) => s + p.x, 0) / this.spots.length;
      x = L / 2 + (mean - L / 2) * 0.6;
      far = 86;
    }
    if (this.view === "spot" && first) {
      const who = this.spots.find((s) => s.track.track === first.track) ?? { x: first.x, z: first.y };
      const to: P2 = second && second.track !== first.track ? [second.x, second.y] : [right ? L : 0, B / 2];
      const [px, pz] = t > first.t ? [first.x, first.y] : [who.x, who.z];
      const yaw = Math.atan2(px - to[0], pz - to[1]);
      const ahead = 9;
      return { x: px - Math.sin(yaw) * ahead, z: pz - Math.cos(yaw) * ahead, far: (ahead + 5.5) * this.turn.zoom, yaw: yaw + this.turn.yaw, tilt: 0.17 + this.turn.tilt, up: 1 };
    }
    const [yaw, tilt, times] = {
      side: [0, 0.46, 1], spot: [0, 0.46, 1], above: [0, 1.5, 1.05],
      behind: [right ? -Math.PI / 2 : Math.PI / 2, 0.36, 1], goal: [right ? Math.PI / 2 : -Math.PI / 2, 0.3, 1],
    }[this.view];
    return { x, z, far: far * times * (tall ? 1.25 : 1) * this.turn.zoom, yaw: yaw + this.turn.yaw, tilt: Math.min(1.55, Math.max(0.05, (tall ? Math.max(tilt, 0.95) : tilt) + this.turn.tilt)), up: 0.6 };
  }

  private toScreen(x: number, y: number, z: number): { left: number; top: number } | null {
    const v = new THREE.Vector3(x, y, z).project(this.camera);
    return v.z > 1 ? null : { left: ((v.x + 1) / 2) * this.size.w, top: ((1 - v.y) / 2) * this.size.h };
  }

  private ask(): void {
    if (!this.frame) this.frame = requestAnimationFrame(this.paint);
  }

  private readonly paint = (time: number): void => {
    this.frame = 0;
    if (!this.moment) return;
    const want = this.aim();
    const gone = Math.min(0.1, (time - this.last) / 1000 || 0.016);
    this.last = time;
    let moving = false;
    if (!this.now || window.matchMedia("(prefers-reduced-motion: reduce)").matches) this.now = want;
    else {
      const ease = 1 - Math.exp(-gone * 7);
      const around = Math.atan2(Math.sin(want.yaw - this.now.yaw), Math.cos(want.yaw - this.now.yaw));
      const next = { ...this.now, yaw: this.now.yaw + around * ease };
      for (const k of ["x", "z", "far", "tilt", "up"] as const) {
        next[k] += (want[k] - next[k]) * ease;
        moving ||= Math.abs(want[k] - next[k]) > (k === "tilt" ? 0.002 : 0.03);
      }
      moving ||= Math.abs(around) > 0.002;
      this.now = next;
    }
    const c = this.now;
    // From a low angle the far half shrinks, so aim a little nearer: less night sky, more pitch.
    const near = 0.07 * c.far * Math.cos(c.tilt);
    const [x, z] = [c.x + near * Math.sin(c.yaw), c.z + near * Math.cos(c.yaw)];
    this.camera.position.set(x + c.far * Math.cos(c.tilt) * Math.sin(c.yaw), c.up + c.far * Math.sin(c.tilt), z + c.far * Math.cos(c.tilt) * Math.cos(c.yaw));
    this.camera.lookAt(x, c.up, z);
    // Nothing on the pitch is taller than 4 m, so from high up the space above it needs no depth steps.
    this.camera.near = Math.max(0.5, 0.8 * (this.camera.position.y - 4));
    this.camera.updateProjectionMatrix();
    this.camera.updateMatrixWorld();
    const big = bigger(c.far);
    if (Math.abs(big - this.big) > 0.004) {
      this.big = big;
      this.figures.forEach((f) => f.root.scale.setScalar(big));
    }
    this.sun.position.set(c.x - 38, 70, c.z + 34);
    this.sun.target.position.set(c.x, 0, c.z);
    this.renderer.render(this.scene, this.camera);
    const placed = this.tags().flatMap((tag) => {
      const p = this.toScreen(tag.x, tag.up > 1.8 ? tag.up * 0.78 * this.big : tag.up, tag.y);
      return p && p.left > -20 && p.left < this.size.w + 20 && p.top > 0 && p.top < this.size.h ? [{ tag, ...p }] : [];
    }).sort((a, b) => b.top - a.top);
    // A label that would cover a lower one moves up above it.
    placed.forEach((p, i) => {
      for (const q of placed.slice(0, i)) {
        if (Math.abs(p.left - q.left) < 4 * (p.tag.text.length + q.tag.text.length) + 18 && Math.abs(p.top - q.top) < 28) p.top = q.top - 28;
      }
    });
    this.onTags(placed);
    if (moving) this.ask();
  };
}
