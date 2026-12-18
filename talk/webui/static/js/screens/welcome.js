// 1-1 첫 실행 환영: 앱 소개와 준비 2단계(프로필 만들기 → AI 연결하기).
import { h } from "../dom.js";

export function render(root) {
  root.append(h("div", { class: "welcome-wrap" },
    h("div", { class: "welcome" },
      h("div", { class: "eyebrow", text: "환영합니다" }),
      h("h1", { text: "수다백단" }),
      h("div", { class: "tagline en" }, h("b", { text: "S" }), "ay it, ", h("b", { text: "U" }), "se it, ",
        h("b", { text: "D" }), "o it ", h("b", { text: "A" }), "gain"),
      h("p", { class: "lead" }, "AI와 영어로 수다 떨고, 원어민 표현으로 바로 고쳐 받아요.", h("br"),
        "시작 전에 두 가지만 준비할게요."),
      h("div", { class: "steps" },
        step(1, "프로필 만들기", "수준·목표에 맞춰 대화 난이도를 정해요", true),
        step(2, "AI 연결하기", "Gemini API 키를 입력해요 (발급 방법 안내)", false)),
      h("a", { class: "btn primary pill big", href: "#/profile?onboarding=1", text: "프로필 만들기",
        style: "font-size: 17px" }),
      h("div", { style: "margin-top: 14px" },
        h("a", { class: "link-btn", href: "#/settings", text: "설정 먼저 보기",
          style: "display: inline-flex; align-items: center" })))));
}

function step(n, title, sub, now) {
  return h("div", { class: "step" + (now ? " now" : "") },
    h("span", { class: "step-num", text: String(n) }),
    h("div", {}, h("div", { class: "step-title", text: title }), h("div", { class: "step-sub", text: sub })));
}
