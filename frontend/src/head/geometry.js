// Head shape (signed distance field) and point generation. No Three.js here:
// this runs inside a web worker so the page never freezes while it builds.
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const smin = (a, b, k) => {
  const h = Math.max(k - Math.abs(a - b), 0) / k;
  return Math.min(a, b) - h * h * k * 0.25;
};
function ell(x, y, z, cx, cy, cz, rx, ry, rz) {
  const px = x - cx, py = y - cy, pz = z - cz;
  const k0 = Math.hypot(px / rx, py / ry, pz / rz);
  const k1 = Math.hypot(px / (rx * rx), py / (ry * ry), pz / (rz * rz));
  return k1 ? (k0 * (k0 - 1)) / k1 : -Math.min(rx, ry, rz);
}
function capsule(x, y, z, ax, ay, az, bx, by, bz, r) {
  const px = x - ax, py = y - ay, pz = z - az;
  const dx = bx - ax, dy = by - ay, dz = bz - az;
  const h = clamp((px * dx + py * dy + pz * dz) / (dx * dx + dy * dy + dz * dz), 0, 1);
  return Math.hypot(px - dx * h, py - dy * h, pz - dz * h) - r;
}

function sdf(x, y, z) {
  const ax = Math.abs(x);
  let d = ell(x, y, z, 0, 0.45, -0.10, 0.73, 0.84, 0.82);             // skull
  d = smin(d, ell(x, y, z, 0, 0.02, 0.14, 0.61, 0.84, 0.61), 0.25);   // face
  d = smin(d, ell(x, y, z, 0, -0.45, 0.24, 0.38, 0.36, 0.45), 0.24);  // jaw
  d = smin(d, ell(x, y, z, 0, -0.69, 0.55, 0.13, 0.11, 0.13), 0.14);  // chin
  d = smin(d, ell(ax, y, z, 0.35, -0.02, 0.54, 0.17, 0.12, 0.14), 0.17); // cheekbone
  d = smin(d, capsule(ax, y, z, 0.07, 0.33, 0.71, 0.44, 0.34, 0.57, 0.045), 0.12); // brow
  d = -smin(-d, ell(ax, y, z, 0.27, 0.18, 0.80, 0.17, 0.10, 0.13), 0.10);          // socket
  d = smin(d, ell(ax, y, z, 0.27, 0.175, 0.635, 0.14, 0.09, 0.10), 0.03);          // eyeball
  d = smin(d, capsule(x, y, z, 0, 0.22, 0.71, 0, -0.13, 0.885, 0.040), 0.10);      // nose
  d = smin(d, ell(x, y, z, 0, -0.155, 0.865, 0.066, 0.060, 0.072), 0.09);
  d = smin(d, ell(ax, y, z, 0.078, -0.175, 0.80, 0.056, 0.044, 0.060), 0.06);
  d = smin(d, ell(x, y, z, 0, -0.355, 0.742, 0.185, 0.046, 0.082), 0.040);         // lips
  d = smin(d, ell(x, y, z, 0, -0.450, 0.735, 0.160, 0.058, 0.082), 0.040);
  let ear = ell(ax, y, z, 0.70, 0.08, -0.10, 0.065, 0.19, 0.12);
  ear = Math.max(ear, -ell(ax, y, z, 0.765, 0.09, -0.08, 0.055, 0.11, 0.065));
  d = smin(d, ear, 0.05);
  d = smin(d, capsule(x, y, z, 0, -0.35, -0.08, 0, -1.45, -0.15, 0.30), 0.18);     // neck
  d = smin(d, ell(x, y, z, 0, -1.85, -0.20, 1.42, 0.36, 0.50), 0.40);              // shoulders
  return d;
}

function normal(x, y, z) {
  const e = 0.004;
  const nx = sdf(x + e, y, z) - sdf(x - e, y, z);
  const ny = sdf(x, y + e, z) - sdf(x, y - e, z);
  const nz = sdf(x, y, z + e) - sdf(x, y, z - e);
  const l = Math.hypot(nx, ny, nz) || 1;
  return [nx / l, ny / l, nz / l];
}

// march inwards from outside until the surface is hit
function march(ox, oy, oz, dx, dy, dz, max) {
  let t = 0;
  for (let i = 0; i < 90 && t < max; i++) {
    const x = ox + dx * t, y = oy + dy * t, z = oz + dz * t;
    const d = sdf(x, y, z);
    if (d < 0.0015) return [x, y, z];
    t += Math.max(d * 0.7, 0.0015);
  }
  return null;
}
const AXIS_Z = -0.08, CROWN_Y = 0.45;
const fromSide = (a, y) =>
  march(Math.sin(a) * 2.2, y, AXIS_Z + Math.cos(a) * 2.2, -Math.sin(a), 0, -Math.cos(a), 2.2);
const fromDome = (a, el) => {
  const dx = Math.sin(a) * Math.cos(el), dy = Math.sin(el), dz = Math.cos(a) * Math.cos(el);
  return march(dx * 2, CROWN_Y + dy * 2, AXIS_Z + dz * 2, -dx, -dy, -dz, 2);
};
// point on the surface for any angle and height, including the top of the head
function surface(a, y) {
  if (y <= CROWN_Y) return fromSide(a, y);
  return fromDome(a, Math.asin(clamp((y - CROWN_Y) / 0.845, 0, 1)));
}

