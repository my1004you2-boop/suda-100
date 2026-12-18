// 앱 틀: 사이드바 메뉴와 화면 전환(#/이름).
import { call, onEvent } from "./bridge.js";
import { fill, h, toast } from "./dom.js";
import { applyTheme } from "./theme.js";
import * as home from "./screens/home.js";
import * as chat from "./screens/chat.js";
import * as daily from "./screens/daily.js";
import * as weekly from "./screens/weekly.js";
import * as history from "./screens/history.js";
import * as settings from "./screens/settings.js";
import { soon } from "./screens/soon.js";

const NAV = [
  ["home", "홈"], ["chat", "대화"], ["daily", "일일 리포트"], ["weekly", "주간 리포트"],
  ["vocab", "단어장"], ["dict", "사전"], ["history", "기록"], ["settings", "설정"],
];

const SCREENS = {
  home, chat, daily, weekly, history, settings,
  vocab: soon("단어장", "대화에서 고친 표현과 저장한 단어가 여기에 모여요. 다음 업데이트에서 열려요."),
  dict: soon("사전", "영한·한영 사전은 다음 업데이트에서 열려요."),
};

const main = document.getElementById("main");
const nav = document.getElementById("nav");
let boot = { speech: false, has_mic: false };
let cleanup = null;
let params = {};

function go(name, p = {}) {
  params = p;
  const target = `#/${name}`;
  if (location.hash === target) route();
  else location.hash = target;
}

function current() {
  const name = location.hash.replace(/^#\//, "").split("?")[0];
  return SCREENS[name] ? name : "home";
}

function drawNav() {
  const name = current();
  fill(nav, ...NAV.map(([id, label]) => h("a", { href: `#/${id}`, "aria-current": id === name ? "page" : null },
    label, id === "chat" && chat.chatActive() ? h("span", { class: "nav-dot", title: "대화 중", "aria-label": "대화 중" }) : null)));
}

function route() {
  if (cleanup) cleanup();
  cleanup = null;
  const name = current();
  drawNav();
  fill(main);
  main.scrollTop = 0;
  const ctx = { params, speech: boot.speech, hasMic: boot.has_mic, go, refreshNav: drawNav };
  params = {};
  cleanup = SCREENS[name].render(main, ctx) || null;
}

async function start() {
  boot = await call("boot");
  const q = new URLSearchParams(location.search);
  applyTheme(q.has("preview") && q.get("theme") ? q.get("theme") : boot.theme);  // 미리보기 스크린샷용
  requestAnimationFrame(() => requestAnimationFrame(() => document.documentElement.classList.remove("booting")));
  chat.initChat({ speech: boot.speech, hasMic: boot.has_mic, onActive: drawNav, go });
  await chat.resumeIfActive();
  window.addEventListener("hashchange", route);
  route();
  onEvent((e) => {
    if (e.type === "startup_done" && ["home", "daily"].includes(current())) route();
    if (e.type === "startup_done" && e.weekly && current() !== "home") {
      toast("지난주 평가서가 도착했어요", { actions: [{ label: "보기", run: () => go("weekly") }] });
    }
  });
}

start().catch((e) => {
  console.error(e);
  document.documentElement.classList.remove("booting");
  fill(main, h("div", { class: "empty" }, h("div", { class: "empty-title", text: "앱을 여는 중에 문제가 생겼어요" }),
    h("div", { text: "앱을 다시 켜 주세요." })));
});
