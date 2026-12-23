// The JARVIS orb: today's sphere of joined points, with less on it and a shape
// for every state. It draws only while it moves and can be seen.
const still = matchMedia('(prefers-reduced-motion: reduce)');
const ORB = (() => {
  const make = (n) => {
    const golden = Math.PI * (3 - Math.sqrt(5)), points = [], edges = [];
    for (let i = 0; i < n; i++) {
      const y = 1 - 2 * (i + 0.5) / n, r = Math.sqrt(1 - y * y);
      points.push([Math.cos(golden * i) * r, y, Math.sin(golden * i) * r]);
    }
    const near = 18 / n; // joins every point to its nearest neighbours
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      const [a, b] = [points[i], points[j]];
      if ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2 < near) edges.push([i, j]);
    }
    return { points, edges };
  };
  return { small: make(46), large: make(170) };
})();

// spin: turns; swell: breathing size; wave: voice on the surface; ring: 0 sphere, 1 flat ring
const POSE = {
  idle: { spin: 0.05, swell: 0, wave: 0, ring: 0, light: 0.75 },
  listening: { spin: 0.12, swell: 0.03, wave: 0.24, ring: 0, light: 1 },
  thinking: { spin: 1.0, swell: -0.14, wave: 0.04, ring: 0.35, light: 0.9 },
  speaking: { spin: 0.3, swell: 0.06, wave: 0.13, ring: 0, light: 1 },
  working: { spin: 0.75, swell: 0, wave: 0, ring: 1, light: 1 },
  needs: { spin: 0, swell: 0.1, wave: 0, ring: 0, light: 1 },
  paused: { spin: 0, swell: -0.05, wave: 0, ring: 1, light: 0.55 },
  offline: { spin: 0, swell: -0.12, wave: 0, ring: 0, light: 0.35 },
};
const orbs = new Map();
let frame = 0, before = 0;

const orbHTML = (cls = '') => `<canvas class="orb ${cls}" aria-hidden="true"></canvas>`;

function loud(state, t) {
  if (state === 'listening') return 0.35 + 0.65 * Math.abs(Math.sin(t * 2.1) * Math.sin(t * 5.3 + 1));
  if (state === 'speaking') return 0.4 + 0.6 * Math.abs(Math.sin(t * 3.1) * Math.cos(t * 1.7));
  return 1;
}

function paint(canvas, o) {
  const size = canvas.clientWidth, dpr = Math.min(2, devicePixelRatio || 1);
  if (!size) return;
  if (canvas.width !== Math.round(size * dpr)) canvas.width = canvas.height = Math.round(size * dpr);
  const c = canvas.getContext('2d'), p = o.pose, t = o.time, R = size * 0.335 * (1 + p.swell), mid = size / 2;
  const { points, edges } = size > 90 ? ORB.large : ORB.small;
  c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, size, size);
  const color = getComputedStyle(canvas).color;
  c.fillStyle = c.strokeStyle = color;
  const core = c.createRadialGradient(mid, mid, 0, mid, mid, R * 1.25);
  core.addColorStop(0, color); core.addColorStop(1, 'transparent');
  c.globalAlpha = 0.2 * p.light; c.fillStyle = core; c.fillRect(0, 0, size, size); c.fillStyle = color;

  const cy = Math.cos(o.turn), sy = Math.sin(o.turn), tilt = 0.42 + p.ring * 0.72, cx = Math.cos(tilt), sx = Math.sin(tilt);
  const level = p.wave * loud(o.state, t);
  const at = points.map(([x, y, z], i) => {
    const flat = Math.hypot(x, z) || 1, out = 1 + p.ring * (1.12 / flat - 1);
    x *= out; z *= out; y *= 1 - p.ring * 0.88;
    const k = 1 + level * (Math.sin(t * 4.2 + y * 3.4) + Math.sin(x * 3 - t * 3.1 + z)) * 0.5;
    const X = (x * cy + z * sy) * k, Z = (z * cy - x * sy) * k, Y = y * k;
    const y2 = Y * cx - Z * sx, z2 = Y * sx + Z * cx, s = 3.4 / (3.4 - z2);
    return [mid + X * R * s, mid + y2 * R * s, z2, i];
  });
  const fine = Math.max(0.6, size / 190);
  c.lineWidth = fine * 0.8;
  [[-9, -0.1, 0.13], [-0.1, 0.5, 0.32], [0.5, 9, 0.62]].forEach(([from, to, alpha]) => {
    c.globalAlpha = alpha * p.light * (1 - p.ring * 0.65); c.beginPath();
    for (const [i, j] of edges) {
      const z = (at[i][2] + at[j][2]) / 2;
      if (z >= from && z < to) { c.moveTo(at[i][0], at[i][1]); c.lineTo(at[j][0], at[j][1]); }
    }
    c.stroke();
  });
  for (const [x, y, z] of at) {
    const d = Math.max(0, Math.min(1, (z + 1.1) / 2.2));
    c.globalAlpha = (0.22 + 0.78 * d) * p.light;
    c.beginPath(); c.arc(x, y, fine * (0.7 + 1.5 * d), 0, 7); c.fill();
  }
  if (o.state === 'working') { // a bright runner on the ring: work is going on
    for (let n = 0; n < 14; n++) {
      const a = t * 2.6 - n * 0.07, z = Math.sin(a) * 1.14, x = Math.cos(a) * 1.14, s = 3.4 / (3.4 - z * cx);
      c.globalAlpha = (1 - n / 14) ** 2; c.beginPath();
      c.arc(mid + x * R * s, mid - z * sx * R * s, fine * (2.6 - n * 0.12), 0, 7); c.fill();
    }
  }
  if (o.state === 'needs') { // one closed circle: it waits for you
    c.globalAlpha = 1; c.lineWidth = fine * 2.2; c.beginPath(); c.arc(mid, mid, size * 0.46, 0, 7); c.stroke();
  }
  c.globalAlpha = 1;
}

function tick(ms) {
  frame = 0;
  const dt = Math.min(0.05, (ms - before) / 1000); before = ms;
  let again = false;
  for (const [canvas, o] of orbs) {
    if (!canvas.isConnected) { orbs.delete(canvas); continue; }
    if (S.away && canvas.closest('#win')) continue; // its window is not on the screen
    const goal = POSE[o.state]; let far = 0;
    for (const k in goal) { const d = goal[k] - o.pose[k]; far = Math.max(far, Math.abs(d)); o.pose[k] += d * (1 - Math.exp(-dt * 7)); }
    o.time += dt; o.turn += dt * o.pose.spin * (o.state === 'idle' ? 0 : 1);
    paint(canvas, o);
    if (far > 0.004 || (goal.spin && o.state !== 'idle')) again = true;
  }
  if (again && !document.hidden) frame = requestAnimationFrame(tick);
}
function wake() { if (!frame) { before = performance.now(); frame = requestAnimationFrame(tick); } }

let last = { pose: { ...POSE.idle }, time: 0, turn: 0.5 };
function setOrbs(state, root = document) {
  root.querySelectorAll('canvas.orb').forEach((canvas) => {
    // A redrawn orb goes on from where the previous one was.
    if (!orbs.has(canvas)) orbs.set(canvas, { pose: { ...last.pose }, time: last.time, turn: last.turn, state });
    const o = orbs.get(canvas); o.state = state; last = o;
    if (still.matches) { o.pose = { ...POSE[state] }; o.time = 0.9; paint(canvas, o); }
  });
  if (!still.matches) wake();
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) wake(); });
addEventListener('resize', wake);
