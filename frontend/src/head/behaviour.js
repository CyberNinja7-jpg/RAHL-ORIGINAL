// One place to tune how each state looks. Values are targets; the head eases to them.
const base = {
  smile: 0.12, brow: 0, frown: 0, open: 0.92, energy: 0.15, bright: 1.0,
  pupil: 0.019, tilt: 0, pitch: 0, warn: 0, attention: 0.6, blink: 1.0
};

export const STATES = {
  IDLE:      { ...base },
  GREETING:  { ...base, smile: 0.95, brow: 0.55, bright: 1.45, energy: 0.45, attention: 1, pupil: 0.022 },
  LISTENING: { ...base, smile: 0.25, brow: 0.28, open: 1.0, energy: 0.45, attention: 1, tilt: 0.055, pupil: 0.022, blink: 1.4 },
  THINKING:  { ...base, smile: 0.0, frown: 0.55, open: 0.78, energy: 1.0, attention: 0.15, tilt: -0.085, pitch: -0.045, pupil: 0.016 },
  SPEAKING:  { ...base, smile: 0.3, brow: 0.12, energy: 0.6, attention: 0.85, bright: 1.1 },
  EXECUTING: { ...base, smile: 0.05, frown: 0.3, open: 0.84, energy: 1.35, attention: 0.35, pitch: 0.05, pupil: 0.016, blink: 1.5 },
  SUCCESS:   { ...base, smile: 0.8, brow: 0.2, open: 0.88, energy: 0.5, bright: 1.25, pitch: -0.035, attention: 1 },
  ERROR:     { ...base, smile: -0.45, brow: 0.35, frown: -0.6, open: 1.0, energy: 0.2, warn: 1, attention: 0.8, tilt: 0.05, pitch: 0.035 }
};

const random = (a, b) => a + Math.random() * (b - a);

// Natural blinking: irregular gaps, sometimes a quick double blink.
export function createBlinker() {
  let next = random(1.5, 3.5), start = -1, again = false;
  return (time, stretch) => {
    if (start < 0 && time >= next) start = time;
    if (start < 0) return 1;
    const t = (time - start) / 0.19;
    if (t >= 1) {
      start = -1;
      if (!again && Math.random() < 0.18) { again = true; next = time + 0.09; }
      else { again = false; next = time + random(2.2, 6.0) * stretch; }
      return 1;
    }
    return t < 0.4 ? 1 - t / 0.4 : (t - 0.4) / 0.6; // closes faster than it opens
  };
}

// Small quick eye jumps when the pointer is not leading the gaze.
export function createGaze() {
  let next = 0, x = 0, y = 0;
  return (time) => {
    if (time > next) {
      next = time + random(0.6, 2.6);
      const wide = Math.random() < 0.2 ? 1 : 0.3;
      x = random(-1, 1) * wide;
      y = random(-0.6, 0.6) * wide;
    }
    return [x, y];
  };
}
