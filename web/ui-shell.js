/* Appearance only. No project state, media controls or network requests. */
(() => {
  "use strict";
  const root = document.documentElement;
  const storageKey = "cutroom-theme";
  const valid = (value) => value === "light" || value === "dark";
  let theme;
  try { theme = localStorage.getItem(storageKey); } catch {}
  // Like pro editors, CUTROOM starts in night mode; Day stays one click away
  // and a saved choice always wins.
  if (!valid(theme)) theme = "dark";

  function applyTheme(value) {
    theme = value;
    root.dataset.theme = theme;
    root.style.colorScheme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#22252a" : "#c2c6cb");
    const button = document.getElementById("themeToggle");
    if (button) {
      button.setAttribute("aria-pressed", String(theme === "dark"));
      button.title = theme === "dark" ? "Switch to day mode" : "Switch to night mode";
      document.getElementById("themeIcon").textContent = theme === "dark" ? "☾" : "☀";
      document.getElementById("themeLabel").textContent = theme === "dark" ? "Night" : "Day";
    }
  }
  applyTheme(theme);

  document.addEventListener("DOMContentLoaded", () => {
    applyTheme(theme);
    document.getElementById("themeToggle")?.addEventListener("click", () => {
      // Cross-fade colors for a moment instead of snapping to the new theme.
      const reducedMotion = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      if (!reducedMotion && root.classList && typeof setTimeout === "function") {
        root.classList.add("flow-theme-switching");
        if (typeof clearTimeout === "function") clearTimeout(applyTheme.fadeTimer);
        applyTheme.fadeTimer = setTimeout(() => root.classList.remove("flow-theme-switching"), 340);
      }
      applyTheme(theme === "dark" ? "light" : "dark");
      try { localStorage.setItem(storageKey, theme); } catch {}
    });
    const chrome = document.getElementById("appChrome");
    if (!chrome) return;
    // One sticky stack. Its real height includes wrapped controls and job status.
    let previousHeight = 0;
    const measure = () => {
      const height = Math.ceil(chrome.getBoundingClientRect().height);
      if (height > 0 && height !== previousHeight) {
        previousHeight = height;
        root.style.setProperty("--app-chrome-height", `${height}px`);
      }
    };
    measure();
    if (window.ResizeObserver) new ResizeObserver(measure).observe(chrome);
    else {
      window.addEventListener("resize", measure);
      new MutationObserver(measure).observe(chrome, { subtree: true, attributes: true, childList: true, characterData: true });
    }
    document.fonts?.ready.then(measure);
  }, { once: true });
})();
