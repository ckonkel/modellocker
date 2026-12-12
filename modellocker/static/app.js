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

// Forms that need a yes first: data-confirm (title), data-confirm-body, data-confirm-ok, data-confirm-danger.
(() => {
  const dlg = document.getElementById("confirm");
  if (!dlg) return;
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!form.matches("[data-confirm]") || form.dataset.confirmed) return;
    e.preventDefault();
    dlg.querySelector("[data-title]").textContent = form.dataset.confirm;
    dlg.querySelector("[data-body]").textContent = form.dataset.confirmBody || "";
    const ok = dlg.querySelector("[data-ok]");
    ok.textContent = form.dataset.confirmOk || "OK";
    ok.classList.toggle("danger", "confirmDanger" in form.dataset);
    dlg.onclose = () => {
      if (dlg.returnValue === "ok") { form.dataset.confirmed = "1"; form.requestSubmit(); }
    };
    dlg.returnValue = "";
    dlg.showModal();
    ok.focus();
  }, true);
})();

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

// Appearance: Auto follows the system; Light or Dark is saved in this browser.
document.querySelectorAll("[data-theme-switch]").forEach((group) => {
  const root = document.documentElement;
  const show = () => {
    const now = root.dataset.theme || "auto";
    group.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.set === now)));
  };
  group.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-set]");
    if (!b) return;
    const v = b.dataset.set;
    if (v === "auto") delete root.dataset.theme; else root.dataset.theme = v;
    try { v === "auto" ? localStorage.removeItem("ml-theme") : localStorage.setItem("ml-theme", v); } catch (_) {}
    const dark = v === "dark" || (v === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute("content", dark ? "#1a1b1d" : "#ffffff"));
    show();
  });
  show();
});

// Actions without a page load. A form with data-inline posts in the background and removes its [data-row];
// any other form that comes back to the same page keeps the scroll position. Without JS both still work.
document.addEventListener("submit", (e) => {
  const form = e.target;
  if (e.defaultPrevented || (form.method || "get").toLowerCase() !== "post") return;
  if (!form.matches("[data-inline]")) {
    try { sessionStorage.setItem("ml-scroll", JSON.stringify({ path: location.pathname + location.search, y: scrollY })); } catch (_) {}
    return;
  }
  e.preventDefault();
  const row = form.closest("[data-row]");
  form.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  fetch(form.action, { method: "POST", body: new FormData(form), redirect: "manual" })
    .then((r) => {
      if (r.type !== "opaqueredirect" && !r.ok) throw new Error(r.status);
      if (!row) return location.reload();
      row.classList.add("leaving");
      const badge = document.querySelector('nav a[href="' + location.pathname + '"] .count');
      if (badge) { const n = parseInt(badge.textContent, 10) - 1; if (n > 0) badge.textContent = n; else badge.remove(); }
      setTimeout(() => {
        const list = row.parentElement;
        row.remove();
        if (list && !list.querySelector("[data-row]")) location.reload();   // last one: show the empty state
      }, 180);
    })
    .catch(() => form.submit());
});
(() => {
  try {
    const saved = JSON.parse(sessionStorage.getItem("ml-scroll") || "null");
    sessionStorage.removeItem("ml-scroll");
    if (saved && saved.path === location.pathname + location.search) scrollTo(0, saved.y);
  } catch (_) {}
})();

// Watch / unwatch a publisher in place.
document.addEventListener("submit", (e) => {
  const form = e.target;
  if (e.defaultPrevented || !form.matches("[data-inline-toggle]")) return;
  e.preventDefault();
  const b = form.querySelector("button"), on = form.querySelector('[name="on"]');
  const org = form.querySelector('[name="org"]').value;
  b.disabled = true;
  fetch(form.action, { method: "POST", body: new FormData(form), redirect: "manual" }).then((r) => {
    if (r.type !== "opaqueredirect" && !r.ok) throw new Error(r.status);
    const now = on.value === "1";
    on.value = now ? "0" : "1";
    b.textContent = (now ? "Watching " : "Watch ") + org;
    b.classList.toggle("on", now);
    b.disabled = false;
  }).catch(() => form.submit());
});
