const $ = (q, el = document) => el.querySelector(q);
const el = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
};
const get = async (path) => (await fetch(path, { cache: "no-store" })).json();
const count = (n, one, many = one + "s") => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;

// The reviewer opens the link printed by the server. Keep the key out of the address bar.
const inLink = location.hash.match(/key=([\w-]+)/);
if (inLink) {
  sessionStorage.setItem("reviewer", inLink[1]);
  history.replaceState(null, "", location.pathname);
}
const key = sessionStorage.getItem("reviewer");

let journal = [], chosen = null, drawn = "", liveId = null;

/* ---- the picture of one run ---- */

const LANES = 46, AXIS = 22;

class Picture {
  constructor(figure, run) {
    this.figure = figure;
    this.canvas = $("canvas", figure);
    this.run = run;
    this.end = run.now === undefined ? Math.max(...run.requests.map((r) => r[0] + (r[1] ?? 0)), run.change_end) : null;
    this.t = this.end ?? run.now;
    this.canvas.addEventListener("pointermove", (e) => this.point(e));
    this.canvas.addEventListener("pointerleave", () => { $(".tip", figure).hidden = true; });
    new ResizeObserver(() => this.draw()).observe(this.canvas);
  }

  get span() { return this.end ?? Math.max(10, this.t + 1); }

  waiting() {
    return this.run.requests.filter(([at, took]) => at <= this.t && (took === null || at + took > this.t)).length;
  }

  draw() {
    const { canvas, run, t } = this;
    const css = getComputedStyle(canvas), color = (name) => css.getPropertyValue(`--${name}`);
    const resolve = (name) => { canvas.style.color = `var(--${name})`; const c = getComputedStyle(canvas).color; canvas.style.color = ""; return c; };
    const ink = {};
    for (const name of ["served", "waited", "failed", "report", "change", "quiet", "rule"]) ink[name] = color(name) && resolve(name);

    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = devicePixelRatio || 1;
    if (!w) return;
    canvas.width = w * dpr; canvas.height = h * dpr;
    const g = canvas.getContext("2d");
    g.scale(dpr, dpr);
    g.font = `12px ${css.fontFamily}`;
    const x = (s) => (s / this.span) * w, top = LANES, bottom = h - AXIS;
    const y = (s) => top + (s / this.span) * (bottom - top);
    this.x = x; this.y = y;

    const step = this.span > 40 ? 10 : this.span > 16 ? 5 : 2;
    g.textAlign = "center";
    for (let s = 0; s <= this.span; s += step) {
      g.fillStyle = ink.rule; g.fillRect(Math.round(x(s)), top, 1, bottom - top);
      g.fillStyle = ink.quiet;
      if (s) g.fillText(`${s} s`, Math.min(x(s), w - 14), h - 6);
    }

    // Two lanes on top: the warehouse report, and the change.
    const lane = (from, to, top, fill, line) => {
      if (from === undefined || from > t) return;
      const a = x(from), b = Math.max(a + 2, x(Math.min(to ?? t, t)));
      g.fillStyle = g.strokeStyle = fill;
      if (line) { g.lineWidth = 1.5; g.strokeRect(a + .75, top + .75, Math.max(1, b - a - 1.5), 10.5); }
      else g.fillRect(a, top, b - a, 12);
    };
    const label = (text, at, top) => {
      if (at === undefined || at > t) return;
      g.fillStyle = ink.quiet; g.textAlign = "right"; g.fillText(text, x(at) - 6, top + 10);
    };
    const report = run.warehouse_report;
    if (report) {
      lane(report[0], report[1], 4, ink.report);
      g.textAlign = "left"; g.fillStyle = ink.quiet;
      if (report[0] <= t) g.fillText("warehouse report", x(report[0]) + 5, 14);
    }
    if (run.change_start !== undefined) {
      const inLine = run.watch?.in_line ?? [];
      lane(run.change_start, run.change_end, 22, ink.change, inLine.length > 0);
      label("change", run.change_start, 22);
    }

    for (const [at, took, , error] of run.requests) {
      if (at > t) break;
      const end = Math.min(took === null ? t : at + took, t);
      const kind = error && took !== null && at + took <= t ? "failed" : end - at > run.limits.longest_ok_wait ? "waited" : "served";
      g.fillStyle = ink[kind];
      const thick = kind === "failed" ? 3 : 1.6;
      g.fillRect(x(at), y(at) - thick / 2, Math.max(kind === "failed" ? 6 : 3, x(end) - x(at)), thick);
    }
    if (t < this.span - .05) { g.fillStyle = ink.change; g.fillRect(x(t), top, 1, bottom - top); }
  }

