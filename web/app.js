import { NOTES_PA, PA, PA_HTML, RULES_PA } from "./strings.js";

const $ = (id) => document.getElementById(id);
const MIN_SECONDS = 8;
const MAX_SECONDS = 40;
const SECONDS_PER_SOUND = 0.15;
const NO_VOICE_SECONDS = 6;
const END_SILENCE_MS = 2000;
const SCALES = [0.85, 1, 1.15, 1.3, 1.5];
const VOICE_LEVEL = 0.12;
const SILENCE_WARN_MS = 1500;
const TAIL_MS = 600;
const DAILY_GOAL = 10;
const WORD_GAP = 0.12;
const MISSING_WORD = 0.7;
const CLEAR = 80;
const CLIP_PAD_BEFORE = 0.06;
const SLOW_RATE = 0.7;
const SVG = (body, size = 16) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
const ICONS = {
  sun: SVG('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
  moon: SVG('<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>'),
  mic: SVG('<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v4M8 21h8"/>', 30),
  stop: SVG('<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>', 28),
  speaker: SVG('<path d="M11 5 6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/>'),
  slow: SVG('<path d="M11 5 6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/>'),
  play: SVG('<path d="M7 4v16l13-8z" fill="currentColor" stroke="none"/>', 12),
  square: SVG('<rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor" stroke="none"/>', 12),
  flame: SVG('<path d="M12 2c1 3 4 5 4 9a4 4 0 0 1-8 0c0-2 1-3 2-4 0 2 1 3 2 3 0-3-1-5 0-8z" fill="currentColor" stroke="none"/><path d="M6 14a6 6 0 0 0 12 0"/>', 15),
  user: SVG('<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>', 15),
  pencil: SVG('<path d="M4 20h4L19 9l-4-4L4 16v4zM13 7l4 4"/>', 16),
  trash: SVG('<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>', 16),
};

const state = {
  slug: null,
  bani: null,
  banis: [],
  traditions: {},
  student: null,
  progress: null,
  rules: {},
  sec: 0,
  idx: 0,
  opts: { hints: true, vishraam: true, roman: true, meaning: false, larivaar: false },
  result: null,
  part: null,
  drill: null,
  fresh: false,
  audio: null,
  selected: null,
  recorder: null,
  busy: false,
  best: {},
  levels: [],
  level: 0,
  lastVoice: 0,
  prefs: { scale: 1, theme: null, welcomed: false, student: null, tradition: null, slug: null },
};

const store = {
  get() {
    try {
      return JSON.parse(localStorage.getItem("bbb-prefs")) || {};
    } catch {
      return {};
    }
  },
  set(prefs) {
    try {
      localStorage.setItem("bbb-prefs", JSON.stringify(prefs));
    } catch {}
  },
};

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "style") node.style.cssText = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null) node.append(c);
  return node;
}

const uiLang = () => (state.prefs.uiLang === "pa" ? "pa" : "en");
const pick = (key) => (uiLang() === "pa" && PA[key]) || key;

function t(key, vars = {}) {
  return pick(key).replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

function tn(key, vars = {}) {
  return pick(key).split(/(\{\w+\})/).filter(Boolean).flatMap((p) => {
    const m = p.match(/^\{(\w+)\}$/);
    return m ? vars[m[1]] ?? "" : p;
  });
}

function secTitle(s) {
  const m = s.title.match(/^Pauri (\d+)$/);
  return m ? t("Pauri {n}", { n: m[1] }) : t(s.title);
}

const ruleText = (rule) => (uiLang() === "pa" && RULES_PA[rule]) || state.rules[rule] || "";
const noteText = (w) => (w.note ? (uiLang() === "pa" && NOTES_PA[w.note]) || w.note : "");

const OFFLINE = "Can't reach the Boli-Bani-Buddy server. Check that it is running, then try again.";

async function request(path, options) {
  try {
    return await fetch(path, options);
  } catch {
    throw new Error(t(OFFLINE));
  }
}

async function api(path, options) {
  const res = await request(path, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof body.detail === "string" ? body.detail : t("Something went wrong. Please try again.");
    throw new Error(detail);
  }
  return body;
}

const tzMinutes = () => -new Date().getTimezoneOffset();

const sections = () => state.bani.sections;
const section = () => sections()[state.sec];
const line = () => section().lines[state.idx];
const band = (score) => (score >= 60 ? "good" : score >= 40 ? "mid" : "low");
const bandColor = (score) => `var(--${score >= 60 ? "correct" : score >= 40 ? "unclear" : "wrong"})`;

class Recorder {
  async start(onLevel) {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    });
    try {
      this.ctx = new AudioContext();
      await this.ctx.audioWorklet.addModule("recorder-worklet.js");
      this.source = this.ctx.createMediaStreamSource(this.stream);
      this.node = new AudioWorkletNode(this.ctx, "recorder");
    } catch (err) {
      this.stream.getTracks().forEach((t) => t.stop());
      if (this.ctx) this.ctx.close();
      throw err;
    }
    this.chunks = [];
    this.node.port.onmessage = (e) => {
      this.chunks.push(e.data);
      let sum = 0;
      for (const s of e.data) sum += s * s;
      onLevel(Math.min(1, Math.sqrt(sum / e.data.length) * 6));
    };
    this.source.connect(this.node);
    this.node.connect(this.ctx.destination);
  }

  async stop() {
    this.node.port.onmessage = null;
    this.source.disconnect();
    this.node.disconnect();
    this.stream.getTracks().forEach((t) => t.stop());
    const sampleRate = this.ctx.sampleRate;
    await this.ctx.close();
    const length = this.chunks.reduce((n, c) => n + c.length, 0);
    const samples = new Float32Array(length);
    let offset = 0;
    for (const c of this.chunks) {
      samples.set(c, offset);
      offset += c.length;
    }
    return { samples, sampleRate };
  }
}

function encodeWav(samples, sampleRate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const text = (o, s) => [...s].forEach((ch, i) => view.setUint8(o + i, ch.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 0x7fff, true));
  return new Blob([view], { type: "audio/wav" });
}

const player = { ctx: null, src: null, button: null, label: "", onTick: null, raf: 0 };
const voiceCache = new Map();

function audioCtx() {
  player.ctx ??= new AudioContext();
  return player.ctx;
}

function stopPlayback() {
  if (player.src) {
    player.src.onended = null;
    try {
      player.src.stop();
    } catch {}
  }
  cancelAnimationFrame(player.raf);
  if (player.onTick) player.onTick(null);
  if (player.button) {
    player.button.innerHTML = player.label;
    player.button.classList.remove("playing", "loading");
  }
  Object.assign(player, { src: null, button: null, onTick: null });
}

async function playBuffer(button, getBuffer, { start = 0, end = null, onTick = null } = {}) {
  const wasThis = player.button === button;
  stopPlayback();
  if (wasThis) return;
  const ctx = audioCtx();
  if (ctx.state === "suspended") await ctx.resume();
  player.button = button;
  player.label = button.innerHTML;
  button.classList.add("loading");
  let buffer;
  try {
    buffer = await getBuffer(ctx);
  } catch (err) {
    stopPlayback();
    showError(err.message);
    return;
  }
  if (player.button !== button) return;
  button.classList.remove("loading");
  const src = ctx.createBufferSource();
  src.buffer = buffer;
  src.connect(ctx.destination);
  const from = Math.max(0, Math.min(start - (end == null ? 0 : 0.15), buffer.duration - 0.05));
  const to = end == null ? buffer.duration : Math.min(buffer.duration, end + 0.15);
  player.src = src;
  player.onTick = onTick;
  button.innerHTML = `${ICONS.square} ${t("Stop")}`;
  button.classList.add("playing");
  src.onended = stopPlayback;
  const began = ctx.currentTime;
  src.start(0, from, Math.max(0.05, to - from));
  if (onTick) {
    const tick = () => {
      const heard = ctx.currentTime - began - (ctx.outputLatency || ctx.baseLatency || 0);
      onTick(heard / (to - from), from + heard);
      player.raf = requestAnimationFrame(tick);
    };
    tick();
  }
}

