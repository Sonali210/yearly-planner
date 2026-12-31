"use strict";
// ---------- helpers ----------
const $ = (s, el = document) => el.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");
const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
const DOW = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
const pad = n => String(n).padStart(2, "0");
const iso = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parse = s => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const add = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return iso(d); };
const wd = s => (parse(s).getDay() + 6) % 7;
const monday = s => add(s, -wd(s));
const nice = (s, o = { weekday: "long", day: "numeric", month: "long" }) => parse(s).toLocaleDateString("en-GB", o);
const short = s => nice(s, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const num = v => (Math.round(v * 10) / 10).toLocaleString(S?.activities.some(a => a.unit === "₹") ? "en-IN" : "en-GB");
const pct = v => v == null ? "–" : Math.round(v * 100) + "%";
const span = (from, to) => { const out = []; for (let d = from; d <= to; d = add(d, 1)) out.push(d); return out; };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

let S = null;
const ui = { view: "today", date: null, month: 1, focus: "all", range: "week", show: "all" };
const pending = {};   // journal text typed but not saved yet

// ---------- server ----------
async function api(path, body) {
  let r, data;
  try {
    r = await fetch("/api/" + path, body === undefined ? {} :
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive: JSON.stringify(body).length < 6e4 });
    data = await r.json();
  } catch { throw new Error("The planner isn't running. Start it again, then retry."); }
  if (!r.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}
function accept(data) {
  data.skew = Date.now() / 1000 - data.now;
  S = data;
  for (const d in pending) S.journal[d] = { ...S.journal[d], ...pending[d] };
}
async function send(path, body, after) {
  try { const d = await api(path, body); accept(d); render(); if (d.note) toast(d.note); if (after) after(d); return d; }
  catch (e) { toast(e.message); }
}
let toastTimer;
function toast(msg) {
  $("#toast").innerHTML = `<div>${esc(msg)}</div>`;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("#toast").innerHTML = "", 4500);
}

// ---------- reading state ----------
const base = () => S.themes.find(t => t.id === S.settings.theme) || S.themes[0];
/** The chosen theme, dressed for a festival when there is one today or one is being previewed. */
const theme = () => { const f = S.festivals.find(x => x.id === (ui.preview || S.festival)); return f ? { ...base(), colors: f.colors, mode: f.mode, motif: f.motif } : base(); };
const eventsOn = d => S.events.filter(e => e.start.slice(0, 10) <= d && (e.allday && e.end > e.start ? e.end.slice(0, 10) > d : e.end.slice(0, 10) >= d && !(e.end.slice(0, 10) === d && e.start.slice(0, 10) < d && e.end.slice(11) === "00:00")));
const eventTime = (e, d) => e.allday ? "All day" : e.start.slice(0, 10) < d ? "Until " + e.end.slice(11) : e.start.slice(11);
const WEATHER = { clear: ["Clear", "Clear"], cloud: ["Cloudy", "Cloudy"], fog: ["Foggy", "Foggy"], rain: ["Rain", "Rain"], snow: ["Snow", "Snow"], storm: ["Storms", "Storms"] };
const group = id => S.groups.find(g => g.id === id);
const activity = id => S.activities.find(a => a.id === id);
const liveGroups = () => S.groups.filter(g => !g.archived_on);
const liveActs = gid => S.activities.filter(a => !a.archived_on && (gid ? a.group_id === gid : !group(a.group_id).archived_on));
const hue = gid => gid && group(gid) ? `--hue:var(--s${group(gid).color})` : "--hue:var(--accent)";
const entry = (aid, d) => S.entries[d]?.[aid];
const MOODS = ["Rough", "Low", "Okay", "Good", "Great"];
const score = (d, focus) => {
  if (focus === "mood") return S.journal[d]?.mood ? (S.journal[d].mood - 1) / 4 : null;
  const s = S.scores[d]; if (!s) return null;
  const [k, id] = String(focus).split(":");
  return (k === "g" ? s.g[id] : k === "a" ? s.a[id] : s.all) ?? null;
};
// Today only counts once something is logged, so mornings don't drag the average down.
const counts = d => d < S.today || (d === S.today && !!S.entries[d]);
function avg(from, to, focus = "all") {
  const v = span(from, to < S.today ? to : S.today).filter(d => focus === "mood" || counts(d)).map(d => score(d, focus)).filter(x => x != null);
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}
const monthEnd = (y, m) => iso(new Date(y, m, 0));
const monthStart = (y, m) => `${y}-${pad(m)}-01`;
const weekDone = (a, d) => span(monday(d), add(monday(d), 6)).filter(x => (S.scores[x]?.a[a.id] ?? 0) >= .999).length;
const monthDate = (a, d) => Math.min(a.month_day, new Date(+d.slice(0, 4), +d.slice(5, 7), 0).getDate());
const nextDue = (a, d) => { const m = +d.slice(8) > monthDate(a, d) ? add(monthEnd(+d.slice(0, 4), +d.slice(5, 7)), 1) : d; return m.slice(0, 8) + pad(monthDate(a, m)); };
const monthDone = (a, d) => span(d.slice(0, 7) + "-01", d).some(x => (S.scores[x]?.a[a.id] ?? 0) >= .999);
/** The first day this planner counts, and the day it opens on: today, or that first day if it hasn't come yet. */
const firstDay = () => S.activities.map(a => a.started_on).sort()[0] || S.today;
const home = () => firstDay() > S.today ? firstDay() : S.today;
const planned = (a, d) => d < firstDay() ? false : a.month_day ? +d.slice(8) === monthDate(a, d) : a.per_week ? a.per_week - weekDone(a, d) > 0 : a.days.includes(wd(d));
const level = s => s == null ? "none" : s <= 0 ? "l0" : s < .4 ? "l1" : s < .7 ? "l2" : s < .95 ? "l3" : "l4";
const show = (v, f) => f === "mood" && v != null ? MOODS[Math.round(v * 4)] : pct(v);
const focusName = f => f === "all" ? "Everything" : f === "mood" ? "Mood" : f[0] === "g" ? group(+f.slice(2))?.name : activity(+f.slice(2))?.name;
const focusHue = f => f === "all" || f === "mood" ? hue() : f[0] === "g" ? hue(+f.slice(2)) : hue(activity(+f.slice(2))?.group_id);
const tipFor = (d, s, f) => `${short(d)}: ${d > S.today ? "still to come" : S.gentle.includes(d) && s == null ? "gentle day" : s == null ? (f === "mood" ? "no mood logged" : "nothing planned") : show(s, f)}`;

// ---------- drawing ----------
const stroke = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const ICON = {
  tick: '<svg viewBox="0 0 24 24" fill="none" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l5 5 9-11"/></svg>',
  clock: '<svg width="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/></svg>',
  left: '<svg width="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>',
  right: '<svg width="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>',
  up: '<svg width="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M5 15l7-7 7 7"/></svg>',
  plane: '<svg class="plane" viewBox="0 0 24 24" fill="currentColor" aria-label="Flight"><path d="M21.5 15.500v-2l-8-5v-5a1.5 1.5 0 0 0-3 0v5l-8 5v2l8-2.500v5l-2 1.500v1.500l3.5-1 3.5 1v-1.500l-2-1.500v-5z"/></svg>',
  owl: '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M9 7c5 1 8 3 9 4h12c1-1 4-3 9-4-1 4-1 6 0 10v11c0 9-7 14-15 14S9 37 9 28V17c1-4 1-6 0-10z" fill="var(--accent)"/><circle cx="17.5" cy="20" r="6.5" fill="var(--paper)"/><circle cx="30.5" cy="20" r="6.5" fill="var(--paper)"/><circle cx="18.5" cy="20" r="2.8" fill="var(--ink)"/><circle cx="29.5" cy="20" r="2.8" fill="var(--ink)"/><path d="M24 23l-2.5 4L24 30l2.5-3z" fill="var(--paper)"/><path d="M18 34c2 1.5 4 1.5 6 0 2 1.5 4 1.5 6 0" fill="none" stroke="var(--paper)" stroke-width="1.5" stroke-linecap="round"/></svg>',
  note: '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M8 9h32v24H22l-9 8v-8H8z" fill="var(--accent)"/><path d="M15 18h18M15 25h11" stroke="var(--paper)" stroke-width="2.5" stroke-linecap="round"/></svg>',
  today: stroke('<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.400 1.400M5.6 18.400L7 17M17 7l1.400-1.400"/>'),
  week: stroke('<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M9 5v14M15 5v14"/>'),
  month: stroke('<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>'),
  year: stroke('<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/>'),
  dashboard: stroke('<path d="M4 20h16M7 16v-5M12 16V5M17 16v-8"/>'),
  goals: stroke('<path d="M6 21V4M6 5h12l-3 4 3 4H6"/>'),
  board: stroke('<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 16l5-5 4 4 3-3 4 4"/><circle cx="15" cy="9" r="1.200"/>'),
  customize: stroke('<path d="M4 8h9M19 8h1M4 16h1M11 16h9"/><circle cx="16" cy="8" r="2.500"/><circle cx="8" cy="16" r="2.500"/>'),
  face: n => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><path d="M8.5 9.500v.8M15.5 9.500v.8M7.5 ${[17,16,15.5,14.5,13.8][n - 1]}Q12 ${[12,14,15.5,18,20.5][n - 1]} 16.5 ${[17,16,15.5,14.5,13.8][n - 1]}"/></svg>`,
};
let uid = 0;
/** One group's score as house-point sand: the lower bulb fills, the upper one empties. */
function meter(g, s) {
  const v = s ?? 0, id = "m" + (++uid), h = 46 * v;
  const gems = [];
  for (let y = 0; y < 13; y++) for (let x = 0; x < 9; x++) gems.push(`<circle cx="${7 + x * 6 + (y % 2) * 3}" cy="${108 - y * 5}" r="2.7"/>`);
  const glass = "M10 8H54C54 34 37 44 37 58S54 82 54 108H10C10 82 27 72 27 58S10 34 10 8Z";
  const art = theme().meter === "hourglass" ? `<svg viewBox="0 0 64 116" aria-hidden="true">
      <defs><clipPath id="${id}"><path d="${glass}"/></clipPath><clipPath id="${id}b"><rect x="0" y="${110 - h}" width="64" height="${h}"/></clipPath></defs>
      <path d="${glass}" fill="color-mix(in oklab, var(--hue) 14%, var(--paper))"/>
      <g clip-path="url(#${id})" fill="var(--hue)"><rect x="8" y="${12 + 40 * v}" width="48" height="${40 * (1 - v)}" opacity=".32"/><g clip-path="url(#${id}b)">${gems.join("")}</g></g>
      <path d="${glass}" fill="none" stroke="var(--ink)" stroke-width="1.5"/><path d="M6 6H58M6 110H58" stroke="var(--ink)" stroke-width="5" stroke-linecap="round"/></svg>`
    : `<svg viewBox="0 0 64 116" aria-hidden="true"><defs><clipPath id="${id}"><rect x="20" y="6" width="24" height="104" rx="12"/></clipPath></defs>
      <g clip-path="url(#${id})"><rect x="20" y="6" width="24" height="104" fill="color-mix(in oklab, var(--hue) 20%, var(--paper))"/><rect x="20" y="${110 - 104 * v}" width="24" height="${104 * v}" fill="var(--hue)"/></g></svg>`;
  return `<div class="meter" style="${hue(g.id)}">${art}<b>${pct(s)}</b><span class="small">${esc(g.name)}</span></div>`;
}
const meters = (from, to) => `<div class="meters">${liveGroups().map(g => meter(g, avg(from, to, "g:" + g.id))).join("")}</div>`;
const scale = f => `<div class="scale" style="${focusHue(f)}"><span>${f === "mood" ? "Rough" : "Missed"}</span>${[0,1,2,3,4].map(i => `<i class="cell l${i}"></i>`).join("")}<span>${f === "mood" ? "Great" : "All done"}</span><i class="cell none gap"></i><span>${f === "mood" ? "Not logged" : "Nothing planned"}</span></div>`;

/** Hills behind every page: a castle for the wizard themes, a mountain for the others. The figure climbs #trail as the day gets done. */
function landscape(rnd) {
  const tone = n => `color-mix(in oklab, var(--page) ${100 - n}%, var(--page-ink))`, castle = base().motif === "candles", dark = theme().mode === "dark" || castle;
  const pine = (x, y, h, n) => `<path d="M${x} ${y - h}l${h * .3} ${h * .42}h${-h * .1}l${h * .2} ${h * .36}h${-h * .8}l${h * .2} ${-h * .36}h${-h * .1}z" fill="${tone(n)}"/><path d="M${x} ${y - h * .24}v${h * .24}" stroke="${tone(n)}" stroke-width="3"/>`;
  const ridge = (y, amp, n, seed) => { let d = `M0 490V${y}`; for (let i = 1; i <= 10; i++) d += `L${i * 140 - 70} ${y - amp * (.35 + rnd(seed + i) * .65)}L${i * 140} ${y - rnd(seed + i + 20) * amp * .3}`; return `<path d="${d}V490H0Z" fill="${tone(n)}"/>`; };
  const windows = (x, y, n) => Array.from({ length: n }, (_, i) => `<rect x="${x}" y="${y + i * 26}" width="6" height="11" rx="3" fill="#ffcf6b" opacity="${.55 + rnd(x + i) * .45}"/>`).join("");
  const tower = (x, w, top) => `<path d="M${x} 400V${top}h${w}V400zM${x - 6} ${top}L${x + w / 2} ${top - w * 1.35}L${x + w + 6} ${top}z" fill="${tone(27)}"/>${windows(x + w / 2 - 3, top + 14, 3)}`;
  const stars = dark ? Array.from({ length: 70 }, (_, i) => `<circle cx="${rnd(i) * 1400}" cy="${60 + rnd(i + 90) * 230}" r="${.6 + rnd(i + 40)}" fill="var(--page-ink)" opacity="${.12 + rnd(i + 7) * .4}"/>`).join("") : "";
  const glow = `<defs><radialGradient id="glow" cx=".6" cy=".75" r=".6"><stop offset="0" stop-color="${dark ? "var(--accent)" : "#ffb98f"}" stop-opacity="${dark ? .3 : .6}"/><stop offset="1" stop-color="${dark ? "var(--accent)" : "#ffb98f"}" stop-opacity="0"/></radialGradient><linearGradient id="fade" x2="0" y2="1"><stop offset="0" stop-color="var(--page)" stop-opacity="0"/><stop offset=".85" stop-color="var(--page)"/></linearGradient></defs><rect width="1400" height="500" fill="url(#glow)"/>`;
  const place = castle ? `<path d="M610 430l70-62 60-18h190l60 26 70 54z" fill="${tone(22)}"/>${tower(712, 30, 262)}${tower(756, 40, 214)}${tower(872, 46, 178)}${tower(934, 28, 252)}<path d="M700 400V312h14v-9h14v9h14v-9h14v9h100v-9h14v9h14v-9h14v9h70v88z" fill="${tone(31)}"/><path d="M806 400v-34a17 17 0 0 1 34 0v34z" fill="#ffcf6b" opacity=".75"/>${windows(740, 330, 2)}${windows(900, 330, 2)}<path id="trail" d="M590 372C660 250 720 330 744 236S820 214 893 122"/>`
    : `<path d="M560 430L700 280L742 306L850 158L930 262L968 236L1110 430Z" fill="${tone(24)}"/><path d="M850 158L930 262L968 236L1110 430H900L872 330L888 268Z" fill="${tone(30)}"/><path d="M850 158L808 215l16 4 14-10 14 16 18-12 20-3z" fill="var(--page)"/><path d="M1062 398h54v-28h-54zM1054 372l35-26 35 26z" fill="${tone(48)}"/><rect x="1080" y="378" width="12" height="12" fill="#ffcf6b"/><path d="M850 160v-30l24 8-24 8" fill="#e2574c" stroke="${tone(60)}" stroke-width="2"/><path id="trail" d="M640 404Q720 380 700 340T770 300T790 250T834 214T850 160"/>`;
  const figure = castle ? `<path d="M-30 9L26 2" stroke="#c99a5b" stroke-width="3" stroke-linecap="round"/><path d="M-26 9l-19-4q-5 8 1 14z" fill="#d9a441"/><path d="M-8 6Q-10-14 4-16Q12-8 8 4zM-6 2Q-24-8-34 2Q-20 4-8 8z" fill="var(--accent)" stroke="var(--page-ink)" stroke-width="1"/><circle cx="7" cy="-20" r="7" fill="#f2cfa8"/><path d="M-1-22L10-42L16-22z" fill="#3a2a55" stroke="var(--page-ink)" stroke-width="1"/>`
    : `<path d="M-5-2l-3 12M4-2l4 12" stroke="#2b3266" stroke-width="4" stroke-linecap="round"/><rect x="-12" y="-19" width="9" height="15" rx="4" fill="#2c8a74"/><rect x="-6" y="-21" width="13" height="21" rx="6" fill="#e2574c"/><circle cx="1" cy="-28" r="7" fill="#f2cfa8"/><path d="M-6-30q7-10 14 0z" fill="#2b3266"/><path d="M6-14l8-3M14-22v32" stroke="#7a5230" stroke-width="2" stroke-linecap="round"/>`;
  return `${stars}${glow}${ridge(350, 90, 8, 3)}${ridge(390, 80, 14, 40)}${place}<path d="M0 490V418Q200 386 420 412T860 416T1400 396V490H0Z" fill="${tone(36)}"/>${[40, 95, 330, 380, 455, 540, 1010, 1150, 1205, 1290, 1345].map((x, i) => pine(x, 424 + rnd(i) * 14, 46 + rnd(i + 9) * 34, 46)).join("")}<g id="climber">${figure}</g><rect y="400" width="1400" height="100" fill="url(#fade)"/>`;
}
const dueOn = d => liveGroups().flatMap(g => liveActs(g.id)).filter(a => planned(a, d) || entry(a.id, d));
const isDone = (a, d) => !!entry(a.id, d) && score(d, "a:" + a.id) >= .999;
function climb() {
  const path = $("#trail"), due = dueOn(S.today); if (!path) return;
  const p = path.getPointAtLength(path.getTotalLength() * (due.length ? due.filter(a => isDone(a, S.today)).length / due.length : 0));
  $("#climber").style.transform = `translate(${p.x}px, ${p.y - 8}px)`;
}
function scenery() {
  const m = theme().motif, W = 1400, rnd = i => ((Math.sin(i * 127.1) * 43758.5) % 1 + 1) % 1;
  let out = ""; const w = S.weather && S.settings.weather_look;
  if (m === "candles") {
    for (let i = 0; i < 13; i++) {
      const x = 40 + i * 110 + rnd(i + 3) * 50, y = 20 + rnd(i + 11) * 24, h = 18 + rnd(i + 5) * 14;
      out += `<g opacity="${.45 + rnd(i) * .4}"><circle cx="${x}" cy="${y - 6}" r="17" fill="#ffcf6b" opacity=".13"/><rect x="${x - 3}" y="${y}" width="6" height="${h}" rx="1.5" fill="#f2e3c0"/><path class="flame" d="M${x} ${y - 14}c4 6 4 8 3 11a3 3 0 0 1-6 0c-1-3-1-5 3-11z" fill="#ffcf6b"/></g>`;
    }
  } else if (m === "leaves") {
    for (let i = 0; i < 26; i++) { const x = rnd(i) * W, y = rnd(i + 50) * 80, r = rnd(i + 9) * 360;
      out += `<path transform="translate(${x} ${y}) rotate(${r}) scale(${.7 + rnd(i + 2)})" d="M0 0C8-12 24-12 34 0 24 12 8 12 0 0Z" fill="var(--accent)" opacity="${.08 + rnd(i + 4) * .12}"/>`; }
  } else if (m === "waves") {
    for (let r = 0; r < 6; r++) { let d = `M-40 ${18 + r * 12}`; for (let x = 0; x < 26; x++) d += ` q14 ${-9 - r} 28 0 t28 0`;
      out += `<path d="${d}" fill="none" stroke="var(--accent)" stroke-width="1.5" opacity="${.35 - r * .045}"/>`; }
  }
  out += festive(m, W, rnd) + weatherLayer(W, rnd);
  $("#scenery").innerHTML = `<svg viewBox="0 0 ${W} 500" preserveAspectRatio="xMidYMin slice">${landscape(rnd)}<svg width="${W}" height="${w ? 500 : 84}" viewBox="0 0 ${W} ${w ? 500 : 84}">${out}</svg></svg>`;
}

