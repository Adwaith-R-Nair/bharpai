// The opening film. Every light is one real minute of the month in the first case, the dark ones
// are the minutes the vendor flagged, and the helix further down is the real ledger. Nothing here
// decides or changes anything. Without WebGL, or with reduced motion, the page works without it.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).cinema = "3.0";

const cinema = { on: false, built: false, three: null, gl: null, eye: null, city: null, chain: null, mouse: [0, 0], lean: [0, 0], shot: null, seen: "", frame: 0,
  view: { x: -40, y: 58, z: 178, tx: 62, ty: -10, tz: -6, dark: 0, rise: 0, spent: 0, open: 0, glow: 1, travel: 0, helix: 0, near: 0, focus: 0 } };
const BLOCK = { wide: 60, row: 1.7, across: 74, down: 58 };

function canFilm() {
  if (still()) return false;
  try {
    // One context for the whole page, asked for once. If the browser says no, the page goes on without the film.
    cinema.context = $("sky").getContext("webgl2", { alpha: false, antialias: false, depth: true, stencil: false, failIfMajorPerformanceCaveat: true });
  } catch (err) {
    cinema.context = null;
  }
  return Boolean(cinema.context);
}

function prepareFilm() {
  // Runs before the data arrives, so the page does not jump when the story opens up.
  cinema.on = canFilm();
  document.documentElement.classList.toggle("film", cinema.on);
  for (const el of document.querySelectorAll("[data-film]")) el.hidden = !cinema.on;
}

const loadScript = (src) => new Promise((done, fail) => {
  const el = document.createElement("script");
  el.src = src;
  el.onload = done;
  el.onerror = () => fail(new Error(`${src} did not load`));
  document.head.append(el);
});

// ---------------------------------------------------------------- what the story says, from the case

function tellStory(c) {
  const spans = caseSpans(c).flagged;
  if (!spans.length) return null;
  const total = spanMs(spans);
  const [from, to] = [spans[0][0], spans[spans.length - 1][1]];
  const date = new Date(from);
  const month = Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1);
  const next = Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1);
  const oneDay = dayMonth(from) === dayMonth(to - 1);
  const minutes = Math.round((next - month) / MINUTE);
  const allowance = c.seconds.allowance;
  const over = c.seconds.broad - allowance;
  $("film-key").textContent = `Every light is one minute of ${monthName(month)}, ${group(minutes)} in all. Scroll to find the ones that went dark.`;
  $("film-when").textContent = oneDay ? `${part(from, { weekday: "long", day: "numeric", month: "long" })}, ${clock(from)} UTC` : periodName(c);
  $("film-flagged").dataset.value = String(total / MINUTE);
  $("film-flagged").textContent = group(c.numbers.broad_min);
  $("film-flagged-words").textContent = `minutes of trouble, by ${c.vendor_name}'s own status page.`;
  $("film-allowed").textContent = group(c.numbers.allowance_min);
  $("film-allowed-words").textContent = over > 0 ? `minutes are all its contract allows. The other ${minutesOf(over)} look like money back.` : "minutes are allowed by its contract. This outage fits inside them.";
  const logs = c.reasons.some((r) => r.code === "CUSTOMER_LOGS_REQUIRED");
  $("film-turn").textContent = logs ? "The contract also asks for your own logs." : upperFirst(OUTCOME_WORDS[c.outcome].toLowerCase());
  $("film-turn-words").textContent = logs ? "Without them, the agent will not claim. So show it when you were down." : verdictText(c, Date.now());
  return { spans, month, next, minutes, allowance: allowance * 1000 };
}

// ---------------------------------------------------------------- the city of minutes

function spotOf(shot, at) {
  // A calendar seen from the air: a block for each day, Monday on the left, a row for each hour.
  const minute = Math.floor((at - shot.month) / MINUTE);
  const lead = (new Date(shot.month).getUTCDay() + 6) % 7;
  const day = Math.floor(minute / 1440);
  const cell = day + lead;
  return [((cell % 7) - 3) * BLOCK.across + (minute % 60) - BLOCK.wide / 2, (Math.floor(cell / 7) - 2) * BLOCK.down + (Math.floor((minute % 1440) / 60) - 11.5) * BLOCK.row];
}