function recordingBuffer(ctx) {
  const { samples, sampleRate } = state.audio;
  let peak = 0;
  for (const s of samples) peak = Math.max(peak, Math.abs(s));
  const gain = peak > 0 && peak < 0.5 ? 0.9 / peak : 1;
  const buffer = ctx.createBuffer(1, samples.length, sampleRate);
  buffer.copyToChannel(gain === 1 ? samples : samples.map((s) => s * gain), 0);
  return buffer;
}

function voiceBuffer(params) {
  const url = `/api/speak?${new URLSearchParams({ bani: state.slug, ...params })}`;
  return async (ctx) => {
    if (!voiceCache.has(url)) {
      const res = await request(url);
      if (!res.ok) throw new Error(t("Could not load the pronunciation audio."));
      voiceCache.set(url, await ctx.decodeAudioData(await res.arrayBuffer()));
    }
    return voiceCache.get(url);
  };
}

function followAlong(words) {
  const weights = words.map((w) => [...w.spoken].length + 2);
  const total = weights.reduce((a, b) => a + b, 0);
  let current = -1;
  return (progress) => {
    let i = -1;
    if (progress != null && progress >= 0 && progress <= 1) {
      let acc = 0;
      i = weights.findIndex((wt) => (acc += wt) / total >= progress);
    }
    if (i === current) return;
    current = i;
    highlightSpeaking(i, false);
  };
}

function followTiming(timing) {
  const last = Math.max(...timing.map((t) => (t ? t[1] : 0)));
  let current = -1;
  return (progress, seconds) => {
    let i = -1;
    if (progress != null && seconds <= last + 0.1) {
      timing.forEach((t, k) => { if (t && t[0] - 0.05 <= seconds) i = k; });
    }
    if (i === current) return;
    current = i;
    highlightSpeaking(i, false);
  };
}

function highlightSpeaking(i, missing) {
  document.querySelectorAll("#line .word").forEach((node, k) => {
    node.classList.toggle("speaking", k === i && !missing);
    node.classList.toggle("speaking-missing", k === i && missing);
  });
}

function wordsBuffer(l, slow, segments) {
  return async (ctx) => {
    const parts = await Promise.all(l.words.map((w, i) => (w.voice || [])[slow ? 1 : 0]
      ? voiceBuffer({ line: l.id, word: i, ...(slow ? { slow: true } : {}) })(ctx)
      : null));
    const gap = Math.round(ctx.sampleRate * WORD_GAP);
    const hole = Math.round(ctx.sampleRate * MISSING_WORD);
    let total = 0;
    const spans = parts.map((b) => {
      const span = [total, total + (b ? b.length : hole)];
      total = span[1] + gap;
      return span;
    });
    const out = ctx.createBuffer(1, total, ctx.sampleRate);
    parts.forEach((b, i) => b && out.copyToChannel(b.getChannelData(0), 0, spans[i][0]));
    segments.push(...spans.map(([a, z], i) => ({ from: a / total, to: z / total, missing: !parts[i] })));
    return out;
  };
}

function phrasesOf(l) {
  const n = l.words.length;
  const cuts = [...new Set((l.visraam || []).map(([w]) => w).filter((w) => w < n - 1))].sort((a, b) => a - b);
  const parts = [];
  let from = 0;
  for (const to of [...cuts, n - 1]) {
    const prev = parts[parts.length - 1];
    if (prev && (to === from || prev[1] === prev[0])) prev[1] = to;
    else parts.push([from, to]);
    from = to + 1;
  }
  return parts;
}

function currentPart() {
  if (state.drill) {
    const { index } = state.drill.words[state.drill.i];
    return phrasesOf(line()).find(([from, to]) => from <= index && index <= to);
  }
  return state.part == null ? null : phrasesOf(line())[state.part];
}

function startDrill() {
  const words = (state.progress?.weak_words || []).filter((w) => findLine(w.line_id));
  if (!words.length || state.recorder || state.busy) return;
  state.drill = { words, i: 0, right: new Set() };
  showDrillWord();
}

function showDrillWord() {
  const w = state.drill.words[state.drill.i];
  const [sec, idx] = findLine(w.line_id);
  goTo(sec, idx, { keepDrill: true });
  state.selected = w.index;
  setHint("Listen, then say this phrase. Take care with {word}", { word: w.text });
  renderLine();
  $("line-card").scrollIntoView({ behavior: "smooth", block: "center" });
}

function stopDrill(message) {
  state.drill = null;
  state.result = null;
  state.audio = null;
  state.selected = null;
  setHint(message || "Listen first, then tap the mic and recite the line");
  renderLine();
  renderWeak();
}

function stepDrill(delta) {
  const d = state.drill;
  const i = d.i + delta;
  if (i < d.words.length) {
    d.i = i;
    showDrillWord();
    return;
  }
  const right = d.right.size;
  const total = d.words.length;
  stopDrill(() => t(`Practice finished: {right} of {total} word${total === 1 ? "" : "s"} now correct.`, { right, total })
    + t(right < total ? " The others stay in your list for next time." : " Shabaash!"));
}

function resultWord(i) {
  const r = state.result;
  return (r && r.words[i - (r.first ?? 0)]) || null;
}

function listenPart(button, slow) {
  const l = line();
  const [from, to] = currentPart();
  const timing = (l.timing || [])[slow ? 1 : 0];
  let onTick = null;
  if (timing && timing[from]) {
    const pad = CLIP_PAD_BEFORE * (slow && l.recited_by ? 1 / SLOW_RATE : 1);
    const shift = Math.max(0, timing[from][0] - pad);
    onTick = followTiming(timing.map((t, i) => (t && i >= from && i <= to ? [t[0] - shift, t[1] - shift] : null)));
  }
  playBuffer(button, voiceBuffer({ line: l.id, word: from, to, ...(slow ? { slow: true } : {}) }), { onTick });
}

function setPart(part) {
  stopPlayback();
  state.part = part;
  state.result = null;
  state.audio = null;
  state.selected = null;
  showError(null);
  if (part == null) setHint("Listen first, then tap the mic and recite the line");
  else setHint("Listen to this part, then tap the mic and repeat it");
  renderLine();
}

function nextPart() {
  const count = phrasesOf(line()).length;
  if (state.part < count - 1) setPart(state.part + 1);
  else {
    setPart(null);
    setHint("Now recite the whole line: tap the mic");
  }
}

function listenLine(button, slow) {
  const l = line();
  if (currentPart()) {
    listenPart(button, slow);
    return;
  }
  if ((l.voice || [])[slow ? 1 : 0]) {
    const timing = (l.timing || [])[slow ? 1 : 0];
    const onTick = timing && timing.some(Boolean) ? followTiming(timing) : followAlong(l.words);
    playBuffer(button, voiceBuffer({ line: l.id, ...(slow ? { slow: true } : {}) }), { onTick });
    return;
  }
  const segments = [];
  let current = -2;
  playBuffer(button, wordsBuffer(l, slow, segments), {
    onTick: (progress) => {
      const i = progress == null ? -1 : segments.findIndex((s) => progress >= s.from && progress < s.to);
      if (i === current) return;
      current = i;
      highlightSpeaking(i, i >= 0 && segments[i].missing);
    },
  });
}

