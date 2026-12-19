// 1-2 프로필 만들기 (첫 실행 1/2단계) 겸 설정의 '프로필 · 프리셋 관리'.
import { call } from "../bridge.js";
import { fill, h, loading, toast } from "../dom.js";

export function render(root, { params, setOnboarded }) {
  const onboarding = Boolean(params.onboarding);
  const screen = h("div", { class: "screen center" }, loading());
  root.append(screen);
  call("profile").then((data) => build(screen, data, onboarding, setOnboarded));
}

function build(screen, data, onboarding, setOnboarded) {
  const v = data.values;
  const state = { level: v.level, goals: [...v.goals], goal: data.daily_goal_min };

  const name = h("input", { class: "input", maxlength: "40", "aria-label": "이름 (AI가 부를 이름)",
    placeholder: "예: 홍길동" });
  name.value = v.name;
  const interests = h("input", { class: "input", maxlength: "200", "aria-label": "관심 주제",
    placeholder: "예: 과학 기술, 요리, 여행" });
  interests.value = v.interests;

  // 영어 수준
  const levelBtns = data.levels.map((l) => {
    const b = h("button", { role: "radio", "aria-checked": String(l.id === state.level),
      onclick: () => { state.level = l.id; levelBtns.forEach((x) => x.setAttribute("aria-checked", String(x === b))); } },
    h("span", { text: l.name }), h("span", { class: "seg-sub", text: l.sub }));
    return b;
  });

  // 학습 목표 (여러 개, 직접 입력 가능)
  const goalBox = h("div", { class: "chips", role: "group", "aria-label": "학습 목표" });
  function drawGoals() {
    const all = [...new Set([...data.goal_choices, ...state.goals])];
    const chips = all.map((g) => h("button", { class: "chip-toggle", "aria-pressed": String(state.goals.includes(g)),
      text: g, onclick: () => {
        state.goals = state.goals.includes(g) ? state.goals.filter((x) => x !== g) : [...state.goals, g];
        drawGoals();
      } }));
    const custom = h("input", { class: "input", style: "width: 180px; border-radius: 999px",
      maxlength: "30", placeholder: "목표 입력 후 Enter", "aria-label": "학습 목표 직접 입력", hidden: true });
    const add = h("button", { class: "chip-toggle add", text: "+ 직접 입력",
      onclick: () => { add.hidden = true; custom.hidden = false; custom.focus(); } });
    custom.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.isComposing) {
        e.preventDefault();
        const g = custom.value.trim();
        if (g && !state.goals.includes(g)) state.goals.push(g);
        drawGoals();
      } else if (e.key === "Escape") drawGoals();
    });
    fill(goalBox, chips, add, custom);
  }
  drawGoals();

  // 하루 목표
  const goalOptions = [...new Set([...data.goal_options, state.goal])].sort((a, b) => a - b);
  const goalBtns = goalOptions.map((m) => {
    const b = h("button", { role: "radio", "aria-checked": String(m === state.goal), text: `${m}분`,
      onclick: () => { state.goal = m; goalBtns.forEach((x) => x.setAttribute("aria-checked", String(x === b))); } });
    return b;
  });

  const values = () => ({ name: name.value, level: state.level, goals: state.goals, interests: interests.value,
    daily_goal_min: state.goal });

  // 프리셋으로 저장
  const presetName = h("input", { class: "input", style: "max-width: 240px", maxlength: "30",
    placeholder: "예: 면접 준비", "aria-label": "프리셋 이름" });
  const presetForm = h("div", { class: "row wrap", hidden: true, style: "margin-top: 12px" }, presetName,
    h("button", { class: "btn primary", text: "저장", onclick: savePreset }),
    h("button", { class: "btn ghost", text: "취소", onclick: () => { presetForm.hidden = true; } }));
  presetName.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) savePreset(); });
  async function savePreset() {
    const out = await call("save_preset", values(), presetName.value);
    const saved = out.values.presets[out.values.presets.length - 1];
    toast(`'${saved.name}' 프리셋을 저장했어요`);
    setOnboarded();
    build(screen, out, onboarding, setOnboarded);
  }

  const presetList = data.values.presets.length ? h("div", { style: "margin-top: 12px" },
    data.values.presets.map((p) => presetRow(p, data, onboarding, screen, setOnboarded))) : null;

  async function next() {
    await call("save_profile", values());
    setOnboarded();
    location.hash = onboarding ? "#/settings?onboarding=1" : "#/settings";
    if (!onboarding) toast("프로필을 저장했어요");
  }

  fill(screen,
    h("div", { class: "screen-head" }, h("div", { class: "grow" },
      onboarding ? h("div", { class: "step-label", text: "1 / 2 단계" }) : null,
      h("h1", { class: "title", text: onboarding ? "프로필 만들기" : "프로필 · 프리셋 관리" })),
    h("span", { class: "small muted", text: "언제든 설정에서 바꿀 수 있어요" })),
    h("div", { class: "card" },
      h("div", { class: "field" }, h("span", { class: "field-label", text: "이름 (AI가 부를 이름)" }), name),
      h("div", { class: "field" }, h("span", { class: "field-label", text: "영어 수준" }),
        h("div", { class: "seg", role: "radiogroup", "aria-label": "영어 수준" }, levelBtns)),
      h("div", { class: "field" }, h("span", { class: "field-label" }, "학습 목표 ",
        h("span", { class: "field-hint", style: "font-weight: 400", text: "· 여러 개 선택" })), goalBox),
      h("div", { class: "field" }, h("span", { class: "field-label" }, "관심 주제 ",
        h("span", { class: "field-hint", style: "font-weight: 400", text: "· AI가 대화 소재로 써요" })), interests),
      h("div", { class: "field" }, h("span", { class: "field-label", text: "하루 목표" }),
        h("div", { class: "seg", role: "radiogroup", "aria-label": "하루 목표" }, goalBtns))),
    h("div", { class: "card", style: "margin-top: 20px" },
      h("div", { class: "row wrap" },
        h("div", { class: "grow", style: "flex: 1" }, h("div", { class: "strong", text: "프리셋으로 저장" }),
          h("div", { class: "small muted", text: "\"면접 준비\", \"여행 전\" 처럼 상황별 프로필을 저장해 두고 바꿔 쓸 수 있어요" })),
        h("button", { class: "btn", text: "+ 프리셋 저장",
          onclick: () => { presetForm.hidden = false; presetName.focus(); } })),
      presetForm, presetList),
    h("div", { class: "flow-nav" },
      h("a", { class: "link-btn", href: onboarding ? "#/welcome" : "#/settings", text: onboarding ? "이전" : "설정으로",
        style: "display: inline-flex; align-items: center" }),
      h("button", { class: "btn primary pill", style: "min-height: 52px; padding: 0 28px",
        text: onboarding ? "다음: AI 연결하기" : "저장", onclick: next })));
}

