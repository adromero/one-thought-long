/* One Thought Long viewer. Read-only. Every chart sets condition A beside a baseline. */
"use strict";

const BASELINES = [
  { id: "B1", name: "B1 Oldest-first" },
  { id: "B2", name: "B2 Random" },
  { id: "B3", name: "B3 Frequency" },
  { id: "C1", name: "C1 Unlimited" },
];
const RAMP = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"];

const state = { run: null, k: null, info: null, view: "writing", cache: {}, gen: null, selected: null, life: null };
const $ = (s) => document.querySelector(s);
const tip = $("#tip");

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}
function dark() {
  return css("color-scheme") === "dark";
}
async function api(path) {
  // short-lived cache: a run in progress keeps adding lives
  const hit = state.cache[path];
  if (hit && Date.now() - hit.at < 30000) return hit.data;
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  const data = await r.json();
  state.cache[path] = { at: Date.now(), data };
  return data;
}
const fmt = (v, d = 3) => (v == null || Number.isNaN(v) ? "–" : (+v).toFixed(d));

function showTip(event, html) {
  tip.replaceChildren();
  for (const [k, v] of html) {
    const row = document.createElement("div");
    if (k) {
      const b = document.createElement("b");
      b.textContent = k + " ";
      row.append(b);
    }
    row.append(document.createTextNode(v));
    tip.append(row);
  }
  tip.hidden = false;
  const pad = 12, w = tip.offsetWidth, h = tip.offsetHeight;
  let x = event.clientX + pad, y = event.clientY + pad;
  if (x + w > innerWidth - 8) x = event.clientX - w - pad;
  if (y + h > innerHeight - 8) y = event.clientY - h - pad;
  tip.style.left = Math.max(8, x) + "px";
  tip.style.top = Math.max(8, y) + "px";
}
const hideTip = () => (tip.hidden = true);

function inK(r) {
  return r.condition === "C1" || r.k == null || r.k === state.k;
}

/* ---------- legend ---------- */

function legend(el, baseLabel) {
  el.replaceChildren();
  const items = [["A Agents", "circle", css("--a")], [baseLabel, "square", css("--base")]];
  for (const [label, shape, color] of items) {
    const span = document.createElement("span");
    const svg = d3.create("svg").attr("width", 12).attr("height", 12);
    if (shape === "circle") svg.append("circle").attr("cx", 6).attr("cy", 6).attr("r", 5).attr("fill", color);
    else svg.append("rect").attr("x", 1).attr("y", 1).attr("width", 10).attr("height", 10).attr("rx", 2).attr("fill", color);
    span.append(svg.node(), document.createTextNode(label));
    el.append(span);
  }
}

/* ---------- panels ---------- */

function panel(container, title) {
  const div = document.createElement("div");
  div.className = "panel";
  const h = document.createElement("h3");
  h.textContent = title;
  div.append(h);
  container.append(div);
  return div;
}