function drawWave() {
  const canvas = $("wave");
  const ctx = canvas.getContext("2d");
  const { width, height } = canvas;
  ctx.clearRect(0, 0, width, height);
  const css = getComputedStyle(document.documentElement);
  const bars = 48;
  const w = width / bars;
  const recent = state.levels.slice(-bars);
  recent.forEach((lv, i) => {
    ctx.fillStyle = lv >= VOICE_LEVEL ? css.getPropertyValue("--correct") : css.getPropertyValue("--line");
    const h = Math.max(4, lv * height);
    const x = (bars - recent.length + i) * w;
    ctx.beginPath();
    ctx.roundRect(x + w * 0.2, (height - h) / 2, w * 0.6, h, 3);
    ctx.fill();
  });
}

function setRecordUI(mode) {
  state.recMode = mode;
  const btn = $("record");
  btn.classList.toggle("recording", mode === "recording");
  btn.classList.toggle("busy", mode === "busy");
  $("record-icon").innerHTML = mode === "recording" ? ICONS.stop : ICONS.mic;
  btn.setAttribute("aria-label", t({ recording: "Stop and check", busy: "Checking" }[mode] || "Start reciting"));
  const recording = mode === "recording";
  $("cancel-rec").hidden = !recording;
  $("prev").hidden = recording;
  $("next").hidden = recording;
  if (!recording) {
    btn.style.setProperty("--level", 0);
    $("voice").hidden = true;
  }
}

function setVoice(started) {
  const voice = $("voice");
  const now = Date.now();
  if (now - state.lastVoice < 600) {
    voice.className = "voice hearing";
    voice.textContent = t("Hearing you");
    voice.hidden = false;
  } else if (now - Math.max(started, state.lastVoice) > SILENCE_WARN_MS) {
    voice.className = "voice quiet";
    voice.textContent = t("Can't hear you. Speak a little louder or check your microphone");
    voice.hidden = false;
  } else {
    voice.hidden = true;
  }
}

function setHint(key, vars) {
  state.hint = typeof key === "function" ? key : () => t(key, vars);
  $("record-hint").textContent = state.hint();
}

function showError(message) {
  $("error").hidden = !message;
  $("error").textContent = message || "";
}

function verdict(result) {
  const what = result.first == null ? "line" : "part";
  const say = (key, vars) => t(key.replaceAll("{what}", what), vars);
  if (result.off_target && result.too_little) {
    return [t("We only heard a little."), say("Recite the whole {what} clearly, from the first word to the last.")];
  }
  if (result.off_target) {
    return [say("That didn't sound like this {what}."), say("Tap Listen to hear it, then recite this {what} from the start.")];
  }
  const n = result.words.filter((w) => w.score != null).length;
  const good = result.words.filter((w) => w.status === "correct").length;
  const cut = result.cut_off ? t(". The recording stopped before you finished, so the last word was not checked. Tap a moment after the last word.") : "";
  const close = result.words.filter((w) => w.status === "correct" && w.score < CLEAR).length;
  const clearer = close ? t(" · {count} could be clearer", { count: close }) : "";
  const sub = t("{good} of {total} words correct", { good, total: n }) + clearer + cut;
  if (result.partial) return [say("You recited only part of the {what}."), say("{sub}. Recite the whole {what}, up to the end.", { sub })];
  if (result.score >= 85) return [t("Shabaash! Very well recited."), sub];
  if (result.score >= 60) return [t("Good. Look at the highlighted words."), sub];
  return [t("Keep practising. Tap a red word to see why."), sub];
}

function sectionStats(s) {
  const ids = s.lines.map((l) => l.id).filter((id) => id in state.best);
  const best = ids.length ? Math.round(ids.reduce((a, id) => a + state.best[id], 0) / ids.length) : null;
  const tip = best == null
    ? t("Not practised yet")
    : t("Best score {best}", { best }) + (ids.length > 1 ? t(" (average of your best on each line)") : "")
      + t(` · {done} of {total} line${s.lines.length === 1 ? "" : "s"} practised`, { done: ids.length, total: s.lines.length });
  return { best, done: ids.length / s.lines.length, tip };
}

function renderSections() {
  const list = $("section-list");
  const select = $("section-select");
  list.replaceChildren();
  select.replaceChildren();
  sections().forEach((s, i) => {
    const { best, done, tip } = sectionStats(s);
    list.append(el("li", {},
      el("button", { "aria-current": i === state.sec ? "true" : "false", title: tip, onclick: () => goTo(i, 0) },
        el("span", { class: "sec-title" }, secTitle(s)),
        s.heading ? el("span", { class: "sec-heading" }, s.heading) : null,
        el("span", { class: "sec-best", style: best == null ? "" : `color: ${bandColor(best)}` }, best == null ? "" : String(best)),
        done ? el("span", { class: "sec-bar" }, el("span", { style: `width:${Math.round(done * 100)}%` })) : null,
      ),
    ));
    const good = s.lines.filter((l) => state.best[l.id] != null && band(state.best[l.id]) === "good").length;
    const progress = !done ? "" : good === s.lines.length ? " ✓" : ` · ${good}/${s.lines.length}`;
    select.append(el("option", { value: i, selected: i === state.sec }, secTitle(s) + progress));
  });
}

function renderDots() {
  const lines = section().lines;
  const best = state.best[line().id];
  const done = lines.filter((l) => state.best[l.id] != null && band(state.best[l.id]) === "good").length;
  const parts = lines.length > 1 ? [t("{done} of {total} done", { done, total: lines.length })] : [];
  if (best != null) parts.push(t(lines.length > 1 ? "best {best}" : "Best {best}", { best }));
  $("dots-label").textContent = parts.join(" · ");
  $("dots").hidden = lines.length < 2;
  $("dots").replaceChildren(...lines.map((l, i) => {
    const best = state.best[l.id];
    return el("button", {
      class: `ldot ${best == null ? "" : band(best)}`,
      "aria-current": i === state.idx ? "true" : "false",
      "aria-label": t("Line {n}", { n: i + 1 }) + (best == null ? "" : t(", best {best}", { best })),
      title: t("Line {n}", { n: i + 1 }) + (best == null ? "" : t(" · best {best}", { best })),
      onclick: () => goTo(state.sec, i),
    });
  }));
}

function renderPauri() {
  const s = section();
  $("pauri-title").replaceChildren(t("All lines · "), el("span", {}, secTitle(s)));
  $("pauri-lines").replaceChildren(...s.lines.map((l, i) => {
    const best = state.best[l.id];
    return el("li", {},
      el("button", { "aria-current": i === state.idx ? "true" : "false", onclick: () => goTo(state.sec, i) },
        el("span", { class: "pl-n" }, String(i + 1)),
        el("span", { class: "pl-text", lang: "pa" }, l.gurmukhi),
        best == null ? null : el("span", { class: `pl-score ${band(best)}` }, String(best)),
      ),
    );
  }));
}

