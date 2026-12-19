// 대화 화면. 대화 자체(세션)는 Python이 들고 있고, 여기는 보여 주기와 입력만 맡는다.
// 다른 메뉴로 갔다 와도 대화와 타이머는 계속된다.
// 대화가 없을 때(시안 3-1): 모드 고르기 창이 열려 있고, 고르면 AI가 먼저, 바로 입력하면 일상 대화로 내가 먼저 시작한다.
import { call } from "../bridge.js";
import { fill, h, icon, toast } from "../dom.js";
import { hex } from "./home.js";
import { refreshMarks, renderMessage, setTerms, typingBubble } from "../messages.js";
import { attachMiniDict } from "../minidict.js";
import { shake } from "../motion.js";

const ERROR_MS = 5000;
const HINT = "단어에 마우스를 올리면 뜻이 보여요 · 점선 = 단어장에 있는 표현";

const st = {
  chat: null,          // {mode, mode_label, topic, messages}
  sending: false,
  starting: false,
  opening: false,
  openError: null,
  pendingText: null,   // 보냈지만 아직 답이 안 온 내 문장
  pendingVoice: false,
  ending: false,
  goal: null,         // {done, goal} 첫 tick 뒤에 채워진다
  micReady: false,
  recording: false,
  transcribing: false,
  speech: false,
  hasMic: false,
  toastSeconds: 8,
};
let timer = null;
let ui = null;           // 화면이 떠 있을 때만 DOM 참조
let onActiveChange = () => {};
let goTo = () => {};

export function initChat({ speech, hasMic, onActive, go }) {
  st.speech = speech;
  st.hasMic = hasMic;
  onActiveChange = onActive;
  goTo = go;
}

export function chatActive() {
  return st.chat !== null;
}

export async function resumeIfActive() {
  const r = await call("chat_state");
  if (r.chat) {
    st.chat = r.chat;
    startTimer();
    onActiveChange(true);
  }
}

/**
 * 대화 시작. firstText가 있으면 AI 첫 마디 없이 그 문장을 바로 보낸다.
 * practice: 단어장·사전에서 고른 연습 표현 (대화에 녹여 준다)
 */
export async function startChat(mode, { firstText = null, viaVoice = false, practice = null, ask = true } = {}) {
  if (st.chat) {
    if (practice) toast("진행 중인 대화가 있어요. 대화를 끝낸 뒤 다시 눌러 주세요");
    return goTo("chat");
  }
  if (st.starting) return;
  if (ask && !firstText && !practice) {   // 홈의 시작 버튼: 끝내지 않은 지난 대화가 있으면 대화 화면에서 먼저 묻는다
    const info = await call("resume_info");
    if (info.pending) {
      toast("끝내지 않은 지난 대화가 있어요. 이어서 할지 골라 주세요");
      return goTo("chat");
    }
  }
  st.starting = true;
  drawControls();
  let r;
  try {
    r = await call("start_chat", mode, practice);
  } finally {
    st.starting = false;
    drawControls();
  }
  if (r.need_key) {
    toast(r.error || "Gemini API 키를 먼저 넣어 주세요", { error: true });
    return goTo("settings", { needKey: true });
  }
  st.chat = r.chat;
  st.openError = null;
  startTimer();
  onActiveChange(true);
  goTo("chat");
  if (firstText) send(firstText, viaVoice);
  else if (!st.chat.messages.length) openConversation();
}

/** 끝내지 않고 앱을 끈 지난 대화를 이어서 한다. */
export async function resumeChat() {
  if (st.chat) return goTo("chat");
  if (st.starting) return;
  st.starting = true;
  let r;
  try {
    r = await call("resume_chat");
  } finally {
    st.starting = false;
  }
  if (r.need_key) {
    toast(r.error || "Gemini API 키를 먼저 넣어 주세요", { error: true });
    return goTo("settings", { needKey: true });
  }
  if (r.error) {
    toast(r.error, { error: true });
    return goTo("chat");
  }
  st.chat = r.chat;
  st.openError = null;
  startTimer();
  onActiveChange(true);
  goTo("chat");
  if (!st.chat.messages.length) openConversation();   // 다른 날 대화: AI가 반갑게 이어서 말을 건다
}

/**
 * 지난 대화 카드: [이어서 하기] [새로 시작]. 오프닝 화면과 대화 화면(모드 고르기)에서 쓴다.
 * onNew: '새로 시작'을 누른 뒤 (남은 대화는 리포트로 마무리된다)
 */
