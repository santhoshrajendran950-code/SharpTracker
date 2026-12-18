"use strict";
const $ = id => document.getElementById(id);
const S = { user: null, events: [], saved: [], ev: null, spec: null, res: null, id: null,
            shared: false, owner: null, dirty: false, stake: 10, fmt: "us", seq: 0 };

// ---- small helpers ----
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style") for (const [p, x] of Object.entries(v)) el.style.setProperty(p, x);
    else if (k in el && k !== "list") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(Infinity).filter(x => x != null && x !== false));
  return el;
}
async function api(path, body, method) {
  let r;
  try {
    r = await fetch(path, body === undefined && !method ? {} : {
      method: method || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  } catch { throw new Error("Can't reach the server. Check that it's running."); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.error || "Something went wrong. Try again."), { status: r.status });
  return d;
}
let toastTimer;
function toast(msg) {
  $("toast").textContent = msg; $("toast").classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("show"), 3200);
}
const guard = fn => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };
const sup = n => [...String(n)].map(c => "⁰¹²³⁴⁵⁶⁷⁸⁹"[c]).join("");
const sci = n => { const [m, e] = n.toExponential(1).split("e+"); return `${m}×10${sup(e)}`; };
const big = n => Math.abs(n) >= 1e15 ? sci(n) : Math.abs(n) >= 1e9
  ? new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n)
  : Math.round(n).toLocaleString("en");
const us = a => a == null ? "–" : Math.round(Math.abs(a)) === 100 ? "Even" : (a > 0 ? "+" : "−") + big(Math.abs(a));
const toUS = p => !p || p >= 1 ? null : p >= .5 ? -100 * p / (1 - p) : 100 * (1 - p) / p;
const pct = p => p == null ? "–" : p > 0 && p < .001 ? "<0.1%" : (100 * p).toFixed(p < .1 ? 1 : 0) + "%";
const show = p => S.fmt === "pct" ? pct(p) : p >= .9995 ? "−∞" : us(toUS(p));
const team = id => S.ev.teams[id] || { id, name: id, short: id };

