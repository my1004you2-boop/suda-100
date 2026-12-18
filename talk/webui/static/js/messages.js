// 말풍선 하나와 그 아래 카드(교정, 도움말, 번역). 대화 화면과 기록 화면이 같이 쓴다.
import { h } from "./dom.js";

// 펼친 카드 ↔ 작은 버튼. 처음엔 펼쳐져 있다.
function foldCard(kind, name, chipText, body) {
  const wrap = h("div", { class: `fold ${kind}` });
  const chip = h("button", { class: "fold-chip", text: chipText, "aria-expanded": "false" });
  const panel = h("div", { class: "fold-body" },
    h("div", { class: "fold-head" }, h("span", { class: "fold-name", text: name }),
      h("button", { text: "접기 ▲", "aria-label": `${name} 접기`, onclick: () => set(false) })),
    body);
  function set(open) {
    panel.hidden = !open;
    chip.hidden = open;
  }
  chip.addEventListener("click", () => set(true));
  wrap.append(panel, chip);
  set(true);
  wrap.dataset.kind = kind;
  return wrap;
}

function correctionCard(c) {
  return foldCard("fix", "원어민은 이렇게 말해요", "원어민 표현 보기 ▼", [
    h("div", { class: "fold-main en", text: c.native }),
    c.why_ko ? h("div", { class: "fold-why", text: c.why_ko }) : null,
    c.extend ? [h("div", { class: "fold-sep" }), h("div", { class: "fold-sub", text: "이렇게 이어 말할 수도 있어요" }),
      h("div", { class: "en", text: c.extend })] : null,
  ]);
}

function helpCard(text) {
  return foldCard("help", "도움말", "도움말 보기 ▼", h("div", { text }));
}

/**
 * @param msg  Message(JSON): role, text, via_voice, correction, help_ko, translation_ko
 * @param opts onSpeak(text): 다시 듣기 (없으면 버튼 없음), pending: 보내는 중 표시
 */
export function renderMessage(msg, { onSpeak = null, pending = false } = {}) {
  if (msg.role === "user") {
    const text = (msg.via_voice ? "🎤 " : "") + msg.text;
    return h("div", { class: "msg user" },
      h("div", { class: "bubble" + (pending ? " pending" : ""), text }),
      msg.correction ? correctionCard(msg.correction) : null,
      msg.help_ko ? helpCard(msg.help_ko) : null);
  }

  const actions = h("div", { class: "msg-actions" });
  if (onSpeak) actions.append(h("button", { text: "▶ 다시 듣기", onclick: () => onSpeak(msg.text) }));
  let trans = null;
  if (msg.translation_ko) {
    trans = h("div", { class: "trans", text: msg.translation_ko, hidden: true });
    const toggle = h("button", { class: "sub", "aria-expanded": "false" });
    const sync = () => {
      toggle.textContent = trans.hidden ? "한국어 번역 ▼" : "번역 접기 ▲";
      toggle.setAttribute("aria-expanded", String(!trans.hidden));
    };
    toggle.addEventListener("click", () => { trans.hidden = !trans.hidden; sync(); });
    sync();
    actions.append(toggle);
  }
  const bubble = h("div", { class: "bubble" }, h("div", { class: "en", text: msg.text }), trans,
    actions.childElementCount ? actions : null);
  return h("div", { class: "msg ai" }, h("div", { class: "msg-row" }, h("div", { class: "avatar", text: "AI" }), bubble));
}

export function typingBubble() {
  return h("div", { class: "msg ai" }, h("div", { class: "msg-row" }, h("div", { class: "avatar", text: "AI" }),
    h("div", { class: "bubble typing", text: "…", "aria-label": "AI가 답장을 쓰는 중" })));
}
