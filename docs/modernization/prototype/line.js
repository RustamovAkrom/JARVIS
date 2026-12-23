// The JARVIS line. Flat when nothing happens; its shape shows the state.
// It redraws only while it moves and is visible.
const still = matchMedia('(prefers-reduced-motion: reduce)');
const lines = new Set();
let frame = 0;

function lineHTML(big) {
  return `<svg class="line${big ? ' big' : ''}" aria-hidden="true" preserveAspectRatio="none">${'<path/>'.repeat(big ? 3 : 1)}</svg>`;
}

function shape(state, x, t, strand) {
  // x: 0..1 along the line, result -1..1
  const edge = Math.sin(Math.PI * x);
  if (state === 'listening') {
    const loud = 0.45 + 0.35 * Math.sin(t * 2.3) + 0.2 * Math.sin(t * 5.1);
    return edge ** 2 * loud * Math.sin(x * (26 + strand * 7) - t * (7 - strand)) * (1 - strand * 0.28);
  }
  if (state === 'speaking') {
    const loud = 0.6 + 0.3 * Math.sin(t * 3.7) * Math.sin(t * 1.3);
    return edge ** 1.5 * loud * Math.sin(x * (9 + strand * 2.5) - t * (3.4 + strand * 0.6)) * (1 - strand * 0.25);
  }
  if (state === 'thinking' || state === 'working') {
    const at = (t * (state === 'thinking' ? 0.55 : 0.3) + strand * 0.08) % 1.3 - 0.15;
    return -Math.exp(-(((x - at) / 0.045) ** 2)) * (0.8 - strand * 0.25);
  }
  if (state === 'needs') return -Math.exp(-(((x - 0.5) / 0.02) ** 2)) * (strand ? 0 : 0.9);
  return 0;
}

function drawLine(svg, t) {
  const w = svg.clientWidth, h = svg.clientHeight;
  if (!w) return;
  const n = Math.min(240, Math.max(40, Math.round(w / 4)));
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  [...svg.children].forEach((path, strand) => {
    let d = '';
    for (let i = 0; i <= n; i++) {
      const y = h / 2 + shape(svg.dataset.state, i / n, t, strand) * (h / 2 - 2);
      d += `${i ? 'L' : 'M'}${(w * i / n).toFixed(1)} ${y.toFixed(1)}`;
    }
    path.setAttribute('d', d);
  });
}

const moving = (state) => !still.matches && !['idle', 'needs', 'offline', undefined].includes(state);

function tick(ms) {
  frame = 0;
  let again = false;
  for (const svg of lines) {
    if (!svg.isConnected) { lines.delete(svg); continue; }
    if (moving(svg.dataset.state)) { drawLine(svg, ms / 1000); again = true; }
  }
  if (again && !document.hidden) frame = requestAnimationFrame(tick);
}

function setLines(state, root = document) {
  root.querySelectorAll('svg.line').forEach((svg) => {
    lines.add(svg);
    svg.dataset.state = svg.dataset.fixed || state;
    drawLine(svg, 0.8);
  });
  if (!frame) frame = requestAnimationFrame(tick);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && !frame) frame = requestAnimationFrame(tick); });
addEventListener('resize', () => lines.forEach((svg) => drawLine(svg, 0.8)));