const COLOURFUL = ["#ff5fa2", "#ffc93c", "#38c6a5", "#4fa3ff", "#ff7a3d", "#a77bff"];
function festive(m, W, rnd) {
  const row = (n, f) => Array.from({ length: n }, (_, i) => f(30 + i * (W - 40) / n + rnd(i + 3) * 20, rnd(i + 11), i)).join("");
  const c = i => COLOURFUL[i % 6], string = `<path d="M0 6${Array.from({ length: 10 }, (_, i) => `Q${70 + i * 140} 34 ${140 + i * 140} 6`).join("")}" fill="none" stroke="var(--page-ink)" stroke-width="1.5" opacity=".7"/>`;
  const sag = x => { const t = (x % 140) / 140; return 6 + 56 * t * (1 - t); };
  switch (m) {
    case "diyas": return row(15, (x, r) => { const y = 50 + r * 14; return `<g><circle cx="${x}" cy="${y - 14}" r="20" fill="#ffb93d" opacity=".16"/><path class="flame" d="M${x} ${y - 25}c6 8 6 13 0 18c-6-5-6-10 0-18z" fill="#ffcf5c"/><path d="M${x - 19} ${y - 7}q19 8 38 0q-4 17-19 17t-19-17z" fill="#c4622d"/><path d="M${x - 19} ${y - 7}q19 8 38 0" stroke="#ffcf5c" stroke-width="2" fill="none"/></g>`; });
    case "fireworks": return row(9, (x, r, i) => { const y = 28 + r * 26, R = 15 + r * 14; return `<g class="burst" stroke="${["#ffd76a", "#ff8fa3", "#8fd3ff"][i % 3]}" stroke-width="2" stroke-linecap="round">${Array.from({ length: 12 }, (_, k) => { const a = k * Math.PI / 6; return `<path d="M${x + Math.cos(a) * R * .4} ${y + Math.sin(a) * R * .4}L${x + Math.cos(a) * R} ${y + Math.sin(a) * R}"/>`; }).join("")}</g>`; });
    case "kites": return row(11, (x, r, i) => { const y = 14 + r * 30; return `<g transform="rotate(${-20 + r * 40} ${x} ${y})"><path d="M${x} ${y - 14}l13 15l-13 17l-13-17z" fill="${c(i)}"/><path d="M${x} ${y - 14}v32M${x - 13} ${y + 1}h26" stroke="var(--page)" stroke-width="1"/><path d="M${x} ${y + 18}q9 10 0 18t4 18" stroke="var(--page-ink)" fill="none" opacity=".7"/></g>`; });
    case "bunting": return string + Array.from({ length: 50 }, (_, i) => { const x = 14 + i * 28, y = sag(x); return `<path d="M${x - 9} ${y}h18l-9 20z" fill="${["#ff9a3c", "#ffffff", "#2fa35a"][i % 3]}"/>`; }).join("");
    case "hearts": return row(22, (x, r, i) => { const y = 14 + r * 46, s = .6 + rnd(i + 5) * .9; return `<path transform="translate(${x} ${y}) scale(${s})" d="M0 5C-5-5-16 0-11 9C-8 14-3 17 0 20C3 17 8 14 11 9C16 0 5-5 0 5Z" fill="${i % 3 ? "#ff8fb0" : "#ffd0dc"}" opacity="${.5 + r * .5}"/>`; });
    case "splashes": return row(20, (x, r, i) => { const y = 14 + r * 56, R = 11 + r * 15; return `<g fill="${c(i)}" opacity=".85"><circle cx="${x}" cy="${y}" r="${R}"/>${Array.from({ length: 9 }, (_, k) => { const a = k * .7 + r * 6, q = R + 4 + rnd(i * 9 + k) * 14; return `<circle cx="${x + Math.cos(a) * q}" cy="${y + Math.sin(a) * q}" r="${1.5 + rnd(k + i) * 4}"/>`; }).join("")}</g>`; });
    case "crescents": return row(12, (x, r, i) => { const y = 24 + r * 24; return i % 2 ? `<path d="M${x} 0V${y}" stroke="#e8c76a"/><path d="M${x - 9} ${y + 4}l9-6l9 6v15l-9 8l-9-8z" fill="#e8c76a"/><path d="M${x - 4} ${y + 7}h8v10h-8z" fill="#fff4cf"/>` : `<path d="M${x} 0V${y}" stroke="#e8c76a" opacity=".6"/><path d="M${x + 6} ${y}a13 13 0 1 0 6 20a11 11 0 1 1-6-20z" fill="#e8c76a"/>`; });
    case "garland": return Array.from({ length: 100 }, (_, i) => { const x = 7 + i * 14, y = sag(x) + 3; return `<circle cx="${x}" cy="${y}" r="8" fill="${i % 4 < 2 ? "#ff9a1f" : "#ffc93c"}"/><circle cx="${x}" cy="${y}" r="3.5" fill="${i % 4 < 2 ? "#e06f00" : "#f0a500"}"/>`; }).join("") + Array.from({ length: 10 }, (_, i) => `<path d="M${140 * i} 10c7 9 7 22 0 34c-7-12-7-25 0-34z" fill="#5fae57"/>`).join("");
    case "feathers": return row(13, (x, r, i) => { const y = 38 + r * 10; return `<g transform="rotate(${-35 + rnd(i) * 70} ${x} ${y})"><path d="M${x} ${y + 34}V${y - 18}" stroke="#e8d28a" stroke-width="1.5"/><ellipse cx="${x}" cy="${y - 8}" rx="13" ry="19" fill="#1f9d73"/><ellipse cx="${x}" cy="${y - 5}" rx="8" ry="11" fill="#e8b93c"/><ellipse cx="${x}" cy="${y - 3}" rx="5" ry="7" fill="#1f55b5"/></g>`; });
    case "pumpkins": return row(12, (x, r, i) => { const y = 36 + r * 22; return i % 3 === 1 ? `<path d="M${x - 24} ${y - 14}q12-10 18 2l6-6l6 6q6-12 18-2q-10 2-12 12q-6-4-12 4q-6-8-12-4q-2-10-12-12z" fill="#7a648f"/>` : `<g><ellipse cx="${x - 8}" cy="${y}" rx="10" ry="13" fill="#e9782a"/><ellipse cx="${x + 8}" cy="${y}" rx="10" ry="13" fill="#e9782a"/><ellipse cx="${x}" cy="${y}" rx="10" ry="14" fill="#ff9340"/><path d="M${x} ${y - 13}q1-7 6-8" stroke="#6ea548" stroke-width="3" fill="none"/><path d="M${x - 8} ${y - 2}l4-6l4 6zM${x + 1} ${y - 2}l4-6l4 6zM${x - 8} ${y + 4}q8 8 17 0z" fill="#2a1408"/></g>`; });
    case "baubles": return string + Array.from({ length: 24 }, (_, i) => { const x = 30 + i * 58, y = sag(x); return `<path d="M${x} ${y}v7" stroke="var(--page-ink)"/><circle cx="${x}" cy="${y + 16}" r="9" fill="${["#d8383f", "#f0c04e", "#e9f1ee"][i % 3]}"/><circle cx="${x - 3}" cy="${y + 13}" r="2.2" fill="#fff" opacity=".7"/>`; }).join("");
  }
  return "";
}
/** Today's real weather, drawn over the theme's own scenery. */
function weatherLayer(W, rnd) {
  const w = S.weather; if (!w || !S.settings.weather_look) return "";
  const cloud = (n, o) => Array.from({ length: n }, (_, i) => { const x = i * W / n + rnd(i + 60) * 80, y = 8 + rnd(i + 70) * 18; return `<g fill="var(--page-ink)" opacity="${o}"><ellipse cx="${x}" cy="${y}" rx="62" ry="13"/><circle cx="${x - 18}" cy="${y - 8}" r="16"/><circle cx="${x + 14}" cy="${y - 10}" r="20"/></g>`; }).join("");
  const rain = () => Array.from({ length: 110 }, (_, i) => `<path class="drop" style="animation-delay:-${(rnd(i + 5) * .9).toFixed(2)}s" d="M${rnd(i) * W} -14l-4 14" stroke="var(--page-ink)" stroke-width="1.5" stroke-linecap="round" opacity=".55"/>`).join("");
  if (w.kind === "rain") return cloud(6, .2) + rain();
  if (w.kind === "storm") return cloud(8, .28) + rain() + [260, 900].map(x => `<path d="M${x} 14l-12 24h10l-8 24l24-32h-11l9-16z" fill="#ffe27a"/>`).join("");
  if (w.kind === "snow") return cloud(5, .15) + Array.from({ length: 70 }, (_, i) => `<circle class="flake" style="animation-delay:-${(rnd(i + 5) * 7).toFixed(2)}s" cx="${rnd(i) * W}" cy="-4" r="${1.5 + rnd(i + 9) * 2}" fill="var(--page-ink)"/>`).join("");
  if (w.kind === "cloud") return cloud(7, .17);
  if (w.kind === "fog") return [16, 36, 56].map(y => `<rect x="0" y="${y}" width="${W}" height="11" rx="5" fill="var(--page-ink)" opacity=".13"/>`).join("");
  return w.day ? `<circle cx="1180" cy="34" r="38" fill="#ffcf5c" opacity=".2"/><circle cx="1180" cy="34" r="20" fill="#ffcf5c"/>` : `<path d="M1186 14a20 20 0 1 0 12 34a17 17 0 1 1-12-34z" fill="#f3ecd2"/>`;
}