function renderLine() {
  const l = line();
  const s = section();
  $("crumbs").replaceChildren(
    t("Ang {ang} · ", { ang: l.ang }), el("b", {}, secTitle(s)), s.heading ? ` · ${s.heading}` : "",
    t(" · line {n} of {total}", { n: state.idx + 1, total: s.lines.length }),
  );

  const box = $("line");
  box.className = "line";
  box.classList.toggle("show-hints", state.opts.hints);
  box.classList.toggle("hide-roman", !state.opts.roman);
  box.replaceChildren();
  document.querySelector('[data-opt="vishraam"]').hidden = !(l.visraam || []).length;

  const marks = Object.fromEntries(state.opts.vishraam ? l.visraam || [] : []);
  const heardPauses = Object.fromEntries(((state.result && state.result.pauses) || []).map((p) => [p.word, p]));
  const pauseMark = (i) => {
    const p = heardPauses[i];
    const type = marks[i] || (p && p.type);
    if (!type && !(p && p.type == null)) return null;
    const how = !p ? "" : p.type == null ? "wrong" : p.paused ? "done" : "skipped";
    const name = t(type === "y" ? "Short pause (yamki)" : "Long pause (vishraam)");
    const title = how === "wrong" ? t("You stopped here, in the middle of a phrase")
      : how === "done" ? t("{name}: you paused here", { name }) : how === "skipped" ? t("{name}: try pausing here", { name }) : name;
    return el("span", { class: `pause ${type || "stop"} ${how}`.trim(), title, "aria-label": title });
  };

  const part = currentPart();
  const aim = state.drill && state.drill.words[state.drill.i];
  if (state.opts.larivaar && !state.result && !part) {
    box.classList.add("larivaar");
    const joined = l.words.map((w) => w.text).join("");
    const tail = l.larivaar.startsWith(joined) ? l.larivaar.slice(joined.length) : "";
    if (tail || joined === l.larivaar) {
      l.words.forEach((w, i) => box.append(w.text, pauseMark(i) || ""));
      box.append(tail);
    } else {
      box.textContent = l.larivaar;
    }
  } else {
    l.words.forEach((w, i) => {
      const r = resultWord(i);
      const close = r && r.status === "correct" && r.score < CLEAR;
      const noVoice = !(l.voice || [])[0] && !(w.voice || [])[0];
      const cls = ["word", w.rules.length ? "hint" : "", noVoice ? "voiceless" : "", r ? r.status : "", close ? "close" : "", r && state.fresh ? "reveal" : "", state.selected === i ? "selected" : "", part && (i < part[0] || i > part[1]) ? "dim" : "", aim && aim.index === i ? "target" : ""];
      box.append(el("button", {
        class: cls.filter(Boolean).join(" "),
        style: r && state.fresh ? `animation-delay:${i * 70}ms` : "",
        onclick: () => select(i),
      },
        el("span", { class: "g" }, w.text),
        el("span", { class: "r" }, w.roman || ""),
      ));
      const mark = pauseMark(i);
      if (mark) box.append(mark);
    });
  }
  const chosen = (state.prefs.meaningLang || uiLang()) === "pa" ? "pa" : "en";
  const lang = chosen === "pa" && l.translation_pa ? "pa" : "en";
  const meaning = lang === "pa" ? l.translation_pa : l.translation;
  $("meaning").hidden = !state.opts.meaning || !meaning;
  $("meaning-text").textContent = meaning || "";
  $("meaning-text").lang = lang;
  $("meaning-credit").textContent = lang === "pa"
    ? "ਅਰਥ: ਪ੍ਰੋ. ਸਾਹਿਬ ਸਿੰਘ, ਸ੍ਰੀ ਗੁਰੂ ਗ੍ਰੰਥ ਸਾਹਿਬ ਦਰਪਣ"
    : t("Translation: Dr. Sant Singh Khalsa");
  document.querySelectorAll(".lang").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === chosen)));
  const [voiceNormal, voiceSlow] = l.voice || [false, false];
  const someWords = (s) => l.words.some((w) => (w.voice || [])[s]);
  const canNormal = voiceNormal || someWords(0);
  const canSlow = voiceSlow || someWords(1);
  $("listen").hidden = !canNormal;
  $("listen-slow").hidden = !canSlow;
  if (player.button !== $("listen")) $("listen").innerHTML = `${ICONS.speaker} ${t(voiceNormal ? "Listen" : "Listen word by word")}`;
  if (player.button !== $("listen-slow")) $("listen-slow").innerHTML = `${ICONS.slow} ${t("Slowly")}`;
  const silent = voiceNormal ? [] : l.words.filter((w) => !(w.voice || [])[0]).map((w) => w.text);
  const named = silent.length <= 3 ? silent.join(", ") : t("{count} words", { count: silent.length });
  $("listen-note").replaceChildren(!canNormal && !canSlow
    ? t("The computer voice can't say this line correctly yet. Ask your Giani.")
    : l.recited_by
      ? t("Recited by {name}", { name: t(l.recited_by) })
      : voiceNormal
      ? t("Computer voice · always confirm with a Giani")
      : el("span", {}, ...tn(silent.length === 1
          ? "Computer voice skips {words} (it can't say it correctly yet). Ask your Giani for this word."
          : "Computer voice skips {words} (it can't say them correctly yet). Ask your Giani for these words.",
        { words: el("b", { lang: "pa" }, named) })));

  const parts = phrasesOf(l);
  const drill = state.drill;
  $("parts-toggle").hidden = Boolean(drill) || parts.length < 2 || !canNormal;
  $("drill-close").hidden = !drill;
  $("parts-toggle").setAttribute("aria-pressed", String(Boolean(part)));
  $("parts-toggle").textContent = t(part ? "Whole line" : "Learn in parts");
  $("parts-bar").hidden = !part;
  if (part) {
    const target = drill && drill.words[drill.i];
    const good = state.result && !state.result.off_target
      && (target ? resultWord(target.index)?.status === "correct" : state.result.score >= 60);
    const [at, count] = drill ? [drill.i, drill.words.length] : [state.part, parts.length];
    $("parts-label").replaceChildren(...(drill
      ? tn("{word} · {n} of {total} to practise", { word: el("b", { lang: "pa" }, target.text), n: at + 1, total: count })
      : [t("Part {n} of {total}", { n: at + 1, total: count })]));
    $("parts-prev").textContent = t(drill ? "← Back" : "← Previous part");
    $("parts-prev").disabled = at === 0;
    $("parts-next").textContent = t(at < count - 1 ? (drill ? "Next word →" : "Next part →") : drill ? "Finish ✓" : "Whole line →");
    $("parts-next").classList.toggle("ready", Boolean(good));
  }

  const first = state.sec === 0 && state.idx === 0;
  const last = state.sec === sections().length - 1 && state.idx === s.lines.length - 1;
  $("prev").disabled = first;
  $("next").disabled = last;

  renderDots();
  renderResult();
  renderDetail();
  renderPauri();
  state.fresh = false;
}

function countUp(node, target) {
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - start) / 800);
    node.textContent = Math.round(target * (1 - (1 - t) ** 3));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function renderResult() {
  const r = state.result;
  $("result").hidden = !r;
  if (!r) return;
  const fg = $("ring-fg");
  fg.style.stroke = bandColor(r.score);
  if (state.fresh) {
    fg.style.strokeDasharray = "0 100";
    countUp($("score-num"), r.score);
    requestAnimationFrame(() => requestAnimationFrame(() => (fg.style.strokeDasharray = `${r.score} 100`)));
  } else {
    $("score-num").textContent = r.score;
    fg.style.strokeDasharray = `${r.score} 100`;
  }
  $("play-all").hidden = !state.audio;
  const [title, sub] = verdict(r);
  $("verdict-title").textContent = title;
  $("verdict-sub").textContent = sub;
  renderPauseNote(r);
}

