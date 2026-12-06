// Small DOM and formatting helpers shared by the player and host pages.

/** Create an element. attrs: class, text, style (object), on<event> handlers, other attributes. */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key === "style") Object.assign(el.style, value);
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

export const $ = (selector, root = document) => root.querySelector(selector);

/** localStorage wrapper that never throws (private mode, blocked storage, ...). */
export const store = {
  get(key) {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key, value) {
    try { localStorage.setItem(key, value); } catch { /* ignore */ }
  },
  remove(key) {
    try { localStorage.removeItem(key); } catch { /* ignore */ }
  },
};

/** Show the section with data-view=name and hide all others. */
export function showView(name) {
  for (const section of document.querySelectorAll("[data-view]")) {
    section.hidden = section.dataset.view !== name;
  }
}

export function toast(message) {
  const box = $("#toasts");
  if (!box) return;
  const item = h("div", { class: "toast", text: message });
  box.append(item);
  setTimeout(() => item.remove(), 4500);
}

export function formatDistance(km) {
  if (km === null || km === undefined) return "–";
  if (km < 10) return `${km.toFixed(1)} km`;
  return `${Math.round(km).toLocaleString("en-US")} km`;
}

export function formatSeconds(seconds) {
  if (seconds < 60) return String(seconds);
  const m = Math.floor(seconds / 60);
  const s = String(seconds % 60).padStart(2, "0");
  return `${m}:${s}`;
}

export function playersById(state) {
  return new Map(state.players.map((p) => [p.id, p]));
}

export function isLastRound(state) {
  return state.round.number >= state.round.total;
}

/** Click an image to see it full screen; click again to close. */
export function enableLightbox(img) {
  img.addEventListener("click", () => {
    if (!img.src) return;
    const overlay = h("div", { class: "lightbox", onclick: () => overlay.remove() },
      h("img", { src: img.src, alt: img.alt }));
    document.body.append(overlay);
  });
}

/** Render the lobby player list as chips. */
export function renderPlayerChips(list, state, { meId = null, onKick = null } = {}) {
  list.replaceChildren(...state.players.map((p) => h("li",
    { class: `chip${p.connected ? "" : " offline"}${p.submitted ? " done" : ""}` },
    h("span", { class: "dot", style: { background: p.color } }),
    h("span", { text: p.id === meId ? `${p.name} (you)` : p.name }),
    p.submitted ? h("span", { text: "✓" }) : null,
    onKick ? h("button", {
      class: "secondary small kick", title: `Remove ${p.name}`, text: "×",
      onclick: () => onKick(p),
    }) : null,
  )));
}

export function setCountdown(el, seconds) {
  el.textContent = formatSeconds(seconds);
  el.classList.toggle("low", seconds <= 10);
}
