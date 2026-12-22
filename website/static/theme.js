(() => {
  const storageKey = "chengyi-theme";
  const root = document.documentElement;
  const browserColor = document.querySelector('meta[name="theme-color"]');
  let theme = root.dataset.theme;

  try {
    const savedTheme = localStorage.getItem(storageKey);
    if (savedTheme === "light" || savedTheme === "dark") theme = savedTheme;
  } catch {
    // The switch remains usable when browser storage is unavailable.
  }

  function applyTheme() {
    root.dataset.theme = theme;
    browserColor.content = theme === "light" ? "#f7f7fc" : "#0c0d15";
  }

  applyTheme();

  document.addEventListener("DOMContentLoaded", () => {
    const button = document.querySelector("[data-theme-toggle]");

    function updateButton() {
      const label = theme === "light" ? "切换到深色主题" : "切换到浅色主题";
      button.setAttribute("aria-label", label);
      button.title = label;
    }

    updateButton();
    button.hidden = false;
    button.addEventListener("click", () => {
      theme = theme === "light" ? "dark" : "light";
      applyTheme();
      updateButton();

      try {
        localStorage.setItem(storageKey, theme);
      } catch {
        // The current page still uses the selected theme.
      }
    });
  });
})();