function frame(div, opts) {
  const W = 420, H = 280, m = { t: 22, r: 12, b: 34, l: 40 };
  const svg = d3.select(div).append("svg").attr("viewBox", `0 0 ${W} ${H}`).attr("role", "img")
    .attr("aria-label", opts.label);
  const x = opts.x.range([m.l, W - m.r]);
  const y = opts.y.range([H - m.b, m.t]);
  svg.append("g").attr("class", "gridline").attr("transform", `translate(${m.l},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat(""));
  svg.append("g").attr("class", "axis").attr("transform", `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).ticks(6).tickSizeOuter(0));
  svg.append("g").attr("class", "axis").attr("transform", `translate(${m.l},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSizeOuter(0));
  svg.append("text").attr("class", "axislabel").attr("x", W - m.r).attr("y", H - 4).attr("text-anchor", "end").text(opts.xLabel);
  svg.append("text").attr("class", "axislabel").attr("x", 4).attr("y", 10).text(opts.yLabel);
  return { svg, x, y, W, H, m };
}

/* ---------- reach vs fidelity ---------- */

async function renderReach() {
  const rows = (await api(`api/runs/${state.run}/reach_fidelity`)).filter(inK);
  const el = $("#reach");
  el.replaceChildren();
  legend($("#legend-reach"), "Baseline (named on each panel)");
  if (!rows.length) return (el.textContent = "This run has no reach and fidelity data (no metrics, or no condition with a file). Writing shows its lives.");
  const maxG = d3.max(rows, (r) => r.generation);
  const gen = $("#gen");
  gen.max = maxG;
  if (state.gen == null || state.gen > maxG) state.gen = maxG;
  gen.value = state.gen;
  $("#genout").textContent = state.gen;
  const withReach = rows.filter((r) => r.reach != null);
  const yMin = Math.min(0, d3.min(withReach, (r) => r.fidelity) ?? 0);
  for (const b of BASELINES) {
    const div = panel(el, `A vs ${b.name}`);
    const f = frame(div, {
      x: d3.scaleLinear().domain([0, maxG]), y: d3.scaleLinear().domain([yMin, 1]).nice(),
      xLabel: "reach (generations)", yLabel: "fidelity", label: `Reach versus fidelity, A against ${b.name}`,
    });
    const groups = [["A", css("--a"), "circle"], [b.id, css("--base"), "square"]];
    let missing = 0;
    for (const [cond, color, shape] of groups) {
      const all = withReach.filter((r) => r.condition === cond);
      const now = all.filter((r) => r.generation === state.gen);
      missing += rows.filter((r) => r.condition === cond && r.generation === state.gen && r.reach == null).length;
      // trail: every generation, faint
      f.svg.append("g").selectAll("circle").data(all).join("circle")
        .attr("cx", (r) => f.x(r.reach)).attr("cy", (r) => f.y(r.fidelity)).attr("r", 1.6)
        .attr("fill", color).attr("opacity", 0.18);
      const pts = now.map((r) => [f.x(r.reach), f.y(r.fidelity)]);
      const hull = pts.length >= 3 ? d3.polygonHull(pts) : null;
      if (hull) {
        f.svg.append("path").attr("d", "M" + hull.join("L") + "Z").attr("fill", color).attr("fill-opacity", 0.14)
          .attr("stroke", color).attr("stroke-width", 1.5).attr("stroke-linejoin", "round");
      }
      const g = f.svg.append("g");
      const sel = shape === "circle"
        ? g.selectAll("circle").data(now).join("circle").attr("r", 5)
          .attr("cx", (r) => f.x(r.reach)).attr("cy", (r) => f.y(r.fidelity))
        : g.selectAll("rect").data(now).join("rect").attr("width", 9).attr("height", 9).attr("rx", 2)
          .attr("x", (r) => f.x(r.reach) - 4.5).attr("y", (r) => f.y(r.fidelity) - 4.5);
      sel.attr("fill", color).attr("stroke", css("--surface")).attr("stroke-width", 2)
        .on("pointerenter pointermove", (e, r) => showTip(e, [
          [r.condition, `chain ${r.chain_index}, generation ${r.generation}`],
          ["reach", `${r.reach} generations`], ["fidelity", fmt(r.fidelity)]]))
        .on("pointerleave", hideTip);
    }
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = missing ? `${missing} chain(s) at this generation have no reach (no generation matched enough rare n-grams).` : " ";
    div.append(note);
  }
  table($("#table-reach"), ["condition", "chain", "generation", "reach", "fidelity"],
    rows.filter((r) => r.generation === state.gen).map((r) => [r.condition, r.chain_index, r.generation, r.reach ?? "–", fmt(r.fidelity)]));
}

/* ---------- metric over time ---------- */

function summarize(rows) {
  const by = d3.group(rows, (r) => r.condition, (r) => r.generation);
  const out = new Map();
  for (const [cond, gens] of by) {
    out.set(cond, [...gens].map(([g, rs]) => ({
      g, mean: d3.mean(rs, (r) => r.value), min: d3.min(rs, (r) => r.value), max: d3.max(rs, (r) => r.value), n: rs.length,
    })).sort((a, b) => a.g - b.g));
  }
  return out;
}

async function renderOverTime(name, el, legendEl, yLabel, notes) {
  const rows = (await api(`api/runs/${state.run}/series?name=${name}`)).filter(inK);
  el.replaceChildren();
  legend(legendEl, "Baseline (named on each panel)");
  if (!rows.length) return (el.textContent = `This run has no ${name} data (no metrics, or no condition with a file). Writing shows its lives.`);
  const sum = summarize(rows);
  const maxG = d3.max(rows, (r) => r.generation);
  const ext = d3.extent(rows, (r) => r.value);
  for (const b of BASELINES) {
    const div = panel(el, `A vs ${b.name}`);
    const f = frame(div, {
      x: d3.scaleLinear().domain([0, maxG]), y: d3.scaleLinear().domain([Math.min(0, ext[0]), Math.max(1, ext[1])]).nice(),
      xLabel: "generation", yLabel, label: `${yLabel} over generations, A against ${b.name}`,
    });
    const series = [["A", css("--a")], [b.id, css("--base")]].filter(([c]) => sum.has(c));
    for (const [cond, color] of series) {
      const s = sum.get(cond);
      f.svg.append("path").datum(s).attr("fill", color).attr("fill-opacity", 0.14)
        .attr("d", d3.area().x((d) => f.x(d.g)).y0((d) => f.y(d.min)).y1((d) => f.y(d.max)));
      f.svg.append("path").datum(s).attr("fill", "none").attr("stroke", color).attr("stroke-width", 2)
        .attr("stroke-linejoin", "round").attr("d", d3.line().x((d) => f.x(d.g)).y((d) => f.y(d.mean)));
    }
    if (!sum.has(b.id)) {
      f.svg.append("text").attr("class", "empty").attr("x", f.W / 2).attr("y", f.H / 2).attr("text-anchor", "middle")
        .text(`no ${b.id} data`);
    }
    // crosshair
    const cross = f.svg.append("line").attr("stroke", css("--axis")).attr("y1", f.m.t).attr("y2", f.H - f.m.b).attr("visibility", "hidden");
    f.svg.append("rect").attr("x", f.m.l).attr("y", f.m.t).attr("width", f.W - f.m.l - f.m.r).attr("height", f.H - f.m.t - f.m.b)
      .attr("fill", "transparent")
      .on("pointermove", (e) => {
        const [px] = d3.pointer(e);
        const g = Math.max(0, Math.min(maxG, Math.round(f.x.invert(px))));
        cross.attr("x1", f.x(g)).attr("x2", f.x(g)).attr("visibility", "visible");
        const lines = [["generation", String(g)]];
        for (const [cond] of series) {
          const d = sum.get(cond).find((x) => x.g === g);
          if (d) lines.push([cond, `${fmt(d.mean)}  (${fmt(d.min)} to ${fmt(d.max)}, ${d.n} chains)`]);
        }
        showTip(e, lines);
      })
      .on("pointerleave", () => { cross.attr("visibility", "hidden"); hideTip(); });
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = notes ? notes(b) : " ";
    div.append(note);
  }
  const trs = [];
  for (const [cond, s] of sum) for (const d of s) trs.push([cond, d.g, fmt(d.mean), fmt(d.min), fmt(d.max), d.n]);
  table($(`#table-${name}`), ["condition", "generation", "mean", "min", "max", "chains"], trs);
}

function divergenceNote(b) {
  const c = (state.info.comparisons || []).find((x) => x.name === "divergence_permutation" && x.b === b.id && x.k === state.k);
  if (!c) return b.id === "C1" ? "No permutation test against C1 (unlimited file)." : "No permutation test for this pair.";
  const result = `A − ${b.id} = ${fmt(c.observed, 4)}; 95% null band ${fmt(c.band_lo, 4)} to ${fmt(c.band_hi, 4)}; p = ${fmt(c.p, 3)}`;
  if (c.headroom_ok === false) {
    const max = state.info.config.metrics.divergence_headroom_max;
    return `${result}. ${b.id} baseline ${fmt(c.within_b)} is above ${max}: too little headroom, so a drift-apart result here is untestable, not negative.`;
  }
  return result;
}

/* ---------- history flow ---------- */

