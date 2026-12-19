// 오프닝: 앱을 켤 때마다 처음 보여 주는 화면 (1-1 환영 화면의 모습, 프로필이 있는 사람용).
// 끝내지 않은 지난 대화가 있으면 이어서 할지 새로 시작할지 여기서 고른다.
import { call } from "../bridge.js";
import { fill, h } from "../dom.js";
import { resumeCard } from "./chat.js";

export function render(root, ctx) {
  const eyebrow = h("div", { class: "eyebrow", text: "다시 만나서 반가워요" });
  const resumeHost = h("div");
  const lead = h("p", { class: "lead short" }, "오늘도 영어로 한바탕 수다 떨어 볼까요?");
  const startBtn = h("a", { class: "btn primary pill big", href: "#/home", text: "시작하기", style: "font-size: 17px" });
  root.append(h("div", { class: "welcome-wrap" },
    h("div", { class: "welcome" },
      eyebrow,
      h("h1", { text: "수다백단" }),
      h("div", { class: "tagline en" }, h("b", { text: "S" }), "ay it, ", h("b", { text: "U" }), "se it, ",
        h("b", { text: "D" }), "o it ", h("b", { text: "A" }), "gain"),
      lead, resumeHost, startBtn)));
  startBtn.focus();

  let alive = true;
  call("opening_info").then((r) => {
    if (!alive) return;
    if (r.name) eyebrow.textContent = `${r.name}님, 다시 만나서 반가워요`;
    if (r.pending) {
      fill(resumeHost, resumeCard(r.pending, { onNew: () => ctx.go("chat") }));
      startBtn.textContent = "홈으로";
      startBtn.classList.replace("primary", "outline");
      resumeHost.querySelector(".btn.brand")?.focus();
    }
  });
  return () => { alive = false; };
}