const LIGHT_VERT = `
attribute float seed; attribute float order; attribute float past;
uniform float uTime, uDark, uScale, uGlow;
varying float vLight; varying float vSeed;
void main() {
  vec4 at = modelViewMatrix * vec4(position, 1.0);
  float far = -at.z;
  float twinkle = 0.78 + 0.22 * sin(uTime * (0.4 + seed * 1.5) + seed * 40.0);
  float lit = mix(0.22, 1.0, past) * twinkle * (0.45 + 0.55 * fract(seed * 7.3));
  if (order >= 0.0) lit *= 1.0 - smoothstep(order - 0.03, order, uDark * 1.03);
  vLight = lit * uGlow * 1.7 * (1.0 - smoothstep(190.0, 470.0, far));
  vSeed = seed;
  gl_Position = projectionMatrix * at;
  gl_PointSize = clamp(uScale * (0.8 + 0.7 * seed) / far, 2.0, 44.0);
}`;
const LIGHT_FRAG = `
varying float vLight; varying float vSeed;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float core = smoothstep(0.42, 0.0, d);
  float halo = pow(max(0.0, 1.0 - d), 2.6) * 0.5;
  vec3 warm = vec3(1.0, 0.80, 0.55); vec3 cool = vec3(0.64, 0.76, 1.0);
  vec3 tone = mix(cool, warm, step(0.72, fract(vSeed * 13.7)));
  gl_FragColor = vec4(tone * (core + halo) * vLight, 1.0);
}`;
const TOWER_VERT = `
attribute float order; attribute float allowed;
uniform float uRise, uTime;
varying float vHigh; varying float vAllowed; varying float vFace; varying float vUp;
void main() {
  float up = smoothstep(order * 0.75, order * 0.75 + 0.25, uRise);
  float tall = up * (9.0 + 0.12 * sin(order * 30.0 + uTime));
  vec3 p = position * step(0.004, up); p.y = (p.y + 0.5) * max(tall, 0.001);
  vHigh = position.y + 0.5; vAllowed = allowed; vFace = abs(normal.x) * 0.35 + abs(normal.z) * 0.6 + abs(normal.y); vUp = up;
  gl_Position = projectionMatrix * modelViewMatrix * instanceMatrix * vec4(p, 1.0);
}`;
const TOWER_FRAG = `
uniform float uSpent;
varying float vHigh; varying float vAllowed; varying float vFace; varying float vUp;
void main() {
  vec3 blue = mix(vec3(0.04, 0.08, 0.34), vec3(0.52, 0.66, 1.0), vHigh * vHigh);
  vec3 gold = mix(vec3(0.34, 0.20, 0.02), vec3(1.0, 0.80, 0.30), vHigh);
  vec3 tone = mix(blue, gold, vAllowed * uSpent);
  gl_FragColor = vec4(tone * (0.45 + 0.75 * vFace) * vUp, 1.0);
}`;

