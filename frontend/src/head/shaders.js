// Shared facial deformation: jaw, lips, cheeks, brows and breathing.
const DEFORM = /* glsl */ `
  uniform float uTime, uJaw, uWide, uSmile, uBrow, uFrown, uBreath;

  vec3 deform(vec3 p) {
    float front = smoothstep(0.2, 0.55, p.z);
    float ax = abs(p.x);

    // jaw and lower lip
    float jaw = smoothstep(-0.397, -0.412, p.y) * smoothstep(-0.95, -0.70, p.y)
              * front * (1.0 - smoothstep(0.12, 0.42, ax));
    float upper = smoothstep(-0.402, -0.388, p.y) * smoothstep(-0.30, -0.36, p.y)
              * front * (1.0 - smoothstep(0.06, 0.22, ax));
    p.y -= jaw * uJaw * 0.07;
    p.y += upper * uJaw * 0.012;

    // lip width, smile corners and cheeks
    vec2 m = vec2(ax - 0.17, p.y + 0.40);
    float corner = exp(-dot(m, m) / 0.012) * front;
    p.x += sign(p.x) * corner * (uSmile * 0.022 + uWide * 0.025);
    p.y += corner * uSmile * 0.040;
    vec2 c = vec2(ax - 0.34, p.y + 0.12);
    float cheek = exp(-dot(c, c) / 0.022) * front;
    p.y += cheek * (uSmile * 0.025 + uJaw * 0.004);
    p.z += cheek * uSmile * 0.018;

    // brows: raise, or draw together when concentrating / concerned
    vec2 b = vec2(ax - 0.24, p.y - 0.34);
    float brow = exp(-(b.x * b.x / 0.045 + b.y * b.y / 0.006)) * front;
    float inner = 1.0 - smoothstep(0.08, 0.36, ax);
    p.y += brow * (uBrow * 0.038 - uFrown * 0.034 * inner);
    p.x -= sign(p.x) * brow * inner * abs(uFrown) * 0.015;

    // breathing: shoulders rise and widen a little
    float chest = smoothstep(-1.0, -1.7, p.y);
    p.y += uBreath * (chest * 0.028 + 0.006);
    p.x *= 1.0 + uBreath * chest * 0.010;
    return p;
  }
`;

export const skinVertex = /* glsl */ `
  ${DEFORM}
  varying vec3 vRest, vNormal, vView;
  void main() {
    vRest = position;
    vNormal = normalize(normalMatrix * normal);
    vec4 mv = modelViewMatrix * vec4(deform(position), 1.0);
    vView = -mv.xyz;
    gl_Position = projectionMatrix * mv;
  }
`;