export function resumeCard(p, { onNew }) {
  const when = p.today ? "오늘" : p.date_label;
  const meta = [`내 말 ${p.turns}번`, p.minutes ? `${p.minutes}분` : null].filter(Boolean).join(" · ");
  const resumeBtn = h("button", { class: "btn brand pill", text: "이어서 하기", onclick: () => resumeChat() });
  const newBtn = h("button", { class: "btn outline pill", text: "새로 시작", onclick: async () => {
    newBtn.disabled = true;
    resumeBtn.disabled = true;
    await call("drop_pending");
    toast("지난 대화는 지금까지 한 만큼 리포트에 저장해요", { ok: true });
    onNew();
  } });
  return h("section", { class: "resume-card", "aria-label": "끝내지 않은 지난 대화" },
    h("div", { class: "resume-eyebrow", text: "끝내지 않은 대화가 있어요" }),
    h("div", { class: "resume-title" }, h("b", { text: `${when} · ${p.mode_label}` }),
      p.topic ? h("span", { class: "resume-topic", text: p.topic }) : null),
    p.last ? h("div", { class: "resume-last en", text: `“${p.last}”` }) : null,
    h("div", { class: "resume-meta", text: meta }),
    h("div", { class: "resume-actions" }, resumeBtn, newBtn));
}

/**
 * 커스텀 페르소나로 대화 시작 (시안 4-1 → 4-2). pid = 저장한 프리셋, values = 만들기 화면 값,
 * opening = 미리보기로 받은 첫마디 (있으면 그대로 쓴다). 시작하면 true.
 */
export async function startCustom(pid = null, values = null, opening = null, { firstText = null, viaVoice = false } = {}) {
  if (st.chat) {
    toast("진행 중인 대화를 먼저 끝내 주세요", { actions: [{ label: "대화로 가기", run: () => goTo("chat") }] });
    return false;
  }
  if (st.starting) return false;
  st.starting = true;
  drawControls();
  let r;
  try {
    r = await call("start_custom", values, pid, opening);
  } finally {
    st.starting = false;
    drawControls();
  }
  if (r.need_key) {
    toast(r.error, { error: true });
    goTo("settings", { needKey: true });
    return false;
  }
  if (r.error) {
    toast(r.error, { error: true });
    return false;
  }
  st.chat = r.chat;
  st.openError = null;
  startTimer();
  onActiveChange(true);
  goTo("chat");
  if (firstText) send(firstText, viaVoice);
  else if (!st.chat.messages.length) openConversation();
  return true;
}