  point(e) {
    const box = this.canvas.getBoundingClientRect(), tip = $(".tip", this.figure);
    const px = e.clientX - box.left, py = e.clientY - box.top;
    let best = null, near = 8;
    for (const r of this.run.requests) {
      if (r[0] > this.t) break;
      const a = this.x(r[0]), b = this.x(Math.min(r[0] + (r[1] ?? 99), this.t));
      const far = Math.abs(this.y(r[0]) - py) + Math.max(0, a - 6 - px, px - b - 6);
      if (far < near) { near = far; best = r; }
    }
    tip.hidden = !best;
    if (!best) return;
    const [at, took, kind, error] = best;
    const wait = took === null ? "never answered" : took < 0.1 ? "answered at once" : `waited ${took.toFixed(1)} s`;
    tip.textContent = `${kind}, sent at ${at.toFixed(1)} s, ${error ? "failed: " + error : wait}`;
    tip.style.left = `${Math.min(px + 12, box.width - 200)}px`;
    tip.style.top = `${Math.max(0, py - 44)}px`;
  }
}

function sentence(run) {
  if (!run.verdict) return "Customers are shopping while the change runs.";
  const c = run.verdict.customers, parts = [];
  if (c.waited) parts.push(`${count(c.waited, "customer request")} kept waiting, up to ${c.longest_wait} seconds.`);
  if (c.failed) parts.push(`${count(c.failed, "customer request")} failed.`);
  const code = run.verdict.reasons.map((r) => r.code);
  if (code.includes("sql_error")) parts.unshift("The change stopped with an error.");
  if (code.includes("data_lost")) parts.push("Data was lost.");
  return run.verdict.passed ? "Passed. No customer noticed." : parts.join(" ") || "It left something broken behind.";
}

function draftView(run, title) {
  const view = $("#draft").content.cloneNode(true).firstElementChild;
  $("h3", view).textContent = title;
  $(".outcome", view).textContent = sentence(run);
  $(".sql", view).textContent = run.sql;
  $(".why", view).textContent = run.why ?? "";
  for (const r of run.verdict?.reasons ?? []) $(".reasons", view).append(el("p", { textContent: r.text }));
  const caption = $("figcaption", view);
  caption.append("Each line is one customer request, from sent to answered. ");
  for (const [name, text] of [["served", "answered"], ["waited", `waited over ${run.limits.longest_ok_wait} s`], ["failed", "failed"]]) {
    const k = el("span", { className: "key", textContent: text });
    k.style.setProperty("--c", `var(--${name})`);
    caption.append(k);
  }
  const kinds = Map.groupBy(run.requests, (r) => r[2]);
  for (const [kind, rows] of kinds) {
    const longest = Math.max(...rows.map((r) => r[1] ?? 0));
    $("tbody", view).append(el("tr", {}, ...[kind, rows.length, `${longest.toFixed(2)} s`, rows.filter((r) => r[3]).length]
      .map((v) => el("td", { textContent: v }))));
  }

  const picture = new Picture($("figure", view), run);
  const slider = $("input", view), play = $(".play", view), now = $(".now", view);
  const show = (t) => {
    picture.t = t;
    picture.draw();
    slider.value = (t / picture.span) * 1000;
    const n = picture.waiting();
    now.replaceChildren(el("b", { textContent: n }), " waiting");
    now.classList.toggle("busy", n > 5);
  };
  let playing = 0;
  const stop = () => { cancelAnimationFrame(playing); playing = 0; play.textContent = "Play"; };
  play.onclick = () => {
    if (playing) return stop();
    const from = picture.t >= picture.end - .05 ? 0 : picture.t, began = performance.now();
    play.textContent = "Pause";
    const frame = () => {
      const t = from + (performance.now() - began) / 1000;
      show(Math.min(t, picture.end));
      if (t < picture.end) playing = requestAnimationFrame(frame); else stop();
    };
    playing = requestAnimationFrame(frame);
  };
  view.restart = () => { stop(); picture.t = picture.end; play.onclick(); };
  slider.oninput = () => { stop(); show((slider.value / 1000) * picture.span); };
  view.follow = (fresh) => { picture.run = fresh; show(fresh.now); };
  if (run.now !== undefined) { $(".play", view).hidden = slider.hidden = true; }
  requestAnimationFrame(() => show(picture.t));
  return view;
}

/* ---- changes ---- */

function changes() {
  const all = new Map();
  for (const e of journal) {
    if (!all.has(e.change)) all.set(e.change, { id: e.change, agent: e.agent, task: e.task || "Untitled change", runs: [], told: [], trace: null, released: false });
    const c = all.get(e.change);
    if (e.kind === "run") c.runs.push(e);
    if (e.kind === "brief") Object.assign(c, { told: e.notes, trace: e.trace });
    if (e.kind === "release") c.released = e.released;
  }
  return [...all.values()].filter((c) => c.runs.length || c.id === liveId).reverse();
}

function drawList(all) {
  $("#change-list").replaceChildren(...all.map((c) => {
    const marks = c.runs.map((r) => el("span", { className: `mark ${r.passed ? "yes" : "no"}`, textContent: r.passed ? "✓" : "✕", title: r.passed ? "passed" : "failed" }));
    const button = el("button", { onclick: () => { chosen = c.id; refresh(true); } }, c.task,
      el("small", {}, ...marks, c.agent, c.told.length ? ", had notes" : "", c.released ? ", released" : ""));
    button.setAttribute("aria-current", c.id === chosen);
    return el("li", {}, button);
  }));
}