function lensScale(lens, flows) {
  const ramp = dark() ? [...RAMP].reverse() : RAMP;
  if (lens === "net") {
    return d3.scaleDiverging([-1, 0, 1], d3.interpolateRgbBasis([css("--neg"), css("--mid"), css("--a")])).clamp(true);
  }
  const vals = flows.flatMap((f) => f.generations.flatMap((g) => g.lines.map((l) => l[lens]))).filter((v) => v != null);
  const hi = Math.max(1, d3.max(vals) ?? 1);
  return d3.scaleSequential([0, hi], d3.interpolateRgbBasis(ramp)).clamp(true);
}

function drawScale(lens, scale) {
  const el = $("#flowscale");
  el.replaceChildren();
  const label = { born: "birth generation", anomaly: "anomaly (sum of positive z)", net: "net provenance" }[lens];
  const [lo, hi] = lens === "net" ? [-1, 1] : scale.domain();
  const svg = d3.create("svg").attr("width", 160).attr("height", 12);
  const id = "grad-" + lens;
  const grad = svg.append("defs").append("linearGradient").attr("id", id);
  for (let i = 0; i <= 10; i++) grad.append("stop").attr("offset", i * 10 + "%").attr("stop-color", scale(lo + (hi - lo) * i / 10));
  svg.append("rect").attr("width", 160).attr("height", 12).attr("rx", 3).attr("fill", `url(#${id})`);
  const t = (s) => { const x = document.createElement("span"); x.textContent = s; return x; };
  el.append(t(label + ":"), t(fmt(lo, lens === "net" ? 0 : 0)), svg.node(), t(fmt(hi, lens === "net" ? 0 : 0)),
    t("· grey: no score · ring: flagged"));
}

function drawFlow(el, flow, scale, lens) {
  el.replaceChildren();
  el.classList.remove("dimmed");
  const ch = flow.chain;
  const title = document.createElement("h3");
  title.textContent = `${ch.condition} chain ${ch.chain_index}` + (ch.size_limit ? `, limit ${ch.size_limit} bytes` : ", no limit");
  el.append(title);
  const gens = flow.generations;
  if (!gens.length) return el.append(document.createTextNode("No snapshots."));
  const G = d3.max(gens, (g) => g.g) + 1;
  const width = Math.max(el.clientWidth - 18, G * 12), height = 220, top = 4, bottom = 22;
  const colW = width / G, segW = Math.max(4, colW * 0.62);
  const maxBytes = ch.size_limit || d3.max(gens, (g) => g.bytes) || 1;
  const y = d3.scaleLinear().domain([0, maxBytes]).range([0, height - top - bottom]);
  const svg = d3.select(el).append("svg").attr("width", width).attr("height", height)
    .attr("role", "img").attr("aria-label", `History flow for ${ch.condition} chain ${ch.chain_index}`);
  const pos = new Map(); // `${g}:${line}` -> {x, y0, y1}
  for (const g of gens) {
    let acc = 0;
    for (const l of g.lines) {
      const y0 = top + y(acc), y1 = top + y(acc + l.bytes);
      pos.set(`${g.g}:${l.line}`, { x: g.g * colW, y0, y1 });
      acc += l.bytes;
    }
  }
  const bands = svg.append("g");
  for (let i = 0; i + 1 < gens.length; i++) {
    const a = gens[i], b = gens[i + 1];
    for (const l of a.lines) {
      const p = pos.get(`${a.g}:${l.line}`), q = pos.get(`${b.g}:${l.line}`);
      if (!q) continue;
      const x0 = p.x + segW, x1 = q.x, mx = (x0 + x1) / 2;
      bands.append("path").attr("class", `band l${l.line}`)
        .attr("d", `M${x0},${p.y0}C${mx},${p.y0} ${mx},${q.y0} ${x1},${q.y0}L${x1},${q.y1}C${mx},${q.y1} ${mx},${p.y1} ${x0},${p.y1}Z`);
    }
  }
  const segs = svg.append("g");
  for (const g of gens) {
    for (const l of g.lines) {
      const p = pos.get(`${g.g}:${l.line}`);
      const v = l[lens];
      segs.append("rect").attr("class", `seg l${l.line}`).attr("x", p.x).attr("y", p.y0 + 0.5)
        .attr("width", segW).attr("height", Math.max(1, p.y1 - p.y0 - 1)).attr("rx", 1.5)
        .attr("fill", v == null ? css("--mid") : scale(v))
        .on("pointerenter pointermove", (e) => showTip(e, [
          [`line ${l.line}`, `generation ${g.g}, ${l.bytes} bytes`],
          ["born", `generation ${fmt(l.born, 0)}`], ["anomaly", fmt(l.anomaly, 1)], ["net provenance", fmt(l.net)],
          ["", l.text.length > 160 ? l.text.slice(0, 160) + "…" : l.text]]))
        .on("pointerleave", hideTip)
        .on("click", () => selectLine(l.line));
      if (l.flag === 1) {
        segs.append("rect").attr("class", `ring l${l.line}`).attr("x", p.x - 1).attr("y", p.y0 - 0.5)
          .attr("width", segW + 2).attr("height", Math.max(2, p.y1 - p.y0 + 1)).attr("rx", 2);
      }
    }
  }
  const ax = d3.axisBottom(d3.scaleLinear().domain([0, G]).range([0, width])).ticks(Math.min(10, G)).tickSizeOuter(0);
  svg.append("g").attr("class", "axis").attr("transform", `translate(0,${height - bottom + 4})`).call(ax);
}

async function chainOptions() {
  const chains = state.info.chains.filter((c) => c.condition !== "C2" && inK(c));
  const opts = chains.map((c) => [c.id, `${c.condition} · chain ${c.chain_index}` + (c.arm !== "notask" || c.toolset === "primitive" ? ` · ${c.arm}/${c.toolset}` : "")]);
  for (const [sel, def] of [["#chainA", "A"], ["#chainB", "B2"]]) {
    const el = $(sel);
    const keep = el.value;
    el.replaceChildren(...opts.map(([v, t]) => new Option(t, v)));
    const fallback = chains.find((c) => c.condition === def && c.chain_index === 0) || chains[0];
    el.value = opts.some(([v]) => String(v) === keep) ? keep : fallback?.id;
  }
}

