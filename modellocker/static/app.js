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
    ml.copyText(code.innerText).then(() => {
      if (copy.classList.contains("done")) return;
      copy.classList.add("done");
      ml.swap(copy, ml.TICK + "Copied", true);
      setTimeout(() => { ml.swap(copy, "Copy"); copy.classList.remove("done"); }, 1500);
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

// Accent: this browser's choice, saved like the theme. Picking the server's default forgets the choice, so a
// later change of the default on the Settings page reaches this browser again.
document.querySelectorAll("[data-accent-switch]").forEach((group) => {
  const root = document.documentElement;
  const show = () => group.querySelectorAll("button").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.accentSet === root.dataset.accent)));
  group.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-accent-set]");
    if (!b) return;
    const v = b.dataset.accentSet;
    root.dataset.accent = v;
    try { v === root.dataset.accentDefault ? localStorage.removeItem("ml-accent") : localStorage.setItem("ml-accent", v); } catch (_) {}
    show();
  });
  show();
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
      if (form.dataset.done) ml.toast(form.dataset.done);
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

// Watch / unwatch a publisher in place (the label swaps through a blur, a toast confirms).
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
    ml.swap(b, (now ? "Watching " : "Watch ") + org);
    b.classList.toggle("on", now);
    b.disabled = false;
    ml.toast(now ? "Watching " + org + ": new models show under Discovered" : "Stopped watching " + org);
  }).catch(() => form.submit());
});

// ---- Motion helpers. Everything here is decoration: with reduced motion it still works, just without movement.
const ml = window.ml = {
  calm: matchMedia("(prefers-reduced-motion: reduce)").matches,
  TICK: '<svg class="tick" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.5l3 3 6-6.5"/></svg>',
  // swap an element's text (or html) through a short blur
  swap(el, content, html) {
    const set = () => { if (html) el.innerHTML = content; else el.textContent = content; };
    if (ml.calm) return set();
    el.classList.remove("swap-in"); el.classList.add("swap-out");
    setTimeout(() => { set(); el.classList.remove("swap-out"); void el.offsetWidth; el.classList.add("swap-in"); }, 110);
  },
  // a toast that arrives with a spring and leaves faster than it came
  toast(text, bad) {
    const box = document.getElementById("toasts");
    if (!box) return;
    const t = document.createElement("div");
    t.className = "toast" + (bad ? " bad" : "");
    t.innerHTML = bad ? "" : ml.TICK;
    t.append(text);
    box.append(t);
    setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), ml.calm ? 0 : 170); }, 2600);
  },
  // navigator.clipboard only exists on https and localhost; over plain http (http://nas:8770) fall back to a selection
  copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise((ok, fail) => {
      const ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.append(ta); ta.select();
      try { document.execCommand("copy") ? ok() : fail(new Error("copy refused")); } catch (err) { fail(err); }
      ta.remove();
    });
  },
  shake(el) {
    if (!el || ml.calm) return;
    el.classList.remove("shake"); void el.offsetWidth; el.classList.add("shake");
    el.addEventListener("animationend", () => el.classList.remove("shake"), { once: true });
  },
};

// Server-side confirmations become toasts; error messages shake once when the page shows them.
document.querySelectorAll("[data-toast]").forEach((n) => { ml.toast(n.dataset.toast); n.hidden = true; });
document.querySelectorAll("p.error, .field .error, div.error").forEach((n) => {
  const field = n.closest(".field, label, .row");
  ml.shake(field && field.querySelector("input, select, textarea") || n);
});
// A field the browser refuses (required, pattern, number range) shakes instead of only showing a bubble.
document.addEventListener("invalid", (e) => {
  const el = e.target;
  el.setAttribute("aria-invalid", "true");
  ml.shake(el);
  el.addEventListener("input", () => el.removeAttribute("aria-invalid"), { once: true });
}, true);

// Search boxes get a clear button; the text dissolves, and a search that was already applied is lifted.
document.querySelectorAll(".search").forEach((box) => {
  const input = box.querySelector('input[name="q"]');
  if (!input) return;
  const applied = input.value !== "";
  const clear = document.createElement("button");
  clear.type = "button"; clear.className = "clear"; clear.setAttribute("aria-label", "Clear the search");
  clear.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  box.append(clear);
  const sync = () => box.classList.toggle("has-text", input.value !== "");
  sync();
  input.addEventListener("input", sync);
  clear.addEventListener("click", () => {
    const done = () => {
      input.classList.remove("dissolve"); input.value = ""; sync(); input.focus();
      if (applied) { const f = input.form; if (f) f.requestSubmit ? f.requestSubmit() : f.submit(); }
    };
    if (ml.calm) return done();
    input.classList.add("dissolve");
    setTimeout(done, 170);
  });
});

// The search on Add asks four sources and can take a few seconds: show skeleton rows and say what it's doing.
document.querySelectorAll("form.finder").forEach((form) => {
  form.addEventListener("submit", () => {
    const q = (form.querySelector('input[name="q"]') || {}).value || "";
    if (!q.trim() || (!q.includes(" ") && (q.includes("/") || q.includes(":")))) return;   // a link: the form opens at once
    const src = form.querySelector(".seg a.on");
    const where = src && src.textContent.trim() !== "All" ? src.textContent.trim() : "Hugging Face, Ollama and ModelScope";
    const wrap = document.createElement("div");
    wrap.innerHTML = '<p class="searching shimmer"></p><div class="skel">' + '<div class="skel-row"><i></i><i></i><i></i><i></i></div>'.repeat(6) + "</div>";
    wrap.querySelector(".searching").textContent = "Searching " + where + "…";
    let next = form.nextElementSibling;
    while (next) { const n = next.nextElementSibling; next.remove(); next = n; }
    form.after(wrap);
  });
});
// Opening a result reads the repo or the Ollama tags first: the row says so while it loads.
document.addEventListener("click", (e) => {
  const row = e.target.closest(".srow-hit");
  if (!row || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
  const go = row.querySelector(".go");
  if (go && !row.querySelector(".pill")) { go.textContent = "Reading files…"; go.classList.add("shimmer"); }
});

// Library numbers pop in digit by digit, once per visit.
(() => {
  if (ml.calm) return;
  let seen = false;
  try { seen = sessionStorage.getItem("ml-digits") === "1"; sessionStorage.setItem("ml-digits", "1"); } catch (_) {}
  if (seen) return;
  document.querySelectorAll(".statusbar .v").forEach((v, row) => {
    const first = v.firstChild;
    if (!first || first.nodeType !== 3) return;
    const text = first.textContent;
    const frag = document.createDocumentFragment();
    [...text].forEach((ch, i) => {
      const s = document.createElement("span");
      s.className = /\s/.test(ch) ? "" : "digit";
      s.style.animationDelay = (row * 60 + i * 35) + "ms";
      s.textContent = ch;
      frag.append(s);
    });
    first.replaceWith(frag);
  });
})();
