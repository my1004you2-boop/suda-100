// 대화 화면. 대화 자체(세션)는 Python이 들고 있고, 여기는 보여 주기와 입력만 맡는다.
// 다른 메뉴로 갔다 와도 대화와 타이머는 계속된다.
import { call } from "../bridge.js";
import { fill, h, icon, toast } from "../dom.js";
import { renderMessage, typingBubble } from "../messages.js";
import { modePicker } from "./home.js";

const ERROR_MS = 5000;

const st = {
  chat: null,          // {mode, mode_label, topic, messages}
  sending: false,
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

export async function startChat(mode) {
  if (st.chat) return goTo("chat");
  const r = await call("start_chat", mode);
  if (r.need_key) return goTo("settings", { needKey: true });
  st.chat = r.chat;
  st.openError = null;
  startTimer();
  onActiveChange(true);
  goTo("chat");
  if (!st.chat.messages.length) openConversation();
}

async function openConversation() {
  st.opening = true;
  st.openError = null;
  drawPending();
  const chat = st.chat;
  const r = await call("opening");
  if (chat !== st.chat || r.gone) return;
  st.opening = false;
  if (r.message) {
    st.chat.messages.push(r.message);
    appendMessage(r.message);
  } else {
    st.openError = r.error || "AI에 연결하지 못했어요.";
  }
  drawPending();
}

// ----- 시간 -----
async function tick(seconds) {
  try {
    const r = await call("tick", seconds, !document.hidden);
    st.goal = { done: r.done, goal: r.goal };
    st.micReady = r.mic_ready;
    drawTime();
    drawMic();
  } catch (e) {
    console.error(e);  // 한 번 실패해도 타이머는 계속 돈다
  }
}

function startTimer() {
  if (timer) return;
  tick(0);  // 목표 막대를 바로 채운다 (시간은 세지 않음)
  timer = setInterval(() => tick(1), 1000);
}

function stopTimer() {
  clearInterval(timer);
  timer = null;
}

// ----- 보내기 -----
async function send(text = null, viaVoice = false) {
  if (st.sending || !st.chat || !st.chat.messages.length) return;
  if (text === null) {
    text = ui.input.value.trim();
    ui.input.value = "";
    autoGrow();
  }
  if (!text) return;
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
    r.messages.forEach(appendMessage);
  } else {
    // 보낸 문장(음성이면 알아들은 문장)을 입력창에 돌려준다. 그새 쓴 글은 지우지 않는다
    if (ui) {
      ui.input.value = `${text} ${ui.input.value.trim()}`.trim();
      autoGrow();
    }
    showError(r.error);
  }
}

async function endChat() {
  if (!st.chat || st.sending || st.ending) return;
  st.ending = true;
  stopTimer();
  drawControls();
  if (ui) {
    ui.alert.className = "chat-alert info";
    ui.alert.textContent = "오늘 대화를 정리하고 있어요…";
  }
  let r = { go: "home" };
  try {
    r = await call("end_chat");
  } finally {
    st.chat = null;
    st.ending = false;
    st.opening = false;
    st.openError = null;
    onActiveChange(false);
  }
  goTo(r.go);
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
  if (st.sending || !st.micReady || st.recording || st.transcribing) return;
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
function appendMessage(msg) {
  if (!ui) return;
  ui.list.append(renderMessage(msg, { onSpeak: st.speech ? speak : null }));
  scrollBottom();
}

function drawPending() {
  if (!ui) return;
  fill(ui.pending);
  if (st.pendingText !== null) {
    ui.pending.append(renderMessage({ role: "user", text: st.pendingText, via_voice: st.pendingVoice }, { pending: true }));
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
  ui.time.textContent = finished ? `오늘 목표 완료  ${done} / ${goal}분` : `오늘 ${done} / ${goal}분`;
  ui.time.classList.toggle("goal-done", finished);
  ui.barFill.style.width = `${goal ? Math.min(100, (done / goal) * 100) : 100}%`;
  ui.bar.classList.toggle("done", finished);
}

function drawMic() {
  if (!ui || !ui.mic) return;
  const b = ui.mic;
  b.classList.toggle("recording", st.recording);
  b.classList.toggle("waiting", !st.micReady);
  b.disabled = !st.micReady || st.transcribing || st.sending;
  fill(b, st.micReady ? (st.transcribing ? "…" : icon("mic")) : "음성 준비 중…");
  b.setAttribute("aria-label", st.recording ? "녹음 중, 떼면 보내기" : "누르고 말하기");
}

function drawControls() {
  if (!ui) return;
  ui.sendBtn.disabled = st.sending || st.ending;
  ui.endBtn.disabled = st.ending;
  drawMic();
}

function scrollBottom() {
  if (!ui) return;
  requestAnimationFrame(() => { if (ui) ui.scroll.scrollTop = ui.scroll.scrollHeight; });
}

function autoGrow() {
  const t = ui.input;
  t.style.height = "auto";
  t.style.height = `${Math.min(160, t.scrollHeight)}px`;
}

export function render(root) {
  if (!st.chat) {
    // 진행 중인 대화가 없으면 모드를 골라 시작한다
    root.append(h("div", { class: "screen" },
      h("div", { class: "screen-head" }, h("div", { class: "grow" }, h("h1", { class: "title", text: "대화" }),
        h("p", { class: "subtitle", text: "모드를 골라 대화를 시작해 보세요" }))),
      modePicker()));
    return () => {};
  }

  const input = h("textarea", { rows: 1, placeholder: "영어로 편하게 말해 보세요 (Enter 보내기 · Shift+Enter 줄바꿈)",
    "aria-label": "보낼 문장" });
  input.addEventListener("input", autoGrow);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });
  const sendBtn = h("button", { class: "btn primary", text: "보내기", onclick: () => send() });
  const endBtn = h("button", { class: "link-btn", text: "대화 끝내고 리포트 보기", onclick: endChat });
  let mic = null;
  if (st.speech && st.hasMic) {
    mic = h("button", { class: "btn icon mic-btn" });
    mic.addEventListener("pointerdown", micDown);
    mic.addEventListener("pointerup", micUp);
    mic.addEventListener("pointerleave", micUp);
  }
  const barFill = h("i", { style: "width: 0" });
  const bar = h("div", { class: "bar chat-bar", role: "presentation" }, barFill);
  const list = h("div", { class: "msg-list" });
  const pending = h("div", { class: "msg-list" });
  const scroll = h("div", { class: "chat-scroll" }, list, pending);
  const time = h("span", { class: "chat-time" });
  const alert = h("div", { class: "chat-alert", role: "alert" });

  root.append(h("div", { class: "screen fill" },
    h("div", { class: "chat-head" },
      h("h1", { class: "title", text: "대화" }),
      h("span", { class: "chip", text: st.chat.mode_label }),
      st.chat.topic ? h("span", { class: "muted small", text: st.chat.topic }) : null,
      h("span", { class: "spacer" }), time, endBtn),
    bar, alert, scroll,
    h("div", { class: "composer" }, input, mic, sendBtn)));

  ui = { input, sendBtn, endBtn, mic, bar, barFill, list, pending, scroll, time, alert, alertJob: null };
  st.chat.messages.forEach(appendMessage);
  drawPending();
  drawTime();
  drawControls();
  input.focus();
  return () => { clearTimeout(ui && ui.alertJob); ui = null; };
}