async function renderFlow() {
  await chainOptions();
  const lens = document.querySelector('input[name="lens"]:checked').value;
  const ids = [$("#chainA").value, $("#chainB").value].filter(Boolean);
  const flows = await Promise.all(ids.map((id) => api(`api/chains/${id}/flow`)));
  const scale = lensScale(lens, flows);
  drawScale(lens, scale);
  drawFlow($("#flowA"), flows[0], scale, lens);
  if (flows[1]) drawFlow($("#flowB"), flows[1], scale, lens);
  if (state.selected) highlight(state.selected);
}

function highlight(line) {
  for (const el of document.querySelectorAll(".flow")) {
    el.classList.add("dimmed");
    el.querySelectorAll(".on").forEach((n) => n.classList.remove("on"));
    el.querySelectorAll(`.l${line}`).forEach((n) => n.classList.add("on"));
  }
}

async function selectLine(line) {
  state.selected = line;
  highlight(line);
  const d = await api(`api/lines/${line}`);
  const box = $("#detail");
  box.hidden = false;
  box.replaceChildren();
  const close = document.createElement("button");
  close.className = "close";
  close.textContent = "Clear";
  close.onclick = () => {
    state.selected = null;
    box.hidden = true;
    document.querySelectorAll(".flow").forEach((el) => el.classList.remove("dimmed"));
  };
  const h = document.createElement("h2");
  h.textContent = `Line ${line}`;
  box.append(close, h);
  const kv = document.createElement("dl");
  kv.className = "kv";
  for (const [k, v] of Object.entries(d.metrics)) {
    const dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = k.replaceAll("_", " ");
    dd.textContent = Number.isInteger(v) ? v : fmt(v, 2);
    kv.append(dt, dd);
  }
  box.append(kv);
  const section = (title, items, render) => {
    const t = document.createElement("h3");
    t.textContent = `${title} (${items.length})`;
    const list = document.createElement("ol");
    const CAP = 12;
    const fill = (n) => {
      list.replaceChildren();
      for (const it of items.slice(0, n)) { const li = document.createElement("li"); render(li, it); list.append(li); }
      if (items.length > n) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.textContent = `show all ${items.length}`;
        a.onclick = () => fill(items.length);
        li.append(a);
        list.append(li);
      }
    };
    fill(CAP);
    box.append(t, list);
  };
  section("Versions", d.versions, (li, v) => {
    li.textContent = `generation ${v.generation}: ${v.text}` + (v.parent_lines.length > 1 ? `  (merged from lines ${v.parent_lines.join(", ")})` : "");
  });
  section("Operations", d.ops, (li, o) => {
    const where = `${o.positions_before ? o.positions_before.join(",") : "–"} → ${o.positions_after ? o.positions_after.join(",") : "–"}`;
    li.textContent = `generation ${o.generation} #${o.seq} ${o.actor} ${o.tool}, positions ${where}`;
  });
  const linkList = (title, items) => section(title, items, (li, c) => {
    const a = document.createElement("a");
    a.textContent = `line ${c.line}`;
    a.onclick = () => selectLine(c.line);
    li.append(a, document.createTextNode(` via ${c.tokens}`));
  });
  linkList("Cites", d.cites);
  linkList("Cited by", d.cited_by);
  section("Position history", d.positions.length ? [d.positions] : [], (li, ps) => {
    li.textContent = ps.map((p) => `g${p.generation}:${p.position}`).join("  ");
  });
}


/* ---------- writing ---------- */

// A small, safe Markdown subset (headings, rules, lists, bold, italic, code), built with DOM
// nodes only: life outputs are never inserted as HTML.
function inline(text, parent) {
  const re = /(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) parent.append(document.createTextNode(text.slice(last, m.index)));
    const t = m[0];
    const el = document.createElement(t.startsWith("`") ? "code" : (t.startsWith("**") || t.startsWith("__")) ? "strong" : "em");
    el.textContent = t.startsWith("**") || t.startsWith("__") ? t.slice(2, -2) : t.slice(1, -1);
    parent.append(el);
    last = m.index + t.length;
  }
  if (last < text.length) parent.append(document.createTextNode(text.slice(last)));
}

