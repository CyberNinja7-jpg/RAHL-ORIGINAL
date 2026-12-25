import { useEffect, useRef } from "react";

// Live light on top of the artwork: comets circling her, sparks rising from the
// core and a pulse that follows the current state and your voice.
const LOOK = {
  IDLE: { speed: 1, glow: 0.25, color: "90,200,255" },
  LISTENING: { speed: 1.5, glow: 0.45, color: "60,255,215" },
  THINKING: { speed: 2.8, glow: 0.55, color: "185,130,255" },
  SPEAKING: { speed: 1.9, glow: 0.6, color: "90,170,255" },
  ERROR: { speed: 0.6, glow: 0.5, color: "255,110,110" }
};
//             centre y, radius x, radius y, tilt, speed
const ORBITS = [
  [262, 440, 70, -0.10, 0.22], [350, 372, 58, 0.14, -0.17], [455, 392, 92, -0.16, 0.14],
  [560, 318, 56, 0.08, -0.25], [640, 420, 74, -0.05, 0.19], [705, 500, 62, 0.03, -0.12]
];

export default function Effects({ mode, voiceRef, statsRef }) {
  const canvasRef = useRef(null);
  const modeRef = useRef(mode);
  useEffect(() => { modeRef.current = mode; }, [mode]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const g = canvas.getContext("2d");
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0.2 : 1;
    const comets = ORBITS.flatMap((orbit) =>
      Array.from({ length: 30 }, () => ({ orbit, angle: Math.random() * 7, size: 1.4 + Math.random() * 2.8, wob: Math.random() * 7 }))
    );
    const sparks = Array.from({ length: 420 }, () => ({
      x: Math.random(), life: Math.random(), rate: 0.05 + Math.random() * 0.12, size: 1 + Math.random() * 2.6
    }));
    // free swarm that drifts and swirls around her
    const swarm = Array.from({ length: 520 }, () => ({
      a: Math.random() * 7, r: 230 + Math.random() * 520, y: 60 + Math.random() * 760,
      s: (0.15 + Math.random() * 0.5) * (Math.random() < 0.5 ? -1 : 1), size: 1 + Math.random() * 2.4, p: Math.random() * 7
    }));
    // glints that shimmer across her face and shoulders
    const glints = Array.from({ length: 160 }, () => ({
      x: 590 + Math.random() * 360, y: 60 + Math.random() * 640, p: Math.random() * 7, f: 1.2 + Math.random() * 2.5
    }));
    const stars = Array.from({ length: 110 }, () => ({
      x: 320 + Math.random() * 900, y: 40 + Math.random() * 700, phase: Math.random() * 7
    }));

    let frame, last = performance.now(), time = 0, frames = 0, since = 0;
    const dot = (x, y, r, color, alpha) => {
      g.fillStyle = `rgba(${color},${alpha})`;
      g.beginPath();
      g.arc(x, y, r, 0, 7);
      g.fill();
    };

    const draw = (now) => {
      frame = requestAnimationFrame(draw);
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      time += dt * calm;
      const look = LOOK[modeRef.current] || LOOK.IDLE;
      const level = modeRef.current === "LISTENING" ? voiceRef.current.level : 0;

      g.clearRect(0, 0, 1536, 1024);
      g.globalCompositeOperation = "lighter";

      // pulse at the core
      const beat = 0.5 + 0.5 * Math.sin(time * 2 * look.speed);
      const radius = 110 + beat * 30 + level * 190;
      const halo = g.createRadialGradient(768, 768, 0, 768, 768, radius);
      halo.addColorStop(0, `rgba(${look.color},${look.glow * (0.6 + beat * 0.4) + level * 0.4})`);
      halo.addColorStop(1, `rgba(${look.color},0)`);
      g.fillStyle = halo;
      g.fillRect(768 - radius, 768 - radius, radius * 2, radius * 2);

      for (const c of comets) {
        const [cy, rx, ry, tilt, speed] = c.orbit;
        c.angle += dt * speed * look.speed * calm * 2;
        const behind = Math.sin(c.angle) < 0;
        for (let i = 0; i < 24; i++) {
          const a = c.angle - i * 0.024 * Math.sign(speed);
          const ex = Math.cos(a) * (rx + Math.sin(time * 2 + c.wob) * 7), ey = Math.sin(a) * ry;
          const x = 768 + ex * Math.cos(tilt) - ey * Math.sin(tilt);
          const y = cy + ex * Math.sin(tilt) + ey * Math.cos(tilt);
          // particles passing behind her head are hidden
          if (behind && Math.abs(x - 768) < 215 && y > 60 && y < 620) continue;
          const onFace = Math.abs(x - 768) < 190 && y > 150 && y < 640;
          const fade = (1 - i / 24) * (behind ? 0.4 : 1) * (onFace ? 0.12 : 1);
          dot(x, y, c.size * (1 - i / 30), i ? look.color : "235,250,255", fade);
        }
      }

      for (const s of sparks) {
        s.life = (s.life + dt * s.rate * look.speed * calm) % 1;
        const spread = 130 + s.life * 380;
        const x = 768 + (s.x - 0.5) * spread * 2 + Math.sin(time * 2 + s.x * 40) * 5;
        const y = 790 - s.life * 520;
        const face = Math.abs(x - 768) < 170 && y < 600;
        dot(x, y, s.size, look.color, Math.sin(s.life * Math.PI) * (face ? 0.2 : 1));
      }

      for (const w of swarm) {
        w.a += dt * w.s * look.speed * calm;
        const x = 768 + Math.cos(w.a) * w.r + Math.sin(time * 0.9 + w.p) * 16;
        const y = w.y + Math.sin(w.a * 2 + w.p) * 34 + Math.sin(time * 1.3 + w.p) * 10;
        const behind = Math.sin(w.a) < 0;
        if (Math.abs(x - 768) < 200 && y > 120 && y < 650) continue;
        dot(x, y, w.size, w.p > 3.5 ? "190,140,255" : look.color, (behind ? 0.35 : 0.85) * (0.6 + 0.4 * Math.sin(time * 3 + w.p * 9)));
      }
      for (const q of glints) {
        const v = Math.pow(Math.max(0, Math.sin(time * q.f + q.p * 9)), 10);
        if (v > 0.04) {
          dot(q.x, q.y, 1 + v * 2.6, "225,248,255", v * 0.95);
          if (v > 0.6) { g.fillStyle = `rgba(225,248,255,${v * 0.6})`; g.fillRect(q.x - 7, q.y - 0.5, 14, 1); g.fillRect(q.x - 0.5, q.y - 7, 1, 14); }
        }
      }

      for (const s of stars) {
        const flash = Math.pow(Math.max(0, Math.sin(time * 1.7 + s.phase * 9)), 12);
        if (flash > 0.05 && !(Math.abs(s.x - 768) < 170 && s.y > 230 && s.y < 600))
          dot(s.x, s.y, 1 + flash * 1.8, "220,245,255", flash);
      }

      frames++;
      since += dt;
      if (since >= 1) {
        statsRef.current = { fps: Math.round(frames / since) };
        frames = 0;
        since = 0;
      }
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [voiceRef, statsRef]);

  return <canvas ref={canvasRef} className="effects" width="1536" height="1024" aria-hidden="true" />;
}
