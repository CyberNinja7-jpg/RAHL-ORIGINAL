import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { STATES, createBlinker, createGaze } from "./behaviour.js";
import * as S from "./shaders.js";

/*
  mode     : IDLE | GREETING | LISTENING | THINKING | SPEAKING | EXECUTING | SUCCESS | ERROR
  voiceRef : optional. { level: 0..1 microphone loudness,
                         mouth: 0..1 or null, wide: -1..1 }
             When real speech audio or phoneme timings exist, write "mouth" and
             "wide" every frame. While mouth is null, SPEAKING uses a generic
             animation that is NOT synchronised to any audio.
  statsRef : optional. Receives { fps, points } measured from this renderer.
*/
export default function QuantumHead({ mode, voiceRef, statsRef }) {
  const mount = useRef(null);
  const modeRef = useRef(mode);
  const [status, setStatus] = useState("loading");

  useEffect(() => { modeRef.current = mode; }, [mode]);

  useEffect(() => {
    const el = mount.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "high-performance" });
    } catch {
      setStatus("unsupported");
      return;
    }

    const quality = Math.min(1, Math.max(0.35, (navigator.hardwareConcurrency || 4) / 10));
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0.2 : 1;
    let pixelRatio = Math.min(window.devicePixelRatio || 1, 1.75);
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
    const body = new THREE.Group();   // breathes and follows the pointer
    scene.add(body);
    const disposables = [];
    const keep = (x) => (disposables.push(x), x);

    const shared = {
      uTime: { value: 0 }, uJaw: { value: 0 }, uWide: { value: 0 }, uSmile: { value: 0 },
      uBrow: { value: 0 }, uFrown: { value: 0 }, uBreath: { value: 0 }, uEnergy: { value: 0 },
      uPulse: { value: 0 }, uWarn: { value: 0 }, uScale: { value: 1 }
    };
    const eyeShared = {
      uOpen: { value: 1 }, uSmile: shared.uSmile, uBright: { value: 1 }, uWarn: shared.uWarn,
      uPupil: { value: 0.019 }, uGaze: { value: new THREE.Vector2() }, uBreath: shared.uBreath
    };

    /* ---------- glow sprite helper ---------- */
    const glowCanvas = document.createElement("canvas");
    glowCanvas.width = glowCanvas.height = 128;
    const g = glowCanvas.getContext("2d");
    const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    grad.addColorStop(0, "rgba(255,255,255,1)");
    grad.addColorStop(0.18, "rgba(255,255,255,0.55)");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, 128, 128);
    const glowMap = keep(new THREE.CanvasTexture(glowCanvas));
    const glow = (parent, x, y, z, w, h, color, opacity, depthTest = true) => {
      const material = keep(new THREE.SpriteMaterial({
        map: glowMap, color, opacity, transparent: true, depthWrite: false,
        depthTest, blending: THREE.AdditiveBlending
      }));
      const sprite = new THREE.Sprite(material);
      sprite.position.set(x, y, z);
      sprite.scale.set(w, h, 1);
      parent.add(sprite);
      return sprite;
    };

    glow(scene, 0, 0.3, -1.4, 4.6, 4.6, 0x1246c8, 0.45);
    const core = glow(body, 0, -1.55, 0.45, 0.9, 0.9, 0x8ff4ff, 0.6, false);
    const coreBeam = glow(body, 0, -1.2, 0.3, 0.16, 1.3, 0x3fc8ff, 0.6, false);

    /* ---------- orbit rings ---------- */
    const ringVertex = `
      varying float vAngle;
      void main() {
        vAngle = atan(position.y, position.x);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`;
    const ringFragment = `
      uniform vec3 uColor; uniform float uPhase, uGain;
      varying float vAngle;
      void main() {
        float a = fract(vAngle / 6.28318 + uPhase);
        float streak = pow(a, 5.0) + pow(fract(a + 0.5), 9.0) * 0.7;
        gl_FragColor = vec4(mix(uColor, vec3(0.85, 0.97, 1.0), streak * 0.7),
                            (0.34 + streak * 0.9) * uGain);
      }`;
    //            height radius tiltX  tiltZ  speed  colour    thickness
    const ringSpec = [
      [ 0.92, 1.14,  0.22, -0.10,  0.07, 0x2f8dff, 0.0067],
      [ 0.60, 1.36, -0.10,  0.19, -0.05, 0x9a55ff, 0.0056],
      [ 0.22, 1.58,  0.16,  0.27,  0.09, 0x35c8ff, 0.008],
      [-0.25, 1.30, -0.14, -0.17, -0.11, 0x6a6cff, 0.0035],
      [-0.62, 1.55,  0.07, -0.25,  0.06, 0x9a55ff, 0.0064],
      [-1.02, 1.85, -0.07,  0.12, -0.08, 0x2fa8ff, 0.008],
      [-1.42, 2.15,  0.04, -0.07,  0.05, 0x8a5cff, 0.0061]
    ];
    const rings = ringSpec.map(([y, radius, tx, tz, speed, color, thick]) => {
      const holder = new THREE.Group();
      holder.position.y = y;
      holder.rotation.set(Math.PI / 2 + tx, tz, 0);
      scene.add(holder);
      const uniforms = [];
      for (const [r, t, gain] of [[radius, thick, 1], [radius, thick * 4, 0.14], [radius + 0.055, thick * 0.4, 0.55]]) {
        const u = { uColor: { value: new THREE.Color(color) }, uPhase: { value: Math.random() }, uGain: { value: gain } };
        holder.add(new THREE.Mesh(
          keep(new THREE.TorusGeometry(r, t, 6, 220)),
          keep(new THREE.ShaderMaterial({
            uniforms: u, vertexShader: ringVertex, fragmentShader: ringFragment,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
          }))
        ));
        uniforms.push({ u, gain });
      }
      return { uniforms, speed };
    });

    /* ---------- base platform ---------- */
    for (const [r, t, y, color, opacity] of [
      [1.45, 0.012, -1.86, 0x6ff0ff, 0.95], [1.66, 0.006, -1.92, 0x2f7bff, 0.7],
      [2.05, 0.016, -2.00, 0x35d0ff, 0.85], [2.20, 0.006, -2.08, 0x9a55ff, 0.65],
      [2.65, 0.010, -2.15, 0x2f7bff, 0.6]
    ]) {
      const ring = new THREE.Mesh(
        keep(new THREE.TorusGeometry(r, t, 6, 200)),
        keep(new THREE.MeshBasicMaterial({ color, opacity, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }))
      );
      ring.position.y = y;
      ring.rotation.x = Math.PI / 2;
      ring.scale.y = 0.62;
      scene.add(ring);
    }

    /* ---------- energy rising from the core + floating dust ---------- */
    const rising = Math.floor(2200 * quality);
    const seeds = new Float32Array(rising * 3);
    for (let i = 0; i < seeds.length; i++) seeds[i] = Math.random();
    const riseGeometry = keep(new THREE.BufferGeometry());
    riseGeometry.setAttribute("position", new THREE.BufferAttribute(seeds, 3));
    const riseMaterial = keep(new THREE.ShaderMaterial({
      uniforms: shared,
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      vertexShader: `
        uniform float uTime, uEnergy, uScale;
        varying vec4 vColor;
        void main() {
          float life = fract(position.y + uTime * (0.05 + position.z * 0.07 + uEnergy * 0.08));
          float a = position.x * 6.28318 + uTime * 0.12 * (position.z - 0.5);
          bool stream = position.z < 0.45;
          float r = stream ? 0.42 + life * (0.5 + position.z) : 1.1 + position.z * 1.5;
          vec3 p = vec3(cos(a) * r, -1.9 + life * (stream ? 2.6 : 3.6), sin(a) * r * 0.7);
          vec3 col = position.x > 0.55 ? vec3(0.6, 0.3, 1.0) : vec3(0.2, 0.75, 1.0);
          vColor = vec4(col, sin(life * 3.14159) * (stream ? 0.65 : 0.45));
          vec4 mv = modelViewMatrix * vec4(p, 1.0);
          gl_Position = projectionMatrix * mv;
          gl_PointSize = (1.2 + fract(position.x * 37.0) * 2.6) * uScale * (6.0 / -mv.z);
        }`,
      fragmentShader: S.pointFragment
    }));
    const riser = new THREE.Points(riseGeometry, riseMaterial);
    riser.frustumCulled = false;
    scene.add(riser);

    /* ---------- head (built off the main thread) ---------- */
    let headPoints = 0, crystal = null;
    const worker = new Worker(new URL("./geometry.worker.js", import.meta.url), { type: "module" });
    worker.onerror = () => { setStatus("failed"); worker.terminate(); };
    worker.onmessage = ({ data }) => {
      const skinGeometry = keep(new THREE.BufferGeometry());
      skinGeometry.setAttribute("position", new THREE.BufferAttribute(data.position, 3));
      skinGeometry.setAttribute("normal", new THREE.BufferAttribute(data.normal, 3));
      skinGeometry.setIndex(new THREE.BufferAttribute(data.index, 1));
      const skin = new THREE.Mesh(skinGeometry, keep(new THREE.ShaderMaterial({
        uniforms: shared, vertexShader: S.skinVertex, fragmentShader: S.skinFragment,
        transparent: true, side: THREE.FrontSide
      })));
      skin.renderOrder = -2;
      skin.frustumCulled = false;
      body.add(skin);

      for (const eye of data.eyes) {
        const geometry = keep(new THREE.BufferGeometry());
        geometry.setAttribute("position", new THREE.BufferAttribute(eye.position, 3));
        geometry.setAttribute("local", new THREE.BufferAttribute(eye.local, 2));
        geometry.setIndex(eye.index);
        const mesh = new THREE.Mesh(geometry, keep(new THREE.ShaderMaterial({
          uniforms: { ...eyeShared, uSide: { value: eye.side } },
          vertexShader: S.eyeVertex, fragmentShader: S.eyeFragment,
          transparent: true, depthWrite: false, side: THREE.DoubleSide
        })));
        mesh.renderOrder = -1;
        body.add(mesh);
      }

      const geometry = keep(new THREE.BufferGeometry());
      geometry.setAttribute("position", new THREE.BufferAttribute(data.points, 3));
      geometry.setAttribute("normal", new THREE.BufferAttribute(data.pointNormals, 3));
      geometry.setAttribute("data", new THREE.BufferAttribute(data.pointData, 4));
      const points = new THREE.Points(geometry, keep(new THREE.ShaderMaterial({
        uniforms: shared, vertexShader: S.pointVertex, fragmentShader: S.pointFragment,
        transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending
      })));
      points.frustumCulled = false;
      body.add(points);
      headPoints = data.points.length / 3;

      const z = data.crystalZ + 0.03;
      crystal = [
        glow(body, 0, 0.74, z, 0.07, 0.46, 0xd8fbff, 1),
        glow(body, 0, 0.74, z, 0.26, 0.10, 0x6fdcff, 0.9),
        glow(body, 0, 0.74, z, 0.55, 0.55, 0x2b7bff, 0.5)
      ];
      setStatus("ready");
      worker.terminate();
    };
    worker.postMessage(quality);

    /* ---------- sizing ---------- */
    function resize() {
      const w = el.clientWidth, h = el.clientHeight;
      if (!w || !h) return;
      renderer.setPixelRatio(pixelRatio);
      renderer.setSize(w, h);
      camera.aspect = w / h;
      const dist = Math.max(6.8, 5.6 / camera.aspect);
      camera.position.set(0, -0.1, dist);
      camera.lookAt(0, -0.46, 0);
      camera.updateProjectionMatrix();
      shared.uScale.value = (h * pixelRatio) / 640;
    }
    const resizer = new ResizeObserver(resize);
    resizer.observe(el);
    resize();

    /* ---------- presence: pointer anywhere on the page ---------- */
    const pointer = { x: 0, y: 0, seen: -100, greet: -100 };
    let time = 0;
    function greet() { pointer.greet = time + 2.4; }
    function onMove(e) {
      const r = el.getBoundingClientRect();
      pointer.x = THREE.MathUtils.clamp((e.clientX - r.left - r.width / 2) / (r.width / 2), -1, 1);
      pointer.y = THREE.MathUtils.clamp((e.clientY - r.top - r.height * 0.38) / (r.height / 2), -1, 1);
      if (time - pointer.seen > 12) greet(); // someone has arrived or come back
      pointer.seen = time;
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerdown", onMove);

    /* ---------- animation ---------- */
    const current = { ...STATES.IDLE };
    const blink = createBlinker();
    const wander = createGaze();
    const gaze = new THREE.Vector2();
    let last = performance.now(), frame = 0, previousMode = "", pulse = 0;
    let jaw = 0, wide = 0, frames = 0, since = 0, slow = 0, onScreen = true;

    function tick(now) {
      frame = requestAnimationFrame(tick);
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      time += dt;
      const ease = (rate) => 1 - Math.exp(-rate * dt);

      let name = modeRef.current;
      if (name === "IDLE" && time < pointer.greet) name = "GREETING";
      const target = STATES[name] || STATES.IDLE;
      for (const key in current) current[key] += (target[key] - current[key]) * ease(key === "warn" ? 3 : 5);
      if (name !== previousMode) {
        if (["SUCCESS", "GREETING", "EXECUTING", "ERROR"].includes(name)) pulse = name === "ERROR" ? 0.35 : 0.8;
        previousMode = name;
      }
      pulse *= Math.exp(-2.2 * dt);

      const voice = voiceRef?.current;
      const level = name === "LISTENING" ? voice?.level ?? 0 : 0;

      // gaze: follow a recently moved pointer, otherwise look around naturally
      const [wx, wy] = wander(time);
      const fresh = time - pointer.seen < 4 ? current.attention : 0;
      let gx = wx * (1 - current.attention * 0.6) * (1 - fresh) + pointer.x * fresh;
      let gy = wy * (1 - current.attention * 0.6) * (1 - fresh) - pointer.y * fresh;
      if (name === "THINKING") { gx = 0.75 + wx * 0.25; gy = 0.7 + wy * 0.2; }
      if (name === "EXECUTING") { gx = wx * 0.9; gy = -0.25; }
      gaze.x += (gx * 0.034 - gaze.x) * ease(22);
      gaze.y += (gy * 0.014 - gaze.y) * ease(22);
      eyeShared.uGaze.value.set(
        gaze.x + Math.sin(time * 13.1) * 0.0005,
        gaze.y + Math.sin(time * 17.3) * 0.0004
      );
      eyeShared.uOpen.value = current.open * blink(time, current.blink);
      eyeShared.uBright.value = current.bright + level * 0.4;
      eyeShared.uPupil.value = current.pupil + Math.sin(time * 0.9) * 0.0008;

      // mouth: real values when supplied, generic movement otherwise
      let mouthTarget = 0, wideTarget = 0;
      if (name === "SPEAKING") {
        if (voice?.mouth != null) {
          mouthTarget = voice.mouth;
          wideTarget = voice.wide ?? 0;
        } else {
          const phrase = Math.sin(time * 1.9) + Math.sin(time * 0.73) > -0.9 ? 1 : 0;
          mouthTarget = phrase * Math.abs(Math.sin(time * 8.6) * 0.65 + Math.sin(time * 13.7) * 0.35);
          wideTarget = Math.sin(time * 5.1) * 0.6 * phrase;
        }
      }
      jaw += (mouthTarget - jaw) * ease(24);
      wide += (wideTarget - wide) * ease(14);

      const breath = Math.sin(time * 1.45) * calm;
      const micro = (a, b) => (Math.sin(time * a) * 0.6 + Math.sin(time * b + 1.7) * 0.4) * calm;
      const near = time - pointer.seen < 8 ? current.attention : 0;
      const yaw = pointer.x * 0.20 * near + micro(0.31, 0.83) * 0.055;
      const pitch = pointer.y * 0.09 * near + current.pitch + micro(0.47, 1.13) * 0.018
        + (name === "SPEAKING" ? jaw * 0.02 : 0);
      const roll = current.tilt * calm + micro(0.23, 0.61) * 0.018 - pointer.x * 0.025 * near;
      body.rotation.y += (yaw - body.rotation.y) * ease(2.6);
      body.rotation.x += (pitch - body.rotation.x) * ease(2.6);
      body.rotation.z += (roll - body.rotation.z) * ease(2.0);
      body.position.y = breath * 0.008;

      shared.uTime.value = time;
      shared.uJaw.value = jaw;
      shared.uWide.value = wide;
      shared.uBreath.value = breath;
      shared.uSmile.value = current.smile + micro(0.37, 0.91) * 0.05;
      shared.uBrow.value = current.brow + micro(0.53, 1.37) * 0.07 + level * 0.25;
      shared.uFrown.value = current.frown;
      shared.uEnergy.value = current.energy + level * 0.8;
      shared.uPulse.value = pulse;
      shared.uWarn.value = current.warn;

      for (const ring of rings) {
        for (const { u, gain } of ring.uniforms) {
          u.uPhase.value += dt * ring.speed * (1 + current.energy * 2.2) * calm;
          u.uGain.value = gain * (0.8 + current.energy * 0.25 + pulse * 0.8 + level * 0.5);
        }
      }
      const beat = 0.5 + 0.5 * Math.sin(time * (1.6 + current.energy * 3));
      core.scale.setScalar(0.5 + beat * 0.15 + current.energy * 0.2 + pulse * 0.7 + level * 0.6);
      coreBeam.material.opacity = 0.35 + beat * 0.25 + current.energy * 0.15;
      if (crystal) {
        const s = 1 + beat * 0.12 * current.energy + pulse * 0.5;
        crystal[0].scale.set(0.07 * s, 0.46 * s, 1);
        crystal[2].material.opacity = 0.3 + current.energy * 0.25 + pulse * 0.3;
      }

      renderer.render(scene, camera);

      // measured frame rate, and lower resolution if the machine struggles
      frames++;
      since += dt;
      if (since >= 1) {
        const fps = Math.round(frames / since);
        if (statsRef) statsRef.current = { fps, points: headPoints + rising };
        slow = fps < 28 ? slow + 1 : 0;
        if (slow >= 4 && pixelRatio > 0.75) { pixelRatio -= 0.25; slow = 0; resize(); }
        frames = 0;
        since = 0;
      }
    }

    const run = () => {
      cancelAnimationFrame(frame);
      if (!document.hidden && onScreen) { last = performance.now(); frame = requestAnimationFrame(tick); }
    };
    const viewer = new IntersectionObserver(([entry]) => { onScreen = entry.isIntersecting; run(); });
    viewer.observe(el);
    document.addEventListener("visibilitychange", run);
    greet();
    run();

    return () => {
      cancelAnimationFrame(frame);
      worker.terminate();
      resizer.disconnect();
      viewer.disconnect();
      document.removeEventListener("visibilitychange", run);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerdown", onMove);
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [voiceRef, statsRef]);

  return (
    <div className="quantum-head" ref={mount}>
      {status === "loading" && <p className="head-note">Forming RAHL…</p>}
      {status === "unsupported" && <p className="head-note">This browser cannot display 3D graphics (WebGL).</p>}
      {status === "failed" && <p className="head-note">The head could not be built. Check the browser console.</p>}
    </div>
  );
}