export const skinFragment = /* glsl */ `
  uniform float uTime, uJaw, uEnergy, uPulse, uWarn;
  varying vec3 vRest, vNormal, vView;

  float band(float v, float w) { return 1.0 - smoothstep(0.0, w, abs(v)); }

  void main() {
    vec3 n = normalize(vNormal), v = normalize(vView), p = vRest;
    float facing = clamp(dot(n, v), 0.0, 1.0);
    float rim = pow(1.0 - facing, 2.4);
    vec3 keyDir = normalize(vec3(-0.45, 0.45, 0.75));
    float key = max(dot(n, keyDir), 0.0);
    float fill = max(dot(n, normalize(vec3(0.85, 0.05, 0.45))), 0.0);
    float spec = pow(max(dot(n, normalize(keyDir + v)), 0.0), 28.0);

    vec3 col = vec3(0.008, 0.028, 0.105);
    col += vec3(0.02, 0.17, 0.50) * key * key;
    col += vec3(0.10, 0.04, 0.34) * fill * fill;
    col += vec3(0.25, 0.62, 0.95) * spec * 0.55;
    col += vec3(0.10, 0.70, 1.00) * rim * 1.35;

    float front = smoothstep(0.35, 0.55, p.z);
    float ax = abs(p.x);

    // lips: cupid's bow on top, full lower lip
    float u = ax / 0.205;
    if (u < 1.0 && front > 0.0) {
      float k = 1.0 - u * u;
      float top = -0.400 + k * 0.078 - 0.020 * exp(-p.x * p.x / 0.0012);
      float low = -0.400 - k * 0.112;
      float lip = smoothstep(low - 0.006, low + 0.006, p.y)
                * (1.0 - smoothstep(top - 0.006, top + 0.006, p.y)) * front;
      vec3 lipCol = vec3(0.07, 0.035, 0.24) + vec3(0.14, 0.14, 0.55) * key
                  + vec3(0.55, 0.60, 1.0) * pow(max(dot(n, normalize(keyDir + v)), 0.0), 14.0) * 0.8;
      col = mix(col, lipCol, lip * 0.92);
      col += vec3(0.20, 0.55, 1.0) * band(p.y - top, 0.007) * 0.45 * front;
      // mouth line, opening into a dark interior while speaking
      float seam = band(p.y + 0.404, 0.008 + uJaw * 0.004) * smoothstep(1.0, 0.8, u);
      col = mix(col, vec3(0.004, 0.006, 0.035), seam * front * 0.9);
    }

    // brows
    float bx = (ax - 0.07) / 0.40;
    if (bx > 0.0 && bx < 1.0) {
      float line = 0.318 + 0.070 * sin(bx * 2.45);
      float thick = mix(0.030, 0.008, bx);
      float brow = band(p.y - line, thick) * front;
      float hair = 0.75 + 0.25 * sin((p.x * 90.0 + p.y * 160.0 * sign(p.x)) * 2.0);
      col = mix(col, vec3(0.004, 0.010, 0.060), brow * hair * 0.95);
    }

    // soft eye shadow and nostrils
    vec2 es = vec2(ax - 0.28, p.y - 0.225);
    col = mix(col, vec3(0.05, 0.02, 0.20), exp(-(es.x * es.x / 0.016 + es.y * es.y / 0.0022)) * front * 0.6);
    vec2 nl = vec2(ax - 0.048, p.y + 0.208);
    col *= 1.0 - exp(-(nl.x * nl.x / 0.0006 + nl.y * nl.y / 0.0001)) * front * 0.75;

    // fine hologram grid and energy rising from the core
    float grid = pow(abs(sin(p.y * 135.0)), 18.0);
    col += vec3(0.03, 0.22, 0.42) * grid * (0.10 + rim * 0.9);
    float rise = pow(max(sin(p.y * 3.2 - uTime * (1.2 + uEnergy * 2.0)), 0.0), 14.0);
    col += vec3(0.05, 0.30, 0.60) * rise * (0.10 + uEnergy * 0.28);
    col += vec3(0.10, 0.50, 0.90) * uPulse * (0.10 + rim);
    col += vec3(0.10, 0.45, 0.85) * exp(-(p.y + 1.45) * (p.y + 1.45) * 6.0) * 0.35;
    col = mix(col, col.brg * vec3(1.7, 0.45, 0.55), uWarn * (0.25 + rim * 0.5));

    float alpha = (0.93 + rim * 0.07) * smoothstep(-1.98, -1.55, p.y);
    gl_FragColor = vec4(col, alpha);
  }
`;

export const pointVertex = /* glsl */ `
  ${DEFORM}
  uniform float uEnergy, uPulse, uScale, uWarn;
  attribute vec4 data;
  varying vec4 vColor;
  void main() {
    float kind = data.x, t = data.y, seed = data.z;
    vec3 p = deform(position);
    vec3 n = normalize(normalMatrix * normal);
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    float facing = dot(n, normalize(-mv.xyz));
    float rim = pow(1.0 - clamp(facing, 0.0, 1.0), 2.0);

    vec3 col = mix(vec3(0.10, 0.55, 1.0), vec3(0.55, 0.25, 1.0),
                   smoothstep(0.1, 0.8, position.x + seed * 0.4 - 0.2));
    float alpha, size = data.w;
    if (kind < 0.5) {
      float twinkle = 0.6 + 0.4 * sin(uTime * (0.6 + seed) * 2.0 + seed * 40.0);
      float disturb = pow(max(sin(uTime * 0.9 + seed * 6.283), 0.0), 30.0);
      p += normal * disturb * 0.035 * (0.4 + uEnergy);
      mv = modelViewMatrix * vec4(p, 1.0);
      alpha = (0.28 + rim * 0.75) * twinkle + disturb * 0.5;
    } else {
      float head = fract(t - uTime * (0.16 + uEnergy * 0.32));
      float pulse = pow(1.0 - head, 14.0);
      alpha = 0.50 + rim * 0.35 + pulse * (0.55 + uEnergy * 0.45) + uPulse * 0.4;
      alpha *= smoothstep(1.0, 0.82, t);
      col = mix(col + vec3(0.12, 0.22, 0.15), vec3(0.85, 0.98, 1.0), pulse);
      size *= 1.0 + pulse * 1.1;
    }
    col = mix(col, vec3(1.0, 0.35, 0.30), uWarn * 0.7);
    alpha *= smoothstep(-0.1, 0.15, facing) * smoothstep(-1.95, -1.6, position.y);
    vColor = vec4(col, alpha);
    gl_Position = projectionMatrix * mv;
    gl_PointSize = size * uScale * (6.0 / -mv.z);
  }
`;

