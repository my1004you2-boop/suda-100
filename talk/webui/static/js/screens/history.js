// 기록: 지난 대화 목록과 다시 보기(읽기 전용, 교정·번역 카드 그대로).
import { call } from "../bridge.js";
import { emptyState, fill, h, loading, toast } from "../dom.js";
import { renderMessage } from "../messages.js";

export function render(root, { speech, params }) {
  const list = h("div", { class: "card history-list", role: "list" });
  const detail = h("div", { class: "history-detail" }, loading());
  const layout = h("div", { class: "history" }, list, detail);
  root.append(h("div", { class: "screen fill" },
    h("div", { class: "screen-head" }, h("div", { class: "grow" }, h("h1", { class: "title", text: "기록" }))),
    layout));

  const speak = speech ? async (text) => {
    const r = await call("speak", text);
    if (r.error) toast(r.error, { error: true });
  } : null;

  call("sessions").then((items) => {
    if (!items.length) {
      layout.replaceWith(emptyState("아직 대화 기록이 없어요", "대화를 마치면 여기에서 다시 볼 수 있어요"));
      return;
    }
    const buttons = items.map((s) => {
      const b = h("button", { role: "listitem", onclick: () => open(s.id) },
        h("span", { class: "strong", text: `${s.title} · ${s.minutes}분` }),
        h("span", { class: "h-meta", text: `${s.mode_label} · ${s.topic}` }));
      b.dataset.id = s.id;
      return b;
    });
    fill(list, ...buttons);

    async function open(id) {
      buttons.forEach((b) => b.setAttribute("aria-current", String(b.dataset.id === id)));
      fill(detail, loading());
      const s = await call("session", id);
      if (!s) return fill(detail, emptyState("이 대화를 읽지 못했어요", ""));
      fill(detail, h("div", { class: "msg-list" }, s.messages.map((m) => renderMessage(m, { onSpeak: speak }))));
      detail.scrollTop = 0;
    }
    // 단어장의 '대화에서 보기'는 #/history?id=세션 으로 온다
    open(items.some((x) => x.id === params.id) ? params.id : items[0].id);
  });
}