// 커스텀 페르소나 대화를 마칠 때 (시안 4-3 → 4-4): 또 쓸지 묻고, 쓰면 이름을 정해 저장.
// {keep, name} 또는 null(대화로 돌아가기)
function askKeepPersona(persona) {
  return new Promise((resolve) => {
    const prevFocus = document.activeElement;
    const box = h("div", { class: "modal", role: "dialog", "aria-modal": "true", "aria-labelledby": "keep-title" });
    const scrim = h("div", { class: "scrim" }, box);
    const minutes = Math.floor(((st.goalLive || 0)) / 60);
    const close = (value) => {
      document.removeEventListener("keydown", onKey);
      scrim.remove();
      if (prevFocus && prevFocus.focus) prevFocus.focus();
      resolve(value);
    };
    const onKey = (e) => {
      if (e.key === "Escape") close(null);
      if (e.key === "Tab") {   // 창 안에서만 돈다
        const f = [...box.querySelectorAll("button, input")].filter((x) => !x.disabled);
        if (!f.length) return;
        const [first, last] = [f[0], f[f.length - 1]];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    function step1() {
      const once = h("button", { class: "choice", onclick: () => close({ keep: false }) },
        h("b", { text: "아니요, 이번만 쓸게요 (일회용)" }), h("span", { text: "페르소나는 지우고, 대화 기록과 리포트는 남아요" }));
      const again = h("button", { class: "choice on", onclick: step2 },
        h("b", { text: "네, 또 쓸래요" }), h("span", { text: "다음 단계에서 이름을 정해 프리셋으로 저장해요" }));
      fill(box,
        h("div", { class: "small sub strong", text: "대화를 마쳤어요 · 1 / 2" }),
        h("h2", { id: "keep-title", class: "modal-title", text: "이 페르소나와 또 대화할까요?" }),
        h("p", {}, h("b", { text: persona.name }), ` · ${persona.who}${minutes ? ` · ${minutes}분 대화` : ""}`),
        once, again,
        h("button", { class: "link-btn modal-back", text: "대화로 돌아가기", onclick: () => close(null) }));
      again.focus();
    }
    function step2() {
      const name = h("input", { class: "input big", value: /^커스텀\s*\d+$/.test(persona.name) ? "" : persona.name,
        placeholder: persona.name, maxlength: 30, "aria-label": "프리셋 이름" });
      name.addEventListener("keydown", (e) => { if (e.key === "Enter") close({ keep: true, name: name.value.trim() }); });
      fill(box,
        h("div", { class: "small sub strong", text: "2 / 2" }),
        h("h2", { id: "keep-title", class: "modal-title", text: "프리셋으로 저장할까요?" }),
        h("p", { text: "저장하면 다음 대화부터 모드 목록에서 바로 고를 수 있어요" }),
        h("label", { class: "field" }, h("span", { class: "field-label", text: "프리셋 이름" }), name),
        h("p", { class: "small sub", text: `이름을 비워 두면 "${persona.name}"로 저장돼요` }),
        h("div", { class: "modal-actions" },
          h("button", { class: "btn outline big", text: "저장 안 하고 마치기", onclick: () => close({ keep: false }) }),
          h("button", { class: "btn brand big", text: "저장하고 마치기", onclick: () => close({ keep: true, name: name.value.trim() }) })),
        h("p", { class: "small sub center", text: "저장하지 않으면 이 페르소나는 사라져요" }));
      name.focus();
    }
    document.addEventListener("keydown", onKey);
    document.body.append(scrim);
    step1();
  });
}

/** 승급전 시작 (시안 5-1 → 5-2). AI가 역할대로 먼저 말을 건다. */
export async function startPromo({ voice = false } = {}) {
  if (st.chat) {
    toast("진행 중인 대화를 먼저 끝내 주세요", { actions: [{ label: "대화로 가기", run: () => goTo("chat") }] });
    return;
  }
  if (st.starting) return;
  st.starting = true;
  let r;
  try {
    r = await call("promo_start");
  } finally {
    st.starting = false;
  }
  if (r.need_key) {
    toast(r.error, { error: true });
    return goTo("settings", { needKey: true });
  }
  if (r.error) {
    toast(r.error, { error: true, actions: r.chat_active ? [{ label: "대화로 가기", run: () => goTo("chat") }] : [] });
    return;
  }
  st.chat = r.chat;
  st.openError = null;
  startTimer();
  onActiveChange(true);
  goTo("chat", voice ? { voice: 1 } : {});
  openConversation();
}

// 승급전 결과가 났다: 대화는 서버가 정리했다. 마지막 답을 잠깐 보여 주고 결과 화면으로
function finishPromo(delay = 0) {
  if (!st.chat || !st.chat.promo) return;
  stopTimer();
  st.chat = null;
  st.sending = false;
  st.opening = false;
  st.openError = null;
  onActiveChange(false);
  if (ui && ui.alert) {
    ui.alert.className = "chat-alert info";
    ui.alert.textContent = "승급전 결과를 정리하고 있어요…";
  }
  setTimeout(() => goTo("promo_result"), delay);
}

async function openConversation() {
  st.opening = true;
  st.openError = null;
  drawPending();
  drawControls();
  const chat = st.chat;
  const r = await call("opening");
  if (chat !== st.chat || r.gone) return;
  st.opening = false;
  if (r.message) {
    st.chat.messages.push(r.message);
    appendMessage(r.message, true);
  } else {
    st.openError = r.error || "AI에 연결하지 못했어요.";
  }
  drawPending();
  drawControls();
}

// ----- 시간 -----
async function tick(seconds) {
  try {
    const r = await call("tick", seconds, !document.hidden);
    st.goal = { done: r.done, goal: r.goal };
    st.goalLive = r.chat_seconds || 0;
    st.micReady = r.mic_ready;
    drawTime();
    drawMic();
    if (r.promo && st.chat && st.chat.promo) {
      st.chat.promo = r.promo;
      drawPromo();
    }
    if (r.promo_done) finishPromo(0);
  } catch (e) {
    console.error(e);  // 한 번 실패해도 타이머는 계속 돈다
  }
}

function startTimer() {
  if (timer) return;
  tick(0);  // 목표 시간을 바로 보여 준다 (시간은 세지 않음)
  timer = setInterval(() => tick(1), 1000);
}

function stopTimer() {
  clearInterval(timer);
  timer = null;
}

// ----- 단어장 -----
async function loadTerms() {
  try {
    const r = await call("vocab_terms");
    setTerms(r.terms);
    st.toastSeconds = r.toast_seconds || st.toastSeconds;
    if (ui && ui.scroll) refreshMarks(ui.scroll);
  } catch (e) {
    console.error(e);
  }
}

function savedToast(saved) {
  toast(`교정 ${saved.length}개를 단어장에 자동 저장했어요 · `, {
    ok: true, strong: saved.map((s) => s.text).join(", "), ms: st.toastSeconds * 1000,
    actions: [
      { label: "되돌리기", run: async () => {
        await call("vocab_undo", saved);
        toast("저장을 되돌렸어요");
        loadTerms();
      } },
      { label: "단어장 보기", accent: true, run: () => goTo("vocab") },
    ],
  });
}

async function saveSentence(text, correction) {
  const r = await call("vocab_add", text, "", "better_phrase", { corrected: correction.native, sentence: text });
  if (r.error) {
    showError(r.error);
    return false;
  }
  toast(r.created ? "단어장에 저장했어요" : "이미 단어장에 있는 문장이에요", { ok: true });
  loadTerms();
  return true;
}

// ----- 보내기 -----
async function send(text = null, viaVoice = false) {
  if (text === null) {
    if (!ui) return;
    text = ui.input.value.trim();
    if (!text && !st.sending && !st.opening && !st.starting) {   // 빈 칸으로 보내기: 입력창을 흔든다
      shake(ui.input.closest(".composer") || ui.input);
      ui.input.focus();
      return;
    }
    if (!text || st.sending || st.opening || st.starting) return;
    ui.input.value = "";
    autoGrow();
  }
  if (!text) return;
  if (!st.chat) {   // 모드를 안 고르고 입력하면 바로 시작 (방금 저장한 커스텀이 골라져 있으면 그걸로)
    const mode = ui ? ui.mode : "daily";
    if (mode.startsWith("custom:")) return startCustom(mode.slice(7), null, null, { firstText: text, viaVoice });
    return startChat(mode, { firstText: text, viaVoice });
  }   // 모드를 안 고르고 입력하면 바로 시작
  if (st.sending || st.opening) return;
  st.sending = true;
  st.pendingText = text;
  st.pendingVoice = viaVoice;
  drawPending();
  drawControls();
  const chat = st.chat;
  const r = await call("send", text, viaVoice);
  st.sending = false;
  st.pendingText = null;
  if (chat !== st.chat || r.gone) return;
  drawPending();
  drawControls();
  if (r.messages) {
    st.chat.messages.push(...r.messages);
    const userEl = appendMessage(r.messages[0]);   // 내 말은 이미 보낸 순간 떠올랐다
    r.messages.slice(1).forEach((m) => appendMessage(m, true));
    if (r.promo) {
      st.chat.promo = r.promo;
      drawPromo();
      if (r.promo_used && r.promo_used.length && userEl) {
        userEl.after(h("div", { class: "promo-note" }, "✓ 이번 티어 표현 사용! ",
          `${r.promo.used.length}/${r.promo.need_expressions}`));
      }
    }
    if (r.promo_done) {
      finishPromo(1800);
      return;
    }
    if (r.saved && r.saved.length) {
      savedToast(r.saved);
      loadTerms();
    }
    for (const u of r.used || []) {
      if (u.promoted) toast(`'${u.text}' 표현을 대화에서 썼어요 · 단어장 단계가 올랐어요`, { ok: true });
    }
  } else {
    // 보낸 문장(음성이면 알아들은 문장)을 입력창에 돌려준다. 그새 쓴 글은 지우지 않는다
    if (ui) {
      ui.input.value = `${text} ${ui.input.value.trim()}`.trim();
      autoGrow();
    }
    showError(r.error);
  }
}

/** 대화를 끝낸다. next가 있으면 리포트 화면 대신 그걸 한다 (모드 바꾸기). */
async function endChat(next = null) {
  if (!st.chat || st.sending || st.ending) return;
  let personaChoice = null;
  const p = st.chat.persona;
  if (p && !p.saved && st.chat.messages.some((m) => m.role === "user")) {
    personaChoice = await askKeepPersona(p);
    if (!personaChoice) return;   // 대화로 돌아가기
  }
  if (!st.chat) return;
  st.ending = true;
  stopTimer();
  drawControls();
  if (ui) {
    ui.alert.className = "chat-alert info";
    ui.alert.textContent = "오늘 대화를 정리하고 있어요…";
  }
  let r = { go: "home" };
  try {
    r = await call("end_chat", personaChoice);
  } finally {
    st.chat = null;
    st.ending = false;
    st.opening = false;
    st.openError = null;
    onActiveChange(false);
  }
  if (r.saved_persona) toast(`"${r.saved_persona}"를 저장했어요 · 다음 대화부터 바로 고를 수 있어요`, { ok: true, ms: 7000 });
  if (next) {
    if (r.go === "daily") toast("지난 대화는 일일 리포트에 저장했어요", { ok: true });
    return next();
  }
  goTo(r.go);
}

// 대화 중 모드 바꾸기: 지금 대화를 끝내고(리포트 저장) 새 모드로 시작한다
function switchMode(mode) {
  if (!st.chat || mode === st.chat.mode) return;
  endChat(() => startChat(mode));
}

function showError(text) {
  if (!ui) return toast(text, { error: true });
  ui.alert.className = "chat-alert";
  ui.alert.textContent = text;
  clearTimeout(ui.alertJob);
  ui.alertJob = setTimeout(() => { if (ui) ui.alert.textContent = ""; }, ERROR_MS);
}

// ----- 음성 -----
async function speak(text) {
  const r = await call("speak", text);
  if (r.error) showError(r.error);
}

async function micDown(e) {
  e.preventDefault();
  if (st.sending || st.opening || !st.micReady || st.recording || st.transcribing) return;
  const r = await call("mic_start");
  if (r.error) return showError(r.error);
  st.recording = true;
  drawMic();
}

async function micUp() {
  if (!st.recording) return;
  st.recording = false;
  st.transcribing = true;
  drawMic();
  const r = await call("mic_stop");
  st.transcribing = false;
  drawMic();
  if (r.error) return showError(r.error);
  if (r.text) send(r.text, true);
}

// ----- 그리기 -----
/** enter: 방금 온 말이면 아래에서 살짝 올라오며 나타난다 (화면을 다시 그릴 때는 그냥). */
function appendMessage(msg, enter = false) {
  if (!ui || !ui.list) return null;
  const el = renderMessage(msg, { onSpeak: st.speech ? speak : null, onSave: saveSentence,
    saved: Boolean(msg.autosaved) });
  if (enter) el.classList.add("enter");
  const promo = st.chat && st.chat.promo;
  const persona = st.chat && st.chat.persona;
  if (persona && msg.role === "ai") {
    const av = el.querySelector(".avatar");
    if (av) { av.textContent = persona.initials; av.classList.add("persona-av"); }
  }
  const avatar = promo && msg.role === "ai" && promo.role_ko ? el.querySelector(".avatar") : null;
  if (avatar) {   // 승급전: AI가 맡은 역할 이름표
    avatar.textContent = promo.role_ko;
    avatar.classList.add("role");
    avatar.setAttribute("aria-label", `AI 역할: ${promo.role_ko}`);
  }
  ui.list.append(el);
  scrollBottom();
  return el;
}

const mmss = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

// 승급전 헤더 (시안 5-2): 대화 시간·교정·이번 티어 표현
function promoHeader(p) {
  const meter = (key, label) => {
    const value = h("span", { class: "pm-value" });
    const bar = h("i");
    const sub = h("div", { class: "pm-sub" });
    const el = h("div", { class: `pm pm-${key}` }, h("div", { class: "pm-top" }, h("span", { text: label }), value),
      h("div", { class: "pm-bar" }, bar), sub);
    return { el, value, bar, sub };
  };
  const meters = { time: meter("time", "대화 시간"), corr: meter("corr", "교정"), expr: meter("expr", "이번 티어 표현") };
  const quit = h("button", { class: "link-btn on-deep", text: "도전 그만하기" });
  let armed = false;
  quit.addEventListener("click", () => {
    if (!armed) {   // 두 번 눌러야 그만둔다
      armed = true;
      quit.textContent = "정말 그만할까요? 한 번 더 누르면 실패로 끝나요";
      setTimeout(() => { armed = false; quit.textContent = "도전 그만하기"; }, 4000);
      return;
    }
    endChat();
  });
  const el = h("section", { class: "promo-head", "aria-label": "승급전 진행 상황" },
    h("div", { class: "promo-head-top" },
      p.next_tier ? hex(p.rank + 1, p.next_tier.id, "small") : null,
      h("b", { class: "grow", text: `${p.next_tier ? p.next_tier.name : ""} 승급전 · ${p.mission}` }), quit),
    h("div", { class: "promo-meters" }, meters.time.el, meters.corr.el, meters.expr.el));
  return { el, meters };
}

function drawPromo() {
  if (!ui || !ui.promo || !st.chat || !st.chat.promo) return;
  const p = st.chat.promo;
  const { time, corr, expr } = ui.promo.meters;
  const s = Math.min(p.seconds, p.max_seconds);
  fill(time.value, h("b", { text: mmss(s) }), ` / ${mmss(p.goal_seconds)}`);
  time.bar.style.width = `${Math.min(100, (s / p.goal_seconds) * 100)}%`;
  time.sub.textContent = s < p.goal_seconds ? `${mmss(p.goal_seconds - s)} 더 이어 가요`
    : `시간 조건 완료 · ${mmss(Math.max(0, p.max_seconds - s))} 안에 나머지를 채워요`;
  time.el.classList.toggle("ok", s >= p.goal_seconds);
  fill(corr.value, h("b", { text: `${p.corrections}번` }), ` / ${p.max_corrections}번까지`);
  corr.bar.style.width = `${Math.min(100, (p.corrections / p.max_corrections) * 100)}%`;
  const left = p.max_corrections - p.corrections + 1;
  corr.sub.textContent = left > 1 ? `${left}번 더 받으면 실패` : "한 번 더 받으면 실패";
  fill(expr.value, h("b", { text: `${p.used.length}개` }), ` / ${p.need_expressions}개`);
  expr.bar.style.width = `${Math.min(100, (p.used.length / p.need_expressions) * 100)}%`;
  const rest = p.expressions.filter((e) => !p.used.includes(e));
  expr.sub.textContent = [p.used.length ? `${p.used.join(", ")} 사용 완료` : "", rest.length ? `${rest.join(", ")} 남음` : ""]
    .filter(Boolean).join(" · ");
  expr.el.classList.toggle("ok", p.used.length >= p.need_expressions);
}

function drawPending() {
  if (!ui || !ui.pending) return;
  fill(ui.pending);
  if (st.pendingText !== null) {
    const mine = renderMessage({ role: "user", text: st.pendingText, via_voice: st.pendingVoice }, { pending: true });
    if (!ui.pendingShown) mine.classList.add("enter");   // 보낸 순간 한 번만
    ui.pendingShown = true;
    ui.pending.append(mine);
  } else {
    ui.pendingShown = false;
  }
  if (st.opening || st.sending) ui.pending.append(typingBubble());
  if (st.openError) {
    ui.pending.append(h("div", { class: "open-error", role: "alert" }, h("span", { text: st.openError }),
      h("button", { class: "btn pill", text: "다시 시도", onclick: openConversation })));
  }
  scrollBottom();
}

function drawTime() {
  if (!ui || !st.goal) return;
  const { done, goal } = st.goal;
  const finished = goal > 0 && done >= goal;
  ui.time.textContent = finished ? `오늘 목표 완료 ${done} / ${goal}분` : `오늘 ${done} / ${goal}분`;
  ui.time.classList.toggle("goal-done", finished);
}

function drawMic() {
  if (!ui || !ui.mic) return;
  const b = ui.mic;
  b.classList.toggle("recording", st.recording);
  b.classList.toggle("waiting", !st.micReady);
  b.disabled = !st.micReady || st.transcribing || st.sending || st.opening || st.starting;
  fill(b, st.micReady ? (st.transcribing ? "…" : icon("mic")) : "음성 준비 중…");
  b.setAttribute("aria-label", st.recording ? "녹음 중, 떼면 보내기" : "누르고 말하기");
}

function drawControls() {
  if (!ui) return;
  ui.sendBtn.disabled = st.sending || st.ending || st.starting;
  if (ui.endBtn) ui.endBtn.disabled = st.ending;
  drawMic();
}

function scrollBottom() {
  if (!ui || !ui.scroll) return;
  requestAnimationFrame(() => { if (ui && ui.scroll) ui.scroll.scrollTop = ui.scroll.scrollHeight; });
}

function autoGrow() {
  const t = ui.input;
  t.style.height = "auto";
  t.style.height = `${Math.min(160, t.scrollHeight)}px`;
}

// 모드 고르기 창 (시안 3-1). 고르면 바로 대화를 시작한다.
function modePopover(data, onClose, { current = data.default, onPick = startChat, onCustom = (id) => startCustom(id),
  note = null } = {}) {
  const row = (m) => h("button", { class: "mode-row" + (m.id === current ? " current" : ""), role: "menuitem",
    "aria-current": m.id === current ? "true" : null, onclick: () => { onClose(); onPick(m.id); } },
  h("span", { class: "mode-row-text" }, h("span", { class: "mode-row-name", text: m.label }),
    h("span", { class: "mode-row-desc", text: m.topic ? `${m.desc} · 오늘: ${m.topic}` : m.desc })),
  m.recommended ? h("span", { class: "badge persona", text: "오늘의 추천" })
    : m.default ? h("span", { class: "badge persona", text: "기본" }) : null);
  const customRow = (m) => h("div", { class: "mode-row-wrap" + (m.id === current ? " current" : "") },
    h("button", { class: "mode-row" + (m.badge === "방금 저장" ? " fresh" : ""), role: "menuitem",
      "aria-current": m.id === current ? "true" : null, onclick: () => { onClose(); onCustom(m.id); } },
    h("span", { class: "mode-row-text" }, h("span", { class: "mode-row-name", text: m.label }),
      h("span", { class: "mode-row-desc", text: m.desc })),
    h("span", { class: "badge persona", text: m.badge })),
    h("button", { class: "mode-edit", text: "수정", "aria-label": `${m.label} 고치기·지우기`,
      onclick: () => { onClose(); goTo("persona", { id: m.id }); } }));
  const custom = data.custom.length
    ? data.custom.map(customRow)
    : h("p", { class: "mode-empty", text: "나만의 대화 상대를 만들어 연습해 보세요" });
  return h("div", { class: "mode-pop", role: "menu", "aria-label": "대화 모드" },
    note ? h("p", { class: "mode-note", text: note }) : null,
    h("div", { class: "mode-sec", text: "기본 모드" }),
    data.modes.map(row),
    h("div", { class: "mode-divider" }),
    h("div", { class: "mode-sec persona", text: "내 커스텀" }),
    custom,
    h("button", { class: "mode-new", text: "+ 새 커스텀 만들기", onclick: () => { onClose(); goTo("persona"); } }));
}

function composer(modeLabel, { picker = false, onToggle = null } = {}) {
  const input = h("textarea", { rows: 1, placeholder: "영어로 입력하세요",
    "aria-label": "보낼 문장 (Enter 보내기 · Shift+Enter 줄바꿈)" });
  input.addEventListener("input", autoGrow);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });
  const modeBtn = h("button", { class: "mode-btn", "aria-haspopup": "menu", "aria-expanded": String(picker),
    onclick: onToggle }, `${modeLabel} ▲`);
  const sendBtn = h("button", { class: "btn primary send-btn", text: "보내기", onclick: () => send() });
  let mic = null;
  if (st.speech && st.hasMic) {
    mic = h("button", { class: "btn icon mic-btn" });
    mic.addEventListener("pointerdown", micDown);
    mic.addEventListener("pointerup", micUp);
    mic.addEventListener("pointerleave", micUp);
  }
  return { el: h("div", { class: "composer" }, modeBtn, input, mic, sendBtn), input, sendBtn, mic, modeBtn };
}