async function drawChange(change) {
  const runs = await Promise.all(change.runs.map((r) => get(`api/runs/${r.run}`)));
  if (chosen !== change.id) return;
  const page = $("#change"), by = el("p", { className: "by" }, change.agent);
  // Meko runs next to the server, so the link is of no use to someone reading a published copy.
  if (change.trace && ["localhost", "127.0.0.1"].includes(location.hostname)) {
    by.append(" · ", el("a", { href: change.trace, target: "_blank", textContent: "What it looked up, in Meko" }));
  }
  page.replaceChildren(el("h1", { textContent: change.task }), by);
  if (change.told.length) {
    const { approved } = await get("api/notes").catch(() => ({ approved: [] }));
    const shown = approved.filter((n) => change.told.includes(n.id));
    const told = el("details", { className: "told" }, el("summary", { textContent: `It was given ${count(change.told.length, "note")} from earlier changes before it started` }));
    told.append(el("ul", { className: "notes" }, ...shown.map((n) => noteView(n))));
    page.append(told);
  }
  const drafts = runs.map((r, i) => draftView(r, `Draft ${i + 1}`));
  if (drafts.length > 1) {
    page.append(el("button", { className: "together", textContent: "Play them side by side", onclick: () => drafts.forEach((d) => d.restart()) }));
  }
  page.append(el("div", { className: "drafts" }, ...drafts));
}

/* ---- notes ---- */

function noteView(note, waiting = false) {
  const item = el("li");
  let block = null;
  note.text.split("\n").forEach((line, i) => {
    if (i === 0) item.append(el("h3", { textContent: line }), el("p", { className: "from", textContent: `Learned by ${note.by}` }));
    else if (line === "Did not work:" || line === "Worked:") {
      item.append(el("h4", { className: line === "Worked:" ? "yes" : "no", textContent: line.slice(0, -1) }));
      item.append(block = el("pre"));
    } else if (line.startsWith("What happened: ")) item.append(el("p", { textContent: line.slice(15) }));
    else if (block && line) block.append(line + "\n");
  });
  if (waiting && key) {
    const decide = (action) => async () => {
      const done = await fetch(`api/notes/${note.id}/${action}`, { method: "POST", headers: { "x-reviewer-key": key } });
      if (!done.ok) $("#key-hint").textContent = (await done.json()).error;
      drawNotes();
    };
    item.append(el("div", { className: "decide" },
      el("button", { className: "approve", textContent: "Approve", onclick: decide("approve") }),
      el("button", { textContent: "Reject", onclick: decide("reject") })));
  }
  return item;
}

async function drawNotes() {
  const { waiting, approved, error } = await get("api/notes");
  $("#waiting-count").textContent = waiting.length || "";
  $("#key-hint").textContent = error ?? (waiting.length === 0 ? "Nothing to review. A note appears here when an agent gets a change wrong and then right."
    : key ? "Approve a note and every agent gets it before its next change." : "To approve notes, open the review link that the server printed when it started.");
  $("#notes-waiting").replaceChildren(...waiting.map((n) => noteView(n, true)));
  $("#notes-approved").replaceChildren(...approved.map((n) => noteView(n)));
}

/* ---- keep up with the server ---- */

async function refresh(force = false) {
  journal = await get("api/journal");
  const all = changes();
  chosen ??= all[0]?.id;
  drawList(all);
  const change = all.find((c) => c.id === chosen);
  if (!change) {
    $("#change").replaceChildren(el("h1", { textContent: "No changes yet" }), el("p", { textContent: "Connect an agent and give it a ticket. Its first try will show up here." }));
    return;
  }
  const state = `${change.id} ${change.runs.length}`;
  if (force || state !== drawn) { drawn = state; await drawChange(change); }
}

let livePart = null;
async function followLive() {
  const run = await get("api/live").catch(() => null);
  const state = $("#state");
  if (run?.recorded) {
    state.textContent = "A recording of real runs. Press Play.";
    return;
  }
  state.textContent = run ? `${run.agent} is rehearsing a change now` : "";
  state.classList.toggle("live", !!run);
  if (run) {
    if (liveId !== run.change) { liveId = run.change; chosen = run.change; await refresh(true); }
    if (!livePart?.isConnected || livePart.run !== run.id) {
      livePart?.remove();
      livePart = draftView(run, "Happening now");
      livePart.run = run.id;
      $(".drafts")?.append(livePart);
    }
    livePart.follow(run);
  } else if (liveId) {
    liveId = null;
    await refresh(true);
    drawNotes();
  }
  setTimeout(followLive, run ? 200 : 1000);
}

for (const button of document.querySelectorAll("nav button")) {
  button.onclick = () => {
    for (const b of document.querySelectorAll("nav button")) b.setAttribute("aria-pressed", b === button);
    for (const m of document.querySelectorAll("main")) m.hidden = m.id !== button.dataset.view;
  };
}
await Promise.all([refresh(), drawNotes()]);
followLive();
setInterval(() => $("#state").textContent.startsWith("A recording") || refresh().catch(() => {}), 4000);