/** A single-series line chart. points: [{x: label, y: number, tip}] */
function line(points, { unit = "", max = null, style = hue(), name }) {
  if (points.length < 2) return `<p class="muted">The line starts after two entries.</p>`;
  const wide = Math.max(...points.map(p => p.y)) >= 1e5 ? 44 : 0, W = 520, H = 190, L = 44 + wide, R = 62 + wide, T = 14, B = 28;
  let lo = max != null ? 0 : Math.min(...points.map(p => p.y)), hi = max ?? Math.max(...points.map(p => p.y));
  if (max == null) {
    const step = [.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find(s => s >= (hi - lo || 1) / 2.5) || 10000;
    lo = Math.floor(lo / step) * step; hi = Math.max(lo + step, Math.ceil(hi / step) * step);
  }
  const X = i => L + i * (W - L - R) / (points.length - 1), Y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  const ticks = [lo, (lo + hi) / 2, hi], end = points[points.length - 1], path = points.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(p.y).toFixed(1)}`).join("");
  const every = Math.ceil(points.length / 5);
  return `<div class="chart" style="${style}"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(name)}, latest ${esc(num(end.y) + unit)}">
    ${ticks.map(t => `<line x1="${L}" x2="${W - R}" y1="${Y(t)}" y2="${Y(t)}" stroke="var(--line)"/><text x="${L - 8}" y="${Y(t) + 4}" text-anchor="end">${num(t)}</text>`).join("")}
    ${points.map((p, i) => i % every === 0 && (i === points.length - 1 || points.length - 1 - i >= every / 2) ? `<text x="${X(i)}" y="${H - 6}" text-anchor="middle">${esc(p.x)}</text>` : "").join("")}
    <path d="${path}" fill="none" stroke="var(--hue)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx="${X(points.length - 1)}" cy="${Y(end.y)}" r="5" fill="var(--hue)" stroke="var(--paper)" stroke-width="2"/>
    <text class="end" x="${X(points.length - 1) + 10}" y="${Y(end.y) + 5}">${num(end.y)}${unit === "%" ? "%" : ""}</text>
    ${points.map((p, i) => { const w = (W - L - R) / (points.length - 1); return `<rect x="${X(i) - w / 2}" y="0" width="${w}" height="${H - B}" fill="transparent" data-tip="${esc(p.tip)}"/>`; }).join("")}
  </svg><details><summary>Show as a table</summary><table><tbody>${points.map(p => `<tr><td>${esc(p.x)}</td><td>${num(p.y)}${unit === "%" ? "%" : " " + esc(unit)}</td></tr>`).join("")}</tbody></table></details></div>`;
}

// ---------- views ----------
/** A picture for the card: the person's own, or a guess from the name. */
const GUESS = [[/linkedin.*(engage|reply)|engage/i, "💬"], [/linkedin|publish|post/i, "✍️"], [/vlog|video|film/i, "🎬"], [/learn|course|study/i, "🧠"], [/read|book/i, "📖"], [/calor/i, "🍽️"], [/water/i, "💧"], [/weight/i, "⚖️"], [/sleep/i, "😴"], [/walk|step/i, "👟"], [/move|gym|work ?out|run|yoga/i, "🏃"], [/eat|food|meal|cook/i, "🥗"], [/call|friend|family/i, "📞"], [/idea/i, "💡"], [/pamper|bath|spa/i, "🛁"], [/skin/i, "🧴"], [/myself|rest|medita/i, "🌿"], [/fun|play/i, "🎉"], [/bill/i, "🧾"], [/invest.*review|review.*invest/i, "📈"], [/saved|saving/i, "🏦"], [/invest/i, "🌱"], [/spent|spend|money|budget/i, "💰"], [/journal|write/i, "✏️"]];
const emoji = a => a.icon || GUESS.find(([r]) => r.test(a.name))?.[1] || "⭐";
/** Ten points for every activity finished, all time. */
const points = () => Object.keys(S.entries).reduce((n, d) => n + Object.keys(S.entries[d]).filter(id => activity(+id)?.kind !== "measure" && S.scores[d]?.a[id] >= .999).length * 10, 0);
/** Planned days finished in a row. An unfinished today doesn't break it. */
function run(a) {
  let n = 0;
  if (a.per_week || a.month_day || a.kind === "measure") return 0;
  for (let d = isDone(a, S.today) ? S.today : add(S.today, -1), i = 0; i < 400; i++, d = add(d, -1)) {
    if (!a.days.includes(wd(d)) || (S.gentle.includes(d) && !isDone(a, d))) continue;
    if (!isDone(a, d)) break;
    n++;
  }
  return n;
}
/** Something that fills up: a glass, or a savings jar. */
function vessel(kind, f) {
  const jar = kind === "jar", h = 100 * Math.min(1, Math.max(0, f)), id = "v" + (++uid), shape = jar ? "M22 26Q10 32 10 46V108Q10 122 24 122H86Q100 122 100 108V46Q100 32 88 26Z" : "M16 14H94L84 116Q83 122 77 122H33Q27 122 26 116Z";
  return `<svg class="vessel" viewBox="0 0 110 130" aria-hidden="true"><defs><clipPath id="${id}"><path d="${shape}"/></clipPath></defs><path d="${shape}" fill="color-mix(in oklab, var(--hue) 10%, var(--paper))"/><g clip-path="url(#${id})"><rect class="fill" x="0" y="${122 - h}" width="110" height="${h}" fill="color-mix(in oklab, var(--hue) ${jar ? 80 : 62}%, var(--paper))"/>${jar ? Array.from({ length: 40 }, (_, i) => { const x = 18 + (i % 6) * 15 + (Math.floor(i / 6) % 2) * 7, y = 114 - Math.floor(i / 6) * 14; return y > 124 - h ? `<circle cx="${x}" cy="${y}" r="5" fill="var(--paper)" opacity=".55"/>` : ""; }).join("") : ""}</g><path d="${shape}" fill="none" stroke="var(--ink)" stroke-opacity=".55" stroke-width="2.5"/>${jar ? `<rect x="20" y="12" width="70" height="15" rx="6" fill="var(--hue)"/>` : `<path d="M66 100L78 2l12-2" fill="none" stroke="var(--accent)" stroke-width="5" stroke-linecap="round" opacity=".7"/>`}</svg>`;
}
const weekHead = days => `<thead><tr><th scope="col"></th>${days.map((d, i) => `<th scope="col"><button data-do="open" data-date="${d}">${DOW[i]}<br>${parse(d).getDate()}</button></th>`).join("")}</tr></thead>`;
const weekRows = (g, days) => `${liveActs(g.id).map(a => `<tr style="${hue(g.id)}"><th scope="row">${esc(a.name)}</th>${days.map(d => {
        const s = score(d, "a:" + a.id), e = entry(a.id, d), txt = !e ? "" : a.kind === "check" ? "✓" : e.v >= 1e7 ? Math.round(e.v / 1e6) + "M" : e.v >= 1e5 ? Math.round(e.v / 1000) + "k" : e.v >= 1000 ? (e.v / 1000).toFixed(1) + "k" : num(e.v);
        return `<td><button class="cell ${level(s)} ${d === S.today ? "today" : ""}" data-do="open" data-date="${d}" ${d > S.today ? "disabled" : ""} data-tip="${esc(a.name)}, ${esc(tipFor(d, s))}${e && a.kind !== "check" ? ` (${num(e.v)} ${esc(a.unit)})` : ""}" aria-label="${esc(a.name)}, ${esc(tipFor(d, s))}">${txt}</button></td>`; }).join("")}</tr>`).join("")}`;
const cell = (d, f) => { const s = d > S.today ? null : score(d, f); return `<button class="cell ${level(s)} ${d === S.today ? "today" : ""}" tabindex="-1" data-do="open" data-date="${d}" data-tip="${esc(tipFor(d, s, f))}" aria-label="${esc(tipFor(d, s, f))}"></button>`; };
const yearStrip = (y, f) => { const all = span(`${y}-01-01`, `${y}-12-31`); return `<div class="weeks">${"<span></span>".repeat(wd(all[0]))}${all.map(d => cell(d, f)).join("")}</div>`; };
const measureChart = a => { const t = S.today; const pts = Object.keys(S.entries).filter(d => S.entries[d][a.id] && d >= add(t, -365)).sort().map(d => ({ x: nice(d, { day: "numeric", month: "short" }), y: S.entries[d][a.id].v, tip: `${short(d)}: ${num(S.entries[d][a.id].v)} ${a.unit}` })); return `<section><h2>${esc(a.name)}</h2><p class="muted small">${esc(a.unit)}, past year</p>${line(pts, { unit: a.unit, style: hue(a.group_id), name: a.name })}</section>`; };

const views = {
  /** A day that hasn't come yet: only the calendar and the three. */
  ahead(d) {
    if (d === firstDay()) {
      const left = Math.round((parse(d) - parse(S.today)) / 864e5), y = d.slice(0, 4), due = dueOn(d), word = S.years[y]?.word;
      return `<div class="head hello"><div><p>${nice(d, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}</p><h1>${y} starts ${left === 1 ? "tomorrow" : `in ${left} days`}</h1>${word ? `<p>My word for ${y} is <em>${esc(word)}</em></p>` : ""}
          <p class="daily-line">Nothing counts until then${S.settings.name ? ", " + esc(S.settings.name) : ""}. Set your goals and make the plan yours.</p><figure class="quote" aria-labelledby="qotd"><h2 id="qotd">Quote of the day</h2><blockquote>${esc(S.daily.text)}</blockquote>${S.daily.by ? `<figcaption>${esc(S.daily.by)}</figcaption>` : ""}</figure></div>
          <div class="pills"><div class="row"><button class="btn main" data-do="view" data-v="goals">Set goals</button><button class="btn" data-do="view" data-v="customize">Change the plan</button></div></div></div>
        <div class="cards"><section class="sheet"><h2>Planned for day one</h2>${liveGroups().map(g => { const mine = due.filter(a => a.group_id === g.id); return mine.length ? `<p style="margin-top:12px"><span class="key" style="${hue(g.id)}"><i class="dot"></i><b>${esc(g.name)}</b></span> ${mine.map(a => esc(a.name)).join(", ")}</p>` : ""; }).join("")}</section>
        <section class="sheet">${this.three(d)}${this.events(d)}</section></div>`;
    }
    return `<div class="head"><div><h1>${nice(d, { weekday: "long" })}</h1><p class="muted">${nice(d, { day: "numeric", month: "long", year: "numeric" })}</p></div>${dayNav(d)}</div>${this.three(d)}${this.events(d) || `<p class="muted">Nothing on the calendar.</p>`}`;
  },
  events(d) {
    const list = eventsOn(d); if (!list.length) return "";
    const full = S.focus.filter(f => f.date === d).length >= 3;
    return `<section class="group"><h2>On the calendar</h2>${list.map(e => `<div class="event"><b>${eventTime(e, d)}</b><div>${e.flight ? ICON.plane : ""}${esc(e.title)}${e.place ? `<div class="small muted">${/^https?:/.test(e.place) ? "Online" : esc(e.place)}</div>` : ""}</div>${full || S.focus.some(f => f.date === d && f.text === e.title.slice(0, 120)) ? "" : `<button class="btn quiet" data-do="event-focus" data-text="${esc(e.title.slice(0, 120))}" aria-label="Add ${esc(e.title)} to the three that matter">Add to my three</button>`}</div>`).join("")}</section>`;
  },
  today() {
    if (ui.date > S.today) return this.ahead(ui.date);
    const d = ui.date, w = theme().words, isToday = d === S.today, j = S.journal[d] || {}, year = S.settings.year;
    const days = Math.round((parse(`${year}-01-01`) - parse(S.today)) / 864e5);
    const soft = S.gentle.includes(d), groups = liveGroups(), small = groups.find(g => /self|care|well/i.test(g.name));
    const h = new Date().getHours(), hello = h < 5 ? "Still up" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening", me = S.settings.name, wx = S.weather;
    const flight = isToday && S.events.find(e => e.flight && e.end >= nowIso() && e.start.slice(0, 10) <= add(d, 3));
    const due = dueOn(d), done = due.filter(a => isDone(a, d)), later = liveActs().filter(a => !due.includes(a)), shown = ui.show === "todo" ? due.filter(a => !done.includes(a)) : ui.show === "done" ? done : due, word = S.years[year]?.word;
    return `<div class="head hello"><div><p>${nice(d, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}${days > 0 && isToday ? `. ${plural(days, "day")} to ${year}` : ""}</p>
        <h1>${isToday ? `${hello}${me ? ", " + esc(me) : ""}` : esc(nice(d, { weekday: "long" }))}</h1>${word ? `<p>My word for ${year} is <em>${esc(word)}</em></p>` : ""}
        ${isToday ? `<p class="daily-line">${esc(S.daily.line)}</p><figure class="quote" aria-labelledby="qotd"><h2 id="qotd">Quote of the day</h2><blockquote>${esc(S.daily.text)}</blockquote>${S.daily.by ? `<figcaption>${esc(S.daily.by)}</figcaption>` : ""}</figure>` : ""}</div>
      <div class="pills"><div class="row">${S.streak ? `<span class="pill">🔥 ${plural(S.streak, "day")} in a row</span>` : ""}<span class="pill" data-tip="Ten for everything you finish">⭐ ${num(points())} points</span></div>
        <div class="row"><span class="pill" style="${hue()}">${ring(due.length ? done.length / due.length : 0)}${done.length} of ${due.length} done</span></div>
        ${isToday && wx ? `<div class="row"><span class="pill">${wx.temp}° ${WEATHER[wx.kind][0].toLowerCase()}, ${wx.low}° to ${wx.high}°${wx.rain >= 50 ? ` ☂ ${wx.rain}%` : ""} <a class="small" href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo.com</a></span></div>` : ""}${dayNav(d)}</div></div>
      <div class="cards">
      ${flight ? `<div class="nudge flight">${ICON.plane}<div><h3>${flight.start <= nowIso() ? "In the air" : flight.start.slice(0, 10) === d ? "You fly today" : flight.start.slice(0, 10) === add(d, 1) ? "You fly tomorrow" : "Flight coming up"}</h3><p>${esc(flight.title)}, ${nice(flight.start.slice(0, 10), { weekday: "long", day: "numeric", month: "short" })}${flight.allday ? "" : ` at ${flight.start.slice(11)}`}.${flight.place ? " " + esc(flight.place) + "." : ""}</p></div></div>` : ""}
      ${isToday && S.nudges.length ? `<div class="nudge">${w.nudge.includes("owl") ? ICON.owl : ICON.note}<div><h3>${esc(w.nudge)}</h3><ul>${S.nudges.map(n => `<li>${esc(n.text)}${n.date ? ` <button class="link" data-do="open" data-date="${n.date}">Fill it in</button>` : n.review ? ` <button class="link" data-do="review">Look back</button>` : ""}</li>`).join("")}</ul></div></div>` : ""}
      ${soft ? `<section class="sheet"><p>A gentle day. Nothing counts as missed, and reminders stay quiet. <button class="link" data-do="gentle">Back to the full plan</button></p>
          ${small ? `<div class="habits">${liveActs(small.id).map(a => this.act(a, d)).join("")}</div>` : ""}<details><summary>Everything else, if you feel like it</summary><div class="habits">${liveActs().filter(a => a.group_id !== small?.id).map(a => this.act(a, d)).join("")}</div></details></section>`
        : `<section class="sheet"><div class="bar-top"><h2>${esc(isToday ? w.morning : "What I did")}</h2><div class="seg" role="group" aria-label="Show">${[["all", "All"], ["todo", "To do"], ["done", "Done"]].map(([k, l]) => `<button data-do="show" data-k="${k}" aria-pressed="${ui.show === k}">${l}</button>`).join("")}</div>
          <form id="quick" class="quick"><input id="q" name="q" autocomplete="off" aria-label="Quick log" placeholder="Quick log: read 20, water 3"><button class="btn">Log</button></form></div>
          ${groups.length ? `<div class="habits">${shown.map(a => this.act(a, d)).join("")}</div>${shown.length ? "" : `<p class="muted">${ui.show === "todo" ? "All done for the day." : "Nothing here yet."}</p>`}` : `<p>No groups yet. Add your first one in Customize.</p>`}
          ${later.length && ui.show !== "done" ? `<details><summary>Not due ${isToday ? "today" : "that day"} (${later.length})</summary><div class="habits">${later.map(a => this.act(a, d)).join("")}</div></details>` : ""}
          <p><button class="btn quiet" data-do="gentle">${isToday ? "Rough day? Make it a gentle one" : "Mark as a gentle day"}</button></p></section>`}
      <div class="today"><div class="sheet">${this.three(d)}${this.events(d)}</div>
      <section class="night" aria-label="Nightly reflection"><h2>${esc(w.night)}</h2>
        <div class="field"><span id="moodl">How was the day?</span><div class="moods" role="group" aria-labelledby="moodl">${MOODS.map((m, i) => `<button data-do="mood" data-n="${i + 1}" id="mood${i}" aria-pressed="${j.mood === i + 1}">${ICON.face(i + 1)}${m}</button>`).join("")}</div></div>
        ${[["win", "One thing that went well"], ["fun", "Something fun I did"], ["care", "How I looked after myself"], ["note", "Anything else"]].map(([k, l]) => `<div class="field"><label for="j-${k}">${l}</label>${k === "note" ? `<textarea id="j-note" data-j="note">${esc(j.note)}</textarea>` : `<input id="j-${k}" data-j="${k}" maxlength="4000" value="${esc(j[k])}">`}</div>`).join("")}
        <p class="small muted" id="saved">Saves as you type.</p>
        ${isToday ? `<form id="tomorrow" class="field"><label for="tm">First thing tomorrow</label><div class="row"><input id="tm" name="text" maxlength="120" style="flex:1;min-width:0"><button class="btn">Add</button></div>${S.focus.filter(f => f.date === add(d, 1)).map(f => `<span class="small muted">${esc(f.text)}</span>`).join("")}</form>` : ""}</section></div></div>`;
  },
  three(d) {
    const mine = S.focus.filter(f => f.date === d), old = d === S.today ? S.focus.filter(f => f.date < d && f.date >= add(d, -7) && !f.done) : [];
    return `<section class="three"><h2>Three that matter</h2>${mine.map(f => `<div class="item" style="${hue()}"><button class="check" id="fo${f.id}" data-do="focus-done" data-id="${f.id}" aria-pressed="${!!f.done}" aria-label="${esc(f.text)}">${ICON.tick}</button><div class="${f.done ? "muted" : ""}">${esc(f.text)}</div><button class="btn quiet" data-do="focus-remove" data-id="${f.id}" aria-label="Remove ${esc(f.text)}">Remove</button></div>`).join("")}
      ${mine.length < 3 ? `<form id="three" class="row"><input id="th" name="text" maxlength="120" aria-label="Add something that matters" placeholder="${["What matters most?", "And second?", "One more, or leave it at two"][mine.length]}"><button class="btn">Add</button></form>
        ${old.length ? `<p class="small muted" style="margin-top:10px">Not finished earlier: ${old.slice(-3).map(f => `<button class="link" data-do="focus-bring" data-id="${f.id}">Bring over “${esc(f.text)}”</button>`).join(" · ")}</p>` : ""}` : ""}</section>`;
  },
  act(a, d) {
    const e = entry(a.id, d), s = e ? score(d, "a:" + a.id) : null, done = s >= .999;
    const when = a.month_day ? (monthDone(a, d) && !e ? "done this month" : planned(a, d) ? "due today" : `due on ${nice(nextDue(a, d), { day: "numeric", month: "short" })}`) : a.per_week ? `${weekDone(a, d)} of ${a.per_week} this week` : a.days.includes(wd(d)) ? "" : "not planned today";
    const goal = a.kind === "limit" ? `up to ${num(a.target)} ${a.unit}` : a.kind === "count" || a.kind === "minutes" ? `${num(a.target)} ${a.unit}` : "";
    const sub = [goal, when, e?.m && a.kind !== "minutes" ? `${num(e.m)} min timed` : "", a.hint].filter(Boolean).map(esc).join(" · ");
    const input = `<input type="number" inputmode="decimal" min="0" step="any" id="v${a.id}" data-log="${a.id}" value="${e ? e.v : ""}" aria-label="${esc(a.name)}${a.unit ? " in " + esc(a.unit) : ""}" placeholder="${esc(a.unit)}">`;
    const step = a.kind === "count" ? `<button class="btn icon" id="p${a.id}" data-do="plus" data-id="${a.id}" aria-label="Add one to ${esc(a.name)}">+1</button>` : "";
    const timer = a.timer_minutes ? `<button class="btn icon" id="t${a.id}" data-do="ask-timer" data-id="${a.id}" aria-label="Start a timer for ${esc(a.name)}" data-tip="Start a ${a.timer_minutes} minute timer">${ICON.clock}</button>` : "";
    const row = run(a), days = span(monday(d), add(monday(d), 6)), part = ["count", "minutes"].includes(a.kind);
    return `<article class="habit ${done ? "done" : ""}" style="${hue(a.group_id)}"><div class="top"><span class="emoji" aria-hidden="true">${esc(emoji(a))}</span>${ui.view === "area" ? "" : `<span class="small">${esc(group(a.group_id).name)}</span>`}${a.kind === "check" ? `<button class="check" id="c${a.id}" data-do="check" data-id="${a.id}" aria-pressed="${!!e}" aria-label="${esc(a.name)}">${ICON.tick}</button>` : part ? ring(s) : ""}</div>
      <div><div class="name">${esc(a.name)}</div>${sub ? `<div class="small">${sub}</div>` : ""}</div>
      ${a.kind !== "check" || timer ? `<div class="controls">${a.kind === "check" ? "" : input + step}${timer}</div>` : ""}
      <div class="foot small"><span>${row > 1 ? `🔥 ${plural(row, "day")}` : ""}</span><span class="dots" aria-hidden="true">${days.map(x => `<i class="${isDone(a, x) ? "on" : ""}"></i>`).join("")}</span></div></article>`;
  },

  /** One area of life on a page of its own: today, goals, this week, the year, its numbers. */
  area() {
    const g = group(ui.area), d = S.today, y = S.settings.year, f = "g:" + g.id, from = monday(d), days = span(from, add(from, 6));
    const now = avg(from, d, f), before = avg(add(from, -7), add(from, -1), f), acts = liveActs(g.id), goals = S.goals.filter(x => x.year === y && x.group_id === g.id);
    const today = acts.filter(a => planned(a, d) || entry(a.id, d)), rest = acts.filter(a => !today.includes(a)), charts = acts.filter(a => a.kind === "measure" || a.kind === "limit");
    const glass = acts.find(a => a.kind === "count"), jar = acts.find(a => a.kind === "measure" && /sav|invest/i.test(a.name)), cups = glass && entry(glass.id, d)?.v || 0, aim = jar && S.goals.find(x => x.activity_id === jar.id && x.year === y), saved = jar ? latest(jar) : 0;
    return `<div class="head"><div><h1>${esc(g.name)}</h1><p>${now == null ? "Nothing logged this week yet." : `${pct(now)} of this week's plan done${before == null ? "" : `, ${delta(now, before)} last week`}.`}</p></div><button class="btn" data-do="edit-activity" data-group="${g.id}">Add an activity</button></div>
      <div class="cards" style="${hue(g.id)}"><section class="sheet"><h2>Today</h2><div class="habits">${today.map(a => this.act(a, d)).join("")}</div>${today.length ? "" : `<p class="muted">Nothing planned here today.</p>`}
        ${rest.length ? `<details><summary>Not due today (${rest.length})</summary><div class="habits">${rest.map(a => this.act(a, d)).join("")}</div></details>` : ""}</section>
      <div class="pair">${glass ? `<section class="sheet fillup" ${/water/i.test(glass.name) ? `style="--hue:var(--s1)"` : ""}><h2>${esc(glass.name)}</h2><button class="tap" data-do="plus" data-id="${glass.id}" aria-label="Add one to ${esc(glass.name)}">${vessel("glass", cups / glass.target)}</button><div><b>${num(cups)}</b><p class="muted">of ${num(glass.target)} ${esc(glass.unit)}. Tap the glass.</p>${cups ? `<button class="btn" data-do="minus" data-id="${glass.id}">Undo</button>` : ""}</div></section>` : ""}
      ${jar ? `<section class="sheet fillup"><h2>${esc(jar.name)}</h2>${vessel("jar", aim ? saved / aim.target : 0)}<div><b>${esc(jar.unit)}${num(saved)}</b><p class="muted">${aim ? `${pct(saved / aim.target)} of ${esc(jar.unit)}${num(aim.target)}` : "Set a goal to start filling the jar."}</p>${aim ? "" : `<button class="btn" data-do="edit-goal" data-group="${g.id}" data-activity="${jar.id}">Set my goal</button>`}</div></section>` : ""}
      <section class="sheet aims"><div class="head"><div><h2>Goals</h2></div><button class="btn" data-do="edit-goal" data-group="${g.id}">Add a goal</button></div>${goalList(goals, `What would you like from ${esc(g.name)} in ${y}?`)}</section></div>
      ${acts.length ? `<section class="sheet"><h2>This week</h2><div class="scroll"><table class="week">${weekHead(days)}<tbody>${weekRows(g, days)}</tbody></table></div></section>` : ""}
      <section class="sheet"><h2>${y} so far</h2><div class="scroll">${yearStrip(y, f)}</div><div style="margin-top:14px">${scale(f)}</div></section>
      ${charts.length ? `<div class="pair">${charts.map(a => measureChart(a).replace("<section>", '<section class="sheet">')).join("")}</div>` : ""}</div>`;
  },

  week() {
    const from = monday(ui.date), days = span(from, add(from, 6)), now = avg(from, days[6]), before = avg(add(from, -7), add(from, -1));
    return `<div class="head"><div><h1>${nice(from, { day: "numeric", month: "short" })} to ${nice(days[6], { day: "numeric", month: "short", year: "numeric" })}</h1>
        <p class="muted">${now == null ? "Nothing logged yet." : `${pct(now)} of the plan done${before == null ? "" : `, ${delta(now, before)} the week before`}.`}</p></div>
        <div class="row"><button class="btn icon" data-do="day" data-n="-7" aria-label="Previous week">${ICON.left}</button><button class="btn" data-do="now">This week</button><button class="btn icon" data-do="day" data-n="7" aria-label="Next week">${ICON.right}</button></div></div>
      ${from > S.today ? "" : meters(from, days[6])}
      ${days.some(d => eventsOn(d).length) ? `<div class="section"><h2>On the calendar</h2><div class="agenda">${days.map((d, i) => eventsOn(d).length ? `<div><h3><button class="link" data-do="open" data-date="${d}">${DOW[i]} ${parse(d).getDate()}</button></h3>${eventsOn(d).map(e => `<p><span class="muted">${eventTime(e, d)}</span> ${e.flight ? ICON.plane : ""}${esc(e.title)}</p>`).join("")}</div>` : "").join("")}</div></div>` : ""}
      <div class="section scroll"><table class="week">${weekHead(days)}<tbody>
      ${liveGroups().map(g => `<tr class="grp"><th scope="rowgroup" colspan="8"><span class="key" style="${hue(g.id)}"><i class="dot"></i>${esc(g.name)}</span></th></tr>${weekRows(g, days)}`).join("")}
      </tbody></table></div><div class="section">${scale("all")}</div>
      <section class="section review" id="review"><h2>Look back, then ahead</h2><p class="muted">${best(from, days[6])}</p>
      <div class="two" style="margin-top:16px">${[["worked", "What worked?"], ["hard", "What got in the way?"], ["next", "What will I change next week?"]].map(([k, l]) => `<div class="field"><label for="r-${k}">${l}</label><textarea id="r-${k}" data-r="${k}" data-week="${from}" maxlength="2000">${esc(S.reviews[from]?.[k])}</textarea></div>`).join("")}</div>
      ${S.reviews[add(from, -7)]?.next ? `<p style="margin-top:16px"><span class="muted">Last week you said you'd change:</span> ${esc(S.reviews[add(from, -7)].next)}</p>` : ""}</section>`;
  },

  month() {
    const y = S.settings.year, m = ui.month, from = monthStart(y, m), to = monthEnd(y, m), now = avg(from, to, ui.focus);
    const before = m > 1 ? avg(monthStart(y, m - 1), monthEnd(y, m - 1), ui.focus) : null;
    const wins = span(from, to).filter(d => S.journal[d] && (S.journal[d].win || S.journal[d].fun || S.journal[d].care));
    return `<div class="head"><div><h1>${MONTHS[m - 1]} ${y}</h1><p class="muted">${from > S.today ? "Still to come." : now == null ? "Nothing logged yet." : `${esc(focusName(ui.focus))}: ${show(now, ui.focus)}${before == null || ui.focus === "mood" ? "" : `, ${delta(now, before)} ${MONTHS[m - 2]}`}.`}</p></div></div>
      <nav class="months" aria-label="Months">${MONTHS.map((x, i) => `<button data-do="month" data-n="${i + 1}" aria-label="${x}" ${m === i + 1 ? 'aria-current="page"' : ""}>${x.slice(0, 3)}</button>`).join("")}</nav>
      ${chips()}
      <div class="cal" style="${focusHue(ui.focus)}">${DOW.map(d => `<div class="dow">${d}</div>`).join("")}${"<span></span>".repeat(wd(from))}
      ${span(from, to).map(d => { const s = score(d, ui.focus), ev = eventsOn(d); return `<button class="cell ${d > S.today ? "none" : level(s)} ${d === S.today ? "today" : ""}" data-do="open" data-date="${d}" aria-label="${esc(tipFor(d, s, ui.focus))}${ev.length ? `, ${plural(ev.length, "event")}` : ""}" ${ev.length ? `data-tip="${esc(ev.slice(0, 5).map(e => `${eventTime(e, d)} ${e.title}`).join(" · "))}"` : ""}><b>${parse(d).getDate()}${ev.length ? `<i class="evs">${ev.some(e => e.flight) ? ICON.plane : ""}${ev.length}</i>` : ""}</b><span class="pct">${s == null || d > S.today ? "" : show(s, ui.focus)}</span></button>`; }).join("")}</div>
      <div class="section">${scale(ui.focus)}</div>
      <div class="section"><h2>By group</h2>${meters(from, to)}</div>
      <div class="section"><div class="head"><div><h2>Goals for ${MONTHS[m - 1]}</h2></div><button class="btn" data-do="edit-goal" data-month="${m}">Add a goal</button></div>${goalList(S.goals.filter(g => g.year === y && g.month === m), "No goals for this month yet.")}</div>
      ${wins.length ? `<div class="section"><h2>Worth remembering</h2>${wins.map(d => `<div class="item"><div><button class="link" data-do="open" data-date="${d}">${nice(d, { day: "numeric", month: "short" })}</button> ${[S.journal[d].win, S.journal[d].fun, S.journal[d].care].filter(Boolean).map(esc).join(" · ")}</div></div>`).join("")}</div>` : ""}`;
  },

  year() {
    const y = S.settings.year, all = span(`${y}-01-01`, `${y}-12-31`);
    return `<div class="head"><div><h1>${y}</h1><p class="muted">Every day of the year. The stronger the colour, the more of that day's plan got done.</p></div>
        <div class="row"><button class="btn icon" data-do="year" data-n="-1" aria-label="Previous year">${ICON.left}</button><button class="btn icon" data-do="year" data-n="1" aria-label="Next year">${ICON.right}</button></div></div>
      ${chips(true)}
      <div class="year" style="${focusHue(ui.focus)}">${MONTHS.map((name, i) => { const from = monthStart(y, i + 1), to = monthEnd(y, i + 1); return `<section class="mini"><h3><button data-do="month" data-n="${i + 1}">${name}</button><span>${avg(from, to, ui.focus) == null ? "" : show(avg(from, to, ui.focus), ui.focus)}</span></h3><div class="days">${"<span></span>".repeat(wd(from))}${span(from, to).map(d => cell(d, ui.focus)).join("")}</div></section>`; }).join("")}</div>
      <div class="section">${scale(ui.focus)}</div>
      <div class="section"><h2>Each group across the year</h2>${liveGroups().map(g => `<div class="strip" style="${hue(g.id)}"><div><span class="key"><i class="dot"></i>${esc(g.name)}</span><span class="muted small">${avg(all[0], all[all.length - 1], "g:" + g.id) == null ? "Not started" : pct(avg(all[0], all[all.length - 1], "g:" + g.id)) + " so far"}</span></div><div class="scroll">${yearStrip(y, "g:" + g.id)}</div></div>`).join("")}
      <details><summary>Show as a table</summary><div class="scroll"><table><thead><tr><th scope="col">Group</th>${MONTHS.map(m => `<th scope="col">${m.slice(0, 3)}</th>`).join("")}</tr></thead><tbody>${[["Everything", "all"], ...liveGroups().map(g => [g.name, "g:" + g.id])].map(([n, f]) => `<tr><td>${esc(n)}</td>${MONTHS.map((_, i) => `<td>${pct(avg(monthStart(y, i + 1), monthEnd(y, i + 1), f))}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details></div>`;
  },

  dashboard() {
    const t = S.today, y = t.slice(0, 4), R = {
      week: [monday(t), t, add(monday(t), -7), add(monday(t), -1), "last week"],
      month: [t.slice(0, 7) + "-01", t, monthStart(...prevMonth(t)), monthEnd(...prevMonth(t)), "last month"],
      year: [`${y}-01-01`, t, null, null, ""] };
    const [from, to, pf, pt, label] = R[ui.range], now = avg(from, to), before = pf && avg(pf, pt);
    const days = span(from, to), mins = days.reduce((n, d) => n + Object.entries(S.entries[d] || {}).reduce((m, [id, e]) => m + (activity(+id).kind === "minutes" ? e.v : e.m), 0), 0);
    const logged = days.filter(d => S.entries[d] || S.journal[d]).length;
    const rates = liveActs().map(a => ({ a, s: avg(from, to, "a:" + a.id) })).filter(r => r.s != null && r.a.kind !== "measure").sort((p, q) => q.s - p.s);
    const trend = Array.from({ length: 12 }, (_, i) => add(monday(t), -7 * (11 - i))).map(w => ({ w, s: avg(w, add(w, 6)) })).filter(p => p.s != null)
      .map(p => ({ x: nice(p.w, { day: "numeric", month: "short" }), y: Math.round(p.s * 100), tip: `Week of ${nice(p.w, { day: "numeric", month: "short" })}: ${pct(p.s)}` }));
    const measures = liveActs().filter(a => a.kind === "measure" || a.kind === "limit");
    return `<div class="head"><div><h1>How I'm doing</h1></div><div class="row" role="group" aria-label="Time range">${[["week", "This week"], ["month", "This month"], ["year", "This year"]].map(([k, l]) => `<button class="btn ${ui.range === k ? "main" : ""}" aria-pressed="${ui.range === k}" data-do="range" data-k="${k}">${l}</button>`).join("")}</div></div>
      <div class="lead"><div><div class="hero">${pct(now)}</div><p class="muted">of the plan done${now != null && before != null ? `, ${delta(now, before)} ${label}` : ""}</p></div>
      <div class="facts"><div><b>${plural(S.streak, "day")}</b><span class="muted">logging streak. One blank day won't break it</span></div><div><b>${logged} of ${days.length}</b><span class="muted">days logged</span></div><div><b>${mins >= 60 ? `${Math.floor(mins / 60)}h ${Math.round(mins % 60)}m` : `${Math.round(mins)} min`}</b><span class="muted">time put in</span></div></div></div>
      ${meters(from, to)}
      ${S.nudges.filter(n => n.group_id).length ? `<div class="section"><div class="nudge">${theme().words.nudge.includes("owl") ? ICON.owl : ICON.note}<div><h3>Needs attention</h3><ul>${S.nudges.filter(n => n.group_id).map(n => `<li>${esc(n.text)}</li>`).join("")}</ul></div></div></div>` : ""}
      <div class="section two"><section><h2>Week by week</h2><p class="muted small">Share of the plan done, last 12 weeks</p>${line(trend, { unit: "%", max: 100, name: "Share of the plan done by week" })}</section>
      <section><h2>Activity by activity</h2><p class="muted small">Average completion, highest first</p>${rates.length ? rates.map(r => `<div class="hbar" style="${hue(r.a.group_id)}" data-tip="${esc(group(r.a.group_id).name)}: ${esc(r.a.name)}, ${pct(r.s)}"><span>${esc(r.a.name)}</span><div class="track"><i style="width:${r.s * 100}%"></i></div><b>${pct(r.s)}</b></div>`).join("") : `<p class="muted">Log a day to see this.</p>`}</section>
      ${measures.map(measureChart).join("")}</div>`;
  },

  goals() {
    const y = S.settings.year;
    return `<div class="head"><div><h1>Goals for ${y}</h1><p class="muted">Tie a goal to an activity and it fills itself in as you log.</p></div><button class="btn main" data-do="edit-goal">Add a goal</button></div>
      <section class="mine"><div class="field"><label for="y-word">My word for ${y}</label><input id="y-word" data-y="word" data-year="${y}" maxlength="40" placeholder="Brave" value="${esc(S.years[y]?.word)}"></div>
      <div class="field"><label for="y-why">What I want this year to feel like</label><textarea id="y-why" data-y="why" data-year="${y}" maxlength="1000">${esc(S.years[y]?.why)}</textarea></div></section>
      <h2>All year</h2>${goalList(S.goals.filter(g => g.year === y && !g.month && !g.quarter), "No year goals yet. Three is plenty. What would make you proud next December?")}
      ${[1, 2, 3, 4].map(q => { const list = S.goals.filter(g => g.year === y && g.quarter === q); return list.length ? `<div class="section"><h2>${QUARTERS[q - 1]}</h2>${goalList(list)}</div>` : ""; }).join("")}
      ${MONTHS.map((m, i) => { const list = S.goals.filter(g => g.year === y && g.month === i + 1); return list.length ? `<div class="section"><h2>${m}</h2>${goalList(list)}</div>` : ""; }).join("")}`;
  },

  board() {
    const y = S.settings.year;
    return `<div class="head"><div><h1>Vision board</h1><p>${S.years[y]?.word ? `${esc(S.years[y].word)}, in pictures.` : `What ${y} looks like.`} Pictures stay on this computer.</p></div><button class="btn main" data-do="add-pictures">Add pictures</button><input type="file" id="pictures" accept="image/*" multiple hidden></div>
      <div class="board">${S.board.filter(b => b.year === y).map(b => `<figure><img src="/api/board/${b.id}" alt="${esc(b.caption) || "Vision board picture"}" loading="lazy"><figcaption><input id="b-${b.id}" data-b="${b.id}" maxlength="80" aria-label="Caption" placeholder="Add a caption" value="${esc(b.caption)}"><button class="btn quiet" data-do="picture-remove" data-id="${b.id}" aria-label="Remove picture ${esc(b.caption)}">Remove</button></figcaption></figure>`).join("")}</div>${S.board.some(b => b.year === y) ? "" : `<p class="muted">Add a few photos of places, people and things you want more of.</p>`}`;
  },

  customize() {
    const s = S.settings, n = s.notify, rows = [["morning", "Morning plan"], ["night", "Log my day"], ["nudge", "A group has gone quiet"], ["weekly", "Weekly report, Sundays"], ["activity", "Activities with a reminder time"], ["meeting", "Calendar, 10 minutes before"], ["flight", "Flights, the evening before and 4 hours ahead"]];
    const old = [...S.groups.filter(g => g.archived_on).map(g => ["groups", g]), ...S.activities.filter(a => a.archived_on).map(a => ["activities", a])];
    return `<div class="head"><div><h1>Make it yours</h1></div></div>
      <h2>Theme</h2><p class="muted" style="margin:4px 0 16px">Changes the colours, the scenery and the way your planner talks to you.</p>
      <div class="themes">${S.themes.map(t => `<div><button class="swatch" id="th-${t.id}" data-do="theme" data-id="${t.id}" aria-pressed="${t.id === s.theme}" style="width:100%"><span class="pic" style="background:${t.colors.page};--h:${t.heading === "fell" ? "Fell" : t.heading === "serif" ? "Palatino,serif" : "system-ui"}"><span style="background:${t.colors.paper};color:${t.colors.ink}">${esc(t.words.morning)}<i style="background:${t.colors.accent}"></i></span></span><em>${esc(t.name)}</em></button>${t.custom ? `<button class="link small" data-do="theme-remove" data-id="${t.id}">Delete</button>` : ""}</div>`).join("")}</div>
      <p style="margin-top:16px"><button class="btn" data-do="new-theme">Make my own theme</button></p>
      ${S.festival ? `<p class="soft" style="margin:18px 0 0">Your planner is dressed for ${esc(S.festivals.find(f => f.id === S.festival).name)} right now, so a new theme shows up afterwards. <button class="link" data-do="festival" data-id="${S.festival}">Skip this one</button></p>` : ""}
      <div class="section"><h2>Festivals and weather</h2>
      <p class="row" style="margin:12px 0"><label class="row"><input type="checkbox" id="set-festivals" data-set="festivals" ${s.festivals ? "checked" : ""}>Dress up for festivals</label></p>
      <details ${ui.preview ? "open" : ""}><summary>Choose and preview festivals</summary><div class="fests">${S.festivals.map(f => `<div class="item"><label class="row"><input type="checkbox" id="fe-${f.id}" data-fest="${f.id}" ${s.festivals_off.includes(f.id) ? "" : "checked"}>${esc(f.name)}</label><span class="muted small" style="margin-right:auto">${festDate(f)}</span><button class="btn quiet" data-do="preview" data-id="${f.id}" aria-label="Preview ${esc(f.name)}">${ui.preview === f.id ? "Stop" : "Preview"}</button></div>`).join("")}</div></details>
      <form id="place" class="form" style="margin-top:20px"><label class="field"><span>My town, for the weather</span><input name="name" id="pl" value="${esc(s.place?.name)}" placeholder="Town or city"></label><div class="wide row"><button class="btn">Save</button>${s.place ? `<span class="muted">${esc([s.place.name, s.place.region].filter(Boolean).join(", "))}</span><label class="row"><input type="checkbox" id="set-weather" data-set="weather_look" ${s.weather_look ? "checked" : ""}>Show it in the scenery</label>` : ""}</div></form>
      <p class="muted small" style="margin-top:10px">The town's name and rough position go to open-meteo.com to get the weather. Nothing else is sent. Clear the box and save to turn it off.</p></div>
      <div class="section"><h2>My calendar</h2><p class="muted" style="margin:4px 0 14px">${S.calendar.count ? `${plural(S.calendar.count, "calendar")} connected, ${plural(S.events.filter(e => e.start.slice(0, 10) >= S.today).length, "event")} ahead. It checks for changes every 10 minutes.` : "In Google Calendar on a computer: Settings, then your calendar's name, then “Secret address in iCal format”. Copy it and paste it here. The planner can read your calendar but never change it."}</p>
      ${S.calendar.error ? `<p class="soft">Last check failed: ${esc(S.calendar.error)}</p>` : ""}
      ${S.calendar.count ? `<div class="row"><button class="btn" data-do="calendar-refresh">Check now</button><button class="btn" data-do="calendar-off">Disconnect</button></div>` : `<form id="calendar" class="form"><label class="field wide"><span>Secret address. For several calendars, separate them with a space</span><input name="urls" id="cal" type="password" autocomplete="off" required></label><div class="wide"><button class="btn main">Connect</button></div></form><p class="muted small" style="margin-top:10px">Treat it like a password: anyone with it can read your calendar. It stays in a private file on this computer.</p>`}</div>
      <div class="section"><h2>My quotes</h2><form id="quotes" class="form"><label class="field wide"><span>One per line, with “ -- ” before the author. They take turns with the built-in ones.</span><textarea name="quotes" id="qu" placeholder="You have done hard things before -- Me">${esc(s.quotes.join("\n"))}</textarea></label><div class="wide"><button class="btn">Save quotes</button></div></form></div>
      <div class="section"><div class="head"><div><h2>Groups and activities</h2></div><button class="btn" data-do="edit-group">Add a group</button></div>
      ${liveGroups().map(g => `<section class="group" style="${hue(g.id)}"><div class="item"><div class="key"><i class="dot"></i><h3>${esc(g.name)}</h3></div>${tools("groups", g)}</div>${liveActs(g.id).map(a => `<div class="item"><div>${esc(a.name)}<div class="small muted">${esc(describe(a))}</div></div>${tools("activities", a)}</div>`).join("")}<p style="padding-top:8px"><button class="btn" data-do="edit-activity" data-group="${g.id}">Add to ${esc(g.name)}</button></p></section>`).join("")}
      ${old.length ? `<details><summary>Archived (${old.length})</summary>${old.map(([t, x]) => `<div class="item"><div>${esc(x.name)}</div><button class="btn" data-do="restore" data-t="${t}" data-id="${x.id}">Bring back</button></div>`).join("")}</details>` : ""}</div>
      <div class="section"><h2>Reminders</h2><div class="scroll"><table><thead><tr><th scope="col">Reminder</th><th scope="col">On</th><th scope="col">Time</th><th scope="col">Email</th><th scope="col">Desktop</th></tr></thead><tbody>
      ${rows.map(([k, l]) => `<tr><td>${l}</td><td><input type="checkbox" id="n-${k}-on" data-n="${k}" data-o="on" aria-label="${l}: on" ${n[k].on ? "checked" : ""}></td><td>${n[k].time ? `<input type="time" id="n-${k}-time" data-n="${k}" data-o="time" aria-label="${l}: time" value="${n[k].time}">` : ""}</td>${["email", "desktop"].map(o => `<td><input type="checkbox" id="n-${k}-${o}" data-n="${k}" data-o="${o}" aria-label="${l}: ${o}" ${n[k][o] ? "checked" : ""}></td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <p class="muted small" style="margin:12px 0">Email and desktop reminders arrive while this computer is awake and the planner is running. The calendar file works on your phone either way.</p>
      <div class="row"><button class="btn" data-do="test-desktop">Test desktop notification</button><a class="btn" style="text-decoration:none;color:inherit" href="/api/calendar.ics">Download calendar file</a></div></div>
      <div class="section"><h2>Email</h2><p class="muted" style="margin:4px 0 16px">${S.smtp.ready ? "Connected. " : ""}The planner sends from your own mailbox. With Gmail, turn on 2-step verification and create an app password at myaccount.google.com/apppasswords. It is stored only on this computer.</p>
      <form id="mail" class="form"><label class="field"><span>Send reminders to</span><input name="to" type="email" id="m-to" value="${esc(s.email_to)}" required></label><label class="field"><span>Mail server</span><input name="host" id="m-host" value="${esc(S.smtp.host || "smtp.gmail.com")}" required></label><label class="field"><span>Port</span><input name="port" id="m-port" type="number" value="${S.smtp.port}" required></label><label class="field"><span>Sign-in email</span><input name="user" id="m-user" value="${esc(S.smtp.user)}" autocomplete="off"></label><label class="field"><span>App password</span><input name="password" id="m-pass" type="password" autocomplete="new-password" placeholder="${S.smtp.ready ? "Saved. Leave blank to keep it" : ""}"></label><div class="wide"><button class="btn main">Save and send a test</button></div></form></div>
      <div class="section"><h2>About this planner</h2><form id="about" class="form"><label class="field"><span>My name</span><input name="name" id="a-name" value="${esc(s.name)}" maxlength="60"></label><label class="field"><span>Year</span><input name="year" id="a-year" type="number" min="2000" max="2100" value="${s.year}"></label><div class="wide"><button class="btn">Save</button></div></form></div>
      <div class="section"><h2>Your data</h2><p class="muted" style="margin:4px 0 14px">Everything you log stays in one file on this computer.</p><div class="row"><a class="btn" style="text-decoration:none;color:inherit" href="/api/export">Download a backup</a><button class="btn" data-do="import">Restore a backup</button><input type="file" id="file" accept=".json" hidden></div></div>
      ${S.repo ? `<div class="section"><h2>Tell the maker</h2><p class="muted" style="margin:4px 0 14px">This planner never reports back, so the only way its maker knows you use it is if you say so.</p><a class="btn" style="display:inline-block;text-decoration:none;color:inherit" target="_blank" rel="noopener" href="${esc(S.repo)}">Star it on GitHub</a></div>` : ""}`;
  },
};
const nowIso = () => { const n = new Date(); return `${iso(n)}T${pad(n.getHours())}:${pad(n.getMinutes())}`; };
const dayNav = d => `<div class="row"><button class="btn icon" data-do="day" data-n="-1" aria-label="Previous day">${ICON.left}</button><input type="date" id="pick" aria-label="Go to date" value="${d}"><button class="btn icon" data-do="day" data-n="1" aria-label="Next day">${ICON.right}</button>${d === S.today ? "" : `<button class="btn" data-do="now">Today</button>`}</div>`;
const festDate = f => { const o = { day: "numeric", month: "short" }, r = f.dates.find(x => x[1] >= S.today) || f.dates[f.dates.length - 1]; const [a, b] = r || [f.yearly[0], f.yearly[f.yearly.length - 1]].map(x => "2028-" + x); return a === b ? nice(a, o) : `${nice(a, o)} to ${nice(b, o)}`; };
const prevMonth = t => { const [y, m] = t.split("-").map(Number); return m === 1 ? [y - 1, 12] : [y, m - 1]; };
const delta = (a, b) => { const d = Math.round(a * 100) - Math.round(b * 100); return d ? `${plural(Math.abs(d), "point")} ${d > 0 ? "above" : "below"}` : "level with"; };
const QUARTERS = ["January to March", "April to June", "July to September", "October to December"];
function best(from, to) {
  const list = liveGroups().map(g => ({ g, s: avg(from, to, "g:" + g.id) })).filter(x => x.s != null).sort((a, b) => b.s - a.s);
  if (list.length < 2) return "Log a few days and your strongest and quietest areas show up here.";
  const lo = list[list.length - 1];
  return `Strongest: ${esc(list[0].g.name)}, ${pct(list[0].s)}. Needs room: ${esc(lo.g.name)}, ${pct(lo.s)}.`;
}
const chips = withActs => `<div class="chips" role="group" aria-label="Show">${[["all", "Everything"], ...liveGroups().map(g => ["g:" + g.id, g.name]), ["mood", "Mood"]].map(([f, n]) => `<button class="btn" id="f-${f}" data-do="focus" data-f="${f}" aria-pressed="${ui.focus === f}" style="${focusHue(f)}"><i class="dot"></i>${esc(n)}</button>`).join("")}
  ${withActs ? `<select id="factivity" aria-label="Show one activity"><option value="">One activity…</option>${liveGroups().map(g => `<optgroup label="${esc(g.name)}">${liveActs(g.id).map(a => `<option value="a:${a.id}" ${ui.focus === "a:" + a.id ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</optgroup>`).join("")}</select>` : ""}</div>`;
const describe = a => [{ check: "Done or not", minutes: `${num(a.target)} min`, count: `${num(a.target)} ${a.unit}`, limit: `Up to ${num(a.target)} ${a.unit}`, measure: `Log ${a.unit || "a number"}` }[a.kind],
  a.month_day ? `once a month, on day ${a.month_day}` : a.per_week ? `${plural(a.per_week, "time")} a week` : a.days.length === 7 ? "every day" : a.days.map(d => DOW[d]).join(", "), a.timer_minutes ? `${a.timer_minutes} min timer` : "", a.remind_at ? `reminder at ${a.remind_at}` : ""].filter(Boolean).join(" · ");
const tools = (t, x) => `<button class="btn quiet icon" data-do="move" data-t="${t}" data-id="${x.id}" data-n="-1" aria-label="Move ${esc(x.name)} up">${ICON.up}</button><button class="btn quiet" data-do="edit-${t === "groups" ? "group" : "activity"}" data-id="${x.id}" aria-label="Edit ${esc(x.name)}">Edit</button><button class="btn quiet" data-do="archive" data-t="${t}" data-id="${x.id}" aria-label="Archive ${esc(x.name)}">Archive</button>`;

const goalSpan = g => { const a = g.month || (g.quarter ? g.quarter * 3 - 2 : 1), b = g.month || (g.quarter ? g.quarter * 3 : 12); return [monthStart(g.year, a), monthEnd(g.year, b)]; };
const goalTarget = g => !g.activity_id && g.steps.length ? g.steps.length : g.target;
/** Where the goal stands against an even pace through its month, quarter or year. */
function pace(g, p) {
  const [from, to] = goalSpan(g), t = goalTarget(g);
  if (p >= t) return "Done";
  if (S.today < from) return "Starts " + nice(from, { day: "numeric", month: "short" });
  if (S.today > to) return "Ended";
  if (t < 4 || activity(g.activity_id)?.kind === "measure") return "";
  const gap = Math.floor(t * span(from, S.today).length / span(from, to).length) - p;
  return gap >= 1 ? `${num(Math.ceil(gap))} to catch up` : "On pace";
}
const latest = a => { const d = Object.keys(S.entries).filter(x => S.entries[x][a.id]).sort().pop(); return d ? S.entries[d][a.id].v : 0; };
function goalProgress(g) {
  if (!g.activity_id) return g.steps.length ? g.steps.filter(s => s.done).length : g.progress;
  const [from, to] = goalSpan(g), a = activity(g.activity_id);
  if (a.kind === "measure") return latest(a);
  const hits = Object.keys(S.entries).filter(d => d >= from && d <= to && S.entries[d][a.id]);
  return ["minutes", "count"].includes(a.kind) ? hits.reduce((n, d) => n + S.entries[d][a.id].v, 0) : hits.filter(d => score(d, "a:" + a.id) >= .999).length;
}
function goalList(list, empty = "") {
  return list.map(g => { const p = goalProgress(g), t = goalTarget(g), r = Math.min(1, p / t), own = !g.activity_id && g.steps.length; return `<div class="goal" style="${hue(g.group_id)}"><div><div class="key"><i class="dot"></i>${esc(g.title)}</div><div class="small muted">${num(p)} of ${num(t)} ${own ? "steps" : esc(g.unit)}${g.activity_id ? ` · counts ${esc(activity(g.activity_id).name)}` : ""}${pace(g, p) ? " · " + pace(g, p) : ""}</div>${g.why ? `<div class="small">Because ${esc(g.why)}</div>` : ""}</div>
    <div class="row">${g.activity_id || own ? "" : `<button class="btn icon" data-do="goal-plus" data-id="${g.id}" aria-label="Add one to ${esc(g.title)}">+1</button>`}<button class="btn quiet" data-do="edit-goal" data-id="${g.id}" aria-label="Edit ${esc(g.title)}">Edit</button></div><div class="track"><i style="width:${r * 100}%"></i></div>${g.steps.length ? `<div class="steps">${g.steps.map((s, i) => `<label><input type="checkbox" id="s-${g.id}-${i}" data-step="${i}" data-goal="${g.id}" ${s.done ? "checked" : ""}>${esc(s.text)}</label>`).join("")}</div>` : ""}</div>`; }).join("") || `<p class="muted">${empty}</p>`;
}

// ---------- render ----------
const VIEWS = { today: "Today", week: "Week", month: "Month", year: "Year", goals: "Goals", board: "Vision board", dashboard: "Dashboard", customize: "Customize" };
const ring = s => `<svg class="ring" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/>${s ? `<circle class="fill" cx="12" cy="12" r="9" pathLength="100" stroke-dasharray="${Math.round(s * 100)} 100"/>` : ""}</svg>`;
let painted = "", rendering = false, was = null;
function render() {
  const t = { ...theme(), scene: base().motif, sky: S.settings.weather_look && S.weather && S.weather.kind + S.weather.day }, root = document.documentElement;
  if (painted !== JSON.stringify(t)) {
    painted = JSON.stringify(t);
    for (const [k, v] of Object.entries(t.colors)) root.style.setProperty("--" + k.replace("_", "-"), v);
    Object.assign(root.dataset, { mode: t.mode, heading: t.heading });
    scenery();
  }
  if (ui.focus !== "all" && ui.focus !== "mood" && !(ui.focus[0] === "g" ? liveGroups().some(g => "g:" + g.id === ui.focus) : liveActs().some(a => "a:" + a.id === ui.focus))) ui.focus = "all";
  const act = document.activeElement, keep = act && act.id && $("#main").contains(act) ? { id: act.id, value: act.value, sel: act.selectionStart, typing: act.matches("input,textarea") } : null;
  if (ui.view === "area" && !liveGroups().some(g => g.id === ui.area)) ui.view = "today";
  rendering = true;
  const title = `${S.settings.name ? S.settings.name + "'s " : ""}${S.settings.year} planner`;
  document.title = title;
  $("#top").innerHTML = `<div class="title">${esc(title)}</div><nav aria-label="Views">${Object.entries(VIEWS).map(([v, l]) => `<button data-do="view" data-v="${v}" ${ui.view === v ? 'aria-current="page"' : ""}>${ICON[v]}<span>${l}</span></button>`).join("")}</nav>`;
  $("#areas").innerHTML = liveGroups().map(g => { const s = avg(monday(S.today), S.today, "g:" + g.id), on = ui.view === "area" && ui.area === g.id;
    return `<button style="${hue(g.id)}" data-do="area" data-id="${g.id}" ${on ? 'aria-current="page"' : ""} data-tip="${s == null ? "Nothing logged this week yet" : pct(s) + " done this week"}">${ring(s)}<span>${esc(g.name)}</span></button>`; }).join("");
  if (ui.view === "area" && was !== ui.area) $("#areas [aria-current]").scrollIntoView({ block: "nearest", inline: "nearest" });
  was = ui.view === "area" ? ui.area : null;
  $("#main").innerHTML = views[ui.view]();
  // The heading sits on the scenery. Everything after it goes on one sheet, unless the view laid out its own cards.
  const rest = [...$("#main").children].slice(1);
  if (rest.length && !rest[0].matches(".cards")) { const sheet = document.createElement("div"); sheet.className = "sheet"; rest[0].before(sheet); sheet.append(...rest); }
  climb();
  if (keep) {
    const el = document.getElementById(keep.id);
    if (el) {
      el.focus({ preventScroll: true });
      if (keep.typing && !["checkbox", "date", "time", "color"].includes(el.type) && el.value !== keep.value) el.value = keep.value;
      try { el.setSelectionRange(keep.sel, keep.sel); } catch { /* number inputs have no caret API */ }
    }
  }
  rendering = false;
  drawTimer();
}
function go(changes) {
  Object.assign(ui, { preview: null }, changes);
  history.replaceState(null, "", "#" + ui.view + (ui.view === "area" ? "-" + ui.area : ""));
  render(); window.scrollTo(0, 0); $("#main").focus({ preventScroll: true });
}

// ---------- timer ----------
let rang = false;
function drawTimer() {
  const t = S.timer, box = $("#timer"); box.hidden = !t;
  if (!t) { rang = false; return; }
  const run = t.elapsed + (t.since ? Date.now() / 1000 - S.skew - t.since : 0), left = Math.ceil(t.target - run), over = left < 0, n = Math.abs(left);
  const clock = `${over ? "+" : ""}${Math.floor(n / 60)}:${pad(n % 60)}`, key = `${t.activity_id}${!!t.since}`;
  if (box.dataset.key !== key || !box.innerHTML) {
    box.dataset.key = key;
    box.innerHTML = `<time></time><span>${esc(activity(t.activity_id)?.name)}</span><button class="btn" data-do="timer" data-a="${t.since ? "pause" : "resume"}">${t.since ? "Pause" : "Resume"}</button><button class="btn main" data-do="timer" data-a="finish">Finish</button><button class="btn" data-do="timer" data-a="discard">Discard</button>`;
  }
  $("time", box).textContent = clock;
  if (left <= 0 && left > -5 && t.since && !rang) { rang = true; chime(); toast(`Time's up. ${theme().words.praise}.`); }
}
function chime() {
  try { const c = new AudioContext(); [660, 880].forEach((f, i) => { const o = c.createOscillator(), g = c.createGain(), at = c.currentTime + i * .35; o.frequency.value = f; g.gain.setValueAtTime(.2, at); g.gain.exponentialRampToValueAtTime(.001, at + .9); o.connect(g).connect(c.destination); o.start(at); o.stop(at + 1); }); } catch { /* sound is optional */ }
}
setInterval(() => S && drawTimer(), 500);
// A tab left open overnight turns to the new day by itself.
setInterval(() => { if (S && iso(new Date()) !== S.today && !$("#dialog").open) refresh(); }, 60000);

// ---------- dialogs ----------
function ask(title, fields, { ok = "Save", extra = "" } = {}, submit) {
  const d = $("#dialog");
  d.innerHTML = `<form method="dialog"><h2>${esc(title)}</h2><div class="form">${fields}</div><p class="error" role="alert" hidden></p><div class="row">${extra}<button type="button" class="btn" data-do="close">Cancel</button><button class="btn main" value="ok">${ok}</button></div></form>`;
  $("form", d).onsubmit = async ev => {
    ev.preventDefault();
    try { const r = await submit(new FormData(ev.target)); if (r) { accept(r); d.close(); render(); } else d.close(); }
    catch (e) { const p = $(".error", d); p.textContent = e.message; p.hidden = false; }
  };
  d.showModal();
}
const input = (name, label, value = "", attrs = "", cls = "") => `<label class="field ${cls}"><span>${label}</span><input name="${name}" value="${esc(value)}" ${attrs}></label>`;
const select = (name, label, options, value, cls = "") => `<label class="field ${cls}"><span>${label}</span><select name="${name}">${options.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(value ?? "") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
const COLOURS = ["Blue", "Orange", "Teal", "Gold", "Pink", "Green", "Violet", "Red"].map((c, i) => [i + 1, c]);
const forms = {
  group(id) {
    const g = id ? group(id) : { color: [1,2,3,4,5,6,7,8].find(c => !liveGroups().some(x => x.color === c)) || 1, nudge_after: 4 };
    ask(id ? `Edit ${g.name}` : "Add a group", input("name", "Name", g.name, 'required maxlength="40"') + select("color", "Colour", COLOURS, g.color) +
      input("nudge_after", "Nudge me after this many quiet days (0 for never)", g.nudge_after, 'type="number" min="0" max="60"') +
      input("nudge_text", "What should the nudge suggest?", g.nudge_text, 'maxlength="200"', "wide"), {}, f => api("groups/save", { id, ...Object.fromEntries(f) }));
  },
  activity(id, gid) {
    const a = id ? activity(id) : { group_id: gid, kind: "check", target: 1, days: [0,1,2,3,4,5,6] };
    ask(id ? `Edit ${a.name}` : "Add an activity", input("name", "Name", a.name, 'required maxlength="60"') + input("icon", "Emoji (optional)", a.icon, 'maxlength="8" placeholder="🌿"') + select("group_id", "Group", liveGroups().map(g => [g.id, g.name]), a.group_id) +
      select("kind", "How do you track it?", [["check", "Done or not"], ["minutes", "Minutes spent"], ["count", "Reach a number"], ["limit", "Stay under a number"], ["measure", "Just log a number"]], a.kind) +
      input("target", "Daily target", a.target || "", 'type="number" min="0" step="any"') + input("unit", "Unit", a.unit, 'maxlength="12" placeholder="glasses, pages, kcal"') +
      select("per_week", "How often?", [["", "On the days below"], ...[1,2,3,4,5,6,7].map(n => [n, `${plural(n, "time")} a week, any day`]), ["month", "Once a month"]], a.month_day ? "month" : a.per_week) +
      input("month_day", "Day of the month", a.month_day || 1, 'type="number" min="1" max="31"') +
      `<fieldset class="dayset wide"><legend class="small" style="padding:0 0 6px">Days</legend>${DOW.map((d, i) => `<label><input type="checkbox" name="days" value="${i}" ${a.days.includes(i) ? "checked" : ""}>${d}</label>`).join("")}</fieldset>` +
      input("timer_minutes", "Timer in minutes (0 for none)", a.timer_minutes || 0, 'type="number" min="0" max="600"') + input("remind_at", "Remind me at", a.remind_at, 'type="time"') +
      input("hint", "Note to self", a.hint, 'maxlength="120"', "wide"), {}, f => api("activities/save", { id, ...Object.fromEntries(f), ...(f.get("per_week") === "month" ? { per_week: null } : { month_day: null }), days: f.getAll("days").map(Number) }));
    const form = $("#dialog form"), sync = () => {
      const k = form.kind.value; form.target.closest("label").hidden = k === "check" || k === "measure"; form.unit.closest("label").hidden = k === "check" || k === "minutes";
      $(".dayset", form).hidden = !!form.per_week.value; form.month_day.closest("label").hidden = form.per_week.value !== "month"; };
    form.onchange = sync; sync();
  },
  goal(id, month, gid, aid) {
    const g = id ? S.goals.find(x => x.id === id) : { year: S.settings.year, month, group_id: gid, activity_id: aid, title: aid ? activity(aid).name : "", unit: aid ? activity(aid).unit : "", target: 1, progress: 0, steps: [] };
    ask(id ? "Edit goal" : "Add a goal", input("title", "Goal", g.title, 'required maxlength="120" placeholder="Publish 100 LinkedIn posts"', "wide") +
      select("group_id", "Group", [["", "None"], ...liveGroups().map(x => [x.id, x.name])], g.group_id) + select("month", "When", [["", `All of ${g.year}`], ...QUARTERS.map((q, i) => ["q" + (i + 1), q]), ...MONTHS.map((m, i) => [i + 1, m])], g.quarter ? "q" + g.quarter : g.month) +
      input("why", "Why does it matter? Because…", g.why, 'maxlength="300"', "wide") +
      input("target", "Target", g.target, 'type="number" min="0.01" step="any" required') + input("unit", "Unit", g.unit, 'maxlength="16" placeholder="posts"') +
      select("activity_id", "Count it from", [["", "I'll update it myself"], ...liveActs().map(a => [a.id, a.name])], g.activity_id) + input("progress", "Progress so far", g.progress, 'type="number" min="0" step="any"') +
      `<label class="field wide"><span>Steps, one per line (optional)</span><textarea name="steps">${esc(g.steps.map(s => s.text).join("\n"))}</textarea></label>`,
      { extra: id ? `<button type="button" class="btn quiet" style="margin-right:auto" data-do="goal-remove" data-id="${id}">Delete goal</button>` : "" }, f => { const v = Object.fromEntries(f), q = v.month[0] === "q";
        return api("goals/save", { id, year: g.year, ...v, month: q ? null : v.month, quarter: q ? v.month[1] : null,
          steps: v.steps.split("\n").map(t => t.trim()).filter(Boolean).map(text => ({ text, done: !!g.steps.find(s => s.text === text)?.done })) }); });
    const form = $("#dialog form"), sync = () => form.progress.closest("label").hidden = !!form.activity_id.value; form.onchange = sync; sync();
  },
  timer(id) {
    const a = activity(id);
    ask(a.name, input("minutes", "Minutes", a.timer_minutes || 25, 'type="number" min="1" max="600" required'), { ok: "Start timer" }, f => api("timer", { action: "start", activity_id: id, minutes: f.get("minutes"), date: ui.date }));
  },
  theme() {
    const t = theme(), c = t.colors, colour = (k, l) => input(k, l, c[k], 'type="color"');
    ask("Make my own theme", input("name", "Name", "", 'required maxlength="40"') + select("base", "Start from", S.themes.map(x => [x.id, x.name]), t.id) + select("mode", "Page is", [["light", "Light"], ["dark", "Dark"]], t.mode) +
      colour("page", "Background") + colour("page_ink", "Text on background") + colour("paper", "Page") + colour("raised", "Boxes") + colour("ink", "Text") + colour("muted", "Quiet text") + colour("line", "Lines") + colour("accent", "Accent") + colour("on_accent", "Text on accent"),
      { ok: "Save and use" }, f => { const { name, base, mode, ...colors } = Object.fromEntries(f);
        for (const [a, b, l] of [["ink", "paper", "Text on the page"], ["page_ink", "page", "Text on the background"], ["on_accent", "accent", "Text on the accent"]]) if (contrast(colors[a], colors[b]) < 4.5) throw new Error(`${l} is too faint to read. Pick colours further apart.`);
        return api("themes/save", { name, base, mode, colors }); });
    const form = $("#dialog form"); form.base.onchange = () => { const b = S.themes.find(x => x.id === form.base.value); form.mode.value = b.mode; for (const k in b.colors) form[k].value = b.colors[k]; };
  },
  welcome() {
    ask(`Welcome to your ${S.settings.year} planner`, `<p class="wide">It starts with eight groups and a few activities in each. Change any of them in Customize.</p>` + input("name", "What should I call you?", S.settings.name, 'maxlength="60"') + select("theme", "Theme", S.themes.map(t => [t.id, t.name]), S.settings.theme) + input("money", "Currency symbol", currency(), 'required maxlength="4"'), { ok: "Open my planner" }, async f => {
      const { money, ...rest } = Object.fromEntries(f), total = S.activities.find(a => a.unit === "$");
      if (total && money !== "$") await api("activities/save", { ...total, unit: money });
      return api("settings", { ...rest, welcomed: true }); });
    $("#dialog select").onchange = e => { S.settings.theme = e.target.value; S.festival = null; render(); };
  },
};
/** A first guess at the person's currency, from the computer's time zone and language. They can change it. */
const currency = () => { const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "", region = (navigator.language || "").split("-")[1];
  return /Calcutta|Kolkata/.test(zone) ? "₹" : /London/.test(zone) ? "£" : /Tokyo/.test(zone) ? "¥" : /^Europe\/(Paris|Berlin|Madrid|Rome|Amsterdam|Brussels|Vienna|Dublin|Lisbon|Helsinki|Athens)/.test(zone) ? "€" : { IN: "₹", GB: "£", JP: "¥", DE: "€", FR: "€", ES: "€", IT: "€" }[region] || "$"; };
const contrast = (a, b) => { const L = h => { const [r, g, bl] = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * bl; }; const [x, y] = [L(a), L(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };

// ---------- actions ----------
const praise = (id, before) => { if (before < .999 && (score(ui.date, "a:" + id) ?? 0) >= .999 && activity(id).kind !== "measure") toast(theme().words.praise + ". +10 points"); };
const log = (id, value) => { const before = entry(id, ui.date) ? score(ui.date, "a:" + id) : 0; return send("log", { activity_id: id, date: ui.date, value }, () => praise(id, before)); };
const actions = {
  view: b => go({ view: b.dataset.v, date: b.dataset.v === "today" ? home() : ui.date }),
  area: b => go({ view: "area", area: +b.dataset.id, date: S.today }),
  month: b => go({ view: "month", month: +b.dataset.n }),
  open: b => go({ view: "today", date: b.dataset.date }),
  now: () => go({ date: home() }),
  day: b => { go({ date: add(ui.date, +b.dataset.n) }); },
  year: b => send("settings", { year: S.settings.year + +b.dataset.n }, () => { ui.date = home(); render(); }),
  range: b => { ui.range = b.dataset.k; render(); },
  focus: b => { ui.focus = b.dataset.f; render(); },
  check: b => log(+b.dataset.id, entry(+b.dataset.id, ui.date) ? null : 1),
  plus: b => log(+b.dataset.id, (entry(+b.dataset.id, ui.date)?.v || 0) + 1),
  minus: b => { const v = (entry(+b.dataset.id, ui.date)?.v || 0) - 1; log(+b.dataset.id, v > 0 ? v : null); },
  show: b => { ui.show = b.dataset.k; render(); },
  mood: b => { const n = +b.dataset.n; journal("mood", S.journal[ui.date]?.mood === n ? null : n); render(); },
  "ask-timer": b => S.timer ? toast("A timer is already running.") : forms.timer(+b.dataset.id),
  timer: b => send("timer", { action: b.dataset.a }, () => b.dataset.a === "finish" && toast(theme().words.praise + ".")),
  theme: b => send("settings", { theme: b.dataset.id }),
  "new-theme": () => forms.theme(),
  "theme-remove": b => send("themes/remove", { id: b.dataset.id }),
  "edit-group": b => forms.group(+b.dataset.id || null),
  "edit-activity": b => forms.activity(+b.dataset.id || null, +b.dataset.group || null),
  "edit-goal": b => forms.goal(+b.dataset.id || null, +b.dataset.month || null, +b.dataset.group || null, +b.dataset.activity || null),
  "goal-plus": b => { const g = S.goals.find(x => x.id === +b.dataset.id); send("goals/save", { ...g, progress: g.progress + 1 }); },
  "goal-remove": b => { $("#dialog").close(); send("goals/remove", { id: +b.dataset.id }, () => toast("Goal deleted.")); },
  archive: b => send(b.dataset.t + "/remove", { id: +b.dataset.id }, () => toast("Archived. Its history is kept.")),
  restore: b => send(b.dataset.t + "/restore", { id: +b.dataset.id }),
  move: b => send(b.dataset.t + "/move", { id: +b.dataset.id, step: +b.dataset.n }),
  "test-desktop": () => send("test-desktop", {}, () => toast("Sent. If nothing appeared, allow notifications for Script Editor in System Settings.")),
  import: () => $("#file").click(),
  "focus-done": b => { const f = S.focus.find(x => x.id === +b.dataset.id); send("focus", { id: f.id, done: !f.done }, () => !f.done && toast(theme().words.praise + ".")); },
  "event-focus": b => send("focus", { date: ui.date, text: b.dataset.text }),
  preview: b => { ui.preview = ui.preview === b.dataset.id ? null : b.dataset.id; render(); if (ui.preview) window.scrollTo(0, 0); },
  festival: b => send("settings", { festivals_off: [...S.settings.festivals_off, b.dataset.id] }),
  "calendar-refresh": () => send("refresh", {}, () => toast(S.calendar.error || "Calendar is up to date.")),
  "calendar-off": () => send("calendar", { disconnect: true }, () => toast("Calendar disconnected.")),
  "focus-remove": b => send("focus", { id: +b.dataset.id, remove: true }),
  "focus-bring": b => send("focus", { id: +b.dataset.id, date: ui.date }),
  gentle: () => send("gentle", { date: ui.date, on: !S.gentle.includes(ui.date) }),
  review: () => { go({ view: "week", date: S.today }); $("#review").scrollIntoView(); $("#r-worked").focus({ preventScroll: true }); },
  "add-pictures": () => $("#pictures").click(),
  "picture-remove": b => send("board", { id: +b.dataset.id, remove: true }),
  close: () => $("#dialog").close(),
};
document.addEventListener("click", e => { const b = e.target.closest("[data-do]"); if (b && S && !b.disabled) actions[b.dataset.do](b); });
/** "read 20" or "skincare": finds the activity whose name best matches the words, then logs it. */
function quick(text) {
  const value = (text.match(/\d+(\.\d+)?/) || [])[0], words = text.toLowerCase().replace(/[\d.]+/g, " ").split(/[^\p{L}]+/u).filter(w => w.length > 1 && !["min", "mins", "minutes", "kg", "kcal", "the", "my", "for", "of", "on"].includes(w));
  const ranked = liveActs().map(a => { const name = a.name.toLowerCase().split(/[^\p{L}]+/u); return { a, n: words.filter(w => name.some(x => x && (x.startsWith(w) || (x.length > 3 && w.startsWith(x))))).length }; }).filter(x => x.n).sort((p, q) => q.n - p.n);
  if (!ranked.length) return toast("No activity matches that. Use a word from its name.");
  const top = ranked.filter(x => x.n === ranked[0].n);
  if (top.length > 1) return toast(`Which one: ${top.slice(0, 3).map(x => x.a.name).join(", or ")}?`);
  const a = top[0].a;
  if (a.kind !== "check" && value == null) return toast(`Add a number, like “${words[0]} ${a.target || 10}”.`);
  const sum = a.kind === "count" || a.kind === "minutes" || a.kind === "limit";
  const v = a.kind === "check" ? 1 : +value + (sum ? entry(a.id, ui.date)?.v || 0 : 0);
  return send("log", { activity_id: a.id, date: ui.date, value: v }, () => { $("#q").value = ""; toast(`${a.name}: ${a.kind === "check" ? "done" : `${num(v)} ${a.unit}`}.`); });
}
/** Shrinks a photo in the browser so the planner's file stays small. */
async function addPictures(files) {
  for (const file of files) {
    try {
      const img = await createImageBitmap(file), k = Math.min(1, 1000 / Math.max(img.width, img.height)), c = document.createElement("canvas");
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
      if (!await send("board", { year: S.settings.year, jpeg: c.toDataURL("image/jpeg", .82).split(",")[1] })) return;
    } catch { toast(`${file.name} couldn't be opened as a picture.`); }
  }
}
document.addEventListener("focusout", e => {
  const el = e.target; if (rendering || !el.dataset) return;
  const { r, week, y, year, b } = el.dataset;
  if (r && el.value !== (S.reviews[week]?.[r] || "")) return send("review", { ...S.reviews[week], week, [r]: el.value });
  if (y && el.value !== (S.years[year]?.[y] || "")) return send("year_page", { ...S.years[year], year, [y]: el.value });
  if (b && el.value !== S.board.find(x => x.id === +b)?.caption) return send("board", { id: +b, caption: el.value });
  if (!el.dataset.log) return;
  const id = +el.dataset.log, old = entry(id, ui.date)?.v;
  if (el.validity.badInput) return toast("Enter a number.");
  if (el.value !== String(old ?? "")) log(id, el.value === "" ? null : +el.value);
});
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.dataset?.log) e.target.blur(); });
document.addEventListener("change", e => {
  const el = e.target;
  if (el.id === "pick" && el.value >= "2000" && el.value < "2101") go({ date: el.value });
  else if (el.dataset.set) send("settings", { [el.dataset.set]: el.checked });
  else if (el.dataset.fest) send("settings", { festivals_off: el.checked ? S.settings.festivals_off.filter(x => x !== el.dataset.fest) : [...S.settings.festivals_off, el.dataset.fest] });
  else if (el.id === "pictures") { const files = [...el.files]; el.value = ""; addPictures(files); }
  else if (el.dataset.step) { const g = S.goals.find(x => x.id === +el.dataset.goal); send("goals/save", { ...g, steps: g.steps.map((s, i) => i === +el.dataset.step ? { ...s, done: el.checked } : s) }); }
  else if (el.id === "factivity") { ui.focus = el.value || "all"; render(); }
  else if (el.dataset.o) send("settings", { notify: { [el.dataset.n]: { [el.dataset.o]: el.type === "checkbox" ? el.checked : el.value } } });
  else if (el.id === "file" && el.files[0]) {
    const file = el.files[0]; el.value = "";
    ask("Restore this backup?", `<p class="wide">Everything in the planner now is replaced by ${esc(file.name)}. Download a backup first if you want to keep it.</p>`, { ok: "Replace everything" }, async () => {
      let blob; try { blob = JSON.parse(await file.text()); } catch { throw new Error("That file isn't a planner backup."); }
      return api("import", blob); });
  }
});
document.addEventListener("submit", async e => {
  const f = e.target;
  if (["quick", "three", "tomorrow"].includes(f.id)) {
    e.preventDefault(); const el = $("input", f), v = el.value.trim(); if (!v) return;
    if (f.id === "quick") return quick(v);
    el.value = "";
    if (!await send("focus", { date: f.id === "three" ? ui.date : add(ui.date, 1), text: v })) el.value = v;
    return;
  }
  if (["place", "calendar", "quotes"].includes(f.id)) {
    e.preventDefault(); const v = $("input, textarea", f).value;
    if (f.id === "quotes") return send("settings", { quotes: v.split("\n") }, () => toast("Quotes saved."));
    toast("One moment…");
    return f.id === "place" ? send("place", { name: v.trim() }, () => toast(v.trim() ? `Weather is on for ${S.settings.place.name}.` : "Weather is off."))
      : send("calendar", { urls: v.split(/\s+/) }, () => toast("Calendar connected."));
  }
  if (f.id !== "mail" && f.id !== "about") return;
  e.preventDefault(); const v = Object.fromEntries(new FormData(f));
  if (f.id === "about") return send("settings", v, () => { ui.date = home(); render(); toast("Saved."); });
  const { to, ...smtp } = v; if (document.activeElement) document.activeElement.blur();
  try { toast("Sending a test email…"); await api("settings", { email_to: to }); await api("smtp", smtp); accept(await api("test-email", {})); render(); toast(`Test sent to ${to}.`); }
  catch (err) { toast(err.message); }
});

// Journal: saved shortly after typing stops, without redrawing the page.
let journalTimer;
function journal(key, value) {
  const d = ui.date; pending[d] = { ...pending[d], [key]: value }; S.journal[d] = { ...S.journal[d], [key]: value };
  clearTimeout(journalTimer); journalTimer = setTimeout(flush, 600);
}
async function flush(leaving) {
  for (const d of Object.keys(pending)) {
    const mine = pending[d], body = { ...S.journal[d], date: d };
    if (leaving === true) { fetch("/api/journal", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); continue; }
    try { const r = await api("journal", body); if (pending[d] === mine) delete pending[d]; accept(r); if ($("#saved")) $("#saved").textContent = "Saved."; }
    catch (e) { if ($("#saved")) $("#saved").textContent = "Not saved yet. " + e.message; journalTimer = setTimeout(flush, 4000); }
  }
}
document.addEventListener("input", e => { if (e.target.dataset?.j) { $("#saved").textContent = "Saving…"; journal(e.target.dataset.j, e.target.value); } });
window.addEventListener("pagehide", () => flush(true));

// Tooltips, for mouse and keyboard
function tip(e) {
  const el = e.target.closest?.("[data-tip]"), box = $("#tip"); box.hidden = !el; if (!el) return;
  box.textContent = el.dataset.tip; const r = el.getBoundingClientRect(), b = box.getBoundingClientRect();
  box.style.left = Math.max(6, Math.min(innerWidth - b.width - 6, r.left + r.width / 2 - b.width / 2)) + "px";
  box.style.top = (r.top - b.height - 8 < 4 ? r.bottom + 8 : r.top - b.height - 8) + "px";
}
["pointerover", "focusin"].forEach(n => document.addEventListener(n, tip));
document.addEventListener("scroll", () => $("#tip").hidden = true, true);

// ---------- start ----------
async function refresh() {
  try {
    const before = S?.today; accept(await api("state"));
    if (!ui.date || (ui.date === before && before !== S.today)) ui.date = home();
    render(); return true;
  } catch (e) { S ? toast(e.message) : $("#main").innerHTML = `<h2>${esc(e.message)}</h2>`; }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && S && !$("#dialog").open) refresh(); });
refresh().then(ok => {
  if (!ok) return;
  const [v, id] = location.hash.slice(1).split("-");
  if (VIEWS[v]) ui.view = v; else if (v === "area") Object.assign(ui, { view: v, area: +id });
  ui.month = S.today.startsWith(S.settings.year + "-") ? +S.today.slice(5, 7) : 1;
  render(); if (!S.settings.welcomed) forms.welcome();
});