function renderPicker(root, voice = false) {
  const time = h("span", { class: "chat-time" });
  const alert = h("div", { class: "chat-alert", role: "alert" });
  const popHost = h("div", { class: "mode-pop-host" });
  let open = true;
  const comp = composer("일상 대화", { picker: true, onToggle: () => setOpen(!open) });
  function setOpen(v) {
    open = v;
    popHost.hidden = !v;
    comp.modeBtn.setAttribute("aria-expanded", String(v));
  }
  const onKey = (e) => { if (e.key === "Escape" && open) setOpen(false); };
  document.addEventListener("keydown", onKey);

  const intro = h("p", {}, "모드를 고르면 AI가 먼저 말을 걸어요. 고르지 않고 입력하면 ", h("b", { text: "일상 대화" }), "로 시작해요");
  const resumeHost = h("div", { class: "resume-host" });
  root.append(h("div", { class: "screen fill" },
    h("div", { class: "chat-head" }, h("h1", { class: "title", text: "대화" }), h("span", { class: "spacer" }), time),
    resumeHost,
    h("div", { class: "chat-intro" }, h("h2", { text: "어떤 모드로 이야기할까요?" }), intro),
    alert, popHost, comp.el));

  const mine = { input: comp.input, sendBtn: comp.sendBtn, mic: comp.mic, time, alert, alertJob: null, mode: "daily" };
  ui = mine;
  call("resume_info").then((r) => {   // 끝내지 않은 지난 대화: 이어서 할지 묻는다 (모드를 고르거나 입력하면 새로 시작)
    if (ui !== mine || !r.pending) return;
    setOpen(false);   // 카드에 먼저 눈이 가도록 모드 창은 접어 둔다 (모드 버튼으로 다시 연다)
    fill(resumeHost, resumeCard(r.pending, { onNew: () => { fill(resumeHost); setOpen(true); comp.input.focus(); } }));
  });
  call("modes").then((data) => {
    if (ui !== mine) return;
    st.goal = data.goal;
    mine.mode = data.default;
    let current = data.default;
    const fresh = data.custom.find((m) => m.badge === "방금 저장");
    if (fresh) {   // 방금 저장한 프리셋 (시안 4-5): 골라 둔 채로 보여 준다
      mine.mode = `custom:${fresh.id}`;
      current = fresh.id;
      comp.modeBtn.textContent = `${fresh.label} ▲`;
      comp.modeBtn.classList.add("persona");
      fill(intro, "저장한 커스텀 페르소나는 모드 목록 아래쪽에 모여 있어요. 입력하면 ", h("b", { text: fresh.label }), "로 시작해요");
    }
    drawTime();
    fill(popHost, modePopover(data, () => setOpen(false), { current, onPick: (id) => startChat(id, { ask: false }) }));
  });
  drawControls();
  if (voice && comp.mic) {   // 홈의 '음성으로 대화하기': 마이크 버튼으로 안내
    comp.mic.focus();
    alert.className = "chat-alert info";
    alert.textContent = "마이크 버튼을 누른 채로 말하면 대화가 시작돼요";
  } else {
    if (voice) {
      alert.className = "chat-alert info";
      alert.textContent = "마이크를 찾지 못했어요. 글로 먼저 시작해 보세요";
    }
    comp.input.focus();
  }
  return () => {
    document.removeEventListener("keydown", onKey);
    clearTimeout(mine.alertJob);
    if (ui === mine) ui = null;
  };
}

