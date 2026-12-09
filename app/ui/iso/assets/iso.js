// JULI monitoring scene (st.components.v2). Streamlit inserts the skeleton HTML once and
// calls this function again with new `data` on every refresh (same parentElement), so the
// scene is set up once and later calls only move attributes. Texts are set with
// textContent only. Nothing is loaded from the network.
//
// All motion (flicker, breathing, the recall cube, the network dots and the 0.8 s moves to
// new values) runs from ONE timer at a low frame rate (`data.fps`, 4 a second). CSS
// animations would make the desktop window (Qt WebEngine) draw 60 frames a second, and
// every frame there costs CPU; attributes are written only when their text changes, so a
// frame without a change is not drawn. Motion pauses while the window is hidden,
// minimized or without focus (the data still update).
// Phases come from the wall clock, so after a remount everything continues where it was.

function reducedMotion(data) {
  return Boolean(data && data.reduce) ||
    (typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches);
}

function parsePoints(text) {
  return (text || "").trim().split(/[\s,]+/).filter(Boolean).map(Number);
}

function formatPoints(values) {
  const out = [];
  for (let i = 0; i + 1 < values.length; i += 2) {
    out.push(values[i].toFixed(1) + "," + values[i + 1].toFixed(1));
  }
  return out.join(" ");
}

function readTranslate(el) {
  const m = /translate\(\s*([-\d.]+)[\s,]+([-\d.]+)\s*\)/.exec(el.getAttribute("transform") || "");
  return m ? [Number(m[1]), Number(m[2])] : [0, 0];
}

function translate(xy) {
  return "translate(" + xy[0].toFixed(1) + " " + xy[1].toFixed(1) + ")";
}

// Write an attribute only when its text changes: an unchanged frame is then not drawn at all.
function setAttr(el, name, value) {
  if (el.getAttribute(name) !== value) el.setAttribute(name, value);
}

function mix(a, b, k) {
  return a + (b - a) * k;
}

// 0 -> 1 -> 0 over one period, smooth at both ends (like CSS ease-in-out between keyframes)
function wave(p) {
  return 0.5 - 0.5 * Math.cos(2 * Math.PI * p);
}

function phaseOf(el, seconds) {
  const period = Number(el.dataset.period) || 1;
  const offset = Number(el.dataset.offset) || 0;
  return ((((seconds - offset) % period) + period) % period) / period;
}

// The recall cube: rests hidden, appears, rises out of the cube, comes back, fades.
function ease(s) {
  return 0.5 - 0.5 * Math.cos(Math.PI * Math.min(1, Math.max(0, s)));
}

function recallFrame(p) {
  if (p < 0.55) return { k: 0, opacity: 0 };
  if (p < 0.62) return { k: 0, opacity: (p - 0.55) / 0.07 };
  if (p < 0.75) return { k: ease((p - 0.62) / 0.13), opacity: 1 };
  if (p < 0.92) return { k: 1 - ease((p - 0.75) / 0.17), opacity: 1 };
  return { k: 0, opacity: 1 - (p - 0.92) / 0.08 };
}

const MOTION = {
  flicker(el, p) {
    const value = el.classList.contains("lit") ? mix(0.35, 0.85, wave(p)).toFixed(2) : "";
    if (el.style.fillOpacity !== value) el.style.fillOpacity = value;
  },
  breathe(el, p) {
    setAttr(el, "transform", "translate(0 " + (-6 * wave(p)).toFixed(1) + ")");
  },
  recall(el, p) {
    const f = recallFrame(p);
    const k = f.k;
    setAttr(el, "transform", "translate(" + (26 * k).toFixed(1) + " " + (-34 * k).toFixed(1) + ")");
    setAttr(el, "opacity", f.opacity.toFixed(2));
  },
};

function mount(root) {
  const scene = {
    root,
    moving: Array.from(root.querySelectorAll("[data-motion]")),
    tweens: new Map(), // element -> {attr: {from, to}}
    tweenStart: 0,
    tweenMs: 800,
    flow: { dots: 0, speed: 0, target: 0, moving: false, phase: 0 },
    fps: 4,
    still: false,
    minimized: false, // the desktop window says so (app/desktop/shell_webview.py)
    blurred: typeof document.hasFocus === "function" ? !document.hasFocus() : false,
    timer: 0,
    last: 0,
  };
  const path = root.querySelector("#net-path");
  scene.path = path;
  scene.pathLength = path ? path.getTotalLength() : 0;
  scene.dots = Array.from(root.querySelectorAll(".dot"));
  // Pause while nobody looks: a hidden tab, a minimized window, a window without focus.
  document.addEventListener("visibilitychange", () => schedule(scene));
  window.addEventListener("juli-window", (event) => {
    scene.minimized = event.detail === "minimized";
    schedule(scene);
  });
  window.addEventListener("blur", () => { scene.blurred = true; schedule(scene); });
  window.addEventListener("focus", () => { scene.blurred = false; schedule(scene); });
  return scene;
}

function byId(root, id) {
  return root.querySelector("#" + CSS.escape(id));
}