export const pointFragment = /* glsl */ `
  varying vec4 vColor;
  void main() {
    float d = length(gl_PointCoord - 0.5) * 2.0;
    if (d > 1.0) discard;
    gl_FragColor = vec4(vColor.rgb, pow(1.0 - d, 1.3) * 1.4 * vColor.a);
  }
`;

export const eyeVertex = /* glsl */ `
  uniform float uBreath;
  attribute vec2 local;
  varying vec2 vLocal;
  void main() {
    vLocal = local;
    vec3 p = position;
    p.y += uBreath * 0.006;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
  }
`;

export const eyeFragment = /* glsl */ `
  uniform float uSide, uOpen, uSmile, uBright, uWarn, uPupil;
  uniform vec2 uGaze;
  varying vec2 vLocal;

  float line(float d, float w) { return 1.0 - smoothstep(w * 0.4, w, abs(d)); }

  void main() {
    float u = vLocal.x / 0.138;
    float outer = u * uSide;                  // -1 inner corner, +1 outer
    float k = max(1.0 - u * u, 0.0);
    float tilt = outer * 0.011;
    float bottom = -0.040 * pow(k, 0.85) + tilt + uSmile * 0.014 * k;
    float top = 0.056 * pow(k, 0.72) + tilt;
    float lid = mix(bottom + 0.002, top, uOpen);   // upper lid closes over eye
    float inX = 1.0 - smoothstep(0.96, 1.0, abs(u));
    float inside = smoothstep(-0.0025, 0.0025, vLocal.y - bottom)
                 * smoothstep(-0.0025, 0.0025, lid - vLocal.y) * inX;

    vec2 c = vLocal - uGaze;
    float r = length(c);
    float shade = 1.0 - 0.55 * smoothstep(0.0, -0.045, vLocal.y - lid) - 0.3 * u * u;
    vec3 col = vec3(0.55, 0.80, 1.00) * clamp(shade, 0.2, 1.0);

    float iris = 1.0 - smoothstep(0.047, 0.050, r);
    float spoke = 0.85 + 0.15 * sin(atan(c.y, c.x) * 34.0);
    vec3 irisCol = mix(vec3(0.25, 0.90, 1.0), vec3(0.01, 0.17, 0.55),
                       smoothstep(0.012, 0.047, r)) * spoke * uBright;
    irisCol = mix(irisCol, vec3(1.0, 0.35, 0.3), uWarn * 0.6);
    col = mix(col, irisCol, iris);
    col = mix(col, vec3(0.0, 0.015, 0.06), 1.0 - smoothstep(uPupil - 0.002, uPupil + 0.002, r));
    col += vec3(1.0) * (1.0 - smoothstep(0.004, 0.011, length(c - vec2(-0.015, 0.016))));
    col += vec3(0.6, 0.9, 1.0) * (1.0 - smoothstep(0.001, 0.006, length(c - vec2(0.017, -0.012))));

    float alpha = inside;

    // lashes: heavier towards the outer corner, with a small flick
    float wing = smoothstep(-0.2, 1.0, outer);
    float lash = line(vLocal.y - lid - 0.004, 0.007 + 0.009 * wing) * inX;
    float t = (outer - 0.85) / 0.35;
    if (t > 0.0 && t < 1.0)
      lash = max(lash, line(vLocal.y - (tilt + 0.012 + t * 0.022), 0.008 * (1.0 - t) + 0.001));
    float strands = step(0.45, fract((vLocal.x - vLocal.y * 0.7 * uSide) * 120.0));
    float fringe = step(lid, vLocal.y) * step(vLocal.y, lid + 0.010 + 0.016 * wing) * strands * inX;
    float dark = max(lash, fringe * 0.8);
    col = mix(col, vec3(0.003, 0.008, 0.045), dark);
    alpha = max(alpha, dark);

    float under = line(vLocal.y - bottom + 0.003, 0.005) * inX;
    col = mix(col, vec3(0.20, 0.55, 0.95), under * 0.7);
    alpha = max(alpha, under * 0.8);
    float crease = line(vLocal.y - (top + 0.020), 0.006) * k;
    col = mix(col, vec3(0.01, 0.03, 0.14), crease * 0.8);
    alpha = max(alpha, crease * 0.6);

    gl_FragColor = vec4(col, alpha);
  }
`;