function buildCity(shot) {
  const T = cinema.three;
  const city = new T.Group();
  const n = shot.minutes;
  const place = new Float32Array(n * 3);
  const seed = new Float32Array(n);
  const order = new Float32Array(n).fill(-1);
  const past = new Float32Array(n);
  const down = [];
  const now = Date.now();
  for (let i = 0; i < n; i += 1) {
    const at = shot.month + i * MINUTE;
    const [x, z] = spotOf(shot, at);
    place.set([x, 0, z], i * 3);
    // A fixed scatter, so the city looks the same on every visit.
    seed[i] = Math.abs(Math.sin(i * 12.9898) * 43758.5453) % 1;
    past[i] = at < now ? 1 : 0;
    if (shot.spans.some(([a, b]) => at + MINUTE > a && at < b)) down.push(i);
  }
  down.forEach((i, k) => { order[i] = (k + 1) / down.length; });
  const lights = new T.BufferGeometry();
  lights.setAttribute("position", new T.BufferAttribute(place, 3));
  lights.setAttribute("seed", new T.BufferAttribute(seed, 1));
  lights.setAttribute("order", new T.BufferAttribute(order, 1));
  lights.setAttribute("past", new T.BufferAttribute(past, 1));
  const lit = new T.ShaderMaterial({ vertexShader: LIGHT_VERT, fragmentShader: LIGHT_FRAG, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
    uniforms: { uTime: { value: 0 }, uDark: { value: 0 }, uScale: { value: 400 }, uGlow: { value: 1 } } });
  const points = new T.Points(lights, lit);
  points.frustumCulled = false;
  city.add(points);

  const box = new T.BoxGeometry(0.62, 1, 1.05);
  const allowed = Math.max(0, shot.allowance / MINUTE);
  box.setAttribute("order", new T.InstancedBufferAttribute(new Float32Array(down.map((_, k) => k / down.length)), 1));
  box.setAttribute("allowed", new T.InstancedBufferAttribute(new Float32Array(down.map((_, k) => (k < Math.ceil(allowed) ? 1 : 0))), 1));
  const stone = new T.ShaderMaterial({ vertexShader: TOWER_VERT, fragmentShader: TOWER_FRAG, uniforms: { uRise: { value: 0 }, uTime: { value: 0 }, uSpent: { value: 0 } } });
  const towers = new T.InstancedMesh(box, stone, down.length);
  const matrix = new T.Matrix4();
  down.forEach((i, k) => towers.setMatrixAt(k, matrix.makeTranslation(place[i * 3], 0, place[i * 3 + 2])));
  towers.frustumCulled = false;
  city.add(towers);

  // The date beside each block, as you would paint it on a street.
  for (let at = shot.month; at < shot.next; at += DAY) {
    const paint = document.createElement("canvas");
    paint.width = 128; paint.height = 96;
    const g = paint.getContext("2d", { willReadFrequently: true });
    g.font = "700 84px \"Anek Latin\", sans-serif";
    g.fillStyle = "#8FA4E8";
    g.textBaseline = "middle";
    g.fillText(String(new Date(at).getUTCDate()), 4, 52);
    const sign = new T.Mesh(new T.PlaneGeometry(12, 9), new T.MeshBasicMaterial({ map: new T.CanvasTexture(paint), transparent: true, opacity: 0.75, depthWrite: false }));
    const [x, z] = spotOf(shot, at);
    sign.rotation.x = -Math.PI / 2;
    sign.position.set(x + 6, 0, z - 7);
    city.add(sign);
  }
  const middle = down.reduce((sum, i) => [sum[0] + place[i * 3] / down.length, sum[1] + place[i * 3 + 2] / down.length], [0, 0]);
  const start = down.length ? [place[down[0] * 3], place[down[0] * 3 + 2]] : [0, 0];
  return { group: city, lit, stone, middle, start };
}

// ---------------------------------------------------------------- the ledger as one strand

const RUNG_VERT = `
attribute float seq; attribute float decision;
varying float vSeq; varying float vDecision; varying float vShade; varying float vFar;
void main() {
  vec4 at = modelViewMatrix * instanceMatrix * vec4(position, 1.0);
  vSeq = seq; vDecision = decision;
  vShade = 0.5 + 0.5 * normalize(mat3(modelViewMatrix) * mat3(instanceMatrix) * normal).y;
  vFar = -at.z;
  gl_Position = projectionMatrix * at;
}`;
const RUNG_FRAG = `
uniform float uBad, uChecked, uTime, uDim, uQuiet;
varying float vSeq; varying float vDecision; varying float vShade; varying float vFar;
void main() {
  // The same three states as the strip on the page: holds, broken here, no longer covered.
  vec3 tone = mix(vec3(0.20, 0.30, 0.95), mix(vec3(0.02, 0.36, 0.22), vec3(0.20, 0.92, 0.56), vDecision), uChecked);
  float dim = uDim * (1.0 - 0.78 * uQuiet);
  if (uBad > 0.5 && vSeq > uBad + 0.5) tone = vec3(0.03, 0.045, 0.13);
  if (uBad > 0.5 && abs(vSeq - uBad) < 0.5) { tone = vec3(1.0, 0.13, 0.08) * (1.25 + 0.35 * sin(uTime * 4.0)); dim = 1.0; }
  float near = 1.0 - smoothstep(40.0, 260.0, vFar);
  gl_FragColor = vec4(mix(vec3(0.0018, 0.003, 0.0103), tone * dim * (0.35 + 0.9 * vShade), near), 1.0);
  #include <colorspace_fragment>
}`;