function applyState(scene, data) {
  const root = scene.root;
  scene.still = reducedMotion(data);
  scene.fps = Math.max(1, Math.min(30, Number(data.fps) || 4));
  scene.tweenMs = Math.max(0, Number(data.duration || 0.8) * 1000);
  root.classList.toggle("still", scene.still);

  for (const [id, value] of Object.entries(data.texts || {})) {
    const el = byId(root, id);
    if (el && el.textContent !== value) el.textContent = value;
  }
  for (const [id, label] of Object.entries(data.labels || {})) {
    const el = byId(root, id);
    if (el) el.setAttribute("aria-label", label);
  }
  for (const [id, items] of Object.entries(data.lists || {})) {
    const el = byId(root, id);
    if (!el) continue;
    const now = Array.from(el.children).map((li) => li.textContent);
    if (now.length === items.length && now.every((text, i) => text === items[i])) continue;
    el.replaceChildren(...items.map((text) => {
      const li = document.createElement("li");
      li.textContent = text;
      return li;
    }));
  }
  for (const [id, flags] of Object.entries(data.classes || {})) {
    const el = byId(root, id);
    if (!el) continue;
    for (const [name, on] of Object.entries(flags)) el.classList.toggle(name, Boolean(on));
  }

  // Attributes: numbers and point lists are tweened, strings are set at once.
  const pending = new Map();
  for (const [id, attrs] of Object.entries(data.attrs || {})) {
    const el = byId(root, id);
    if (!el) continue;
    for (const [name, target] of Object.entries(attrs)) {
      if (typeof target === "string") {
        if (el.getAttribute(name) !== target) el.setAttribute(name, target);
        continue;
      }
      let from;
      if (name === "translate") from = readTranslate(el);
      else if (name === "points") from = parsePoints(el.getAttribute("points"));
      else from = Number(el.getAttribute(name) || 0);
      const to = Array.isArray(target) ? target.map(Number) : Number(target);
      const entry = pending.get(el) || {};
      entry[name] = { from, to };
      pending.set(el, entry);
    }
  }
  scene.tweens = pending;
  scene.tweenStart = performance.now();
  if (scene.still || !scene.ready || scene.tweenMs === 0) {
    setTweens(scene, 1);
    scene.tweens = new Map();
  }
  scene.ready = true;

  const flow = data.flow || {};
  scene.flow.dots = Math.min(scene.dots.length, Number(flow.dots) || 0);
  scene.flow.target = Number(flow.speed) || 0;
  scene.flow.moving = Boolean(flow.moving) && scene.flow.target > 0;
  if (!scene.flow.moving) scene.flow.speed = 0;

  if (scene.still) drawStill(scene);
  else frame(scene, performance.now());
  schedule(scene);
}

function setTweens(scene, k) {
  for (const [el, attrs] of scene.tweens) {
    for (const [name, { from, to }] of Object.entries(attrs)) {
      if (name === "translate") {
        setAttr(el, "transform", translate([mix(from[0], to[0], k), mix(from[1], to[1], k)]));
      } else if (Array.isArray(to)) {
        const now = to.map((v, i) => (from.length === to.length ? mix(from[i], v, k) : v));
        setAttr(el, name, formatPoints(now));
      } else {
        setAttr(el, name, String(Math.round(mix(from, to, k) * 1000) / 1000));
      }
    }
  }
}

function placeDots(scene) {
  const { flow, dots, path, pathLength } = scene;
  if (!path || !pathLength) return;
  dots.forEach((dot, i) => {
    if (i >= flow.dots) {
      setAttr(dot, "opacity", "0");
      return;
    }
    const along = (((flow.phase + (i * pathLength) / flow.dots) % pathLength) + pathLength) % pathLength;
    const p = path.getPointAtLength(along);
    setAttr(dot, "cx", p.x.toFixed(1));
    setAttr(dot, "cy", p.y.toFixed(1));
    setAttr(dot, "opacity", flow.moving ? "0.95" : "0.5");
  });
}

// Reduced motion: the state only, nothing moves (lit cells steady, plates at rest).
function drawStill(scene) {
  for (const el of scene.moving) {
    el.style.fillOpacity = "";
    if (el.dataset.motion === "breathe") el.removeAttribute("transform");
    if (el.dataset.motion === "recall") setAttr(el, "opacity", "0");
  }
  placeDots(scene);
}

// One frame of everything that moves.
function frame(scene, now) {
  const dt = scene.last ? Math.min(1000, now - scene.last) : 0;
  scene.last = now;
  if (scene.tweens.size) {
    const t = Math.min(1, (now - scene.tweenStart) / scene.tweenMs);
    setTweens(scene, 1 - Math.pow(1 - t, 3)); // ease-out
    if (t >= 1) scene.tweens = new Map();
  }
  const seconds = Date.now() / 1000;
  for (const el of scene.moving) MOTION[el.dataset.motion](el, phaseOf(el, seconds));
  const flow = scene.flow;
  if (flow.moving) {
    flow.speed += (flow.target - flow.speed) * Math.min(1, dt / 800); // no jumps
    flow.phase = (flow.phase + (flow.speed * dt) / 1000) % (scene.pathLength || 1);
  }
  placeDots(scene);
}

function paused(scene) {
  return document.hidden || scene.minimized || scene.blurred;
}

function schedule(scene) {
  clearTimeout(scene.timer);
  scene.timer = 0;
  if (scene.still || paused(scene) || !scene.root.isConnected) return;
  const tick = () => {
    if (!scene.root.isConnected) return; // the page was left: stop for good
    if (paused(scene)) return; // resumed by visibilitychange / focus / "restored"
    frame(scene, performance.now());
    scene.timer = setTimeout(tick, 1000 / scene.fps);
  };
  scene.last = performance.now();
  scene.timer = setTimeout(tick, 1000 / scene.fps);
}

export default function (component) {
  const { data, parentElement } = component;
  const root = parentElement.querySelector(".iso-root");
  if (!root) return;
  if (!root.__juliScene) root.__juliScene = mount(root);
  applyState(root.__juliScene, data || {});
  // No cleanup function on purpose: Streamlit runs a returned cleanup when a newer data
  // update overtakes this call, which would tear down a scene that is still on screen.
  // The timer stops by itself when the scene leaves the document.
}