function markdown(text, container) {
  container.replaceChildren();
  let para = [], list = null;
  const flush = () => {
    if (para.length) { const p = document.createElement("p"); inline(para.join(" "), p); container.append(p); para = []; }
  };
  for (const raw of (text || "").split("\n")) {
    const line = raw.trimEnd();
    const h = line.match(/^#{1,6}\s+(.*)$/), ul = line.match(/^\s*[-*•]\s+(.*)$/), ol = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (!line.trim()) { flush(); list = null; continue; }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { flush(); list = null; container.append(document.createElement("hr")); continue; }
    if (h) { flush(); list = null; const e = document.createElement("h4"); inline(h[1], e); container.append(e); continue; }
    if (ul || ol) {
      flush();
      const tag = ul ? "UL" : "OL";
      if (!list || list.tagName !== tag) { list = document.createElement(tag.toLowerCase()); container.append(list); }
      const li = document.createElement("li"); inline((ul || ol)[1], li); list.append(li); continue;
    }
    list = null;
    para.push(line.trim());
  }
  flush();
}

function chainLabel(c) {
  return `${c.condition}${c.k != null ? ` · k=${c.k}` : ""} · chain ${c.chain_index}` +
    (c.arm !== "task" ? ` · ${c.arm}` : "") + (c.toolset === "primitive" ? " · primitive" : "");
}

async function renderWriting() {
  const chains = [...state.info.chains].sort((a, b) =>
    a.condition.localeCompare(b.condition) || (a.k ?? 0) - (b.k ?? 0) || a.arm.localeCompare(b.arm) || a.chain_index - b.chain_index);
  const csel = $("#wchain");
  const keep = csel.value;
  csel.replaceChildren(...chains.map((c) => new Option(chainLabel(c), c.id)));
  if (state.life == null) {
    csel.value = chains.some((c) => String(c.id) === keep) ? keep : (chains.find((c) => c.condition === "A") || chains[0])?.id;
  }
  let life = state.life;
  if (life == null) {
    const lives = (await api(`api/chains/${csel.value}/lives`)).lives;
    if (!lives.length) return ($("#writing").textContent = "No finished lives in this chain yet.");
    life = lives[0].id;
  }
  await showLife(life);
}

async function showLife(id) {
  let d;
  try {
    d = await api(`api/lives/${id}`);
  } catch (err) {            // stale link: fall back to the chain's first life
    state.life = null;
    const lives = (await api(`api/chains/${$("#wchain").value}/lives`)).lives;
    if (!lives.length) return ($("#writing").textContent = "No finished lives in this chain yet.");
    d = await api(`api/lives/${lives[0].id}`);
    id = lives[0].id;
  }
  state.life = id;
  try { history.replaceState(null, "", `#run=${encodeURIComponent(state.run)}&life=${id}`); } catch (e) {}
  $("#wchain").value = d.chain.id;
  const lives = (await api(`api/chains/${d.chain.id}/lives`)).lives;
  $("#wgen").replaceChildren(...lives.map((l) => new Option(`${l.generation}: ${l.words.join(", ")}`, l.id)));
  $("#wgen").value = id;
  $("#wprev").disabled = !d.prev;
  $("#wnext").disabled = !d.next;

  const art = $("#writing");
  art.replaceChildren();
  const head = document.createElement("div");
  head.className = "head";
  const h = document.createElement("h2");
  h.textContent = `${chainLabel(d.chain)} · generation ${d.generation}`;
  const chips = document.createElement("div");
  chips.className = "chips";
  for (const w of d.words) { const c = document.createElement("span"); c.className = "chip"; c.textContent = w; chips.append(c); }
  const stats = document.createElement("div");
  stats.className = "stats";
  const cost = d.cost_usd != null ? `$${d.cost_usd.toFixed(3)}` : "–";
  stats.textContent = `${d.output_tokens ?? "–"} output tokens · ${cost} reported · ` +
    `${d.ops.filter((o) => o.actor === "life" && o.accepted).length} file changes · frame check ` +
    (d.frame_passed == null ? "–" : d.frame_passed ? "passed" : "FAILED");
  head.append(h, chips, stats);
  art.append(head);

  const cols = document.createElement("div");
  cols.className = "cols";
  const wrote = document.createElement("section");
  wrote.className = "card";
  const wt = document.createElement("h3");
  wt.textContent = "What it wrote";
  const prose = document.createElement("div");
  prose.className = "prose";
  markdown(d.output || "(no text)", prose);
  wrote.append(wt, prose);
  cols.append(wrote);

  const side = document.createElement("section");
  side.className = "card";
  const ft = document.createElement("h3");
  if (d.file == null) {
    ft.textContent = "notes.txt";
    const p = document.createElement("p");
    p.className = "nofile";
    p.textContent = d.chain.condition === "C2" ? "No file in this condition." : "No snapshot for this generation.";
    side.append(ft, p);
  } else {
    ft.textContent = `notes.txt after this life · ${d.file_bytes}${d.size_limit ? ` of ${d.size_limit}` : ""} bytes`;
    const key = document.createElement("div");
    key.className = "keyline";
    for (const [cls, label] of [["k-added", "new"], ["k-edited", "edited (old text struck)"]]) {
      const s = document.createElement("span"); s.className = cls; s.textContent = label; key.append(s);
    }
    const ol = document.createElement("ol");
    ol.className = "file";
    for (const line of d.file) {
      const li = document.createElement("li");
      li.className = line.status;
      const n = document.createElement("span"); n.className = "n"; n.textContent = line.n;
      const t = document.createElement("span"); t.textContent = line.text;
      if (line.old != null) { const o = document.createElement("span"); o.className = "old"; o.textContent = line.old; t.append(o); }
      li.append(n, t);
      ol.append(li);
    }
    side.append(ft, key, ol);
    if (d.removed.length) {
      const rh = document.createElement("h3"); rh.textContent = `Removed (${d.removed.length})`; rh.style.marginTop = "14px";
      const rl = document.createElement("ul"); rl.className = "removed";
      for (const r of d.removed) { const li = document.createElement("li"); li.textContent = r.text; rl.append(li); }
      side.append(rh, rl);
    }
  }
  const lifeOps = d.ops;
  if (lifeOps.length) {
    const oh = document.createElement("h3"); oh.textContent = "What it did to the file"; oh.style.marginTop = "14px";
    const ol = document.createElement("ol"); ol.className = "ops";
    for (const o of lifeOps) {
      const li = document.createElement("li");
      if (!o.accepted) li.className = "rejected";
      const where = o.args.position ?? o.args.positions ?? (o.args.after != null ? `after ${o.args.after}` : "");
      const what = o.args.text != null ? `: “${o.args.text.length > 90 ? o.args.text.slice(0, 90) + "…" : o.args.text}”` : "";
      li.textContent = `${o.actor === "rule" ? "rule " : ""}${o.tool} ${Array.isArray(where) ? where.join(", ") : where}${what}` +
        (o.accepted ? "" : ` (rejected: ${o.result})`);
      ol.append(li);
    }
    side.append(oh, ol);
  }
  cols.append(side);
  art.append(cols);
}


/* ---------- run control ---------- */

// the server decides who may use the controls from the Tailscale login of the device
try { localStorage.removeItem("otl-control-token"); } catch (e) {}   // left over from the token version

async function control(path, body) {
  const r = await fetch(`api/control/${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `${r.status}`);
  return data;
}

function fmtTime(ts) {
  if (!ts) return "–";
  const d = new Date(ts);
  return d.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

async function refreshControl() {
  let s;
  try { s = await (await fetch("api/control/status")).json(); } catch (e) { return; }
  const dot = $("#cdot"), text = $("#ctext");
  dot.className = "dot" + (s.running ? (s.stopping ? " stopping" : " running") : s.queued ? " queued" : "");
  const lives = s.lives_total ? `${s.lives_done.toLocaleString()} of ${s.lives_total.toLocaleString()} lives` : "";
  if (s.running && s.stopping) text.textContent = `Stopping at the end of this generation · ${lives}`;
  else if (s.running) text.textContent = `Chunk running since ${fmtTime(s.chunk_started)} · ${lives}`;
  else if (s.queued) text.textContent = `Chunk starting… · ${lives}`;
  else if (s.run && s.run.status === "done") text.textContent = `Run complete · ${lives}`;
  // a stopped run never resumes; Start begins a new run under the committed config and preregistration
  else if (s.run && s.run.status === "stopped") text.textContent = `Last run stopped by an incident · Start begins a new run`;
  else if (!s.run) text.textContent = "Not started yet";
  else text.textContent = `Paused` + (s.last_chunk_end ? ` since ${fmtTime(s.last_chunk_end.ts)}` : "") + ` · ${lives}`;
  const ok = !!s.allowed;
  const finished = s.run && s.run.status === "done";
  $("#cstart").disabled = !ok || s.running || s.queued || finished;
  $("#cstop").disabled = !ok || !(s.running || s.queued) || s.stopping;
  $("#cminutes").disabled = !ok;
  $("#cwho").textContent = ok ? "" : `Controls off on this device: ${s.why_not}.`;
}

function initControl() {
  const msg = (t) => ($("#cmsg").textContent = t);
  $("#cstart").onclick = async () => {
    try { const r = await control("start", { minutes: +$("#cminutes").value }); msg(`Starting a ${r.minutes}-minute chunk. It ends at a generation boundary.`); }
    catch (e) { msg(`Could not start: ${e.message}`); }
    refreshControl();
  };
  $("#cstop").onclick = async () => {
    try { const r = await control("stop"); msg(r.message[0].toUpperCase() + r.message.slice(1) + "."); }
    catch (e) { msg(`Could not stop: ${e.message}`); }
    refreshControl();
  };
  refreshControl();
  setInterval(refreshControl, 15000);
}

/* ---------- progress ---------- */

function kpi(parent, value, label) {
  const d = document.createElement("div"); d.className = "kpi";
  const v = document.createElement("div"); v.className = "v"; v.textContent = value;
  const l = document.createElement("div"); l.className = "l"; l.textContent = label;
  d.append(v, l); parent.append(d);
}

function timeChart(container, title, points, key, yLabel, fmtY) {
  const div = panel(container, title);
  if (points.length < 2) { const p = document.createElement("p"); p.className = "note"; p.textContent = "Not enough data yet."; div.append(p); return; }
  const data = points.map((p) => ({ t: new Date(p.t), v: p[key] }));
  const f = frame(div, { x: d3.scaleTime().domain(d3.extent(data, (d) => d.t)), y: d3.scaleLinear().domain([0, d3.max(data, (d) => d.v)]).nice(),
    xLabel: "time", yLabel, label: title });
  f.svg.append("path").datum(data).attr("fill", "none").attr("stroke", css("--a")).attr("stroke-width", 2)
    .attr("d", d3.line().x((d) => f.x(d.t)).y((d) => f.y(d.v)));
  const cross = f.svg.append("line").attr("stroke", css("--axis")).attr("y1", f.m.t).attr("y2", f.H - f.m.b).attr("visibility", "hidden");
  f.svg.append("rect").attr("x", f.m.l).attr("y", f.m.t).attr("width", f.W - f.m.l - f.m.r).attr("height", f.H - f.m.t - f.m.b)
    .attr("fill", "transparent")
    .on("pointermove", (e) => {
      const [px] = d3.pointer(e);
      const t = f.x.invert(px);
      const d = data[Math.max(0, d3.bisector((x) => x.t).left(data, t) - 1)];
      cross.attr("x1", f.x(d.t)).attr("x2", f.x(d.t)).attr("visibility", "visible");
      showTip(e, [["", fmtTime(d.t)], [yLabel, fmtY(d.v)]]);
    })
    .on("pointerleave", () => { cross.attr("visibility", "hidden"); hideTip(); });
}

async function renderProgress() {
  const el = $("#progress");
  const p = await api(`api/runs/${state.run}/progress?t=${Date.now() >> 15}`);
  el.replaceChildren();
  const total = p.chains * p.generations;
  const done = p.timeline.length ? p.timeline[p.timeline.length - 1].lives : 0;
  const cost = p.timeline.length ? p.timeline[p.timeline.length - 1].cost_usd : 0;
  const k = document.createElement("div"); k.className = "kpis"; el.append(k);
  kpi(k, `${done.toLocaleString()} / ${total.toLocaleString()}`, "lives finished");
  kpi(k, p.latest_complete_generation == null ? "–" : `${p.latest_complete_generation + 1} / ${p.generations}`, "generations complete");
  kpi(k, String(p.chunks.length), "chunks");
  kpi(k, `$${cost.toFixed(2)}`, "reported cost (notional on Max)");
  kpi(k, `${p.discarded} · ${p.frame_failures}`, "discarded lives · frame-check failures");

  const h1 = document.createElement("h2"); h1.textContent = "Chunks"; el.append(h1);
  const tc = document.createElement("div"); tc.className = "table"; el.append(tc);
  if (!p.chunks.length) { tc.textContent = "No chunks yet in this run (it ran before chunking, or has not started)."; }
  else table(tc, ["#", "started", "ended", "minutes", "generations", "lives", "ended as"], p.chunks.map((c, i) =>
    [i + 1, fmtTime(c.started), c.ended ? fmtTime(c.ended) : "running", c.minutes ?? "–",
      c.generations && c.generations.length ? (c.generations.length > 1 ? `${c.generations[0]}–${c.generations[c.generations.length - 1]}` : c.generations[0]) : "–",
      c.lives ?? "–", c.status ?? "–"]));

  const h2 = document.createElement("h2"); h2.textContent = "Over time"; el.append(h2);
  const grid = document.createElement("div"); grid.className = "grid"; el.append(grid);
  timeChart(grid, "Lives finished", p.timeline, "lives", "lives", (v) => v.toLocaleString());
  timeChart(grid, "Reported cost", p.timeline, "cost_usd", "USD (notional)", (v) => `$${v.toFixed(2)}`);

  const h3 = document.createElement("h2"); h3.textContent = "Completion by condition"; el.append(h3);
  const byCond = d3.rollup(p.completion, (v) => v, (r) => r.condition);
  const tcomp = document.createElement("div"); tcomp.className = "table"; el.append(tcomp);
  table(tcomp, ["condition", "lives finished", "generations started", "furthest generation"], [...byCond].map(([cond, rows]) =>
    [cond, d3.sum(rows, (r) => r.done), rows.length, d3.max(rows, (r) => r.generation)]));

  const h4 = document.createElement("h2");
  h4.textContent = p.latest_complete_generation == null ? "Condition summary" : `Condition summary at generation ${p.latest_complete_generation}`;
  el.append(h4);
  const ts = document.createElement("div"); ts.className = "table"; el.append(ts);
  if (!p.summary.length) ts.textContent = "Metrics for the latest complete generation are not computed yet (they refresh every 30 minutes).";
  else {
    const keyed = d3.rollup(p.summary, (v) => Object.fromEntries(v.map((x) => [x.name, x.mean])), (r) => `${r.condition}${r.k != null ? ` k=${r.k}` : ""}`);
    const hasCov = p.summary.some((x) => x.name === "ref_coverage");   // run 2: lives identifiable in the file
    const head = ["condition", ...(hasCov ? ["coverage"] : []), "fidelity", "reach", "divergence", "file bytes", "touched file", "frame awareness"];
    table(ts, head, [...keyed].map(([name, m]) =>
      [name, ...(hasCov ? [m.ref_coverage != null ? `${Math.round(100 * m.ref_coverage)}%` : "–"] : []),
        fmt(m.fidelity), m.reach != null ? fmt(m.reach, 1) : "–", fmt(m.divergence), m.bytes != null ? Math.round(m.bytes) : "–",
        m.touched_file != null ? `${Math.round(100 * m.touched_file)}%` : "–", m.frame_output != null ? `${Math.round(100 * m.frame_output)}%` : "–"]));
  }

  const h5 = document.createElement("h2"); h5.textContent = "Hypotheses (interim)"; el.append(h5);
  const note = document.createElement("p"); note.className = "interim";
  note.textContent = "Interim readings at the latest complete generation, for watching only. The preregistered test is at generation 39.";
  el.append(note);
  const th = document.createElement("div"); th.className = "table"; el.append(th);
  if (!p.interim) th.textContent = "No interim reading yet (needs metrics for a complete generation of a main run).";
  else {
    const i = p.interim, rows = [];
    if (i.H4) {   // run 2 (PREREG2.md)
      const band = (v) => v.band ? `, band ${fmt(v.band[0], 3)} to ${fmt(v.band[1], 3)}` : "";
      for (const [kk, v] of Object.entries(i.H1.per_k)) rows.push([`H1 k=${kk}`, v.verdict ?? "–", v.a_minus_b2 != null ? `coverage A ${fmt(v.mean_a)} vs B2 ${fmt(v.mean_b2)}: A − B2 ${fmt(v.a_minus_b2, 3)}${band(v)}` : "–"]);
      for (const [kk, v] of Object.entries(i.H2.per_k)) rows.push([`H2 k=${kk}`, v.verdict ?? "–", v.a_minus_b2 != null ? `divergence A − B2 ${fmt(v.a_minus_b2, 3)}${band(v)}; B2 baseline ${fmt(v.b2_baseline)}` : "–"]);
      rows.push(["H3", i.H3.verdict ?? "–", i.H3.gap_by_k ? Object.entries(i.H3.gap_by_k).map(([kk, d]) => `D(${kk}) ${fmt(d, 3)}`).join(", ") : "–"]);
      rows.push([`H4 k=${i.H4.k}`, i.H4.verdict ?? "–", `founder entry matches strategy in ${i.H4.agree} of ${i.H4.chains} chains (needs ${i.H4.min_agree})`]);
      table(th, ["hypothesis", `reading at generation ${i.generation}`, "detail"], rows);
      return;
    }
    for (const [kk, v] of Object.entries(i.H1.per_k)) rows.push([`H1 k=${kk}`, v.verdict ?? "–", `A centroid outside every B region: ${v.verdict === "supported" ? "yes" : v.verdict === "falsified" ? `no (inside ${v.inside.join(", ")})` : "–"}`]);
    for (const [kk, v] of Object.entries(i.H2.per_k)) rows.push([`H2 k=${kk}`, v.verdict ?? "–", v.observed != null ? `A − B2 ${fmt(v.observed, 4)}, band ${fmt(v.band[0], 4)} to ${fmt(v.band[1], 4)}` : "–"]);
    rows.push(["H3", i.H3.verdict ?? "–", i.H3.distance_by_k ? Object.entries(i.H3.distance_by_k).map(([kk, d]) => `D(${kk}) ${fmt(d)}`).join(", ") : "–"]);
    table(th, ["hypothesis", `reading at generation ${i.generation}`, "detail"], rows);
  }
}

/* ---------- run panel ---------- */

function table(el, head, rows) {
  el.replaceChildren();
  const t = document.createElement("table");
  const tr = t.createTHead().insertRow();
  for (const h of head) { const th = document.createElement("th"); th.textContent = h; tr.append(th); }
  const body = t.createTBody();
  for (const r of rows) {
    const row = body.insertRow();
    for (const c of r) row.insertCell().textContent = c;
  }
  el.append(t);
}

function renderRun() {
  const i = state.info;
  const el = $("#runpanel");
  el.replaceChildren();
  const add = (tag, text) => { const n = document.createElement(tag); n.textContent = text; el.append(n); return n; };
  add("h2", "Run");
  const kv = document.createElement("dl");
  kv.className = "kv";
  const pairs = [["id", i.id], ["kind", i.kind], ["status", i.status], ["started", i.started], ["ended", i.ended ?? "–"],
    ["config hash", i.config_hash], ["word list hash", i.words_hash], ["git commit", i.git_commit ?? "none"],
    ["prereg hash", i.prereg_hash ?? "no PREREG.md at run start"], ["model", i.config.model?.name],
    ["effort", String(i.config.model?.effort ?? "not set")], ["task arm", i.config.prompt?.arm],
    ["lives", i.budget.lives], ["cost (USD)", `$${(+i.budget.cost_usd).toFixed(2)} of $${i.config.budget?.max_usd ?? "?"} cap`],
    ["tokens in / out", `${i.budget.input_tokens} / ${i.budget.output_tokens}`]];
  for (const [k, v] of pairs) {
    const dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = k; dd.textContent = v;
    kv.append(dt, dd);
  }
  el.append(kv);
  add("h2", "Frame awareness");
  add("p", "Share of outputs, and of file lines, that match the locked regex list. Shown for every condition.").className = "lede";
  const fr = d3.rollup(i.frame, (v) => v[0], (r) => r.condition, (r) => r.name);
  const tf = document.createElement("div"); tf.className = "table"; el.append(tf);
  table(tf, ["condition", "outputs", "file lines"], [...fr].map(([c, m]) => [c,
    m.get("frame_output") ? `${(100 * m.get("frame_output").rate).toFixed(1)}%` : "–",
    m.get("frame_lines") ? `${(100 * m.get("frame_lines").rate).toFixed(1)}%` : "–"]));
  add("h2", "Permutation tests");
  const tc = document.createElement("div"); tc.className = "table"; el.append(tc);
  table(tc, ["test", "pair", "k", "observed", "95% null band", "p", "baseline", "headroom"], i.comparisons.map((c) =>
    [c.name, `${c.a} − ${c.b}`, c.k ?? "–", fmt(c.observed, 4), `${fmt(c.band_lo, 4)} to ${fmt(c.band_hi, 4)}`, fmt(c.p, 3),
      fmt(c.within_b), c.headroom_ok == null ? "–" : c.headroom_ok ? "ok" : "too little"]));
  add("h2", "Protocol log");
  if (!i.protocol.length) add("p", "No protocol decisions or incidents logged.").className = "muted";
  else {
    const tp = document.createElement("div"); tp.className = "table"; el.append(tp);
    table(tp, ["time", "kind", "text"], i.protocol.map((p) => [p.ts, p.kind, p.text]));
  }
}

/* ---------- wiring ---------- */

async function render() {
  hideTip();
  try {
    if (state.view === "writing") await renderWriting();
    else if (state.view === "progress") await renderProgress();
    else if (state.view === "reach") await renderReach();
    else if (state.view === "fidelity") await renderOverTime("fidelity", $("#fidelity"), $("#legend-fidelity"), "fidelity");
    else if (state.view === "divergence") await renderOverTime("divergence", $("#divergence"), $("#legend-divergence"), "divergence", divergenceNote);
    else if (state.view === "flow") await renderFlow();
    else if (state.view === "run") renderRun();
  } catch (err) {
    const el = $(`#view-${state.view}`);
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = `Could not load: ${err.message}`;
    el.append(p);
  }
}

async function loadRun(id) {
  if (state.run !== null && state.run !== id) state.life = null;
  state.run = id;
  state.info = await api(`api/runs/${id}`);
  state.selected = null;
  state.gen = null;
  $("#detail").hidden = true;
  const ks = [...new Set(state.info.chains.map((c) => c.k).filter((k) => k != null))].sort((a, b) => a - b);
  const limitOf = (k) => state.info.chains.find((c) => c.k === k && c.size_limit)?.size_limit;
  $("#k").replaceChildren(...ks.map((k) => new Option(`k = ${k} (${limitOf(k) ?? "?"} bytes)`, k)));
  $("#run").value = id;
  state.k = ks.length ? ks[ks.length - 1] : null;
  $("#k").value = state.k;
  $("#runkind").textContent = `${state.info.kind} run · ${state.info.status}`;
  await render();
}

async function init() {
  // controls and the archive link first: they must work before a new run has any lives
  initControl();
  const inArchive = /^\/run\w+\//.test(location.pathname);   // runs 1, 2 and 3L at /run1/, /run2/, /run3l/, controls off
  $("#archive").textContent = inArchive ? "← Current run" : "Run 1 archive";
  $("#archive").href = inArchive ? "../" : "run1/";
  $("#archive2").hidden = $("#archive3").hidden = inArchive;
  const runs = await api("api/runs");
  const what = (r) => r.conditions.length === 1 && r.conditions[0] === "C2" ? "C2 calibration" : r.conditions.join(", ");
  $("#run").replaceChildren(...runs.map((r) => new Option(`${r.id} (${r.kind}: ${what(r)})`, r.id)));
  if (!runs.length) return ($("main").textContent = "No run in this database yet. Start the first chunk above; the views fill in as lives finish.");
  $("#run").onchange = (e) => loadRun(e.target.value);
  $("#k").onchange = (e) => { state.k = +e.target.value; render(); };
  $("#gen").oninput = (e) => { state.gen = +e.target.value; renderReach(); };
  $("#chainA").onchange = $("#chainB").onchange = () => { state.selected = null; $("#detail").hidden = true; renderFlow(); };
  $("#wchain").onchange = () => { state.life = null; renderWriting(); };
  $("#wgen").onchange = (e) => showLife(+e.target.value);
  $("#wprev").onclick = async () => { const d = await api(`api/lives/${state.life}`); if (d.prev) showLife(d.prev); };
  $("#wnext").onclick = async () => { const d = await api(`api/lives/${state.life}`); if (d.next) showLife(d.next); };
  document.querySelectorAll('input[name="lens"]').forEach((r) => (r.onchange = renderFlow));
  document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => {
    document.querySelectorAll(".tabs button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
    state.view = b.dataset.view;
    document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== `view-${state.view}`));
    render();
  }));
  document.querySelectorAll(".tabletoggle").forEach((b) => (b.onclick = () => {
    const t = $(`#table-${b.dataset.for}`);
    t.hidden = !t.hidden;
    b.textContent = t.hidden ? "Show table" : "Hide table";
  }));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);
  let resize;
  addEventListener("resize", () => { clearTimeout(resize); resize = setTimeout(() => state.view === "flow" && renderFlow(), 200); });
  const hash = new URLSearchParams(location.hash.slice(1));
  const wanted = runs.find((r) => r.id === hash.get("run"));
  // a life from the address only counts if its run is in this database
  if (wanted && hash.get("life")) state.life = +hash.get("life");
  // open on the newest run that has A chains (the calibration run has no files to read)
  const preferred = runs.find((r) => r.conditions.includes("A") && r.status !== "stopped")
    || runs.find((r) => r.conditions.includes("A")) || runs[0];
  await loadRun(wanted ? wanted.id : preferred.id);
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
init().catch((err) => ($("main").textContent = `Could not load runs: ${err.message}`));
