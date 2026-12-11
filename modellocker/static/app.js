// Tabs and copy buttons. No framework; the pages work without it.
document.addEventListener("click", (e) => {
  const tab = e.target.closest("[data-tab]");
  if (tab) {
    const group = tab.closest("[data-tabs]");
    group.querySelectorAll("[data-tab]").forEach((b) => b.classList.toggle("on", b === tab));
    group.querySelectorAll("[data-pane]").forEach((p) => p.classList.toggle("on", p.dataset.pane === tab.dataset.tab));
    try { localStorage.setItem("ail-tab-" + group.dataset.tabs, tab.dataset.tab); } catch (_) {}
  }
  const copy = e.target.closest("[data-copy]");
  if (copy) {
    const code = copy.parentElement.querySelector("code");
    navigator.clipboard.writeText(code.innerText).then(() => {
      copy.textContent = "Copied"; copy.classList.add("done");
      setTimeout(() => { copy.textContent = "Copy"; copy.classList.remove("done"); }, 1400);
    });
  }
});
document.querySelectorAll("[data-tabs]").forEach((group) => {
  let want = null;
  try { want = localStorage.getItem("ail-tab-" + group.dataset.tabs); } catch (_) {}
  const btn = want && group.querySelector(`[data-tab="${want}"]`);
  if (btn) btn.click();
});

// A button that just did something stays disabled for a few seconds, so a double click can't undo it.
document.querySelectorAll("button[data-cooldown]").forEach((btn) => {
  const label = btn.querySelector("[data-label]") || btn;
  const text = label.textContent;
  let left = parseInt(btn.dataset.cooldown, 10) || 0;
  const tick = () => {
    if (left <= 0) { btn.disabled = false; label.textContent = text; return; }
    btn.disabled = true; label.textContent = `${text} (${left})`; left -= 1; setTimeout(tick, 1000);
  };
  tick();
});
