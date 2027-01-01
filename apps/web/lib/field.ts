/**
 * Smooth maps out of coarse squares: who owns the space, and where somebody spent the time. The numbers come
 * in one per square; here they become a surface that can be coloured at every pixel.
 */

export interface Field {
  cols: number;
  rows: number;
  /** Row by row, from the top left corner of the pitch. */
  v: Float32Array;
}

const FINER = 6; // points along each side of a square

/** One pass along the rows: a cubic B-spline, which has no corners and never overshoots. Turns the map on its side. */
function pass(v: ArrayLike<number>, cols: number, rows: number): Float32Array {
  const out = new Float32Array(cols * FINER * rows);
  for (let i = 0; i < cols * FINER; i += 1) {
    const at = (i + 0.5) / FINER - 0.5;
    const k = Math.floor(at);
    const f = at - k;
    const w = [(1 - f) ** 3 / 6, (3 * f ** 3 - 6 * f ** 2 + 4) / 6, (-3 * f ** 3 + 3 * f ** 2 + 3 * f + 1) / 6, f ** 3 / 6];
    const c = [-1, 0, 1, 2].map((d) => Math.min(cols - 1, Math.max(0, k + d)));
    for (let r = 0; r < rows; r += 1) {
      const o = r * cols;
      out[i * rows + r] = w[0] * v[o + c[0]] + w[1] * v[o + c[1]] + w[2] * v[o + c[2]] + w[3] * v[o + c[3]];
    }
  }
  return out;
}

export function smooth(v: ArrayLike<number>, cols: number, rows: number): Field {
  return { cols: cols * FINER, rows: rows * FINER, v: pass(pass(v, cols, rows), rows, cols * FINER) };
}

/** 0 to 1, how surely team 0 is there first, between two samples of the space map. */
export function owners(space: { cols: number; rows: number; step: number; first: number; frames: (string | null)[] }, t: number): Field | null {
  const at = t / space.step - space.first;
  const k = Math.max(0, Math.floor(at + 1e-6));
  const a = space.frames[k];
  if (!a) return null;
  const b = space.frames[k + 1] ?? a;
  const f = Math.min(1, Math.max(0, at - k));
  const v = Float32Array.from(a, (c, i) => (parseInt(c, 36) * (1 - f) + parseInt(b[i], 36) * f) / 35);
  return smooth(v, space.cols, space.rows);
}

export type Rgb = [number, number, number];
export const rgb = (hex: string): Rgb => [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16)) as Rgb;

/** A shirt colour as ground: a white or yellow team is toned down, so the players and the lines stand out on it. */
export function ground(hex: string): Rgb {
  const c = rgb(hex);
  const light = (0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]) / 255;
  const k = Math.min(1, 0.6 / Math.max(0.01, light));
  return c.map((x) => x * k) as Rgb;
}

/** Paint a field on a canvas. `shade` gets the value, and how many metres away the line at `edge` is. */
export function paint(canvas: HTMLCanvasElement, field: Field, metres: number, edge: number, shade: (v: number, away: number) => [...Rgb, number]): void {
  const c = canvas.getContext("2d");
  if (!c) return;
  const { width: W, height: H } = canvas;
  const { cols, rows, v } = field;
  const picture = c.createImageData(W, H);
  const cell = metres / cols;
  for (let y = 0; y < H; y += 1) {
    const fy = Math.min(rows - 1, Math.max(0, ((y + 0.5) * rows) / H - 0.5));
    const r = Math.min(rows - 2, Math.floor(fy));
    const dy = fy - r;
    for (let x = 0; x < W; x += 1) {
      const fx = Math.min(cols - 1, Math.max(0, ((x + 0.5) * cols) / W - 0.5));
      const q = Math.min(cols - 2, Math.floor(fx));
      const dx = fx - q;
      const o = r * cols + q;
      const [a, b, d, e] = [v[o], v[o + 1], v[o + cols], v[o + cols + 1]];
      const top = a + (b - a) * dx;
      const low = d + (e - d) * dx;
      const value = top + (low - top) * dy;
      const slope = Math.hypot((b - a) * (1 - dy) + (e - d) * dy, low - top) / cell;
      const s = shade(value, Math.abs(value - edge) / Math.max(0.02, slope));
      const at = (y * W + x) * 4;
      picture.data[at] = s[0];
      picture.data[at + 1] = s[1];
      picture.data[at + 2] = s[2];
      picture.data[at + 3] = s[3] * 255;
    }
  }
  c.putImageData(picture, 0, 0);
}
