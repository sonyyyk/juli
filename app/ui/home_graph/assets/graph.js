// JULI home memory graph (st.components.v2). Streamlit inserts the skeleton once and calls
// this function again with new `data` on every refresh (same parentElement): the graph is
// set up once, later calls only move and fill the slots, so the breathing never restarts.
// Texts are set with textContent only. Nothing is loaded from the network.
//
// The only motion is the dot of the J breathing, from ONE timer at a low frame rate
// (`data.fps`): CSS animations would make the desktop window (Qt WebEngine) draw 60 frames
// a second. The phase comes from the wall clock; the timer pauses while the window is
// hidden, minimized or without focus. prefers-reduced-motion (or data.reduce): no breathing.
//
// The page's refresh is driven from here too: every `data.refresh` seconds the graph asks
// Python for new data (trigger "tick", which reruns only its fragment), and only while the
// page is seen. Hidden or minimized: no refresh at all; back again: one refresh at once.
// The same data also set the header logo (alert mark) and the chat panel's status line,
// so one refresh every 10 s does all three.

function reducedMotion(data) {
  return Boolean(data && data.reduce) ||
    (typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches);
}

function setText(node, text) {
  if (node && node.textContent !== text) node.textContent = text;
}

function setAttr(node, name, value) {
  const text = String(value);
  if (node && node.getAttribute(name) !== text) node.setAttribute(name, text);
}

function mount(root) {
  const graph = {
    root, data: {}, timer: null, paused: false, trigger: null,
    cards: [...root.querySelectorAll(".hg-card")],
    branches: [...root.querySelectorAll(".hg-branch")],
    ends: [...root.querySelectorAll(".hg-end")],
    hints: [...root.querySelectorAll(".hg-hint")],
    dot: root.querySelector(".hg-dot"), halo: root.querySelector(".hg-halo"),
  };
  const open = (card) => {
    const incident = card.dataset.incident;
    if (incident && graph.trigger) graph.trigger("open_case", incident);
  };
  graph.cards.forEach((card) => {
    card.addEventListener("click", () => open(card));
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(card); }
    });
  });
  const more = root.querySelector(".hg-more");
  if (more) more.addEventListener("click", () => graph.trigger && graph.trigger("go", "monitoring"));
  graph.hidden = false;      // not seen: hidden tab or minimized window (no refresh, no motion)
  graph.blurred = false;     // seen but without focus (refresh goes on, no motion)
  const update = () => {
    graph.paused = graph.hidden || graph.blurred;
    if (!graph.paused) schedule(graph);
    refreshWhenSeen(graph);
  };
  document.addEventListener("visibilitychange", () => { graph.hidden = document.hidden; update(); });
  window.addEventListener("juli-window", (event) => {
    graph.hidden = event.detail === "minimized"; update();
  });
  window.addEventListener("blur", () => { graph.blurred = true; update(); });
  window.addEventListener("focus", () => { graph.blurred = false; update(); });
  graph.due = Date.now() + 1000 * (graph.data.refresh || 10);
  graph.refresher = setTimeout(() => refreshTick(graph), 1000);
  return graph;
}

function askForData(graph) {
  graph.due = Date.now() + 1000 * (graph.data.refresh || 10);
  graph.missed = false;
  if (graph.trigger) graph.trigger("tick", Date.now());
}

function refreshTick(graph) {
  graph.refresher = null;
  if (!graph.root.isConnected) return;
  if (graph.hidden) {
    if (Date.now() >= graph.due) graph.missed = true;   // remember: refresh on return
    return;  // no timer while hidden; refreshWhenSeen starts it again
  }
  if (Date.now() >= graph.due) askForData(graph);
  graph.refresher = setTimeout(() => refreshTick(graph), 1000);
}

function refreshWhenSeen(graph) {
  if (graph.hidden) {
    if (Date.now() >= graph.due) graph.missed = true;
    return;
  }
  if (graph.missed || Date.now() >= graph.due) askForData(graph);  // one refresh at once
  if (!graph.refresher) graph.refresher = setTimeout(() => refreshTick(graph), 1000);
}

