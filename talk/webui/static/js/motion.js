// 작은 움직임 모음: 숫자 카운트업, 성공 체크, 입력 오류 흔들기.
// Windows에서 '애니메이션 효과'를 꺼 둔 사람(prefers-reduced-motion)에게는 움직이지 않고 결과만 보여 준다.
import { fill, h } from "./dom.js";

const COUNT_MS = 700;

export function reducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** 글 속 첫 숫자를 0부터 올린다 ("12분", "38%", "3.5" 모두). 다 오르면 원래 글 그대로. */
export function countUp(el, ms = COUNT_MS) {
  const text = el.textContent;
  const m = text.match(/\d+(?:\.\d+)?/);
  if (!m || reducedMotion()) return;
  const target = Number(m[0]);
  if (!target) return;
  const decimals = (m[0].split(".")[1] || "").length;
  const before = text.slice(0, m.index);
  const after = text.slice(m.index + m[0].length);
  el.style.fontVariantNumeric = "tabular-nums";   // 숫자가 바뀌어도 너비가 흔들리지 않게
  const start = performance.now();
  function step(now) {
    if (!el.isConnected) return;
    const t = Math.min(1, (now - start) / ms);
    const eased = 1 - (1 - t) ** 3;
    el.textContent = t < 1 ? `${before}${(target * eased).toFixed(decimals)}${after}` : text;
    if (t < 1) requestAnimationFrame(step);
  }
  el.textContent = `${before}${(0).toFixed(decimals)}${after}`;
  requestAnimationFrame(step);
}

export function countUpAll(root, selector) {
  root.querySelectorAll(selector).forEach((el) => countUp(el));
}

/** 버튼을 '✓ 완료' 모양으로: 체크 표시가 그려진다. */
export function doneCheck(btn, label) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "check-ic");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M5 12.5l4.5 4.5L19 7.5");
  svg.append(path);
  fill(btn, svg, h("span", { text: label }));
  btn.classList.remove("just-done");
  void btn.offsetWidth;   // 다시 눌러도 처음부터 그리게
  btn.classList.add("just-done");
}

/** 입력칸을 좌우로 살짝 흔든다 (잘못 넣었을 때). 초점도 옮긴다. */
export function shake(el) {
  if (!el) return;
  el.focus?.();
  if (reducedMotion()) return;
  el.classList.remove("shake");
  void el.offsetWidth;
  el.classList.add("shake");
  el.addEventListener("animationend", () => el.classList.remove("shake"), { once: true });
}