export function render(root, ctx = {}) {
  document.body.classList.add("in-chat");
  if (!st.chat) {
    const done = renderPicker(root, Boolean(ctx.params && ctx.params.voice));
    return () => { done(); document.body.classList.remove("in-chat"); };
  }

  const endBtn = h("button", { class: "link-btn", text: "대화 끝내고 리포트 보기", onclick: () => endChat() });
  const list = h("div", { class: "msg-list" });
  const pending = h("div", { class: "msg-list" });
  const scroll = h("div", { class: "chat-scroll" }, list, pending);
  const time = h("span", { class: "chat-time" });
  const alert = h("div", { class: "chat-alert", role: "alert" });
  // 모드 버튼: 고르기 창을 입력창 위에 띄운다
  const popHost = h("div", { class: "mode-pop-float", hidden: true });
  let popOpen = false;
  const comp = composer(st.chat.mode_label, { onToggle: () => setPop(!popOpen) });
  function setPop(v) {
    if (v && (st.sending || st.ending)) return;
    popOpen = v;
    popHost.hidden = !v;
    comp.modeBtn.setAttribute("aria-expanded", String(v));
    if (!v) return;
    fill(popHost, h("div", { class: "mode-pop" }, h("div", { class: "md-loading" }, h("span", { class: "spinner" }))));
    call("modes").then((data) => {
      if (!popOpen) return;
      fill(popHost, modePopover(data, () => setPop(false), {
        current: st.chat && (st.chat.persona ? st.chat.persona.id : st.chat.mode), onPick: switchMode,
        onCustom: (id) => { if (!st.chat || !st.chat.persona || st.chat.persona.id !== id) endChat(() => startCustom(id)); },
        note: "다른 모드를 고르면 지금 대화를 끝내고(리포트에 저장) 새 모드로 시작해요" }));
    });
  }
  const onPopKey = (e) => { if (e.key === "Escape" && popOpen) setPop(false); };
  const onPopDown = (e) => { if (popOpen && !popHost.contains(e.target) && !comp.modeBtn.contains(e.target)) setPop(false); };
  document.addEventListener("keydown", onPopKey);
  document.addEventListener("pointerdown", onPopDown);

  const promo = st.chat.promo ? promoHeader(st.chat.promo) : null;
  if (promo) comp.modeBtn.hidden = true;   // 승급전 중에는 모드를 바꾸지 않는다
  if (st.chat.persona) comp.modeBtn.classList.add("persona");
  root.append(h("div", { class: "screen fill" },
    promo ? promo.el : h("div", { class: "chat-head" },
      h("h1", { class: "title", text: "대화" }),
      st.chat.persona ? h("span", { class: "badge persona", text: `${st.chat.persona.name} · ${st.chat.persona.who}` })
        : h("span", { class: "badge brand", text: st.chat.mode_label }),
      st.chat.topic && !st.chat.persona ? h("span", { class: "chat-topic", text: st.chat.topic }) : null,
      h("span", { class: "chat-hint", text: HINT }),
      h("span", { class: "spacer" }), time, endBtn),
    alert, scroll, h("div", { class: "composer-wrap" }, popHost, comp.el)));

  const mine = { input: comp.input, sendBtn: comp.sendBtn, endBtn: promo ? null : endBtn, mic: comp.mic, list, pending,
    scroll, time, alert, alertJob: null, promo };
  ui = mine;
  if (st.chat.prior && st.chat.prior.length) {   // 다른 날 남겨 둔 대화를 이어 가는 중
    list.append(h("div", { class: "prior-label", text: `${st.chat.prior_date} 대화` }));
    st.chat.prior.forEach((m) => appendMessage(m)?.classList.add("prior"));
    list.append(h("div", { class: "prior-label now", text: "오늘 이어서" }));
  }
  st.chat.messages.forEach((m) => appendMessage(m));
  const detach = attachMiniDict(scroll, { onSpeak: st.speech ? speak : null, onSaved: loadTerms, go: goTo });
  loadTerms();
  drawPending();
  drawTime();
  drawControls();
  drawPromo();
  if (ctx.params && ctx.params.voice && comp.mic) {   // '음성으로 도전하기'
    comp.mic.focus();
    alert.className = "chat-alert info";
    alert.textContent = "마이크 버튼을 누른 채로 말해 보세요";
  } else comp.input.focus();
  return () => {
    document.removeEventListener("keydown", onPopKey);
    document.removeEventListener("pointerdown", onPopDown);
    detach();
    clearTimeout(mine.alertJob);
    if (ui === mine) ui = null;
    document.body.classList.remove("in-chat");
  };
}