function buildHelix(ledger) {
  const T = cinema.three;
  const group = new T.Group();
  const count = ledger.length;
  const gap = 0.9;
  const shared = { uBad: { value: 0 }, uChecked: { value: 0 }, uTime: { value: 0 }, uQuiet: { value: 0 } };
  const paint = (dim) => new T.ShaderMaterial({ vertexShader: RUNG_VERT, fragmentShader: RUNG_FRAG, uniforms: { ...shared, uDim: { value: dim } } });
  const facts = (each) => {
    const seq = new Float32Array(count * each);
    const decision = new Float32Array(count * each);
    for (let i = 0; i < count * each; i += 1) {
      seq[i] = Math.floor(i / each) + 1;
      decision[i] = ledger[Math.floor(i / each)].kind === "DECISION" ? 1 : 0;
    }
    return { seq, decision };
  };
  const build = (shape, each, dim) => {
    for (const [name, list] of Object.entries(facts(each))) shape.setAttribute(name, new T.InstancedBufferAttribute(list, 1));
    const mesh = new T.InstancedMesh(shape, paint(dim), count * each);
    mesh.frustumCulled = false;
    group.add(mesh);
    return mesh;
  };
  const bars = build(new T.BoxGeometry(1, 0.3, 0.3), 1, 0.4);
  const beads = build(new T.IcosahedronGeometry(0.62, 2), 2, 1);
  const at = new T.Object3D();
  ledger.forEach((r, i) => {
    const turn = i * 0.21;
    // How long the rung is comes from the receipt's own fingerprint.
    const reach = 6.5 + (parseInt(r.hash.slice(0, 2), 16) / 255) * 5;
    at.position.set((i - count / 2) * gap, 0, 0);
    at.rotation.set(turn, 0, Math.PI / 2);
    at.scale.set(reach * 2, 1, 1);
    at.updateMatrix();
    bars.setMatrixAt(i, at.matrix);
    for (const side of [0, 1]) {
      const sign = side ? -1 : 1;
      at.position.set((i - count / 2) * gap, Math.cos(turn) * reach * sign, Math.sin(turn) * reach * sign);
      at.scale.setScalar(r.kind === "DECISION" ? 1.35 : 0.8);
      at.updateMatrix();
      beads.setMatrixAt(i * 2 + side, at.matrix);
    }
  });
  group.visible = false;
  return { group, shared, count, gap };
}

function paintHelix(helix, seconds) {
  helix.shared.uBad.value = chain.broken ? chain.broken.seq : chain.result && !chain.result.ok ? chain.result.at || 1 : 0;
  helix.shared.uChecked.value = chain.result ? 1 : 0;
  helix.shared.uTime.value = seconds;
  // Beside the receipts the rest of the strand stays low, so the words read and the broken rung stands out.
  helix.shared.uQuiet.value = cinema.view.focus;
}

// ---------------------------------------------------------------- one frame

function sizeFilm() {
  const { gl, eye } = cinema;
  // Drawn a little larger than shown, which smooths the edges without asking more of the driver.
  gl.setPixelRatio(window.innerWidth < 700 ? Math.min(window.devicePixelRatio || 1, 1.75) : Math.max(1.4, Math.min(window.devicePixelRatio || 1, 1.75)));
  gl.setSize(window.innerWidth, window.innerHeight, false);
  eye.aspect = window.innerWidth / window.innerHeight;
  // A tall phone sees less to each side, so it stands further back.
  eye.fov = eye.aspect < 0.8 ? 66 : 44;
  eye.updateProjectionMatrix();
  if (cinema.city) cinema.city.lit.uniforms.uScale.value = gl.domElement.height * 1.75;
}

function paintFrame(time) {
  cinema.frame = requestAnimationFrame(paintFrame);
  const { view, gl, eye, city, stage, lean, mouse } = cinema;
  // Change a receipt and the camera flies to the rung that broke. Put it back and it lets go.
  view.focus += ((chain.broken && view.near ? 1 : 0) - view.focus) * 0.05;
  const strand = Math.max(view.helix, view.focus * 0.7);
  const shown = Math.max(view.glow * view.open, strand);
  const canvas = gl.domElement;
  canvas.style.opacity = String(Math.min(1, shown));
  canvas.style.visibility = shown > 0.01 ? "visible" : "hidden";
  if (shown <= 0.01 || document.hidden) return;
  const seconds = time / 1000;
  lean[0] += (mouse[0] - lean[0]) * 0.04;
  lean[1] += (mouse[1] - lean[1]) * 0.04;
  const helixTurn = strand > view.glow;
  city.group.visible = !helixTurn;
  if (cinema.chain) cinema.chain.group.visible = helixTurn;
  if (helixTurn && cinema.chain) {
    paintHelix(cinema.chain, seconds);
    const { count, gap, group } = cinema.chain;
    if (chain.broken) cinema.spot = (chain.broken.seq - 1 - count / 2) * gap;
    const along = (view.travel - 0.5) * (count - 60) * gap;
    const x = along + ((cinema.spot ?? along) + 3.5 - along) * view.focus;
    group.rotation.x = seconds * 0.06;
    const close = view.focus * 9;
    eye.position.set(x - 26 + close + lean[0] * 3, 9 - lean[1] * 3, 30 - close);
    eye.lookAt(x + 12 - close * 1.4, view.focus * 3, 0);
  } else {
    city.lit.uniforms.uTime.value = seconds;
    city.lit.uniforms.uDark.value = view.dark;
    city.stone.uniforms.uTime.value = seconds;
    city.stone.uniforms.uRise.value = view.rise;
    city.stone.uniforms.uSpent.value = view.spent;
    const reach = Math.max(4, view.y) * 0.12;
    eye.position.set(view.x + lean[0] * reach + Math.sin(seconds * 0.12) * reach * 0.5, view.y - lean[1] * reach * 0.5, view.z);
    eye.lookAt(view.tx + lean[0] * reach * 0.2, view.ty, view.tz);
  }
  gl.render(stage, eye);
}