// ---- the board ----
function teamRow(g, r, i, side) {
  const id = g[side], t = id && team(id), p = side === "a" ? g.pa : g.pb;
  if (!t) return h("button", { className: "team open", disabled: true }, h("i"), h("small"), h("b", {}, "Open"));
  const slot = S.res.layout.slots[S.res.spec.field.indexOf(id)];
  const picked = g.pick === id, over = g.src === "result";
  const reach = S.res.reach[id]?.[r];
  return h("button", {
    className: "team" + (picked ? " picked" : "") + (picked && over && !g.hit ? " miss" : ""),
    disabled: !(g.a && g.b), "aria-pressed": String(picked), style: t.color ? { "--team": t.color } : {},
    title: `${t.name}: ${pct(reach)} to win this round from here` + (S.ev.teams[id] ? "" : ". No market price."),
    onclick: () => pick(r, i, picked ? null : id),
  }, h("i"), h("small", {}, slot ? String(slot[1]) : ""), h("b", {}, t.short),
     p == null ? null : h("span", {}, over ? (p === 1 ? "Won" : "Lost") : show(p)));
}
function cell(g, r, i) {
  if (g.bye) return h("div", { className: "cell bye" });
  const src = { ml: "Moneyline", yours: "Your line", result: "Final" }[g.src] || "";
  return h("div", { className: "cell" + (g.pick ? " on" : "") },
    r === S.res.games.length - 1 ? champion() : null,
    h("div", { className: "game" }, teamRow(g, r, i, "a"), teamRow(g, r, i, "b")),
    h("div", { className: "under" }, src,
      g.a && g.b && g.src !== "result"
        ? h("button", { onclick: () => lineDialog(g, r), "aria-label": `Set a line for ${team(g.a).name} against ${team(g.b).name}` }, "Set line") : null));
}
function champion() {
  const c = S.res.champion;
  return h("div", { className: "champ" }, c
    ? [h("strong", {}, team(c).short), h("p", {}, `${show(S.res.champion_odds)} to win it all`)]
    : h("p", {}, "Pick every round to crown a champion."));
}
function draw() {
  const R = S.res, board = $("board"), L = R.layout, last = R.games.length - 1;
  const at = [board.scrollLeft, board.scrollTop], focus = document.activeElement?.closest?.(".team")?.dataset.k;
  const mirrored = L.slots.length >= 8;
  const col = (r, from, to, side) => {
    const cls = ["col", side];
    const free = L.reseed && r === 0;             // reseeding: no fixed path to draw
    if (r === last) cls.push("final");
    else if (!free) cls.push("linked");
    if (mirrored && r === last - 1) cls.push("straight");
    if (r > 0 && !(L.reseed && r === 1)) cls.push("fed");
    const games = R.games[r].slice(from, to).map((g, k) => cell(g, r, from + k));
    return h("section", { className: cls.join(" "), "aria-label": L.rounds[r].name },
      h("h2", {}, L.rounds[r].name + (L.reseed && r === 1 ? " (reseeded)" : "")), h("div", { className: "games" }, games));
  };
  const cols = [];
  for (let r = 0; r < last; r++) cols.push(col(r, 0, mirrored ? R.games[r].length / 2 : undefined, "left"));
  cols.push(col(last, 0, 1, "left"));
  if (mirrored) for (let r = last - 1; r >= 0; r--) cols.push(col(r, R.games[r].length / 2, undefined, "right"));
  board.replaceChildren(...cols);
  board.querySelectorAll(".team").forEach((b, n) => b.dataset.k = n);
  [board.scrollLeft, board.scrollTop] = at;
  if (focus) board.querySelector(`.team[data-k="${focus}"]`)?.focus({ preventScroll: true });
  slip(); notes(); buttons();
}
function notes() {
  const e = S.ev, box = [...e.notes];
  const stock = S.spec.size === e.size && S.spec.field.join() === e.field.map(x => x || "").join();
  if (stock && e.field_note) box.unshift(e.field_note);
  if (!S.res.full) box.push("Some slots are empty. Use Edit field to fill them.");
  if (S.owner) box.unshift(`Made by ${S.owner}. Saving makes your own copy.`);
  const t = new Date(e.at * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const links = e.sources.length && !e.estimated
    ? [" Prices from ", ...e.sources.flatMap((s, i) => [i ? ", " : "", h("a", { href: s.url, target: "_blank", rel: "noopener" }, s.title)]), ` at ${t}.`] : [];
  $("notes").replaceChildren(box.join(" "), ...links);
}
function slip() {
  const R = S.res, k = [];
  const dead = R.prob === 0;
  const headline = !R.picked ? "No picks yet" : dead ? "Busted" : us(R.american ?? toUS(R.prob));
  const say = !R.picked ? "Pick winners and the price of your bracket builds here."
    : dead ? "A pick has already lost, so this can't be perfect."
    : (R.prob >= .9995 ? "Nothing left to go wrong" : `1 in ${big(Math.max(1, 1 / R.prob))}`)
      + (R.picked < R.total ? ` that these ${R.picked} picks all hit` : " to be perfect");
  const item = (t, d) => k.push(h("div", {}, h("dt", {}, t), h("dd", {}, d)));
  if (R.picked && !dead) {
    const pays = h("span", { id: "pays" }, money(S.stake / R.prob));
    item("Fair payout", h("span", {}, "$", h("input", { type: "number", min: 1, max: 1e6, value: S.stake, "aria-label": "Stake in dollars",
      oninput: e => { S.stake = Math.max(0, +e.target.value || 0); pays.textContent = money(S.stake / R.prob); } }), " pays ", pays));
  }
  item("Picks", `${R.picked} of ${R.total}`);
  if (R.picked) item("Expected points", `${R.expected_points.toFixed(0)} of ${R.max_points}`);
  if (R.games.some(x => x.some(g => g.src === "result"))) item("Points so far", String(R.points));
  if (R.champion && R.champion_market != null) item(`${team(R.champion).short} title futures`, show(R.champion_market));
  $("slip").replaceChildren(h("div", { className: "big" }, headline), h("div", { className: "say" }, say), h("dl", {}, k));
}
const money = n => "$" + big(n);
function buttons() {
  $("auth").textContent = S.user ? `Log out ${S.user}` : "Log in";
  $("mine").hidden = !S.user;
  $("share").hidden = !S.id;
  $("share").textContent = S.shared ? "Sharing on" : "Share";
  $("save").textContent = S.id && !S.dirty ? "Saved" : "Save";
  $("save").disabled = !!S.id && !S.dirty;
  $("sim").disabled = $("fav").disabled = S.res.picked === S.res.total;
  $("clear").disabled = !S.res.picked;
}

// ---- changes ----
async function reprice(spec, path = "/api/price", extra = {}) {
  const n = ++S.seq;
  const res = await api(path, { ...spec, ...extra });
  if (n !== S.seq) return;
  S.res = res; S.spec = res.spec;
  draw();
}
const edit = guard(async (change, path, extra) => {
  const spec = structuredClone(S.spec);
  change(spec); S.dirty = true;
  if (!path) S.spec = spec;       // quick clicks build on each other
  await reprice(spec, path, extra);
});
const pick = (r, i, id) => edit(s => {
  while (s.picks.length <= r) s.picks.push([]);
  s.picks[r][i] = id;
});

// ---- dialogs ----
function open(wide, ...kids) {
  const d = $("dlg");
  d.className = wide ? "wide" : "";
  d.replaceChildren(...kids.flat(Infinity).filter(Boolean)); if (!d.open) d.showModal();
  d.querySelector("[autofocus]")?.focus();
}
const close = () => $("dlg").close();
$("dlg").addEventListener("click", e => { if (e.target === $("dlg")) close(); });
const cancel = (t = "Cancel") => h("button", { type: "button", onclick: close }, t);

function lineDialog(g, r) {
  const [a, b] = [team(g.a), team(g.b)], err = h("p", { className: "err", role: "alert" });
  const best = S.res.layout.rounds[r].best_of;
  const same = x => [x[0], x[1]].sort().join("|") === [g.a, g.b].sort().join("|");
  const other = h("p", {}, "");
  const input = h("input", { autofocus: true, inputMode: "text", placeholder: us(g.oa).replace("−", "-").replace("Even", "+100"), oninput: () => {
    const p = parse(input.value); other.textContent = p ? `That makes ${b.name} ${us(toUS(1 - p))}.` : ""; } });
  const parse = v => { const n = +v.replace("−", "-").trim(); return Number.isFinite(n) && Math.abs(n) >= 100 ? (n > 0 ? 100 / (n + 100) : -n / (-n + 100)) : null; };
  const drop = s => { s.lines = s.lines.filter(x => !same(x)); };
  open(false, h("h2", {}, `${a.name} against ${b.name}`),
    h("p", {}, (best > 1 ? `This is the price to win the best-of-${best} series. ` : "") + "Your line replaces ours for this matchup, with no house cut."),
    h("form", { onsubmit: e => {
      e.preventDefault();
      if (!parse(input.value)) { err.textContent = "Enter American odds, like -150 or +130."; return; }
      const n = +input.value.replace("−", "-"); close();
      edit(s => { drop(s); s.lines.push([g.a, g.b, n]); });
    } }, h("label", { className: "f" }, `${a.name} to win`, input), other, err,
      h("div", { className: "row" }, h("button", { className: "solid" }, "Set line"),
        g.src === "yours" ? h("button", { type: "button", onclick: () => { close(); edit(drop); } }, "Use our price") : null, cancel())));
}

function fieldDialog() {
  const official = S.ev.size == null && S.ev.id !== "other" && S.ev.field.length;
  const err = h("p", { className: "err", role: "alert" });
  const slots = S.res.layout.slots, inputs = [];
  const lookup = v => { const x = v.trim().toLowerCase(); return Object.values(S.ev.teams).find(t => [t.name, t.short].some(n => n.toLowerCase() === x))?.id || v.trim(); };
  const sizeNow = S.spec.size == null ? "" : String(S.spec.size);
  const size = h("select", { onchange: guard(async () => {
    await edit(s => resize(s, size.value ? +size.value : null)); fieldDialog();
  }) }, official ? h("option", { value: "" }, "Official format") : null,
    [4, 8, 16, 32, 64, 128].map(n => h("option", { value: String(n) }, `${n} teams`)));
  size.value = sizeNow;
  const groups = S.res.layout.sections.map(sec => [sec ? h("h3", {}, sec) : null, h("div", { className: "slots" },
    slots.map((s, i) => [s, i]).filter(([s]) => s && s[0] === sec).sort((x, y) => x[0][1] - y[0][1]).map(([s, i]) => {
      const t = S.spec.field[i];
      const el = h("input", { list: "teams", value: t ? team(t).name : "", maxLength: 60, placeholder: "Empty" });
      inputs.push([i, el]);
      return h("label", {}, h("span", {}, String(s[1])), el);
    }))]);
  const paste = h("textarea", { rows: 6, placeholder: "One name per line, from the top of the draw to the bottom" });
  const apply = async (spec) => {
    try { S.dirty = true; await reprice(spec); close(); } catch (e) { err.textContent = e.message; }
  };
  open(true, h("h2", {}, "Edit field"),
    h("p", {}, "Choose from the list or type any name. A name the futures market doesn't list is priced as a longshot until you set your own lines."),
    h("label", { className: "f" }, "Bracket size", size), err,
    h("form", { onsubmit: e => {
      e.preventDefault();
      const s = structuredClone(S.spec);
      for (const [i, el] of inputs) s.field[i] = el.value.trim() ? lookup(el.value) : null;
      apply(s);
    } }, groups, h("details", {}, h("summary", {}, "Paste a draw"), paste,
        h("button", { type: "button", onclick: () => {
          const names = paste.value.split("\n").map(x => x.replace(/^\s*[([]?\d{1,3}[)\].:]?\s+/, "").replace(/\s*[([](\d{1,2}|WC|Q|LL|PR|[A-Z]{3})[)\]]\s*$/, "").trim()).filter(Boolean);
          if (names.length < 2) { err.textContent = "Paste at least two names, one per line."; return; }
          const s = structuredClone(S.spec);
          let open = S.res.layout.slots.map((x, i) => x ? i : -1).filter(i => i >= 0);
          if (names.length !== open.length) {
            const n = [4, 8, 16, 32, 64, 128].find(n => n >= names.length);
            if (!n) { err.textContent = "A draw can have up to 128 names."; return; }
            s.size = n; s.field = Array(n).fill(null); open = [...Array(n).keys()];
          }
          s.picks = []; open.forEach((i, k) => { s.field[i] = names[k] ? lookup(names[k]) : null; });
          apply(s);
        } }, "Use this draw")),
      h("div", { className: "row" }, h("button", { className: "solid" }, "Update field"),
        S.ev.field.length ? h("button", { type: "button", onclick: () => apply(fresh(S.ev)) }, "Reset to default") : null, cancel())));
}
function seedOrder(n) { let o = [1]; while (o.length < n) { const m = o.length * 2 + 1; o = o.flatMap(s => [s, m - s]); } return o; }
function resize(s, n) {
  s.picks = []; s.size = n;
  if (n == null || n === S.ev.size) { s.size = S.ev.size; s.field = [...S.ev.field]; return; }
  const best = Object.values(S.ev.teams).filter(t => !t.out).sort((a, b) => (b.title || 0) - (a.title || 0));
  s.field = seedOrder(n).map(k => best[k - 1]?.id || null);
}
function fresh(ev) {
  return { event: ev.id, size: ev.size, field: ev.field.length ? [...ev.field] : Array(ev.size || 8).fill(null), picks: [], lines: [] };
}

function authDialog(then, signup = false) {
  const err = h("p", { className: "err", role: "alert" });
  const name = h("input", { autofocus: true, autocomplete: "username", required: true, maxLength: 24 });
  const pw = h("input", { type: "password", autocomplete: signup ? "new-password" : "current-password", required: true, minLength: signup ? 8 : 1 });
  const word = signup ? "Create account" : "Log in";
  open(false, h("h2", {}, word),
    h("p", {}, signup ? "Save as many brackets as you like and share them by link." : "Log in to save and share your brackets."),
    h("form", { onsubmit: async e => {
      e.preventDefault(); err.textContent = "";
      try {
        S.user = (await api(signup ? "/api/signup" : "/api/login", { name: name.value, password: pw.value })).user;
        S.saved = (await api("/api/start")).brackets; close(); buttons();
        if (then) then(); else toast(`Logged in as ${S.user}`);
      } catch (x) { err.textContent = x.message; }
    } }, h("label", { className: "f" }, "Username", name),
      h("label", { className: "f" }, signup ? "Password (8 characters or more)" : "Password", pw), err,
      signup ? h("p", {}, "There's no password reset yet, so keep it somewhere safe.") : null,
      h("div", { className: "row" }, h("button", { className: "solid" }, word),
        h("button", { type: "button", onclick: () => authDialog(then, !signup) }, signup ? "I have an account" : "Create account"), cancel())));
}
async function mineDialog() {
  S.saved = (await api("/api/start")).brackets;
  const label = id => S.events.find(e => e.id === id)?.name || id;
  open(true, h("h2", {}, "My brackets"), S.saved.length ? h("ul", { className: "list" }, S.saved.map(b => h("li", {},
    h("a", { href: "/b/" + b.id }, b.name, h("small", {}, `${label(b.event)}, saved ${new Date(b.updated * 1000).toLocaleDateString()}`
      + (b.prob ? ` at ${us(toUS(b.prob))}` : ""))),
    h("button", { className: "bad", "aria-label": `Delete ${b.name}`, onclick: guard(async e => {
      if (e.target.dataset.sure !== "1") { e.target.dataset.sure = "1"; e.target.textContent = "Delete for good?"; return; }
      await api("/api/brackets/" + b.id, {}, "DELETE");
      if (S.id === b.id) { S.id = null; S.shared = false; S.dirty = true; history.replaceState(null, "", "/"); buttons(); }
      mineDialog();
    }) }, "Delete"))))
    : h("p", {}, "Nothing saved yet. Build a bracket, then press Save."), cancel("Close"));
}

// ---- toolbar ----
const save = guard(async () => {
  if (!S.user) return authDialog(save);
  const body = { ...S.spec, name: $("name").value || `My ${S.ev.name} bracket` };
  const b = await api("/api/brackets" + (S.id ? "/" + S.id : ""), body, S.id ? "PUT" : "POST")
    .catch(e => { if (e.status === 401) { S.user = null; authDialog(save); return null; } throw e; });
  if (!b) return;
  Object.assign(S, { id: b.id, shared: b.shared, owner: null, dirty: false });
  $("name").value = b.name; history.replaceState(null, "", "/b/" + b.id);
  buttons(); notes(); toast("Saved");
});
$("save").onclick = save;
$("share").onclick = guard(async () => {
  const on = !S.shared;
  await api(`/api/brackets/${S.id}/share`, { on }, "PUT"); S.shared = on; buttons();
  if (!on) return toast("Sharing off. The link only works for you now.");
  const url = location.origin + "/b/" + S.id;
  try { await navigator.clipboard.writeText(url); toast("Link copied. Anyone with it can view this bracket."); }
  catch { toast("Sharing on: " + url); }
});
$("name").oninput = () => { S.dirty = true; buttons(); };
$("fav").onclick = () => edit(() => {}, "/api/autofill", { mode: "favorites" });
$("sim").onclick = () => edit(() => {}, "/api/autofill", { mode: "odds" });
$("clear").onclick = () => edit(s => { s.picks = []; });
$("field").onclick = () => S.res && fieldDialog();
$("mine").onclick = guard(mineDialog);
$("auth").onclick = guard(async () => {
  if (!S.user) return authDialog();
  await api("/api/logout", {}); S.user = null; S.saved = [];
  location.href = "/";
});
$("fmt").onchange = e => { S.fmt = e.target.value; try { localStorage.fmt = S.fmt; } catch {} if (S.res) draw(); };
$("event").onchange = guard(async e => {
  if (S.dirty && S.res?.picked && !confirm("Leave this bracket? Unsaved picks will be lost.")) { e.target.value = S.ev.id; return; }
  history.replaceState(null, "", "/"); await load(e.target.value);
});
addEventListener("beforeunload", e => { if (S.dirty && S.res?.picked && S.user) e.preventDefault(); });

// ---- loading ----
async function load(eid, saved) {
  $("board").classList.add("wait");
  try {
    S.ev = await api("/api/events/" + eid);
    Object.assign(S, { id: saved?.mine ? saved.id : null, shared: !!saved?.shared && !!saved?.mine,
                       owner: saved && !saved.mine ? saved.owner : null, dirty: false });
    $("event").value = eid; $("name").value = saved?.name || "";
    $("teams").replaceChildren(...Object.values(S.ev.teams).filter(t => !t.out).sort((a, b) => a.name.localeCompare(b.name)).map(t => h("option", { value: t.name })));
    if (!S.ev.available && !saved) {
      S.spec = null; S.res = null; $("slip").replaceChildren(); $("notes").textContent = "";
      $("board").replaceChildren(h("div", { className: "empty" }, h("h2", {}, "Futures aren't posted yet"),
        h("p", {}, `${S.ev.name} opens here once the title market lists. To start now, use Build your own and set the lines yourself.`),
        h("button", { className: "solid", onclick: guard(() => load("other")) }, "Build your own")));
      return;
    }
    await reprice(saved ? saved.body : fresh(S.ev));
  } finally { $("board").classList.remove("wait"); }
}
(async () => {
  try { S.fmt = localStorage.fmt || "us"; } catch {}
  $("fmt").value = S.fmt;
  try {
    const d = await api("/api/start");
    Object.assign(S, { user: d.user, events: d.events, saved: d.brackets });
    $("event").replaceChildren(...d.events.map(e => h("option", { value: e.id }, e.name)));
    const m = location.pathname.match(/^\/b\/([\w-]{16})$/);
    if (m) {
      try { const b = await api("/api/brackets/" + m[1]); return await load(b.event, b); }
      catch (e) { toast(e.message); history.replaceState(null, "", "/"); }
    }
    // open on whatever is being played now, else whatever starts next
    const today = new Date().toISOString().slice(0, 10);
    const next = d.events.filter(e => e.window && e.window[1] >= today && e.available !== false).sort((a, b) => a.window[0] < b.window[0] ? -1 : 1)[0];
    await load(next ? next.id : "other");
  } catch (e) {
    $("board").replaceChildren(h("div", { className: "empty" }, h("h2", {}, "Couldn't load the bracket"), h("p", {}, e.message),
      h("button", { className: "solid", onclick: () => location.reload() }, "Try again")));
  }
})();
