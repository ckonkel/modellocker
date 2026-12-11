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

// Machine form: picking a known card fills its memory; add and remove GPU rows; shared-memory machines hide them.
document.querySelectorAll("[data-machine-form]").forEach((form) => {
  const rows = form.querySelector("[data-gpu-rows]");
  const known = {};
  document.querySelectorAll("#known-gpus option").forEach((o) => { known[o.value.toLowerCase()] = parseFloat(o.dataset.gb) || 0; });
  form.addEventListener("change", (e) => {
    if (e.target.matches("[data-gpu-name]")) {
      const gb = known[e.target.value.trim().toLowerCase()];
      const mem = e.target.closest(".gpu-row").querySelector("[data-gpu-vram]");
      if (gb && mem && !mem.value) mem.value = gb;
      if (gb === 0) {                       // a shared-memory chip (Apple M-series and the like)
        const box = form.querySelector("[data-unified]");
        box.checked = true; form.classList.add("is-unified");
      }
    }
    if (e.target.matches("[data-unified]")) form.classList.toggle("is-unified", e.target.checked);
  });
  form.addEventListener("click", (e) => {
    if (e.target.closest("[data-gpu-add]")) {
      const row = rows.lastElementChild.cloneNode(true);
      row.querySelectorAll("input").forEach((i) => { i.value = ""; });
      rows.appendChild(row);
      row.querySelector("input").focus();
    }
    const rm = e.target.closest("[data-gpu-remove]");
    if (rm) {
      const row = rm.closest(".gpu-row");
      if (rows.children.length > 1) row.remove(); else row.querySelectorAll("input").forEach((i) => { i.value = ""; });
    }
  });
});

// Starter list: running total, quick picks.
document.querySelectorAll("[data-starter]").forEach((form) => {
  const boxes = [...form.querySelectorAll("input[name=source]:not(:disabled)")];
  const sum = form.querySelector("[data-sum]"), go = form.querySelector("[data-go]");
  const update = () => {
    const on = boxes.filter((b) => b.checked);
    const gb = on.reduce((t, b) => t + parseFloat(b.dataset.gb || 0), 0);
    sum.textContent = on.length ? `${on.length} model${on.length > 1 ? "s" : ""}, ${gb.toFixed(1)} GB` : "Nothing ticked";
    go.disabled = !on.length;
    go.textContent = on.length ? `Download ${on.length}` : "Download";
  };
  form.addEventListener("change", update);
  form.addEventListener("click", (e) => {
    const pick = e.target.closest("[data-pick]");
    if (!pick) return;
    boxes.forEach((b) => { b.checked = pick.dataset.pick === "gpu" && b.dataset.level === "gpu"; });
    update();
  });
  update();
});
