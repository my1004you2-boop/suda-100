// 홈. Phase 1에서는 예전 '오늘 대화' 화면(모드 카드, 대화 시작, 이번 주, 오늘 목표)을 새 디자인으로 옮긴 것.
// 퀘스트 대시보드(시안 2-1)는 Phase 5에서 바꾼다.
import { call } from "../bridge.js";
import { fill, h, icon, loading } from "../dom.js";
import { chatActive, startChat } from "./chat.js";

// 모드 4개 중 하나 고르기 + 대화 시작 버튼. 대화 화면(대화가 없을 때)에서도 쓴다.
export function modePicker() {
  const box = h("div", { class: "card" }, loading());
  call("home").then((home) => {
    let selected = home.selected;
    const cards = home.modes.map((m) => {
      const b = h("button", { class: "mode-card", role: "radio", "aria-checked": String(m.id === selected),
        onclick: () => pick(m.id) },
      h("div", { class: "mode-head" }, h("span", { class: "mode-name", text: m.label }),
        m.id === home.recommended ? h("span", { class: "chip", text: "오늘의 추천" }) : null),
      h("span", { class: "mode-topic", text: m.topic }));
      b.dataset.mode = m.id;
      return b;
    });
    function pick(mode) {
      selected = mode;
      call("pick_mode", mode);
      cards.forEach((c) => c.setAttribute("aria-checked", String(c.dataset.mode === mode)));
    }
    const start = h("button", { class: "btn brand big", onclick: () => startChat(selected) },
      icon("chat"), home.chat_active || chatActive() ? "대화로 돌아가기" : "대화 시작");
    fill(box, 
      h("div", { class: "card-title", text: "오늘은 어떤 대화를 할까요?" }),
      h("div", { class: "mode-grid", role: "radiogroup", "aria-label": "대화 모드" }, cards),
      h("div", { style: "margin-top: 20px" }, start));
  });
  return box;
}

export function render(root, { refreshNav }) {
  const screen = h("div", { class: "screen" }, loading());
  root.append(screen);
  call("home").then((home) => {
    const recommended = home.modes.find((m) => m.id === home.recommended);
    const banner = home.banner ? h("div", { class: "banner" }, h("span", { text: home.banner }),
      h("span", { class: "spacer" }),
      h("button", { class: "link-btn", style: "color: inherit", text: "평가서 보기",
        onclick: () => { call("dismiss_banner"); location.hash = "#/weekly"; } })) : null;
    const { done, goal } = home.goal;
    const finished = goal > 0 && done >= goal;
    const barFill = h("i", { style: `width: ${goal ? Math.min(100, (done / goal) * 100) : 100}%` });

    fill(screen, 
      h("div", { class: "screen-head" }, h("div", { class: "grow" },
        h("h1", { class: "title", text: home.greeting }),
        h("p", { class: "subtitle", text: `오늘 추천: ${recommended ? recommended.label : ""}` }))),
      banner,
      h("div", { class: "home-grid" },
        modePicker(),
        h("div", { class: "card" },
          h("div", { class: "card-title", text: "이번 주" }),
          h("div", { class: "week", "aria-label": "이번 주 대화한 날" }, home.week.map((d) =>
            h("div", { class: "day" + (d.done ? " done" : "") + (d.today ? " today" : ""),
              "aria-label": `${d.name}요일 ${d.done ? "대화함" : "아직"}${d.today ? " (오늘)" : ""}` },
            d.name))),
          h("div", { class: "goal-line" }, h("span", { class: "strong", text: "오늘 목표" }),
            h("span", { class: "goal-num" }, h("b", { text: String(done) }), ` / ${goal}분`)),
          h("div", { class: "bar" + (finished ? " done" : "") }, barFill),
          finished ? h("p", { class: "small ok-text", style: "margin-top: 8px", text: "오늘 목표를 채웠어요" }) : null)));
    refreshNav();
  });
  return () => {};
}