function renderPauseNote(r) {
  const note = $("pause-note");
  const ps = r.pauses || [];
  const words = line().words;
  const named = (list) => list.slice(0, 2).flatMap((p, k) => [k ? ", " : "", el("b", { lang: "pa" }, words[p.word].text)]);
  const marked = ps.filter((p) => p.type);
  const skipped = marked.filter((p) => !p.paused);
  const wrong = ps.filter((p) => p.type == null);
  const parts = [];
  if (marked.length) parts.push(t("Vishraam: paused at {done} of {total}", { done: marked.length - skipped.length, total: marked.length }));
  if (skipped.length) parts.push(el("span", {}, ...tn("try a short pause after {words}", { words: named(skipped) })));
  if (wrong.length) parts.push(el("span", { class: "wrong" }, ...tn("avoid stopping after {words} (it breaks the phrase)", { words: named(wrong) })));
  note.hidden = !parts.length;
  note.replaceChildren(...parts.flatMap((p, k) => [k ? " · " : "", p]));
}

function renderDetail() {
  const box = $("detail");
  const i = state.selected;
  if (i == null) {
    box.hidden = true;
    return;
  }
  const w = line().words[i];
  const r = resultWord(i);
  const parts = [
    el("div", { class: "detail-head" },
      el("span", { class: "detail-word", lang: "pa" }, w.text),
      w.spoken !== w.text
        ? el("span", { class: "detail-spoken" }, ...tn("Read as {word}", { word: el("b", { lang: "pa" }, w.spoken) }), w.roman ? ` (${w.roman})` : "")
        : el("span", { class: "detail-spoken" }, w.roman || ""),
      r && r.score != null
        ? (r.status === "correct" && r.score < CLEAR
          ? el("span", { class: "badge unclear" }, t("almost right · {score}", { score: r.score }))
          : el("span", { class: `badge ${r.status}` }, `${t(r.status)} · ${r.score}`))
        : null,
      r && r.status === "cut" ? el("span", { class: "badge cut" }, t("not finished")) : null,
    ),
  ];
  if (r && r.tip) parts.push(el("p", {}, el("b", {}, t("Tip: ")), tipText(w, r)));
  const mark = Object.fromEntries(line().visraam || [])[i];
  if (mark) parts.push(el("p", {}, t(mark === "y" ? "Pause briefly after this word (yamki)." : "Pause after this word (vishraam).")));
  if (!(r && r.issue)) for (const rule of w.rules) parts.push(el("p", {}, noteText(w) || ruleText(rule)));
  if (r && r.heard && r.status !== "correct" && r.status !== "cut") parts.push(el("p", {}, t("Heard: "), el("span", { lang: "pa" }, r.heard)));
  if (parts.length === 1 && !w.rules.length) parts.push(el("p", {}, t("Read this word as it is written.")));

  const [voiceNormal, voiceSlow] = w.voice || [false, false];
  const actions = [];
  if (voiceNormal) {
    actions.push(el("button", {
      class: "play",
      html: `${ICONS.play} ${t("Correct pronunciation")}`,
      onclick: (e) => playBuffer(e.currentTarget, voiceBuffer({ line: line().id, word: i })),
    }));
  }
  if (voiceSlow) {
    actions.push(el("button", {
      class: "play",
      html: `${ICONS.play} ${t("Slowly")}`,
      onclick: (e) => playBuffer(e.currentTarget, voiceBuffer({ line: line().id, word: i, slow: true })),
    }));
  }
  if (!voiceNormal && !voiceSlow) {
    parts.push(el("p", { class: "no-voice" }, t("The computer voice can't say this word correctly yet. Ask your Giani to say it for you.")));
  }
  if (r && state.audio && r.end > r.start) {
    actions.push(el("button", {
      class: "play",
      html: `${ICONS.play} ${t("Your recording")}`,
      onclick: (e) => playBuffer(e.currentTarget, recordingBuffer, { start: r.start, end: r.end }),
    }));
  }
  if (actions.length) parts.push(el("div", { class: "detail-actions" }, actions));
  box.replaceChildren(...parts);
  box.hidden = false;
}

function tipText(w, r) {
  if (uiLang() !== "pa") return r.tip;
  const spoken = w.spoken;
  if (r.status === "cut") return t("The recording stopped before this word was finished. Tap the button a moment after the last word.");
  if (r.tip.startsWith("You stopped before")) return t("You stopped before '{spoken}'. Recite the whole line.", { spoken });
  if (r.status === "correct") {
    return r.heard && r.heard !== spoken
      ? t("Almost right. We heard '{heard}' instead of '{spoken}'.", { heard: r.heard, spoken })
      : t("Almost right. Say '{spoken}' a little more clearly.", { spoken });
  }
  if (r.issue === "nasal") return t("Say the nasal sound in '{spoken}'.", { spoken });
  if (r.issue) return t("Read '{spoken}', not '{text}'. {why}", { spoken, text: w.text, why: noteText(w) || ruleText(r.issue) });
  if (r.status === "missed") return t("'{spoken}' was skipped.", { spoken });
  if (r.status === "wrong") return t("Expected '{spoken}', heard '{heard}'.", { spoken, heard: r.heard || "…" });
  if (r.status === "unclear") return t("Say '{spoken}' more clearly.", { spoken });
  return r.tip;
}

function renderStudent() {
  const who = $("who");
  who.innerHTML = `${ICONS.user} `;
  who.append(state.student ? state.student.name : t("Not saving"));
  who.classList.toggle("guest", !state.student);
  const p = state.progress;
  $("stats").hidden = !p;
  if (!p) return;
  const days = t(p.streak === 1 ? "{n} day" : "{n} days", { n: p.streak });
  $("streak").innerHTML = `${ICONS.flame} `;
  $("streak").append(days);
  $("streak").classList.toggle("lit", p.streak > 0);
  $("streak").title = p.streak ? t("You have practised {days} in a row", { days }) : t("Practise today to start a streak");
  $("today-text").textContent = t("Today {done}/{goal}", { done: Math.min(p.today_lines, DAILY_GOAL), goal: DAILY_GOAL });
  $("today-fill").style.width = `${Math.min(100, (p.today_lines / DAILY_GOAL) * 100)}%`;
  $("today").classList.toggle("done", p.today_lines >= DAILY_GOAL);
  $("today").title = t(`{n} line${p.today_lines === 1 ? "" : "s"} practised today · goal {goal}`, { n: p.today_lines, goal: DAILY_GOAL });
}

function findLine(lineId) {
  for (const [sec, s] of sections().entries()) {
    const idx = s.lines.findIndex((l) => l.id === lineId);
    if (idx >= 0) return [sec, idx];
  }
  return null;
}

function weakButton(w) {
  const [sec, idx] = findLine(w.line_id);
  const section = secTitle(sections()[sec]);
  const where = sec === state.sec ? t("line {n}", { n: idx + 1 }) : t("{section} · line {n}", { section, n: idx + 1 });
  return el("button", {
    class: "weak-word",
    title: t("Missed {misses} of {attempts} times · {section}, line {n}", { misses: w.misses, attempts: w.attempts, section, n: idx + 1 }),
    onclick: () => {
      goTo(sec, idx);
      select(w.index);
      $("line-card").scrollIntoView({ behavior: "smooth", block: "center" });
    },
  },
    el("span", { class: "g", lang: "pa" }, w.text),
    el("span", { class: "weak-where" }, t("{where} · missed {misses}×", { where, misses: w.misses })),
  );
}

