// JULI Memory page: the ring graph (st.components.v2). Python sends an SVG element tree
// ({tag, attrs, children, text}); this file only turns it into DOM nodes with
// createElementNS / setAttribute / textContent (record text never becomes markup) and
// reports the node the user chose. Nothing is loaded from the network, no timers.

const NS = "http://www.w3.org/2000/svg";

function build(node) {
  const element = document.createElementNS(NS, node.tag);
  const attrs = node.attrs || {};
  for (const name of Object.keys(attrs)) {
    if (name === "xmlns") continue;  // implied by createElementNS
    element.setAttribute(name, attrs[name]);
  }
  if (typeof node.text === "string") element.textContent = node.text;
  for (const child of node.children || []) element.appendChild(build(child));
  return element;
}

function nodeOf(target) {
  const item = target && target.closest ? target.closest("[data-node]") : null;
  return item && item.getAttribute("role") === "button" ? item : null;
}

function light(root, id) {
  root.classList.toggle("hovering", Boolean(id));
  root.querySelectorAll(".re, .rl").forEach((line) => {
    const hot = Boolean(id) && (line.getAttribute("data-src") === id ||
                                line.getAttribute("data-dst") === id);
    line.classList.toggle("hot", hot);
  });
}

function wire(root) {
  const choose = (item) => {
    if (item && root.__trigger) root.__trigger("select", item.getAttribute("data-node"));
  };
  root.addEventListener("click", (event) => choose(nodeOf(event.target)));
  root.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const item = nodeOf(event.target);
    if (!item) return;
    event.preventDefault();
    choose(item);
  });
  root.addEventListener("mouseover", (event) => {
    const item = nodeOf(event.target);
    light(root, item ? item.getAttribute("data-node") : null);
  });
  root.addEventListener("mouseleave", () => light(root, null));
  root.addEventListener("focusin", (event) => {
    const item = nodeOf(event.target);
    light(root, item ? item.getAttribute("data-node") : null);
  });
  root.addEventListener("focusout", () => light(root, null));
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const root = parentElement.querySelector(".mr-root");
  if (!root) return;
  if (!root.__wired) {
    wire(root);
    root.__wired = true;
  }
  root.__trigger = setTriggerValue;
  if (!data || !data.tree || root.__key === data.key) return;
  // Keep the keyboard focus on the same card across a redraw (a choice redraws the tree).
  const focused = nodeOf(root.getRootNode().activeElement || null);
  const focusId = focused ? focused.getAttribute("data-node") : null;
  root.__key = data.key;
  root.replaceChildren(build(data.tree));
  light(root, null);
  if (focusId) {
    const again = root.querySelector('[data-node="' + CSS.escape(focusId) + '"]');
    if (again) again.focus();
  }
}