export function buildHead(quality) {
  /* ---- solid skin mesh ---- */
  const cols = Math.round(220 + 80 * quality);
  const rows = [];
  for (let i = 0; i <= 50; i++) rows.push({ el: (Math.PI / 2) * (1 - i / 50) });
  const face = Math.round(110 + 40 * quality);
  for (let i = 1; i <= face; i++) rows.push({ y: CROWN_Y - (i / face) * 1.3 });
  for (let i = 1; i <= 56; i++) rows.push({ y: -0.85 - (i / 56) * 1.13 });

  const pos = [], nor = [], index = [];
  for (let r = 0; r < rows.length; r++) {
    for (let c = 0; c <= cols; c++) {
      const t = (c / cols) * Math.PI * 2 - Math.PI;
      const a = t - 0.45 * Math.sin(t); // more columns across the face
      const row = rows[r];
      let p = row.y === undefined ? fromDome(a, row.el) : fromSide(a, row.y);
      if (!p) p = [0, row.y ?? 1.29, AXIS_Z];
      pos.push(...p);
      nor.push(...normal(...p));
      if (r && c) {
        const i = r * (cols + 1) + c, up = i - cols - 1;
        index.push(up - 1, i - 1, up, up, i - 1, i);
      }
    }
  }

  /* ---- particles: kind 0 skin dust, 1 neural pathway ---- */
  const P = [], N = [], D = []; // D = kind, path position, random seed, size
  const add = (p, kind, t, size) => {
    const n = normal(...p);
    P.push(p[0] + n[0] * 0.014, p[1] + n[1] * 0.014, p[2] + n[2] * 0.014);
    N.push(...n);
    D.push(kind, t, Math.random(), size);
  };

  const dust = Math.floor(26000 * quality);
  for (let i = 0; i < dust; i++) {
    const a = Math.random() * Math.PI * 2 - Math.PI;
    const y = -1.9 + Math.random() * 3.18;
    const faceArea = Math.abs(a) < 0.85 && y > -0.75 && y < 0.55;
    if (faceArea && Math.random() < 0.75) continue; // keep the face clear
    const p = surface(a, y);
    if (p) add(p, 0, 0, Math.random() < 0.02 ? 3.2 : 0.7 + Math.random());
  }

  // pathway = list of [angle, height] control points, mirrored left/right
  const path = (pts, steps, size) => {
    for (const side of [-1, 1]) {
      for (let i = 0; i <= steps; i++) {
        const f = (i / steps) * (pts.length - 1);
        const k = Math.min(pts.length - 2, Math.floor(f));
        const u = f - k;
        const a = pts[k][0] + (pts[k + 1][0] - pts[k][0]) * u;
        const y = pts[k][1] + (pts[k + 1][1] - pts[k][1]) * u;
        const p = surface(side * a, y);
        if (p) add(p, 1, i / steps, size);
      }
    }
  };
  // flowing crown strands (hair-like neural tracts)
  for (let i = 0; i < 17; i++) {
    const s = i / 16;
    const sway = () => (Math.random() - 0.5) * 0.07;
    path([[0.02 + s * 0.04, 0.82 + s * 0.42], [0.30 + s * 0.45, 0.80 + s * 0.40 + sway()],
          [0.75 + s * 0.70, 0.74 + s * 0.36 + sway()], [1.15 + s * 1.00, 0.48 + s * 0.46 + sway()],
          [1.40 + s * 1.30, 0.10 + s * 0.55], [1.55 + s * 1.45, -0.35 + s * 0.55]], 230, 1.7);
  }
  path([[0.0, 0.60], [0.01, 1.0], [0.02, 1.27]], 90, 1.9);             // centre line
  path([[0.03, 0.62], [0.45, 0.55], [0.95, 0.42], [1.25, 0.05]], 150, 1.9); // temple
  path([[1.45, -0.05], [1.0, -0.38], [0.55, -0.72], [0.25, -1.05], [0.16, -1.75]], 230, 1.9);
  path([[1.6, -0.20], [1.45, -0.80], [1.2, -1.35], [1.45, -1.70]], 180, 1.9);
  path([[2.3, -0.3], [2.0, -1.0], [1.55, -1.55], [1.5, -1.90]], 160, 1.9);

  /* ---- eye patches that sit exactly on the eyeballs ---- */
  const eyes = [-1, 1].map((side) => {
    const nx = 48, ny = 32, ePos = [], eUv = [], eIdx = [];
    for (let j = 0; j <= ny; j++) {
      for (let i = 0; i <= nx; i++) {
        const u = (i / nx - 0.5) * 0.36, v = (j / ny - 0.5) * 0.24;
        const hit = march(side * 0.27 + u, 0.178 + v, 2, 0, 0, -1, 3);
        ePos.push(side * 0.27 + u, 0.178 + v, (hit ? hit[2] : 0.6) + 0.005);
        eUv.push(u, v);
        if (i && j) {
          const k = j * (nx + 1) + i, low = k - nx - 1;
          eIdx.push(low - 1, low, k - 1, low, k, k - 1);
        }
      }
    }
    return { side, position: new Float32Array(ePos), local: new Float32Array(eUv), index: eIdx };
  });

  path([[0.75, 0.50], [0.95, 0.22], [0.80, -0.20], [0.50, -0.55], [0.12, -0.70]], 130, 1.5); // jawline
  path([[0.10, -0.95], [0.55, -1.20], [1.0, -1.45], [1.3, -1.80]], 120, 1.7);
  path([[0.02, -1.0], [0.04, -1.45], [0.10, -1.85]], 80, 1.8);

  const crystal = march(0, 0.74, 2, 0, 0, -1, 3);

  return {
    position: new Float32Array(pos),
    normal: new Float32Array(nor),
    index: new Uint32Array(index),
    points: new Float32Array(P),
    pointNormals: new Float32Array(N),
    pointData: new Float32Array(D),
    eyes,
    crystalZ: crystal ? crystal[2] : 0.65
  };
}