function renderWeak() {
  const words = (state.progress?.weak_words || []).filter((w) => findLine(w.line_id));
  const here = words.filter((w) => findLine(w.line_id)[0] === state.sec);
  const elsewhere = words.filter((w) => findLine(w.line_id)[0] !== state.sec);
  $("weak").hidden = !words.length;
  $("weak-practice").innerHTML = `${ICONS.play} `;
  $("weak-practice").append(t(`Today's practice · {n} word${words.length === 1 ? "" : "s"}`, { n: words.length }));
  $("weak-practice").hidden = Boolean(state.drill);
  $("weak-title").replaceChildren(...tn("Words to practise in {section}", { section: el("span", {}, secTitle(section())) }));
  const parts = here.map(weakButton);
  if (!here.length) parts.push(el("p", { class: "weak-none" }, t("No words to practise in this section.")));
  if (elsewhere.length) {
    parts.push(state.showAllWeak
      ? el("div", { class: "weak-elsewhere" },
          el("div", { class: "weak-elsewhere-head" },
            t("In other sections ({n})", { n: elsewhere.length }),
            el("button", { class: "weak-toggle", onclick: () => { state.showAllWeak = false; renderWeak(); } }, t("hide"))),
          el("div", { class: "weak-list" }, elsewhere.map(weakButton)))
      : el("button", { class: "weak-toggle", onclick: () => { state.showAllWeak = true; renderWeak(); } },
          t(`{n} more in other section${elsewhere.length === 1 ? "" : "s"} · show`, { n: elsewhere.length })));
  }
  $("weak-list").replaceChildren(...parts);
}

function applyProgress(progress) {
  state.progress = progress;
  state.best = Object.fromEntries(Object.entries(progress?.best || {}).map(([k, v]) => [Number(k), v]));
  renderStudent();
  renderWeak();
}

async function loadProgress() {
  if (!state.student) {
    applyProgress(null);
    return;
  }
  try {
    applyProgress(await api(`/api/students/${state.student.id}/progress?bani=${state.slug}&tz=${tzMinutes()}`));
  } catch {
    applyProgress(null);
  }
}

function renderPickers() {
  $("bani-select").replaceChildren(...state.banis.map((b) =>
    el("option", { value: b.slug, selected: b.slug === state.slug }, b.name.gurmukhi)));
  $("tradition-select").replaceChildren(...Object.entries(state.traditions).map(([key, label]) =>
    el("option", { value: key, selected: key === state.prefs.tradition }, t(label))));
  const showBani = state.banis.length > 1;
  const showVersion = Boolean(state.bani?.has_versions);
  for (const [id, show] of [["bani-select", showBani], ["tradition-select", showVersion]]) {
    $(id).hidden = !show;
    document.querySelector(`label[for="${id}"]`).hidden = !show;
  }
  document.querySelector(".pickers").hidden = !showBani && !showVersion;
  $("bani-title").textContent = state.bani?.name.gurmukhi || "";
  $("bani-title").hidden = showBani;
}

async function openPicker() {
  const dialog = $("picker");
  $("picker-error").hidden = true;
  $("picker-name").value = "";
  let students = [];
  try {
    students = await api(studentsUrl());
  } catch {}
  state.pickerStudents = students;
  $("picker-list").replaceChildren(...students.map(studentRow));
  if (!dialog.open) dialog.showModal();
  if (!students.length) $("picker-name").focus();
}