// ---------------------------------------------------------------- scroll drives the camera

function direct(gsap, ScrollTrigger) {
  const { view, city } = cinema;
  const [mx, mz] = city.middle;
  const [sx, sz] = city.start;
  const tall = window.innerWidth < 700;
  const flagged = $("film-flagged");
  const full = Number(flagged.dataset.value);
  const final = flagged.textContent;
  gsap.to(view, { open: 1, duration: 2.6, ease: "power2.out" });
  const film = gsap.timeline({ defaults: { ease: "power1.inOut" }, scrollTrigger: { trigger: "#film", start: "top top", end: "bottom bottom", scrub: 1.1 } });
  film.to(view, { x: mx - 6, y: 34, z: mz + 27, tx: mx - (tall ? 0 : 13), ty: 0, tz: mz - 5, duration: 1 }, 0)
    .to(view, { dark: 1, duration: 0.55, ease: "none" }, 0.72)
    .to(view, { x: sx + 46, y: 24, z: sz + 4, tx: sx + 8, ty: 4, tz: sz, duration: 0.5, ease: "power1.in" }, 1.35)
    .to(view, { x: sx + 13, y: 14.5, z: sz - 21, tx: sx + (tall ? 3 : 8.5), ty: 4.5, tz: sz + 2, duration: 0.6, ease: "power1.out" }, 1.85)
    .to(view, { rise: 1, duration: 0.8, ease: "none" }, 1.4)
    .to(view, { spent: 1, duration: 0.25 }, 2.2)
    .to(view, { x: sx + 40, y: 44, z: sz + 2, duration: 0.5, ease: "power1.in" }, 2.6)
    .to(view, { x: mx - (tall ? 0 : 22), y: 70, z: mz + 30, tx: mx - (tall ? 0 : 22), ty: 0, tz: mz, duration: 0.55, ease: "power1.out" }, 3.1)
    .to(view, { glow: 0.16, duration: 0.3 }, 3.65);
  // The count runs with your scroll and ends on the exact figure from the case.
  ScrollTrigger.create({ trigger: "#film-one", start: "top 70%", end: "top 10%", scrub: true,
    onUpdate: (self) => { flagged.textContent = self.progress > 0.985 ? final : group((full * self.progress).toFixed(1)); }, onLeave: () => { flagged.textContent = final; } });
  for (const el of document.querySelectorAll(".chapter-words")) {
    gsap.fromTo(el, { autoAlpha: 0, y: 60 }, { autoAlpha: 1, y: 0, ease: "power2.out", scrollTrigger: { trigger: el.parentElement, start: "top 55%", end: "top 12%", scrub: true } });
    gsap.to(el, { autoAlpha: 0, y: -60, ease: "power2.in", immediateRender: false, scrollTrigger: { trigger: el.parentElement, start: "bottom 72%", end: "bottom 38%", scrub: true } });
  }
  gsap.to(".hero-words", { autoAlpha: 0, y: -80, ease: "power1.in", scrollTrigger: { trigger: "#top", start: "15% top", end: "75% top", scrub: true } });
  gsap.to(view, { glow: 0, ease: "none", immediateRender: false, scrollTrigger: { trigger: "#board-section", start: "top 80%", end: "top 15%", scrub: true } });

  if (cinema.chain) {
    gsap.fromTo(view, { helix: 0 }, { helix: 1, ease: "none", scrollTrigger: { trigger: "#strand", start: "top 55%", end: "top 5%", scrub: true } });
    gsap.fromTo(view, { travel: 0 }, { travel: 1, ease: "none", scrollTrigger: { trigger: "#strand", start: "top bottom", end: "bottom bottom", scrub: 1.1 } });
    gsap.to(view, { helix: 0.13, ease: "none", immediateRender: false, scrollTrigger: { trigger: "#receipts", start: "top 90%", end: "top 35%", scrub: true } });
    gsap.to(view, { helix: 0, ease: "none", immediateRender: false, scrollTrigger: { trigger: "#receipts", start: "bottom 80%", end: "bottom 30%", scrub: true } });
  }
  if (cinema.chain) ScrollTrigger.create({ trigger: "#receipts", start: "top 80%", end: "bottom 20%", onToggle: (self) => { view.near = self.isActive ? 1 : 0; } });
  gsap.fromTo(".how-steps li", { opacity: 0.18, y: 40 }, { opacity: 1, y: 0, stagger: 0.5, ease: "power2.out", scrollTrigger: { trigger: ".how-steps", start: "top 85%", end: "top 35%", scrub: true } });

  // The parts below grow when a case opens or a list unfolds, so the marks are measured again.
  let height = document.body.scrollHeight;
  let timer = 0;
  new ResizeObserver(() => {
    if (Math.abs(document.body.scrollHeight - height) < 4) return;
    height = document.body.scrollHeight;
    clearTimeout(timer);
    timer = setTimeout(() => ScrollTrigger.refresh(), 200);
  }).observe(document.body);
}