function setHeader(data) {
  // The header logo and the status line are plain page elements outside this component;
  // they are drawn by Python on a full run and only updated here between full runs.
  const logo = data.logo || {};
  const img = document.querySelector("img.juli-logo");
  if (img && logo.src && img.getAttribute("src") !== logo.src) {
    img.setAttribute("src", logo.src);
    img.setAttribute("alt", logo.title || "JULI");
    img.setAttribute("title", logo.title || "JULI");
  }
  const watch = data.watch || {};
  const line = document.querySelector(".home-watch");
  if (line && typeof watch.text === "string") {
    setText(line.querySelector(".home-watch-text"), watch.text);
    const dot = line.querySelector(".home-dot");
    if (dot) dot.classList.toggle("off", !watch.fresh);
  }
}

// The breath is quantized to a few steps: an attribute is written only when its step
// changes, so most timer ticks draw nothing (every drawn frame costs CPU without a GPU).
const STEPS = 6;

function breathe(graph, now) {
  const period = (graph.data.period || 4) * 1000;
  const phase = (Math.sin((now % period) / period * 2 * Math.PI) + 1) / 2;
  const step = Math.round(phase * STEPS) / STEPS;
  if (step === graph.step) return;
  graph.step = step;
  setAttr(graph.dot, "r", (26 + 2 * step).toFixed(2));
  setAttr(graph.halo, "r", (28 + 10 * step).toFixed(2));
  setAttr(graph.halo, "opacity", (0.05 + 0.12 * step).toFixed(3));
}

function schedule(graph) {
  if (graph.timer || graph.paused || reducedMotion(graph.data)) return;
  const tick = () => {
    graph.timer = null;
    if (!graph.root.isConnected || graph.paused || reducedMotion(graph.data)) return;
    breathe(graph, Date.now());
    graph.timer = setTimeout(tick, 1000 / (graph.data.fps || 8));
  };
  graph.timer = setTimeout(tick, 0);
}

function applyState(graph, data) {
  graph.data = data;
  const cards = data.cards || [];
  graph.cards.forEach((node, i) => {
    const card = cards[i];
    const branch = graph.branches[i], end = graph.ends[i];
    if (!card) {
      node.hidden = true;
      setAttr(branch, "d", "");
      setAttr(end, "r", 0);
      return;
    }
    node.hidden = false;
    node.className = "hg-card " + card.style + (card.selected ? " selected" : "") +
      (card.dimmed ? " dimmed" : "") + (card.incident ? "" : " static");
    node.dataset.incident = card.incident || "";
    node.style.left = card.left + "%";
    node.style.top = card.top + "%";
    node.style.transform = "translateY(-50%) rotate(" + card.angle + "deg)";
    setText(node.querySelector(".hg-mk"), card.mark || "");
    setText(node.querySelector(".hg-count"), card.count || "");
    setText(node.querySelector(".hg-text"), card.statement || "");
    setAttr(node, "title", card.statement || "");  // the whole text, if a very long one is cut
    setText(node.querySelector(".hg-cap"), card.caption || "");
    node.setAttribute("aria-label", (card.statement || "") + ". " + (card.caption || ""));
    const kind = card.branch + (card.dimmed ? " dim" : "");
    setAttr(branch, "class", "hg-branch " + kind);
    setAttr(branch, "d", card.path);
    setAttr(end, "class", "hg-end " + card.branch);
    setAttr(end, "cx", card.end[0]);
    setAttr(end, "cy", card.end[1]);
    setAttr(end, "r", 4);
  });
  const hints = data.hints || [];
  graph.hints.forEach((node, i) => {
    node.hidden = !hints[i];
    setText(node, hints[i] || "");
  });
  (data.strip || []).forEach((item) => {
    const node = graph.root.querySelector("#hg-v-" + item.name);
    if (!node) return;
    node.classList.toggle("hot", Boolean(item.hot));
    setText(node.querySelector(".hg-value"), item.text);
  });
  graph.root.classList.toggle("alert", Boolean(data.alert));
  setHeader(data);
  if (reducedMotion(data)) {
    setAttr(graph.dot, "r", 26);
    setAttr(graph.halo, "opacity", 0);
  } else {
    schedule(graph);
  }
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const root = parentElement.querySelector(".hg-root");
  if (!root) return;
  if (!root.__juliGraph) root.__juliGraph = mount(root);
  root.__juliGraph.trigger = setTriggerValue;
  applyState(root.__juliGraph, data || {});
  // No cleanup function on purpose (as in the monitoring scene): a cleanup would tear down
  // a graph that is still on screen when a newer update overtakes this call.
}
