// 단어장 복습 퀴즈 (시안 없음 — 토큰과 카드 모양을 따라 만듦).
// 문제 → 고르기(클릭 또는 숫자키 1~4) → 정답 확인 → 다음(Enter). 끝나면 결과와 다시 볼 표현.
import { call } from "../bridge.js";
import { emptyState, fill, h, icon, loading, toast } from "../dom.js";
import { startChat } from "./chat.js";

export function render(root, { speech, go, params = {} }) {
  const size = Number(params.size) || 0;   // 홈의 '1분 퀴즈' = 퀘스트 문제 수
  const fromHome = Boolean(size);
  const screen = h("div", { class: "screen" }, loading());
  root.append(screen);
  let qs = [];
  let i = 0;
  let picked = null;
  const results = [];   // {q, correct, promoted}

  const speak = speech ? async (text) => {
    const r = await call("speak", text.replace(/\([^)]*\)/g, "").trim());
    if (r.error) toast(r.error, { error: true });
  } : null;

  function head(sub) {
    return h("div", { class: "screen-head" },
      h("div", { class: "grow" }, h("h1", { class: "title", text: fromHome ? "1분 퀴즈" : "퀴즈로 복습하기" }),
        h("p", { class: "subtitle", text: sub })),
      fromHome ? h("button", { class: "link-btn", text: "홈으로", onclick: () => go("home") }) : null,
      h("button", { class: "link-btn", text: "단어장으로", onclick: () => go("vocab") }));
  }

  async function start() {
    fill(screen, loading());
    i = 0;
    picked = null;
    results.length = 0;
    const r = size ? await call("quiz_start", size) : await call("quiz_start");
    qs = r.questions || [];
    if (!qs.length) {
      fill(screen, head("복습할 때가 된 표현부터 문제를 내요"),
        emptyState("아직 퀴즈를 낼 수 없어요", r.reason || "단어장에 표현을 더 모아 주세요",
          h("div", { class: "row-gap" }, h("button", { class: "btn brand pill", text: "대화하러 가기", onclick: () => go("chat") }),
            h("button", { class: "btn pill outline", text: "단어장으로", onclick: () => go("vocab") }))));
      return;
    }
    drawQuestion();
  }

  async function choose(n) {
    if (picked !== null) return;
    picked = n;
    const q = qs[i];
    const correct = n === q.answer;
    drawQuestion();
    let promoted = false;
    try {
      const r = await call("quiz_answer", q.item_id, correct);
      promoted = Boolean(r.promoted && correct);
      if (promoted) toast(`'${q.text}' 단계가 올랐어요 · ${r.status === "mastered" ? "외움" : "복습 중"}`, { ok: true });
    } catch (e) {
      console.error(e);
    }
    results.push({ q, correct, promoted });
  }

  function next() {
    if (picked === null) return;
    i += 1;
    picked = null;
    if (i >= qs.length) drawResult(); else drawQuestion();
  }

  function drawQuestion() {
    const q = qs[i];
    const answered = picked !== null;
    const correct = answered && picked === q.answer;
    const opts = q.options.map((text, n) => {
      let cls = "quiz-opt";
      if (answered && n === q.answer) cls += " right";
      else if (answered && n === picked) cls += " wrong";
      return h("button", { class: cls, disabled: answered, "aria-keyshortcuts": String(n + 1), onclick: () => choose(n) },
        h("span", { class: "quiz-num", text: String(n + 1) }), h("span", { class: "en", text }));
    });
    const bar = h("i", { style: `width: ${((i + (answered ? 1 : 0)) / qs.length) * 100}%` });
    const feedback = answered ? h("div", { class: "quiz-feedback " + (correct ? "ok" : "no"), role: "status" },
      h("b", { text: correct ? "정답이에요!" : "아쉬워요" }),
      h("span", { text: correct ? "" : ` 정답: ${q.options[q.answer]}` }),
      q.meaning_ko ? h("span", { class: "muted", text: ` · ${q.text} = ${q.meaning_ko}` }) : null,
      speak ? h("button", { class: "btn icon small", "aria-label": "정답 듣기", onclick: () => speak(q.options[q.answer]) }, icon("play")) : null)
      : null;
    fill(screen, head("복습할 때가 된 표현부터 문제를 내요"),
      h("div", { class: "card quiz-card" },
        h("div", { class: "quiz-top" }, h("span", { class: "muted", text: `${i + 1} / ${qs.length}` }),
          h("div", { class: "bar quiz-bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(qs.length),
            "aria-valuenow": String(i + (answered ? 1 : 0)) }, bar)),
        h("p", { class: "quiz-prompt", text: q.prompt }),
        q.question ? h("p", { class: "quiz-q" + (q.type === "meaning" ? "" : " en"), text: q.question }) : null,
        h("div", { class: "quiz-opts" }, opts),
        feedback,
        answered ? h("div", { class: "quiz-next" }, h("button", { class: "btn primary pill", text: i + 1 >= qs.length ? "결과 보기" : "다음 문제",
          onclick: next })) : null));
    if (answered) screen.querySelector(".quiz-next button").focus();
  }

  function drawResult() {
    const right = results.filter((r) => r.correct).length;
    const wrong = results.filter((r) => !r.correct);
    const up = results.filter((r) => r.promoted);
    fill(screen, head("오늘 복습 끝!"),
      h("div", { class: "card quiz-card" },
        h("div", { class: "quiz-score", text: `${results.length}문제 중 ${right}개 맞혔어요` }),
        up.length ? h("p", { class: "muted", text: `단계가 오른 표현: ${up.map((r) => r.q.text).join(", ")}` }) : null,
        wrong.length ? [h("div", { class: "section-title", text: "다시 볼 표현" }),
          h("ul", { class: "quiz-review" }, wrong.map((r) => h("li", {}, h("b", { class: "en", text: r.q.text }),
            r.q.meaning_ko ? ` · ${r.q.meaning_ko}` : "")))] : h("p", { text: "모두 맞혔어요. 대화에서 직접 써 보면 '실전 사용' 단계로 올라가요." }),
        h("div", { class: "row-gap quiz-actions" },
          h("button", { class: "btn pill outline", text: "다시 풀기", onclick: start }),
          h("button", { class: "btn pill outline", text: "단어장으로", onclick: () => go("vocab") }),
          h("button", { class: "btn pill brand", text: wrong.length ? "틀린 표현으로 대화하기" : "이 표현들로 대화하기",
            onclick: () => startChat("daily", { practice: (wrong.length ? wrong : results).slice(0, 8).map((r) => r.q.text) }) }))));
  }

  function onKey(e) {
    if (!qs.length || i >= qs.length || e.target.closest?.("input, textarea")) return;
    if (picked === null && /^[1-4]$/.test(e.key) && Number(e.key) <= qs[i].options.length) {
      e.preventDefault();
      choose(Number(e.key) - 1);
    }
  }
  document.addEventListener("keydown", onKey);
  start().catch((e) => {
    console.error(e);
    fill(screen, emptyState("퀴즈를 열지 못했어요", "앱을 다시 켜 주세요."));
  });
  return () => document.removeEventListener("keydown", onKey);
}