function stopFilm() {
  // Whatever went wrong, the page underneath stays whole.
  cancelAnimationFrame(cinema.frame);
  cinema.on = false;
  if (globalThis.ScrollTrigger) {
    for (const one of globalThis.ScrollTrigger.getAll()) one.kill();
    globalThis.gsap.set(".hero-words, .chapter-words, .how-steps li", { clearProps: "all" });
  }
  document.documentElement.classList.remove("film");
  for (const el of document.querySelectorAll("[data-film]")) el.hidden = true;
}

async function startFilm() {
  if (!cinema.on) return;
  try {
    const c = first.c;
    const shot = c && tellStory(c);
    if (!shot) { stopFilm(); return; }
    const v = `?v=${document.documentElement.dataset.version}`;
    const [three] = await Promise.all([import("./vendor/three.module.min.js"), loadScript(`vendor/gsap.min.js${v}`).then(() => loadScript(`vendor/ScrollTrigger.min.js${v}`))]);
    cinema.three = three;
    const { gsap, ScrollTrigger } = globalThis;
    gsap.registerPlugin(ScrollTrigger);
    cinema.gl = new three.WebGLRenderer({ canvas: $("sky"), context: cinema.context, antialias: false, alpha: false });
    cinema.gl.setClearColor(0x060a1a, 1);
    cinema.eye = new three.PerspectiveCamera(44, 1, 0.5, 900);
    cinema.stage = new three.Scene();
    cinema.city = buildCity(shot);
    cinema.stage.add(cinema.city.group);
    if (state.data.ledger.length > 80) {
      cinema.chain = buildHelix(state.data.ledger);
      cinema.stage.add(cinema.chain.group);
      $("strand-count").textContent = `${group(state.data.ledger.length)} receipts, one strand.`;
    } else $("strand").hidden = true;
    sizeFilm();
    window.addEventListener("resize", sizeFilm);
    window.addEventListener("pointermove", (event) => { cinema.mouse = [(event.clientX / window.innerWidth) * 2 - 1, (event.clientY / window.innerHeight) * 2 - 1]; }, { passive: true });
    // A busy graphics card can drop the scene for a moment. It comes back by itself, so wait for it.
    let gone = 0;
    $("sky").addEventListener("webglcontextlost", () => { clearTimeout(gone); gone = setTimeout(stopFilm, 12000); });
    $("sky").addEventListener("webglcontextrestored", () => clearTimeout(gone));
    direct(gsap, ScrollTrigger);
    cinema.frame = requestAnimationFrame(paintFrame);
    document.documentElement.classList.add("rolling");
  } catch (err) {
    console.warn("The opening film did not start:", err);
    stopFilm();
  }
}

prepareFilm();
