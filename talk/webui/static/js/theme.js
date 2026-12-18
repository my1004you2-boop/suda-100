// 화면 테마: light / dark / system. system은 기기(Windows) 설정을 따른다.

const media = window.matchMedia("(prefers-color-scheme: dark)");
let preference = "system";

export function resolveTheme(pref) {
  if (pref === "light" || pref === "dark") return pref;
  return media.matches ? "dark" : "light";
}

export function applyTheme(pref) {
  preference = pref;
  document.documentElement.dataset.theme = resolveTheme(pref);
}

export function currentPreference() {
  return preference;
}

media.addEventListener("change", () => {
  if (preference === "system") applyTheme("system");
});