function presetRow(p, data, onboarding, screen, setOnboarded) {
  const levelName = (data.levels.find((l) => l.id === p.level) || {}).name || "";
  const summary = [levelName, ...p.goals, p.daily_goal_min ? `${p.daily_goal_min}분` : null].filter(Boolean).join(" · ");
  const active = data.values.active_preset === p.id;
  const redraw = (out) => build(screen, out, onboarding, setOnboarded);
  let confirmDelete = false;
  const del = h("button", { class: "btn ghost", text: "삭제", onclick: async () => {
    if (!confirmDelete) {
      confirmDelete = true;
      del.textContent = "정말 삭제할까요?";
      return;
    }
    redraw(await call("delete_preset", p.id));
  } });
  const nameInput = h("input", { class: "input", style: "max-width: 200px", maxlength: "30", "aria-label": "새 프리셋 이름" });
  nameInput.value = p.name;
  const rename = h("div", { class: "row", hidden: true }, nameInput,
    h("button", { class: "btn", text: "확인", onclick: async () => redraw(await call("rename_preset", p.id, nameInput.value)) }));
  return h("div", { class: "preset-row" },
    h("div", { class: "grow" }, h("div", { class: "strong" }, p.name, " ", active ? h("span", { class: "chip", text: "사용 중" }) : null),
      h("div", { class: "small muted", text: summary })),
    active ? null : h("button", { class: "btn", text: "사용하기", onclick: async () => {
      redraw(await call("apply_preset", p.id));
      toast(`'${p.name}' 프리셋으로 바꿨어요`);
    } }),
    h("button", { class: "btn ghost", text: "이름 바꾸기", onclick: () => { rename.hidden = false; nameInput.focus(); } }),
    del, rename);
}
