// DOM 도우미. AI가 쓴 글이 들어가므로 innerHTML 대신 textContent만 쓴다(아이콘 상수 제외).

export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k === "style") el.style.cssText = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  append(el, kids);
  return el;
}

// replaceChildren은 null을 "null" 글자로 바꿔 버리므로, 빈 값을 건너뛰는 이것을 쓴다
export function fill(el, ...kids) {
  el.replaceChildren();
  append(el, kids);
  return el;
}

function append(el, kids) {
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
}

// 고정된 아이콘 모양(사용자 글 아님)
const ICONS = {
  mic: '<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  chat: '<path d="M4 12a8 8 0 1 1 3.3 6.5L4 20l1.2-3.6A8 8 0 0 1 4 12Z"/><path d="M9 12h.01M12 12h.01M15 12h.01"/>',
  play: '<path d="M8 5v14l11-7Z" fill="currentColor" stroke="none"/>',
  speaker: '<path d="M4 9v6h4l5 4V5L8 9Z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
};

export function icon(name) {
  const span = document.createElement("span");
  span.className = "svg-ic";
  span.setAttribute("aria-hidden", "true");
  span.innerHTML = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" `
    + `stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;
  return span;
}

/**
 * 아래쪽 알림. ok = ✓ 표시, strong = 굵게 붙일 글, actions = [{label, run, accent}]
 */
export function toast(text, { error = false, ok = false, strong = "", ms = 5000, actions = [] } = {}) {
  const area = document.getElementById("toasts");
  const el = h("div", { class: "toast" + (error ? " error" : "") + (ok ? " ok" : ""), role: error ? "alert" : "status" },
    h("span", { class: "toast-text" }, text, strong ? h("b", { text: strong }) : null),
    actions.map((a) => h("button", { class: "toast-act" + (a.accent ? " accent" : ""), text: a.label,
      onclick: () => { el.remove(); a.run(); } })));
  area.append(el);
  setTimeout(() => el.remove(), ms);
  return el;
}

export function emptyState(title, text, ...extra) {
  return h("div", { class: "empty" }, h("div", { class: "empty-title", text: title }),
    text ? h("div", { text }) : null, extra);
}

export function loading() {
  return h("div", { class: "empty" }, h("div", { class: "spinner", "aria-label": "불러오는 중" }));
}