function studentRow(s) {
  const row = el("div", { class: "picker-row" });
  const show = (...children) => row.replaceChildren(...children);
  const fail = (err) => {
    $("picker-error").textContent = err.message;
    $("picker-error").hidden = false;
  };
  const normal = () => show(
    el("button", {
      class: `picker-person${state.student?.id === s.id ? " current" : ""}`,
      onclick: () => chooseStudent(s),
    }, el("span", { class: "picker-initial" }, s.name.slice(0, 1).toUpperCase()), el("span", { class: "picker-name" }, s.name)),
    el("button", { class: "picker-icon", html: ICONS.pencil, title: t("Rename {name}", { name: s.name }), "aria-label": t("Rename {name}", { name: s.name }), onclick: renaming }),
    el("button", { class: "picker-icon", html: ICONS.trash, title: t("Remove {name}", { name: s.name }), "aria-label": t("Remove {name}", { name: s.name }), onclick: confirming }),
  );
  function renaming() {
    $("picker-error").hidden = true;
    const input = el("input", { value: s.name, maxlength: 40, "aria-label": t("New name"), autocomplete: "off" });
    show(el("form", {
      class: "picker-add picker-edit",
      onsubmit: async (e) => {
        e.preventDefault();
        try {
          const renamed = await api(`/api/students/${s.id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: input.value }),
          });
          s.name = renamed.name;
          if (state.student?.id === s.id) {
            state.student = renamed;
            renderStudent();
          }
          $("picker-error").hidden = true;
          normal();
        } catch (err) {
          fail(err);
        }
      },
    }, input, el("button", { type: "submit" }, t("Save")), el("button", { type: "button", class: "picker-cancel", onclick: normal }, t("Cancel"))));
    input.focus();
    input.select();
  }
  function confirming() {
    $("picker-error").hidden = true;
    show(el("div", { class: "picker-confirm" },
      el("span", {}, ...tn("Remove {name} and all their scores?", { name: el("b", {}, s.name) })),
      el("button", {
        class: "picker-remove",
        onclick: async () => {
          try {
            await api(`/api/students/${s.id}`, { method: "DELETE" });
          } catch (err) {
            fail(err);
            return;
          }
          state.prefs.students = (state.prefs.students || []).filter((id) => id !== s.id);
          if (state.prefs.student === s.id) {
            state.prefs.student = null;
            state.student = null;
            applyProgress(null);
            renderSections();
            renderLine();
          }
          store.set(state.prefs);
          row.remove();
          if (!$("picker-list").children.length) $("picker-name").focus();
        },
      }, t("Remove")),
      el("button", { class: "picker-cancel", onclick: normal }, t("Cancel")),
    ));
  }
  normal();
  return row;
}

function closePicker() {
  if (state.prefs.student == null) chooseStudent(null);
  else $("picker").close();
}

function studentsUrl() {
  const ids = [...new Set([...(state.prefs.students || []), state.prefs.student].filter(Boolean))];
  return `/api/students?ids=${ids.join(",")}`;
}

async function chooseStudent(student) {
  state.student = student;
  state.prefs.student = student ? student.id : 0;
  if (student) state.prefs.students = [...new Set([...(state.prefs.students || []), student.id])];
  store.set(state.prefs);
  $("picker").close();
  await loadProgress();
  renderSections();
  renderLine();
}

async function addStudent(e) {
  e.preventDefault();
  try {
    const student = await api("/api/students", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("picker-name").value }),
    });
    await chooseStudent(student);
  } catch (err) {
    $("picker-error").textContent = err.message;
    $("picker-error").hidden = false;
  }
}

async function loadBani(slug, position = null) {
  if (state.recorder || state.busy || state.starting) {
    renderPickers();
    return;
  }
  stopPlayback();
  const ticket = (state.loadTicket = (state.loadTicket || 0) + 1);
  let bani;
  try {
    bani = await api(`/api/banis/${slug}?tradition=${state.prefs.tradition}`);
  } catch (err) {
    showError(err.message);
    renderPickers();
    return;
  }
  if (ticket !== state.loadTicket) return;
  state.slug = slug;
  state.prefs.slug = slug;
  store.set(state.prefs);
  state.bani = bani;
  renderPickers();
  await loadProgress();
  const [sec, idx] = position || [0, 0];
  const valid = sections()[sec] && sections()[sec].lines[idx];
  goTo(valid ? sec : 0, valid ? idx : 0);
}

function applyPrefs() {
  const { scale, theme, welcomed } = state.prefs;
  document.documentElement.style.setProperty("--scale", scale);
  if (theme) document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
  const dark = theme ? theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  $("theme").innerHTML = dark ? ICONS.sun : ICONS.moon;
  $("theme").setAttribute("aria-label", t(dark ? "Switch to light theme" : "Switch to dark theme"));
  $("font-down").disabled = scale <= SCALES[0];
  $("font-up").disabled = scale >= SCALES[SCALES.length - 1];
  $("welcome").hidden = welcomed;
  store.set(state.prefs);
}

const STATIC_ATTRS = ["title", "aria-label", "placeholder"];

function captureStatic() {
  document.querySelectorAll("[data-t]").forEach((n) => (n.dataset.t ||= n.textContent.trim()));
  document.querySelectorAll("[data-t-html]").forEach((n) => (n.dataset.en = n.innerHTML.trim()));
  for (const a of STATIC_ATTRS) document.querySelectorAll(`[${a}]`).forEach((n) => n.setAttribute(`data-en-${a}`, n.getAttribute(a)));
}

function applyLanguage() {
  const pa = uiLang() === "pa";
  document.documentElement.lang = uiLang();
  document.querySelectorAll("[data-t]").forEach((n) => (n.textContent = t(n.dataset.t)));
  document.querySelectorAll("[data-t-html]").forEach((n) => (n.innerHTML = pa ? PA_HTML[n.dataset.tHtml] : n.dataset.en));
  for (const a of STATIC_ATTRS) document.querySelectorAll(`[data-en-${a}]`).forEach((n) => n.setAttribute(a, t(n.getAttribute(`data-en-${a}`))));
  $("ui-lang").textContent = pa ? "EN" : "ਪੰ";
  $("picker-lang").textContent = pa ? "English" : "ਪੰਜਾਬੀ";
  for (const id of ["ui-lang", "picker-lang"]) {
    $(id).title = pa ? "Show in English" : "ਪੰਜਾਬੀ ਵਿੱਚ ਵੇਖੋ";
    $(id).setAttribute("aria-label", $(id).title);
    $(id).lang = pa ? "en" : "pa";
  }
}

function setLanguage(lang) {
  state.prefs.uiLang = lang;
  applyLanguage();
  applyPrefs();
  setRecordUI(state.recMode || "idle");
  if (state.hint) $("record-hint").textContent = state.hint();
  if ($("picker").open) $("picker-list").replaceChildren(...(state.pickerStudents || []).map(studentRow));
  if (!state.bani) return;
  renderPickers();
  renderStudent();
  renderSections();
  renderLine();
  renderWeak();
}

const toggleLanguage = () => setLanguage(uiLang() === "pa" ? "en" : "pa");

function stepScale(dir) {
  const i = SCALES.indexOf(state.prefs.scale);
  state.prefs.scale = SCALES[Math.max(0, Math.min(SCALES.length - 1, (i < 0 ? 1 : i) + dir))];
  applyPrefs();
}

function toggleTheme() {
  const dark = state.prefs.theme ? state.prefs.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  state.prefs.theme = dark ? "light" : "dark";
  applyPrefs();
}

function select(i) {
  stopPlayback();
  state.selected = state.selected === i ? null : i;
  renderLine();
}

function goTo(sec, idx, { keepDrill = false } = {}) {
  if (state.recorder || state.busy) return;
  stopPlayback();
  state.sec = sec;
  state.idx = idx;
  state.part = null;
  if (!keepDrill) state.drill = null;
  state.result = null;
  state.audio = null;
  state.selected = null;
  showError(null);
  history.replaceState(null, "", `#${state.slug}/${sec}.${idx}`);
  setHint("Listen first, then tap the mic and recite the line");
  renderSections();
  renderLine();
  renderWeak();
}

function move(delta) {
  let { sec, idx } = state;
  idx += delta;
  if (idx < 0) {
    if (sec === 0) return;
    sec -= 1;
    idx = sections()[sec].lines.length - 1;
  } else if (idx >= sections()[sec].lines.length) {
    if (sec === sections().length - 1) return;
    sec += 1;
    idx = 0;
  }
  goTo(sec, idx);
}

function timeLimit(l) {
  const sounds = l.words.reduce((n, w) => n + [...w.spoken].length, 0);
  return Math.min(MAX_SECONDS, Math.max(MIN_SECONDS, Math.round(sounds * SECONDS_PER_SOUND * 2.5 + 4)));
}

async function cancelRecording() {
  if (!state.recorder) return;
  clearInterval(state.timer);
  const recorder = state.recorder;
  state.recorder = null;
  await recorder.stop();
  $("wave").classList.remove("on");
  $("time-bar").hidden = true;
  setRecordUI("idle");
  Object.assign(state, state.beforeRecording || {}, { fresh: false });
  setHint("Recording cancelled. Tap the mic when you're ready.");
  renderLine();
}

async function stopRecording({ tail = 0, heard = true } = {}) {
  clearInterval(state.timer);
  const recorder = state.recorder;
  state.recorder = null;
  state.busy = true;
  setRecordUI("busy");
  setHint(heard ? "Finishing…" : "");
  if (tail) await new Promise((resolve) => setTimeout(resolve, tail));
  const audio = await recorder.stop();
  $("wave").classList.remove("on");
  $("time-bar").hidden = true;
  if (heard) {
    await submit(audio);
    return;
  }
  state.busy = false;
  setRecordUI("idle");
  showError(t("We didn't hear anything. Check that your microphone is on, then tap the mic and recite the line."));
  setHint("Tap the mic to try again");
}

async function toggleRecord() {
  if (state.busy || state.starting) return;
  if (state.recorder) {
    await stopRecording({ tail: TAIL_MS, heard: state.heardAt > 0 });
    return;
  }

  showError(null);
  stopPlayback();
  const recorder = new Recorder();
  state.levels = [];
  state.level = 0;
  state.lastVoice = 0;
  state.heardAt = 0;
  state.starting = true;
  try {
    await recorder.start((level) => {
      state.levels.push(level);
      state.level = Math.max(level, state.level * 0.85);
      if (level >= VOICE_LEVEL) {
        state.lastVoice = Date.now();
        state.heardAt ||= state.lastVoice;
      }
      $("record").style.setProperty("--level", state.level.toFixed(3));
      drawWave();
    });
  } catch (err) {
    showError(t("Microphone not available. Allow microphone access in the browser and try again."));
    return;
  } finally {
    state.starting = false;
  }
  state.recorder = recorder;
  state.beforeRecording = { result: state.result, audio: state.audio, selected: state.selected };
  state.result = null;
  state.selected = null;
  renderLine();
  $("wave").classList.add("on");
  setRecordUI("recording");
  const started = Date.now();
  const limit = timeLimit(line());
  const bar = $("time-bar");
  bar.hidden = false;
  bar.firstElementChild.style.width = "100%";
  setHint("Recite the line · up to {limit}s · stops by itself when you finish", { limit });
  state.timer = setInterval(() => {
    if (!state.recorder) return;
    const now = Date.now();
    const elapsed = (now - started) / 1000;
    bar.firstElementChild.style.width = `${Math.max(0, 100 - (elapsed / limit) * 100)}%`;
    bar.classList.toggle("low", limit - elapsed <= 3);
    setHint("Recording {elapsed}s of {limit}s · stops by itself when you finish", { elapsed: Math.floor(elapsed), limit });
    setVoice(started);
    if (!state.heardAt && elapsed >= NO_VOICE_SECONDS) stopRecording({ heard: false });
    else if (state.heardAt && now - state.lastVoice >= END_SILENCE_MS) stopRecording();
    else if (elapsed >= limit) stopRecording();
  }, 200);
}

async function submit(audio) {
  state.busy = true;
  setRecordUI("busy");
  try {
    const status = await api("/api/status");
    setHint(status.model_loaded ? "Checking your recitation…" : "Loading the speech model (first time only, this can take a few minutes)…");
    const lineId = line().id;
    const form = new FormData();
    form.append("bani", state.slug);
    form.append("line", lineId);
    form.append("tz", tzMinutes());
    form.append("audio", encodeWav(audio.samples, audio.sampleRate), "recording.wav");
    if (state.student) form.append("student", state.student.id);
    const part = currentPart();
    if (part) {
      form.append("first", part[0]);
      form.append("last", part[1]);
    }
    const result = await api("/api/score", { method: "POST", body: form });
    state.result = result;
    state.fresh = true;
    state.audio = audio;
    if (result.progress) applyProgress(result.progress);
    else if (!result.off_target && !part) state.best[lineId] = Math.max(result.score, state.best[lineId] ?? 0);
    let firstIssue = result.words.findIndex((w) => w.status !== "correct" && w.status !== "unchecked");
    if (firstIssue < 0) firstIssue = result.words.findIndex((w) => w.status === "correct" && w.score < CLEAR);
    state.selected = firstIssue >= 0 && !result.off_target ? firstIssue + (result.first ?? 0) : null;
    const good = !result.off_target && result.score >= 60;
    const target = state.drill && state.drill.words[state.drill.i];
    const fixed = target && !result.off_target && resultWord(target.index)?.status === "correct";
    if (fixed) state.drill.right.add(state.drill.i);
    if (target) state.selected = target.index;
    setHint(result.off_target ? "Tap the mic and try again"
      : fixed ? "Correct! {word} leaves your practice list. Go to the next word"
      : target ? "Not yet. Tap {word} to hear it alone, then say the phrase again"
      : part && good ? "Well done. Go to the next part, or repeat this one"
      : part ? "Listen to this part again, then repeat it"
      : "Tap a word to compare with the correct pronunciation", { word: target?.text });
    renderSections();
  } catch (err) {
    showError(err.message);
    setHint("Tap the mic to try again");
  } finally {
    state.busy = false;
    setRecordUI("idle");
    renderLine();
  }
}

function bindControls() {
  $("record").addEventListener("click", toggleRecord);
  $("cancel-rec").addEventListener("click", cancelRecording);
  $("prev").addEventListener("click", () => move(-1));
  $("next").addEventListener("click", () => move(1));
  $("font-down").addEventListener("click", () => stepScale(-1));
  $("font-up").addEventListener("click", () => stepScale(1));
  $("theme").addEventListener("click", toggleTheme);
  $("ui-lang").addEventListener("click", toggleLanguage);
  $("picker-lang").addEventListener("click", toggleLanguage);
  $("listen").addEventListener("click", (e) => listenLine(e.currentTarget, false));
  $("listen-slow").addEventListener("click", (e) => listenLine(e.currentTarget, true));
  $("parts-toggle").addEventListener("click", () => {
    if (state.recorder || state.busy) return;
    if (state.drill) stopDrill();
    else setPart(state.part == null ? 0 : null);
  });
  $("weak-practice").addEventListener("click", startDrill);
  $("drill-close").addEventListener("click", () => !state.recorder && !state.busy && stopDrill());
  $("parts-prev").addEventListener("click", () => !state.recorder && !state.busy && (state.drill ? stepDrill(-1) : setPart(state.part - 1)));
  $("parts-next").addEventListener("click", () => !state.recorder && !state.busy && (state.drill ? stepDrill(1) : nextPart()));
  $("play-all").addEventListener("click", (e) => playBuffer(e.currentTarget, recordingBuffer));
  $("welcome-close").addEventListener("click", () => {
    state.prefs.welcomed = true;
    applyPrefs();
  });
  $("section-select").addEventListener("change", (e) => goTo(Number(e.target.value), 0));
  $("bani-select").addEventListener("change", (e) => loadBani(e.target.value));
  $("tradition-select").addEventListener("change", (e) => {
    state.prefs.tradition = e.target.value;
    store.set(state.prefs);
    loadBani(state.slug);
  });
  $("who").addEventListener("click", openPicker);
  $("picker-form").addEventListener("submit", addStudent);
  $("picker-skip").addEventListener("click", () => chooseStudent(null));
  $("picker-close").addEventListener("click", closePicker);
  $("picker").addEventListener("cancel", (e) => {
    e.preventDefault();
    closePicker();
  });
  $("picker").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) closePicker();
  });
  document.querySelectorAll(".lang").forEach((b) => {
    b.addEventListener("click", () => {
      state.prefs.meaningLang = b.dataset.lang;
      store.set(state.prefs);
      renderLine();
    });
  });
  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const opt = chip.dataset.opt;
      state.opts[opt] = !state.opts[opt];
      chip.setAttribute("aria-pressed", String(state.opts[opt]));
      renderLine();
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("select, input, textarea")) return;
    if (e.key === "Escape" && state.recorder) cancelRecording();
    else if (e.key === "ArrowLeft") move(-1);
    else if (e.key === "ArrowRight") move(1);
    else if (e.code === "Space" && e.target === document.body) {
      e.preventDefault();
      toggleRecord();
    }
  });
}

async function init() {
  state.prefs = { ...state.prefs, ...store.get() };
  state.prefs.uiLang ??= (navigator.language || "").startsWith("pa") ? "pa" : "en";
  captureStatic();
  applyLanguage();
  setHint("Tap to start, recite the line, tap again to finish");
  applyPrefs();
  setRecordUI("idle");
  bindControls();
  try {
    let traditions, students;
    [state.banis, traditions, state.rules, students] = await Promise.all([
      api("/api/banis"), api("/api/traditions"), api("/api/rules"), api(studentsUrl()),
    ]);
    state.traditions = traditions.traditions;
    if (!(state.prefs.tradition in state.traditions)) state.prefs.tradition = traditions.default;
    state.student = students.find((s) => s.id === state.prefs.student) || null;
    const [hashSlug, pos] = location.hash.slice(1).split("/");
    const slugs = state.banis.map((b) => b.slug);
    const slug = [hashSlug, state.prefs.slug].find((s) => slugs.includes(s)) || slugs[0];
    const position = hashSlug === slug && pos ? pos.split(".").map(Number) : null;
    await loadBani(slug, position);
    if (state.prefs.student == null || (state.prefs.student && !state.student)) openPicker();
  } catch (err) {
    showError(t("Could not load Gurbani: {error}", { error: err.message }));
  }
}

init();
