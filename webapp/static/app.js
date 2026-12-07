"use strict";
// ============================================================ tiện ích
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = v => v == null ? "–" : Math.round(v);
const cls = v => v == null ? "" : v >= 80 ? "ok" : v >= 60 ? "mid" : "bad";  // màu trạng thái thống nhất toàn app
const avg = xs => { xs = xs.filter(x => x != null); return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null; };
const store = { get(k, d) { try { return localStorage.getItem(k) ?? d } catch { return d } },
                set(k, v) { try { localStorage.setItem(k, v) } catch {} } };
const dtFmt = s => new Date(s).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
const view = () => $("#view");

const ICONS = {
  home: "M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z", briefcase: "M3 7h18v13H3z M8 7V4h8v3 M3 12h18", chat: "M4 5h16v11H9l-5 4z",
  wave: "M3 12h1 M7 8v8 M11 4v16 M15 7v10 M19 10v4", blocks: "M3 3h8v8H3z M13 3h8v8h-8z M3 13h8v8H3z M13 13h8v8h-8z",
  headphones: "M3 18v-6a9 9 0 0 1 18 0v6 M3 15h3v6H5a2 2 0 0 1-2-2z M21 15h-3v6h1a2 2 0 0 0 2-2z",
  book: "M3 5h6a3 3 0 0 1 3 3v12a2 2 0 0 0-2-2H3z M21 5h-6a3 3 0 0 0-3 3v12a2 2 0 0 1 2-2h7z",
  chart: "M4 20V11 M10 20V5 M16 20v-6 M21 20H3", clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 7v5l3 2",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M19 12l2-1-1-3-2 .3-1.5-1.5L17 5l-3-1-1 2h-2l-1-2-3 1 .5 2L6 8.3 4 8l-1 3 2 1v1l-2 1 1 3 2-.3 1.5 1.5L7 19l3 1 1-2h2l1 2 3-1-.5-2 1.5-1.5 2 .3 1-3-2-1z",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z M5 11a7 7 0 0 0 14 0 M12 18v3",
  speaker: "M4 9h4l5-4v14l-5-4H4z M16.5 9a4 4 0 0 1 0 6 M19 6.5a8 8 0 0 1 0 11",
  left: "M15 18l-6-6 6-6", right: "M9 18l6-6-6-6", redo: "M4 12a8 8 0 1 0 2.5-5.8L4 8.5 M4 4v4.5h4.5",
  flag: "M5 21V4 M5 4h12l-2 4 2 4H5", flame: "M12 3c1 4 6 5.5 6 11a6 6 0 0 1-12 0c0-3 2-4.5 2.5-7 1.5 1 2.5 2.5 2.5 4.5 1.5-2 1-6 1-8.5z",
  sparkle: "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z", target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  chevrons: "M11 17l-5-5 5-5 M18 17l-5-5 5-5", check: "M5 12l5 5 9-10", play: "M8 5v14l11-7z", stop: "M7 7h10v10H7z",
  list: "M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01",
};
const FILLED = new Set(["play", "stop"]);
const ico = (n, s = 20) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="${FILLED.has(n) ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICONS[n]}"/></svg>`;

function toast(msg, kind = "info", ms = 6000) {
  if (!msg) return;
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = `<span>${esc(msg)}</span><button aria-label="Đóng">×</button>`;
  el.querySelector("button").onclick = () => el.remove();
  $("#toasts").append(el);
  setTimeout(() => el.remove(), ms);
}

async function api(path, opts = {}) {
  if (opts.json !== undefined) {
    opts = { ...opts, body: JSON.stringify(opts.json), headers: { "Content-Type": "application/json" } };
    delete opts.json;
  }
  let r;
  try { r = await fetch(path, opts); } catch { throw new Error("Không kết nối được máy chủ app (cửa sổ chay-app.bat đã tắt?)."); }
  const d = await r.json().catch(() => ({ error: "Máy chủ trả lỗi " + r.status }));
  if (!r.ok || (d && d.error)) throw new Error(d.error || "Lỗi " + r.status);
  return d;
}

// ============================================================ component dùng lại
const ring = (v, size = "") => `<div class="ring ${size} ${cls(v)}" style="--v:${v == null ? 0 : Math.round(v)}" role="img" aria-label="${fmt(v)} điểm"><b>${fmt(v)}</b></div>`;
const bar = (v, max = 100, kind = "") => `<div class="bar ${kind}"><i style="width:${Math.max(0, Math.min(100, (v || 0) * 100 / max))}%"></i></div>`;
let SCALES = {};  // thang điểm ngữ pháp / từ vựng / nội dung, lấy từ server (cùng nguồn với prompt của Claude)
const subscore = (label, v, tip = "") => `<div class="subscore"${tip ? ` title="${esc(tip)}"` : ""}><span>${label}${tip ? ` <span class="mute" aria-hidden="true">ⓘ</span>` : ""}</span><b class="c-${cls(v)}">${fmt(v)}</b>${bar(v, 100, cls(v))}</div>`;
const empty = (icon, title, text, action = "") => `<div class="empty"><div class="empty-ico">${ico(icon, 32)}</div><h3>${esc(title)}</h3><p>${text}</p>${action}</div>`;
const skeleton = (n = 3) => `<div class="card"><div class="skel h-lg"></div>${'<div class="skel w-80"></div><div class="skel w-60"></div>'.repeat(n)}</div>`;
const pageHead = (title, sub = "", right = "") => `<div class="page-head"><div class="grow"><h1>${title}</h1>${sub ? `<p>${sub}</p>` : ""}</div>${right}</div>`;

// ============================================================ cài đặt (lưu trên trình duyệt)
const SPEEDS = { "1": "Bình thường (1x)", "0.85": "Chậm vừa (0.85x)", "0.7": "Chậm (0.7x)" };
const Settings = {
  get voice() { return store.get("voice", "en-US-AndrewNeural") }, set voice(v) { store.set("voice", v) },
  get speed() { return store.get("speed", "1") }, set speed(v) { store.set("speed", v) },
  get mic() { return store.get("micId", "") }, set mic(v) { store.set("micId", v) },
};

async function refreshUsage() {
  try {
    const u = await api("/api/usage");
    const stt = u.stt_seconds * 100 / u.stt_limit, tts = u.tts_chars * 100 / u.tts_limit, hi = Math.max(stt, tts);
    const el = $("#usage");
    el.innerHTML = `<span class="side-foot-text">Azure: chấm ${Math.round(stt)}% · đọc ${Math.round(tts)}%</span>${bar(hi, 100, hi > 80 ? "bad" : "")}`;
    el.title = `Hạn mức Azure tháng ${u.month.slice(5)} (F0): chấm ${(u.stt_seconds / 60).toFixed(1)}/${u.stt_limit / 60} phút, đọc ${(u.tts_chars / 1000).toFixed(1)}k/${u.tts_limit / 1000}k ký tự. Bấm để xem chi tiết.`;
    return u;
  } catch {}
}

// ============================================================ phát âm thanh
const Player = {
  a: new Audio(), done: null,
  get playing() { return !!this.done },
  stop() { this.a.pause(); if (this.done) this.done(false); },
  play(url) {
    this.stop();
    return new Promise(resolve => {
      const finish = ok => { if (this.done !== finish) return; this.done = null; resolve(ok); onPlayerChange(); };
      this.done = finish;
      this.a.src = url;
      this.a.onended = () => finish(true);
      this.a.onerror = async () => {  // lấy thông điệp lỗi tiếng Việt từ server
        try { const d = await (await fetch(url)).json(); toast(d.error, "error"); } catch { toast("Không phát được âm thanh.", "error"); }
        finish(false);
      };
      this.a.play().catch(() => finish(false));
      onPlayerChange();
    });
  },
};
function onPlayerChange() { if ($("#runRoot")) renderDock(); }
function playTTS(text, speed = Settings.speed, ipa = "") {  // ipa: đọc theo phiên âm (nghe từng âm tiết)
  if (Rec.active || !text) return Promise.resolve(false);
  const url = `/api/tts?speed=${speed}&voice=${encodeURIComponent(Settings.voice)}&text=${encodeURIComponent(text)}${ipa ? "&ipa=" + encodeURIComponent(ipa) : ""}`;
  return Player.play(url).finally(refreshUsage);
}
document.addEventListener("click", e => {  // nút nghe dùng chung: data-tts="câu" data-speed="0.7" data-ipa="..", data-rec="id lượt"
  const b = e.target.closest("[data-tts],[data-rec]");
  if (!b) return;
  if (b.dataset.rec) Player.play("/api/recording/" + b.dataset.rec);
  else playTTS(b.dataset.tts, b.dataset.speed || Settings.speed, b.dataset.ipa);
});

// ============================================================ thu âm: getUserMedia -> WAV 16 kHz mono
const Rec = {
  active: false, stopNow: false, cancel: false,
  async open() {
    const base = { echoCancellation: true, noiseSuppression: true, channelCount: 1 };
    try {
      return await navigator.mediaDevices.getUserMedia({ audio: Settings.mic ? { ...base, deviceId: { exact: Settings.mic } } : base });
    } catch (e) {
      if (Settings.mic && (e.name === "OverconstrainedError" || e.name === "NotFoundError")) {  // mic đã chọn bị rút ra
        Settings.mic = "";
        toast("Không thấy mic đã chọn trong Cài đặt, chuyển về mic mặc định.", "warn");
        return this.open();
      }
      if (e.name === "NotAllowedError") throw new Error("Trình duyệt đang chặn mic. Bấm biểu tượng ổ khoá cạnh thanh địa chỉ, cho phép Micro, rồi tải lại trang.");
      if (e.name === "NotFoundError") throw new Error("Không thấy mic nào. Cắm mic rồi thử lại.");
      if (e.name === "NotReadableError") throw new Error("Mic đang bị app khác chiếm (Zoom, Meet...). Tắt app đó rồi thử lại.");
      throw new Error("Không mở được mic: " + e.message);
    }
  },
  async record({ noSpeechSec = 20, maxSec = 180, silenceStop = 2.0, onLevel = () => {} }) {
    const stream = await this.open();
    Player.stop();
    this.active = true; this.stopNow = false; this.cancel = false;
    const ctx = new AudioContext();
    const src = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(4096, 1, 1);
    const chunks = [], calib = [];
    let t = 0, started = false, silent = 0, thr = 20, recent = [];
    return await new Promise(resolve => {
      const finish = () => {
        proc.onaudioprocess = null;
        proc.disconnect(); src.disconnect();
        stream.getTracks().forEach(k => k.stop());
        ctx.close();
        this.active = false;
        onLevel(0, t);
        resolve({ ...toWav16k(chunks, ctx.sampleRate), started, secs: t, cancelled: this.cancel });
      };
      proc.onaudioprocess = e => {
        const x = new Float32Array(e.inputBuffer.getChannelData(0));
        chunks.push(x);
        const dur = x.length / ctx.sampleRate;
        t += dur;
        let s = 0; for (let i = 0; i < x.length; i++) s += x[i] * x[i];
        const rms = Math.sqrt(s / x.length) * 32768;  // cùng thang int16 như server.py
        onLevel(rms, t);
        if (t <= 0.5) {  // đo nền ồn bằng trung vị
          calib.push(rms);
          const sorted = [...calib].sort((a, b) => a - b);
          thr = Math.max(20, sorted[sorted.length >> 1] * 2.5);
        } else {
          const loud = rms > thr;
          recent = [...recent, loud].slice(-4);
          if (loud) { silent = 0; if (recent.filter(Boolean).length >= 2) started = true; }
          else if (started) silent += dur;
        }
        if (this.stopNow || this.cancel || (started && silent >= silenceStop) || (!started && t >= noSpeechSec) || t >= maxSec) finish();
      };
      src.connect(proc); proc.connect(ctx.destination);
    });
  },
};
function toWav16k(chunks, rate) {
  let n = 0; for (const c of chunks) n += c.length;
  const all = new Float32Array(n); let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
  const ratio = rate / 16000, m = Math.floor(n / ratio), pcm = new Float32Array(m);
  let peak = 0;
  for (let i = 0; i < m; i++) {  // hạ mẫu bằng trung bình khối (lọc thấp đơn giản)
    const a = Math.floor(i * ratio), b = Math.max(a + 1, Math.floor((i + 1) * ratio));
    let s = 0; for (let j = a; j < b; j++) s += all[j];
    pcm[i] = s / (b - a);
    peak = Math.max(peak, Math.abs(pcm[i]));
  }
  const peak16 = peak * 32768;
  const rawPeakDb = 20 * Math.log10(Math.max(peak16, 1e-3) / 32768);
  let gain = 1;
  if (peak16 > 0 && peak16 < 8000) gain = Math.min(40, 0.7 * 32767 / peak16);  // mic nhỏ -> khuếch đại như server.py
  const buf = new ArrayBuffer(44 + m * 2), v = new DataView(buf);
  const str = (p, s) => { for (let i = 0; i < s.length; i++) v.setUint8(p + i, s.charCodeAt(i)); };
  str(0, "RIFF"); v.setUint32(4, 36 + m * 2, true); str(8, "WAVE"); str(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 16000, true);
  v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, "data"); v.setUint32(40, m * 2, true);
  for (let i = 0; i < m; i++) v.setInt16(44 + i * 2, Math.max(-32768, Math.min(32767, Math.round(pcm[i] * gain * 32768))), true);
  return { blob: new Blob([buf], { type: "audio/wav" }), rawPeakDb, gain };
}
const levelPct = rms => Math.max(0, Math.min(1, (20 * Math.log10(Math.max(rms, 1e-3) / 32768) + 60) / 60));

// ============================================================ chế độ luyện + menu
const MODES = {
  script: { name: "Phỏng vấn", desc: "Hỏi đáp theo kịch bản: chọn bộ câu hỏi, trả lời tự do, Claude nhận xét.", base: "phong-van", qa: true, icon: "briefcase" },
  free: { name: "Giao tiếp", desc: "Claude sinh câu hỏi theo chủ đề và mức độ, có thể hỏi nối tiếp.", base: "giao-tiep", qa: true, icon: "chat" },
  words: { name: "Sổ từ phát âm", desc: "Luyện các từ anh hay đọc sai đến khi đúng thì thôi.", base: "phat-am/so-tu", icon: "target" },
  pairs: { name: "Cặp âm dễ nhầm", desc: "ship/sheep, think/sink, light/right, âm cuối...", base: "phat-am/cap-am", icon: "wave" },
  shadow: { name: "Nhại giọng", desc: "App đọc mẫu, anh đọc theo, Azure chấm theo câu mẫu.", base: "phat-am/nhai-giong", icon: "headphones" },
  review: { name: "Ôn cấu trúc câu", desc: "Ôn các cấu trúc anh từng nói sai, theo lịch lặp lại ngắt quãng.", base: "cau-truc/on-tap", icon: "blocks" },
  listen: { name: "Nghe", desc: "Nghe chép chính tả: Azure đọc từng câu, anh gõ lại, rồi nói lại câu đó để chấm phát âm.", base: "nghe", icon: "headphones" },
  read: { name: "Đọc to", desc: "Dán một đoạn văn hoặc để Claude soạn, đọc từng câu, Azure chấm và tô màu từng từ trên đoạn.", base: "doc", icon: "book" },
};
// group: tiêu đề nhóm hiện trước mục đó; children: mục con, hiện thành thanh tab ở đầu trang; foot: nằm sát chân menu
const NAV = [
  { path: "", label: "Trang chủ", icon: "home" },
  { path: "phong-van", label: "Phỏng vấn", icon: "briefcase", group: "Luyện nói" },
  { path: "giao-tiep", label: "Giao tiếp", icon: "chat" },
  { path: "nghe", label: "Nghe", icon: "headphones" },
  { path: "doc", label: "Đọc to", icon: "book" },
  { path: "phat-am", label: "Phát âm", icon: "wave", group: "Luyện sửa lỗi", children: [
    { path: "phat-am/so-tu", label: "Sổ từ phát âm" }, { path: "phat-am/cap-am", label: "Cặp âm dễ nhầm" }, { path: "phat-am/nhai-giong", label: "Nhại giọng" }] },
  { path: "cau-truc", label: "Cấu trúc câu", icon: "blocks", children: [
    { path: "cau-truc/so", label: "Sổ cấu trúc câu" }, { path: "cau-truc/on-tap", label: "Ôn tập" }] },
  { path: "tien-do", label: "Tiến độ", icon: "chart", group: "Theo dõi" },
  { path: "lich-su", label: "Lịch sử", icon: "clock" },
  { path: "cai-dat", label: "Cài đặt", icon: "gear", foot: true },
];
function renderNav() {
  const link = it => `${it.group ? `<div class="nav-group">${esc(it.group)}</div>` : ""}<a class="nav-item${it.foot ? " nav-foot" : ""}" href="#/${it.children ? it.children[0].path : it.path}" data-path="${it.path}" title="${esc(it.label)}">
    ${ico(it.icon)}<span class="nav-label">${esc(it.label)}</span>${it.children ? `<span class="nav-badge hidden" data-badge="${it.path}"></span>` : ""}</a>`;
  $("#nav").innerHTML = NAV.map(link).join("");
  $("#collapse").innerHTML = ico("chevrons", 18);
  $("#collapse").onclick = () => { store.set("sideMin", store.get("sideMin") === "1" ? "0" : "1"); applySide(); };
}
// Hạn mức mỗi ngày (Cài đặt): số còn lại = hạn mức trừ số đã làm hôm nay, không quá số đang đến hạn. Làm xong hiện dấu tích.
const Quota = {
  get words() { return Math.max(1, +store.get("qWords", 10) || 10) }, set words(v) { store.set("qWords", v) },
  get grammar() { return Math.max(1, +store.get("qGrammar", 5) || 5) }, set grammar(v) { store.set("qGrammar", v) },
};
const quotaLeft = h => ({ w: Math.max(0, Math.min(Quota.words - h.words_done, h.words_due.length)),
                          g: Math.max(0, Math.min(Quota.grammar - h.grammar_done, h.grammar_due)) });
const quotaTxt = (left, q) => left ? `${left}/${q}` : "✓";
// số còn lại của hạn mức hôm nay cạnh Phát âm / Cấu trúc câu trên menu
async function refreshBadges() {
  let h;
  try { h = await api("/api/home"); } catch { return; }
  const L = quotaLeft(h);
  for (const [p, left, q, done, what] of [["phat-am", L.w, Quota.words, h.words_done, "từ"], ["cau-truc", L.g, Quota.grammar, h.grammar_done, "cấu trúc"]]) {
    const b = $(`[data-badge="${p}"]`);
    b.textContent = quotaTxt(left, q); b.classList.toggle("done", !left); b.classList.remove("hidden");
    b.title = left ? `Hôm nay còn ${left} ${what} trong hạn mức ${q} (đã làm ${done})` : `Xong hạn mức hôm nay (${done} ${what})`;
  }
  return h;
}
// thanh tab mục con ở đầu trang Phát âm / Cấu trúc câu
const subTabs = path => {
  const it = NAV.find(n => n.children && path.startsWith(n.path + "/"));
  return it ? `<nav class="subtabs" aria-label="${esc(it.label)}">${it.children.map(c =>
    `<a class="chip ${path === c.path ? "on" : ""}" href="#/${c.path}"${path === c.path ? ` aria-current="page"` : ""}>${esc(c.label)}</a>`).join("")}</nav>` : "";
};
const applySide = () => document.body.classList.toggle("side-min", store.get("sideMin") === "1" || innerWidth < 900);
addEventListener("resize", applySide);
function highlightNav(path) {
  $$("#nav .nav-item").forEach(a => {
    const p = a.dataset.path;
    a.classList.toggle("on", p === "" ? path === "" : path === p || path.startsWith(p + "/"));
  });
}
const curPath = () => location.hash.replace(/^#\/?/, "").replace(/\/$/, "");
function setHash(path, push = false) {  // đổi URL mà không vẽ lại màn hình
  history[push ? "pushState" : "replaceState"](null, "", "#/" + path);
  highlightNav(path);
}

// ============================================================ điều hướng theo hash
// ORIGIN: trang gần nhất không phải màn luyện; nút ← và Esc ở màn luyện quay về đây, giữ vị trí cuộn và làm nổi bật thẻ vừa luyện.
const isRunPath = p => /\/buoi\/\d+/.test(p);
let ORIGIN = null, PAGE = null, BACK = null;
const SCROLL = {};
function notePage(path) { if (PAGE != null && !isRunPath(PAGE)) SCROLL[PAGE] = scrollY; PAGE = path; }
function pageLabel(p) {
  if (p === "") return "Trang chủ";
  if (/^cau-truc\/so\/\d+$/.test(p)) return "Thẻ cấu trúc";
  const m = Object.values(MODES).find(x => x.base === p);
  if (m) return m.name;
  for (const n of NAV) for (const c of [n, ...(n.children || [])]) if (c.path === p) return c.label;
  return "Quay lại";
}
const backTarget = () => ORIGIN ?? MODES[S.sess.mode].base;
function exitRun() {
  if (!S.sess) return;
  const st = S.sess.settings, tried = (xs, k) => (xs || []).filter((_, q) => (S.turns[q] || []).length).map(x => x[k]);  // chỉ thẻ đã luyện
  BACK = { sid: S.sess.id, wids: tried(st.wb, "word_id"), pids: tried(st.review, "pattern_id") };
  location.hash = "#/" + backTarget();
}
function highlightBack(b) {
  const sel = [`[data-sid="${b.sid}"]`, ...b.wids.map(i => `[data-wid="${i}"]`), ...b.pids.map(i => `[data-pid="${i}"]`)].join(",");
  $$(sel, view()).forEach(el => el.classList.add("hl"));
}
function stopRun() {
  if (Rec.active) Rec.cancel = true;
  Player.stop();
  S.autoMsg = null;
}
// Thoát buổi mà có lượt nói mới thì tự tổng kết: số liệu tính ngay, nhận xét Claude chạy nền (dữ liệu từng lượt đã lưu sẵn)
const autoFinish = id => api(`/api/sessions/${id}/finish`, { method: "POST" }).catch(() => {});
function leaveRun() {
  stopRun();
  if (S.dirty && S.sess) { S.dirty = false; autoFinish(S.sess.id); toast("Đã lưu, mở lại trong Lịch sử hoặc Trang chủ."); }
}
addEventListener("pagehide", () => { if (S.dirty && S.sess) navigator.sendBeacon(`/api/sessions/${S.sess.id}/finish`); });
async function route() {
  const path = curPath();
  notePage(path);
  highlightNav(path);
  refreshBadges();
  const run = path.match(/^(.+)\/buoi\/(\d+)(?:\/([\w-]+))?$/);
  if (run) return openRun(+run[2], run[3]);
  leaveRun();
  ORIGIN = path;
  const back = BACK, want = back ? SCROLL[path] || 0 : 0;
  BACK = null;
  const pat = path.match(/^cau-truc\/so\/(\d+)$/);
  const mode = Object.keys(MODES).find(k => MODES[k].base === path);
  const page = path === "" ? renderHome : path === "phat-am/so-tu" ? renderWordbook : pat ? () => renderPattern(+pat[1]) : mode ? () => renderSetup(mode)
    : { "tien-do": renderProgress, "lich-su": renderHistory, "cau-truc/so": renderGrammar, "cai-dat": renderSettings, "phat-am": () => (location.hash = "#/phat-am/so-tu"),
        "cau-truc": () => (location.hash = "#/cau-truc/so") }[path];
  view().scrollTop = 0; scrollTo(0, 0);
  if (!page) { view().innerHTML = `<div class="page">${empty("target", "Không có trang này", "Đường dẫn không đúng.", `<a class="btn btn-primary" href="#/">Về trang chủ</a>`)}</div>`; return; }
  try { await page(); } catch (e) { view().innerHTML = `<div class="page"><div class="alert error">${esc(e.message)}</div></div>`; }
  if (back && curPath() === path) { scrollTo(0, want); highlightBack(back); }
}
addEventListener("hashchange", route);

// ============================================================ trang chủ
async function renderHome() {
  view().innerHTML = `<div class="page">${pageHead("Chào anh Linh", new Date().toLocaleDateString("vi-VN", { weekday: "long", day: "numeric", month: "long" }))}
    <div class="grid-3">${skeleton(1).repeat(3)}</div></div>`;
  const h = await api("/api/home");
  if (curPath() !== "") return;  // anh đã sang trang khác
  const L = quotaLeft(h), last = h.last;
  const lastHtml = last ? `<div class="card" data-sid="${last.id}"><div class="card-title">${ico(MODES[last.mode].icon)}<h3>Buổi gần nhất</h3><span class="chip">${dtFmt(last.started)}</span></div>
      <p style="margin:0 0 4px"><b>${esc(MODES[last.mode].name)}</b>${last.topic ? " · " + esc(last.topic) : ""}</p>
      <p class="mute small" style="margin:0 0 12px">${last.n_turns} lượt nói / ${last.n_items} câu${last.finished ? " · đã tổng kết" : ""}</p>
      <div class="row"><a class="btn btn-primary" href="#/${MODES[last.mode].base}/buoi/${last.id}/${last.resume + 1}">${ico("mic", 18)} Luyện tiếp</a>
      <a class="btn" href="#/${MODES[last.mode].base}/buoi/${last.id}/tong-ket">Xem tổng kết</a></div></div>`
    : `<div class="card">${empty("briefcase", "Chưa có buổi luyện nào", "Bắt đầu bằng một buổi phỏng vấn thử 5 câu.", `<a class="btn btn-primary" href="#/phong-van">Luyện phỏng vấn</a>`)}</div>`;
  // một dòng kế hoạch: tên, số còn lại / hạn mức, thanh đã làm, nút làm ngay (xong thì dấu tích và nút luyện thêm)
  const plan = (icon, name, left, q, done, btn, more) => `<div class="plan-row">${ico(icon)}<div class="grow"><b>${name}</b>
      <span class="${left ? "" : "c-ok"}">${left ? `còn ${left}/${q}` : `${ico("check", 16)} xong hạn mức hôm nay`}</span>${bar(Math.min(done, q), q, left ? "" : "ok")}</div>
      ${left ? btn : more}</div>`;
  view().innerHTML = `<div class="page" id="homeRoot">${pageHead("Chào anh Linh", new Date().toLocaleDateString("vi-VN", { weekday: "long", day: "numeric", month: "long" }),
      `<div class="home-stats"><span title="Chuỗi ngày luyện liên tiếp">${ico("flame", 18)} <b>${h.streak}</b> ngày liên tiếp</span>
       <span title="Số phút đã nói hôm nay">${ico("clock", 18)} <b>${h.minutes_today}</b> phút hôm nay</span><span title="Lượt chấm hôm nay">${ico("mic", 18)} <b>${h.turns_today}</b> lượt</span></div>`)}
    <div class="grid-2"><div class="card plan"><div class="card-title">${ico("target")}<h3>Kế hoạch hôm nay</h3><a class="small" href="#/cai-dat">Đổi hạn mức</a></div>
      ${plan("wave", "Từ phát âm", L.w, Quota.words, h.words_done, `<button class="btn btn-primary" id="homeWords">${ico("mic", 18)} Luyện ${L.w} từ</button>`,
        `<a class="btn btn-sm" href="#/phat-am/so-tu">Mở sổ</a>`)}
      ${plan("blocks", "Cấu trúc câu", L.g, Quota.grammar, h.grammar_done, `<a class="btn btn-primary" href="#/cau-truc/on-tap">${ico("redo", 18)} Ôn ${L.g} cấu trúc</a>`,
        `<a class="btn btn-sm" href="#/cau-truc/so">Mở sổ</a>`)}</div>${lastHtml}</div>
    <h3 style="margin:8px 0 12px">Bắt đầu nhanh</h3>
    <div class="grid">${["script", "free", "shadow", "pairs"].map(k => `<a class="tile" href="#/${MODES[k].base}"><div class="tile-ico">${ico(MODES[k].icon, 22)}</div>
      <h3>${MODES[k].name}</h3><p>${MODES[k].desc}</p></a>`).join("")}</div></div>`;
  if ($("#homeWords")) $("#homeWords").onclick = () => startWordbook({ count: L.w }).catch(e => toast(e.message, "error"));
}

// ============================================================ màn thiết lập buổi luyện
const SETUP = {};
function renderSetup(mode) {
  const m = MODES[mode];
  view().innerHTML = `<div class="page">${subTabs(m.base)}${pageHead(m.name, m.desc)}<div class="card" id="setupCard"><div id="setupBody">${'<div class="skel w-80"></div>'.repeat(3)}</div><div id="setupErr"></div></div></div>`;
  return Promise.resolve(SETUP[mode]($("#setupBody"))).catch(setupError);
}
function setupError(e) { const b = $("#setupErr"); if (b) b.innerHTML = e ? `<div class="alert error">${esc(e.message || e)}</div>` : ""; }
const opts = (o, sel) => Object.entries(o).map(([k, v]) => `<option value="${k}"${k == sel ? " selected" : ""}>${esc(v)}</option>`).join("");
async function busy(btn, label, fn) {
  const old = btn.innerHTML;
  btn.disabled = true; btn.innerHTML = `<span class="spin"></span> ${label}`; setupError();
  try { await fn(); } catch (e) { setupError(e); }
  if (document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
}

SETUP.script = async body => {
  const sets = await api("/api/sets");
  body.innerHTML = `
    <div class="form-grid">
      <label class="field" style="grid-column:span 2">Bộ câu hỏi<select id="setSel">${sets.map(s => `<option value="${s.id}">${esc(s.name)} (${s.questions.length} câu)</option>`).join("")}</select></label>
      <label class="field">Thứ tự<select id="setOrder">${opts({ seq: "Theo thứ tự", shuffle: "Xáo trộn" })}</select></label>
      <label class="field">Số câu<input id="setCount" type="number" min="1"></label>
    </div>
    <div class="row"><button class="btn btn-sm" id="setEdit">Sửa bộ</button><button class="btn btn-sm" id="setNew">+ Bộ mới</button><button class="btn btn-sm btn-danger" id="setDel">Xoá bộ</button></div>
    <div id="setEditor" class="hidden card tight" style="margin-top:12px;box-shadow:none;background:var(--surface-2)">
      <label class="field">Tên bộ<input id="setName"></label>
      <label class="field" style="margin-top:12px">Câu hỏi (mỗi dòng một câu)<textarea id="setText"></textarea></label>
      <div class="row"><button class="btn btn-primary btn-sm" id="setSave">Lưu bộ</button><button class="btn btn-sm" id="setCancel">Huỷ</button></div>
    </div>
    <div class="row" style="margin-top:20px"><button class="btn btn-primary btn-lg" id="setStart">${ico("mic")} Bắt đầu</button></div>`;
  let editing = null;
  const cur = () => sets.find(s => s.id == $("#setSel").value);
  const syncCount = () => { const s = cur(); $("#setCount").value = s ? s.questions.length : ""; $("#setCount").max = s ? s.questions.length : 1; };
  syncCount();
  $("#setSel").onchange = syncCount;
  const openEditor = s => { editing = s; $("#setEditor").classList.remove("hidden"); $("#setName").value = s ? s.name : ""; $("#setText").value = s ? s.questions.join("\n") : ""; $("#setName").focus(); };
  $("#setNew").onclick = () => openEditor(null);
  $("#setEdit").onclick = () => cur() && openEditor(cur());
  $("#setCancel").onclick = () => $("#setEditor").classList.add("hidden");
  $("#setDel").onclick = async () => {
    const s = cur(); if (!s || !confirm(`Xoá bộ "${s.name}"?`)) return;
    try { await api(`/api/sets/${s.id}`, { method: "DELETE" }); renderSetup("script"); toast("Đã xoá bộ câu hỏi."); } catch (e) { setupError(e); }
  };
  $("#setSave").onclick = async () => {
    const json = { name: $("#setName").value, questions: $("#setText").value.split("\n") };
    try {
      if (editing) await api(`/api/sets/${editing.id}`, { method: "PUT", json });
      else await api("/api/sets", { method: "POST", json });
      renderSetup("script"); toast("Đã lưu bộ câu hỏi.");
    } catch (e) { setupError(e); }
  };
  $("#setStart").onclick = () => {
    const s = cur(); if (!s) return setupError("Chưa có bộ câu hỏi nào. Bấm + Bộ mới.");
    let qs = [...s.questions];
    if ($("#setOrder").value === "shuffle") qs.sort(() => Math.random() - .5);
    qs = qs.slice(0, Math.max(1, +$("#setCount").value || qs.length));
    startSession("script", qs, s.name, { order: $("#setOrder").value }).catch(setupError);
  };
};

const TOPICS = { job: "Phỏng vấn xin việc", ai: "AI và công nghệ", salary: "Thương lượng lương", free: "Trao đổi tự do" };
SETUP.free = body => {
  body.innerHTML = `
    <div class="form-grid">
      <label class="field">Chủ đề<select id="frTopic">${opts(TOPICS)}</select></label>
      <label class="field">Số câu<select id="frCount">${opts({ 5: 5, 10: 10, 15: 15 })}</select></label>
      <label class="field">Mức độ<select id="frLevel">${opts({ easy: "Dễ", medium: "Vừa", hard: "Khó" }, "medium")}</select></label>
    </div>
    <label class="field">Ghi chú cho Claude<input id="frNotes" placeholder="Ví dụ: vị trí marketing, cấp trưởng phòng"></label>
    <label class="check"><input type="checkbox" id="frFollow"><span><b>Hỏi nối tiếp</b><br><span class="mute small">Câu kế tiếp do Claude viết lại dựa trên câu anh vừa trả lời (chờ quá 15 giây thì dùng câu soạn sẵn).</span></span></label>
    <div class="row" style="margin-top:16px"><button class="btn btn-primary btn-lg" id="frStart">${ico("sparkle")} Soạn câu hỏi và bắt đầu</button></div>`;
  $("#frNotes").value = store.get("frNotes", "");
  $("#frStart").onclick = () => {
    const st = { topic: $("#frTopic").value, count: +$("#frCount").value, level: $("#frLevel").value,
                 notes: $("#frNotes").value.trim(), followup: $("#frFollow").checked };
    store.set("frNotes", st.notes);
    busy($("#frStart"), `Claude đang soạn ${st.count} câu hỏi (khoảng 20 giây)...`, async () => {
      const { questions } = await api("/api/questions", { method: "POST", json: st });
      await startSession("free", questions, TOPICS[st.topic] + (st.notes ? " · " + st.notes : ""), st);
    });
  };
};

SETUP.shadow = body => {
  body.innerHTML = `<label class="field">Câu hoặc đoạn cần luyện
      <textarea id="shText" placeholder="I'd love to tell you about my latest project.&#10;Thanks for having me, Renat. I'll keep it short."></textarea></label>
    <div class="form-grid"><label class="field">Cách luyện<select id="shSplit">${opts({ lines: "Mỗi dòng là một câu, luyện lần lượt", whole: "Đọc cả đoạn một lần (tối đa 3000 ký tự)" }, store.get("shSplit", "lines"))}</select></label></div>
    <div class="row"><button class="btn btn-primary btn-lg" id="shStart">${ico("mic")} Bắt đầu</button></div>`;
  $("#shText").value = store.get("shText", "");
  $("#shStart").onclick = () => {
    const lines = $("#shText").value.split("\n").map(s => s.trim()).filter(Boolean);
    const whole = $("#shSplit").value === "whole";
    if (!lines.length) return setupError("Chưa có câu nào.");
    const items = whole ? [lines.join(" ")] : lines;
    if (items.some(s => s.length > 3000)) return setupError("Đoạn quá dài: tối đa 3000 ký tự mỗi lần đọc. Anh chia thành vài đoạn nhỏ hơn.");
    store.set("shText", $("#shText").value); store.set("shSplit", $("#shSplit").value);
    startSession("shadow", items, whole ? "Cả đoạn" : "", { whole }).catch(setupError);
  };
};

const LEVELS = { easy: "Dễ", medium: "Vừa", hard: "Khó" };
SETUP.listen = body => {
  body.innerHTML = `<p class="mute" style="margin-top:0">Claude soạn 10 câu, ưu tiên các cấu trúc trong Sổ cấu trúc câu và các từ trong Sổ từ phát âm.
    Mỗi câu: nghe (nghe lại, nghe chậm được), gõ lại câu nghe được, bấm Kiểm tra, rồi bấm mic nói lại câu đó.</p>
    <div class="form-grid">
      <label class="field">Chủ đề<select id="lsTopic">${opts(TOPICS, store.get("lsTopic", "job"))}</select></label>
      <label class="field">Độ khó<select id="lsLevel">${opts(LEVELS, store.get("lsLevel", "medium"))}</select></label>
    </div>
    <div class="row" style="margin-top:16px"><button class="btn btn-primary btn-lg" id="lsStart">${ico("sparkle")} Soạn 10 câu và bắt đầu</button></div>`;
  $("#lsStart").onclick = () => {
    const st = { kind: "dictation", topic: $("#lsTopic").value, level: $("#lsLevel").value };
    store.set("lsTopic", st.topic); store.set("lsLevel", st.level);
    busy($("#lsStart"), "Claude đang soạn 10 câu (khoảng 20 giây)...", async () => {
      const { sentences } = await api("/api/gen-text", { method: "POST", json: st });
      await startSession("listen", sentences, `${TOPICS[st.topic]} · ${LEVELS[st.level]}`, st);
    });
  };
};

const STYLES = { linkedin: "Bài LinkedIn", email: "Email công việc", script: "Kịch bản video", story: "Câu chuyện ngắn" };
// Tách đoạn thành câu: xuống dòng, hoặc sau . ! ? (kể cả có ngoặc kép đóng). shortcut: "e.g." hay "Mr." cũng bị tách, ít gặp trong bài nói.
const splitSentences = text => text.split(/\n+|(?<=[.!?]["”')]?)\s+/).map(s => s.trim()).filter(s => /[a-z0-9]/i.test(s));
SETUP.read = body => {
  body.innerHTML = `<label class="field">Đoạn văn (bài LinkedIn, email, kịch bản video...)
      <textarea id="rdText" style="min-height:180px" placeholder="Dán đoạn văn tiếng Anh vào đây, hoặc để Claude soạn ở dưới."></textarea></label>
    <div class="card tight" style="box-shadow:none;background:var(--surface-2);margin-top:12px"><div class="form-grid">
      <label class="field">Chủ đề<select id="rdTopic">${opts(TOPICS, store.get("rdTopic", "ai"))}</select></label>
      <label class="field">Loại<select id="rdStyle">${opts(STYLES, store.get("rdStyle", "linkedin"))}</select></label>
      <label class="field">Độ khó<select id="rdLevel">${opts(LEVELS, store.get("rdLevel", "medium"))}</select></label></div>
      <button class="btn btn-sm" id="rdGen">${ico("sparkle", 16)} Để Claude soạn đoạn văn</button></div>
    <p class="mute small">App chia đoạn thành từng câu. Anh đọc từng câu, Azure chấm theo câu (thấy từ bỏ sót, đọc sai, đọc thêm), từ đọc sai tự vào Sổ từ phát âm.</p>
    <div class="row" style="margin-top:8px"><button class="btn btn-primary btn-lg" id="rdStart">${ico("mic")} Bắt đầu đọc</button></div>`;
  $("#rdText").value = store.get("rdText", "");
  $("#rdGen").onclick = () => {
    const st = { kind: "passage", topic: $("#rdTopic").value, style: $("#rdStyle").value, level: $("#rdLevel").value };
    ["Topic", "Style", "Level"].forEach(k => store.set("rd" + k, st[k.toLowerCase()]));
    busy($("#rdGen"), "Claude đang soạn (khoảng 20 giây)...", async () => { $("#rdText").value = (await api("/api/gen-text", { method: "POST", json: st })).text; });
  };
  $("#rdStart").onclick = () => {
    const text = $("#rdText").value.trim(), items = splitSentences(text);
    if (!items.length) return setupError("Chưa có đoạn văn nào.");
    if (items.some(s => s.length > 3000)) return setupError("Có câu dài quá 3000 ký tự. Anh thêm dấu chấm hoặc xuống dòng để chia nhỏ.");
    store.set("rdText", text);
    startSession("read", items, items[0].slice(0, 60) + (items[0].length > 60 ? "..." : ""), {}).catch(setupError);
  };
};

// ============================================================ Sổ từ phát âm
const WST = { learning: ["Cần luyện", "bad"], near: ["Gần đạt", "mid"], mastered: ["Đã đúng", "ok"] };
// bộ lọc, trang, kiểu xem giữ nguyên khi quay lại sổ; more = đang mở hàng "Lọc thêm"
const WB = { q: "", date: "", day: "", ph: "", status: "", sort: "errors", page: 0, more: false };
const WB_PAGE = 30;
const startWordbook = json => api("/api/wordbook/practice", { method: "POST", json }).then(({ id }) => { location.hash = `#/phat-am/so-tu/buoi/${id}/1`; });
// thanh trang dùng chung cho các sổ
const pager = (page, n, per, unit) => n <= per ? "" : `<div class="pager"><button class="btn btn-sm" data-page="${page - 1}" ${page ? "" : "disabled"}>${ico("left", 16)} Trước</button>
  <span class="small mute">Trang ${page + 1}/${Math.ceil(n / per)} · ${n} ${unit}</span>
  <button class="btn btn-sm" data-page="${page + 1}" ${(page + 1) * per < n ? "" : "disabled"}>Sau ${ico("right", 16)}</button></div>`;
const viewSeg = (id, cur) => `<div class="seg" id="${id}" role="group" aria-label="Kiểu xem">${[["table", "Bảng"], ["cards", "Thẻ"]].map(([k, n]) =>
  `<button data-view="${k}" class="${cur === k ? "on" : ""}" aria-pressed="${cur === k}">${n}</button>`).join("")}</div>`;
async function renderWordbook() {
  const P = "phat-am/so-tu";
  view().innerHTML = `<div class="page">${subTabs(P)}${pageHead("Sổ từ phát âm")}${skeleton(3)}</div>`;
  const [{ words: ws, today }, h] = await Promise.all([api("/api/wordbook"), api("/api/home")]);
  if (curPath() !== P) return;
  const left = quotaLeft(h).w, due = ws.filter(w => w.due);
  const head = pageHead("Sổ từ phát âm", "Từ nào Azure chấm sai khi anh nói tự ghi vào đây. Luyện đến khi đúng thì thôi.",
    `<button class="btn btn-primary" id="wbGo" ${due.length ? "" : "disabled"}>${ico("mic", 18)} ${left ? `Luyện ${left} từ hôm nay` : due.length ? "Luyện thêm 10 từ" : "Không còn từ cần luyện"}</button>`);
  if (!ws.length) {
    view().innerHTML = `<div class="page">${subTabs(P)}${head}<div class="card">${empty("target", "Sổ từ đang trống",
      "Luyện một buổi Phỏng vấn, Giao tiếp hoặc Nhại giọng. Từ nào Azure chấm dưới 70 sẽ tự ghi vào đây.", `<a class="btn btn-primary" href="#/phong-van">Luyện phỏng vấn</a>`)}</div></div>`;
    return;
  }
  const phs = {};
  for (const w of ws) for (const p of w.phonemes) { phs[p.ipa] = `/${p.ipa}/`; if (p.final) phs[p.ipa + "|cuối"] = `/${p.ipa}/ ở cuối từ`; }
  const sel = (k, label, o) => `<select id="w-${k}" aria-label="${label}" title="${label}">${opts(o, WB[k])}</select>`;
  const vmode = store.get("wbView", "table");
  view().innerHTML = `<div class="page">${subTabs(P)}${head}
    <div class="card tight"><p class="small mute" style="margin:0 0 10px" title="Đạt một lượt = đọc từ đơn và đọc từ trong câu đều từ 85 (đọc câu trước mà đạt thì tính luôn). Đạt 3 lượt liên tiếp, ở ít nhất 2 ngày khác nhau là Đã đúng. Nói sai lại khi luyện nói thì tự mở lại Cần luyện.">
        Hôm nay ${left ? `còn <b>${left}/${Quota.words}</b> từ` : `<b class="c-ok">xong hạn mức ${Quota.words} từ</b>`} · sổ có ${ws.length} từ: ${due.length} cần luyện, ${ws.filter(w => w.status === "mastered").length} đã đúng
        <span aria-hidden="true">ⓘ</span></p>
      <div class="filters">
        <input id="w-q" class="grow" placeholder="Tìm từ, nghĩa..." value="${esc(WB.q)}" aria-label="Tìm">
        ${sel("status", "Trạng thái", { "": "Mọi trạng thái", due: "Cần luyện hôm nay", learning: "Cần luyện", near: "Gần đạt", mastered: "Đã đúng" })}
        ${sel("sort", "Sắp xếp", { errors: "Sai nhiều nhất", recent: "Mới ghi gần đây", score: "Điểm gần đây thấp nhất" })}
        <button class="btn btn-sm" id="wMore" aria-expanded="false">Lọc thêm<span id="wMoreN"></span></button>
        ${viewSeg("wView", vmode)}
      </div>
      <div class="filters hidden" id="wMoreRow">
        ${sel("date", "Ngày ghi vào sổ", { "": "Mọi ngày ghi vào sổ", today: "Ghi hôm nay", week: "Ghi tuần này", day: "Ghi vào ngày..." })}
        <input type="date" id="w-day" class="hidden" value="${esc(WB.day)}" aria-label="Ngày">
        ${sel("ph", "Âm sai", { "": "Mọi âm sai", ...Object.fromEntries(Object.entries(phs).sort()) })}
      </div>
    </div><div id="wList"></div></div>`;
  const monday = new Date(today); monday.setDate(monday.getDate() - (monday.getDay() + 6) % 7);
  const weekStart = monday.toISOString().slice(0, 10);
  const draw = (keepPage = false) => {
    for (const k of ["q", "date", "day", "ph", "status", "sort"]) WB[k] = $("#w-" + k).value;
    if (!keepPage) WB.page = 0;
    const nMore = !!WB.date + !!WB.ph;
    $("#w-day").classList.toggle("hidden", WB.date !== "day");
    $("#wMoreRow").classList.toggle("hidden", !WB.more && !nMore);
    $("#wMore").setAttribute("aria-expanded", String(WB.more || !!nMore));
    $("#wMoreN").textContent = nMore ? ` (${nMore})` : "";
    const d0 = w => w.created.slice(0, 10), [ph, fin] = WB.ph.split("|"), q = WB.q.trim().toLowerCase();
    const list = ws.filter(w => (WB.date === "today" ? d0(w) === today : WB.date === "week" ? d0(w) >= weekStart : WB.date === "day" ? !WB.day || d0(w) === WB.day : true)
      && (!ph || w.phonemes.some(p => p.ipa === ph && (!fin || p.final)))
      && (!WB.status || (WB.status === "due" ? w.due : w.status === WB.status))
      && (!q || [w.word, w.meaning_vi].join(" ").toLowerCase().includes(q)))
      .sort(WB.sort === "recent" ? (a, b) => b.created.localeCompare(a.created) : WB.sort === "score" ? (a, b) => (a.best_recent ?? -1) - (b.best_recent ?? -1)
        : (a, b) => b.n_errors - a.n_errors || a.word.localeCompare(b.word));
    WB.page = Math.min(WB.page, Math.max(0, Math.ceil(list.length / WB_PAGE) - 1));
    const shown = list.slice(WB.page * WB_PAGE, (WB.page + 1) * WB_PAGE);
    const stChip = w => { const [st, sc] = WST[w.status] || WST.learning; return `<span class="chip ${sc}">${st}</span>`; };
    const practice = w => `<button class="btn btn-sm" data-practice-word="${w.id}" title="Luyện từ này, rồi các từ cần luyện khác">${ico("mic", 14)} Luyện</button>`;
    const row = w => `<tr data-wid="${w.id}"><td><b class="wb-word">${esc(w.word)}</b></td><td class="mute">${esc(w.ipa || "")}</td>
      <td class="wb-mean" title="${esc(w.meaning_vi || "")}">${w.meaning_vi ? esc(w.meaning_vi) : `<span class="mute">${w.ipa ? "" : "đang tra..."}</span>`}</td>
      <td class="num">${w.n_errors}</td><td class="num c-${cls(w.best_recent)}">${w.best_recent == null ? `<span class="mute">–</span>` : fmt(w.best_recent)}</td>
      <td>${stChip(w)}</td><td class="nowrap"><button class="btn btn-sm icon-btn" data-tts="${esc(w.word)}" aria-label="Nghe ${esc(w.word)}" title="Nghe mẫu">${ico("speaker", 16)}</button>${practice(w)}</td></tr>`;
    const card = w => {
      const said = w.said[0];
      return `<div class="tile" data-wid="${w.id}" data-practice-word="${w.id}" title="Bấm để luyện từ này"><div class="row" style="gap:8px">
          <h3 style="margin:0;font-size:22px">${esc(w.word)}</h3><span class="mute">${esc(w.ipa || "")}</span><span class="spacer"></span>
          <button class="btn btn-sm" data-tts="${esc(w.word)}" title="Nghe mẫu">${ico("speaker", 16)}</button></div>
        <p>${w.meaning_vi ? esc(w.meaning_vi) : w.ipa ? "" : "Claude đang tra phiên âm, nghĩa..."}</p>
        <div class="row" style="gap:6px;margin-top:10px">${stChip(w)}<span class="chip">sai ${w.n_errors} lần</span>
          <span class="chip ${cls(w.best_recent)}">${w.best_recent == null ? "chưa luyện" : "cao nhất gần đây " + fmt(w.best_recent)}</span>
          ${w.phonemes.slice(0, 3).map(p => `<span class="chip">/${esc(p.ipa)}/${p.final ? " cuối" : ""}</span>`).join("")}</div>
        ${said ? `<div class="row" style="margin-top:10px;gap:6px;flex-wrap:nowrap"><span class="small" style="flex:1">“${esc(said.text)}”</span>
          ${said.turn_id ? `<button class="btn btn-sm" data-rec="${said.turn_id}" title="Nghe lại giọng anh lúc đọc sai">${ico("play", 14)}</button>` : ""}</div>` : ""}</div>`;
    };
    const vm = store.get("wbView", "table");
    $("#wList").innerHTML = !list.length ? `<div class="card">${empty("target", "Không có từ nào khớp bộ lọc", "Thử bỏ bớt điều kiện lọc.")}</div>`
      : (vm === "table" ? `<div class="card tight"><table class="compact"><tr><th>Từ</th><th>IPA</th><th>Nghĩa</th><th class="num">Lần sai</th><th class="num">Cao nhất</th><th>Trạng thái</th><th></th></tr>
          ${shown.map(row).join("")}</table></div>`
        : `<div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(320px,1fr))">${shown.map(card).join("")}</div>`) + pager(WB.page, list.length, WB_PAGE, "từ");
  };
  $$("#view select, #view input").forEach(el => el.oninput = () => draw());
  $("#wMore").onclick = () => { WB.more = !WB.more; draw(true); };
  $("#wView").onclick = e => {
    const b = e.target.closest("[data-view]"); if (!b) return;
    store.set("wbView", b.dataset.view);
    $$("#wView button").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
    draw(true);
  };
  $("#wList").onclick = e => {
    const pg = e.target.closest("[data-page]");
    if (pg) { WB.page = +pg.dataset.page; draw(true); $("#wList").scrollIntoView({ block: "start" }); return; }
    const t = e.target.closest("[data-practice-word]");
    if (t && (t.tagName === "BUTTON" || !e.target.closest("button")))
      startWordbook({ word_ids: [+t.dataset.practiceWord], count: Math.max(left, 10) }).catch(err => toast(err.message, "error"));
  };
  $("#wbGo").onclick = () => startWordbook({ count: left || 10 }).catch(e => toast(e.message, "error"));
  draw(true);
}

// Buổi luyện từ: chạy trong màn luyện chung. Mỗi từ là một màn với 2 bước, bước k của từ w là câu 2w+k
// (server lưu từng bước là một câu: wb[2w] từ đơn, wb[2w+1] trong câu). Đạt bước 1 thì tự sang bước 2, xong bước 2 thì tự sang từ sau.
const wbItem = (i = S.idx) => S.sess.settings.wb?.[i];
const isWB = () => !!S.sess?.settings.wb;
const wbN = () => S.items.length >> 1;
const wbW = (i = S.idx) => i >> 1;
const wbPassed = q => (S.turns[q] || []).some(t => t.claude?.passed);
const wbStepDone = q => wbPassed(q) || (q % 2 === 0 && wbPassed(q + 1));  // đọc câu trước mà đạt thì tính luôn từ đơn
const wbLand = w => wbStepDone(2 * w) ? 2 * w + 1 : 2 * w;  // mở một từ: vào bước đầu tiên chưa đạt
const wbSteps = i => [0, 1].map(k => {
  const q = (i & ~1) + k, done = wbStepDone(q);
  return `<button class="chip ${q === i ? "on" : done ? "ok" : ""}" data-step="${q}" ${q === i ? `aria-current="step"` : ""}>${done ? "✓ " : ""}Bước ${k + 1} · ${k ? "Đọc trong câu" : "Đọc từ đơn"}</button>`;
}).join(`<span class="mute" aria-hidden="true">›</span>`);
function wbAuto(q, t) {  // chấm xong: đạt thì tự chuyển bước / sang từ sau, chờ 1,6 giây cho anh kịp thấy điểm
  if (!t.claude?.passed) return;
  const w = wbW(q), lastW = w >= wbN() - 1, step2 = q % 2 === 0 && !wbPassed(q + 1) ? q + 1 : null;
  S.autoMsg = step2 != null ? `Đạt ${fmt(t.claude.score)}! Sang bước 2: đọc trong câu...` : lastW ? "Xong từ cuối, đang tổng kết buổi..." : `Xong từ “${t.claude.word}”! Sang từ tiếp theo...`;
  renderDock();
  clearTimeout(S.autoT);
  S.autoT = setTimeout(() => {
    if (!S.autoMsg || !$("#runRoot") || S.idx !== q || Rec.active || S.phase) return;
    S.autoMsg = null;
    if (step2 != null) goTo(step2); else if (lastW) finishSession(); else goTo(wbLand(w + 1));
  }, 1600);
}
const markWord = (text, word) => esc(text).replace(new RegExp(`\\b(${word.replace(/[^\w']/g, "")})\\b`, "gi"), "<mark>$1</mark>");
function wbHint(it) {
  const inf = S.sess.settings.info[it.word_id] || {};
  if (it.kind === "sent") return `<p class="mute" style="margin:8px 0 0">Chú ý từ <b>${esc(it.word)}</b> ${esc(inf.ipa || "")}: nhiều lỗi chỉ lộ ra khi nối âm trong câu.</p>`;
  const syl = inf.syllables || [];
  return `<div class="row" style="gap:12px;margin-top:6px;justify-content:center"><b style="font-size:24px">${esc(inf.ipa || "")}</b>${inf.meaning_vi ? `<span class="mute">${esc(inf.meaning_vi)}</span>` : ""}</div>
    ${syl.length > 1 ? `<div class="row" style="margin-top:10px;gap:6px;justify-content:center"><span class="small mute">Nghe từng âm tiết:</span>${syl.map(s =>
      `<button class="chip" data-tts="${esc(s.text)}" data-ipa="${esc(s.ipa)}" data-speed="0.7">${esc(s.text)} <span class="mute">/${esc(s.ipa)}/</span></button>`).join("")}</div>` : ""}
    ${inf.tip_vi ? `<div class="alert info" style="margin-bottom:0">${esc(inf.tip_vi)}</div>` : ""}
    ${inf.bad?.length ? `<p class="small mute" style="margin:8px 0 0">Âm anh hay sai ở từ này: ${inf.bad.map(x => "<b>/" + esc(x) + "/</b>").join(" ")}</p>` : ""}`;
}
function wbBlock(t) {
  const c = t.claude, phs = c.phonemes || [];
  const head = `<div class="block-head">${ico("target")}<h3>${c.wb === "word" ? "Từ đơn" : "Từ trong câu"}: ${esc(c.word)}</h3></div>`;
  const notes = phs.filter(p => (p.score ?? 100) < 60).map(p => `<li><b>/${esc(p.ipa)}/</b> ${fmt(p.score)} điểm: ${p.heard
    ? `anh đọc giống <b>/${esc(p.heard)}/</b>, cần đọc <b>/${esc(p.ipa)}/</b>` : "đọc chưa rõ âm này"}</li>`);
  const s = c.srs;
  const st = c.wb === "word" ? (c.passed ? `<b>Đạt</b> (từ 85). Tự chuyển sang bước 2: đọc từ này trong câu.` : "Chưa đạt (cần từ 85). Nghe mẫu rồi bấm <kbd>R</kbd> đọc lại.")
    : c.need_word ? "Chưa đạt (cần từ 85), lượt này chưa tính. Đọc lại câu, hoặc bấm Bước 1 luyện từ đơn trước."
    : !s ? "Lần đọc lại trong buổi không đổi trạng thái của từ (mỗi buổi tính một lượt)."
    : s.status === "mastered" ? "<b>Đã đúng!</b> Từ này ra khỏi danh sách cần luyện. Nói sai lại thì sẽ tự mở lại."
    : c.passed ? `<b>Đạt lượt này</b>: ${s.streak}/3 lượt liên tiếp${s.streak >= 3 ? ", cần đạt thêm một lượt vào ngày khác" : ""}.`
    : "Chưa đạt: chuỗi đạt về 0. Bấm <kbd>R</kbd> đọc lại cho quen, hoặc <kbd>→</kbd> sang từ sau.";
  return head + `<div class="score-line">${ring(c.score)}<div>${phs.length ? `<div class="words" style="font-size:22px">${phs.map(p =>
      `<span class="w ${cls(p.score)}" data-tip="${esc(`/${p.ipa}/ ${fmt(p.score)} điểm` + (p.heard ? `\nNghe giống /${p.heard}/` : ""))}">${esc(p.ipa)}</span>`).join("")}</div>
      <p class="small mute" style="margin:6px 0 0">Từng âm của từ (IPA), rê chuột xem điểm</p>` : `<p class="mute">Azure không nghe thấy từ này.</p>`}</div></div>
    ${notes.length ? `<div class="said"><h4>Âm cần sửa</h4><ul class="tight">${notes.join("")}</ul></div>` : ""}
    <div class="alert ${c.passed ? "info" : "warn"}">${st}</div>`;
}

const PAIRS = [
  { name: "ship / sheep: /ɪ/ ngắn và /iː/ dài", pairs: ["ship sheep", "sit seat", "live leave", "fill feel"],
    sents: ["The sheep is on the ship.", "Please sit in your seat.", "I live here, but I leave at six."] },
  { name: "think / sink: /θ/ và /s/", pairs: ["think sink", "thick sick", "thank sank", "path pass"],
    sents: ["I think the sink is broken.", "Thank you for the thick book.", "Take the path to pass the test."] },
  { name: "three / free: /θr/ và /fr/", pairs: ["three free", "thought fought", "thirst first", "thrill frill"],
    sents: ["Three free tickets for the show.", "I thought they fought about money.", "My first thought was free coffee."] },
  { name: "bad / bed: /æ/ và /e/", pairs: ["bad bed", "man men", "sad said", "pan pen"],
    sents: ["The bad bed is in the back room.", "Ten men ran to the van.", "She said she was sad."] },
  { name: "light / right: /l/ và /r/", pairs: ["light right", "lead read", "long wrong", "glass grass"],
    sents: ["Turn right at the light.", "The long answer was wrong.", "Put the glass on the grass."] },
  { name: "Âm cuối /s/ /t/ /d/ /z/", pairs: ["cats dogs", "worked played", "bus buzz", "price prize", "hat had"],
    sents: ["He likes cats and dogs.", "She worked late and played games.", "What's the price of the prize?"] },
  { name: "Nguyên âm dài, ngắn: full / fool, cut / cart", pairs: ["full fool", "pull pool", "look Luke", "cut cart"],
    sents: ["Pull the boat into the pool.", "The cup is full of cool water.", "Look, Luke cut the cart in half."] },
];
SETUP.pairs = body => {
  body.innerHTML = `<p class="mute" style="margin-top:0">Chọn nhóm âm. Mỗi nhóm: đọc từng cặp từ, rồi đọc câu chứa cặp từ.</p>
    <div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:8px">${PAIRS.map((p, i) => `<label class="check card tight" style="margin:0;box-shadow:none">
      <input type="checkbox" value="${i}"><span><b>${esc(p.name)}</b><br><span class="mute small">${p.pairs.join(" · ")}</span></span></label>`).join("")}</div>
    <div class="row" style="margin-top:16px"><button class="btn btn-primary btn-lg" id="prStart">${ico("mic")} Bắt đầu</button></div>`;
  $("#prStart").onclick = () => {
    const sel = $$("input:checked", body).map(x => PAIRS[+x.value]);
    if (!sel.length) return setupError("Chọn ít nhất một nhóm.");
    startSession("pairs", sel.flatMap(p => [...p.pairs, ...p.sents]), sel.map(p => p.name.split(":")[0]).join(", ")).catch(setupError);
  };
};

// ============================================================ buổi luyện: một câu một màn
// S.turns[q] = mọi lần nói của câu q (lần 1, lần 2...), S.view[q] = id lần đang xem.
// dirty = có lượt nói mới từ lần tổng kết gần nhất (thoát buổi thì tự tổng kết); autoMsg/autoT = đang chờ tự chuyển bước (luyện từ)
const S = { sess: null, items: [], planned: [], idx: 0, turns: {}, fixes: {}, dict: {}, view: {}, followups: {}, phase: null, phaseQ: -1, waitFollow: false,
            dirty: false, autoMsg: null, autoT: 0 };
const isQA = () => !!MODES[S.sess.mode].qa;
const isReview = () => S.sess.mode === "review";
const REVIEW_KINDS = { a: ["Nói lại câu đúng", "Câu anh từng nói sai. Nói lại câu này cho đúng."],
  b: ["Dịch nói", "Nói câu này bằng tiếng Anh."], c: ["Tự đặt câu", "Tự nói một câu mới dùng cấu trúc này, nên nói về công việc của anh."] };
const runBase = () => `${MODES[S.sess.mode].base}/buoi/${S.sess.id}`;
const langScore = t => t.claude_status === "done" ? avg([t.claude.grammar, t.claude.vocab, t.claude.content]) : null;
const turnScore = t => { const l = langScore(t); return l != null && t.pron != null ? 0.5 * t.pron + 0.5 * l : t.pron; };  // giống app.py
function bestTurn(q) {  // lần có điểm cao nhất, dùng tính tổng buổi
  let best = null;
  for (const t of S.turns[q] || []) if (t.status === "ok" && (!best || (turnScore(t) ?? 0) >= (turnScore(best) ?? 0))) best = t;
  return best;
}
function qScore(q) {  // điểm một câu, giống app.py: bài Nghe = trung bình chép chính tả và nói lại
  const b = bestTurn(q), p = b ? turnScore(b) : null;
  return S.sess.mode === "listen" ? avg([S.dict[q]?.claude.score, p]) : p;
}
const isListen = () => S.sess.mode === "listen";
const viewedTurn = q => { const ts = S.turns[q] || []; return ts.find(t => t.id === S.view[q]) || ts[ts.length - 1] || null; };

function loadSession(s) {
  S.sess = { id: s.id, mode: s.mode, topic: s.topic || "", settings: s.settings || {}, report: s.report || null, grammar_top: s.grammar_top || [] };
  S.items = [...s.items]; S.planned = s.items; S.turns = {}; S.fixes = {}; S.dict = {}; S.view = {}; S.followups = {}; S.phase = null; S.dirty = false; S.autoMsg = null;
  for (const t of s.turns || []) {
    if (t.status === "dict") S.dict[t.q_idx] = t;
    else if (t.claude?.fix_of) (S.fixes[t.claude.fix_of] ||= []).push(t);  // lần nói lại câu đã sửa, không tính vào điểm buổi
    else (S.turns[t.q_idx] ||= []).push(t);
    if (t.prompt) S.items[t.q_idx] = t.prompt;
  }
  for (const t of s.turns || []) if (t.claude_status === "pending") pollTurn(t);
}
async function startSession(mode, items, topic, settings = {}) {
  const { id } = await api("/api/sessions", { method: "POST", json: { mode, items, topic, settings } });
  leaveRun();  // bắt đầu buổi mới từ trang tổng kết: buổi cũ có lượt mới thì tổng kết luôn
  loadSession({ id, mode, topic, settings, items, turns: [] });
  notePage(`${runBase()}/1`);
  setHash(`${runBase()}/1`, true);
  renderRun();
  goTo(0, true);
}
async function openRun(id, sub) {
  if (S.sess?.id !== id) {
    leaveRun();
    view().innerHTML = `<div class="run">${skeleton(2)}${skeleton(3)}</div>`;
    try { loadSession(await api("/api/sessions/" + id)); }
    catch (e) { view().innerHTML = `<div class="page"><div class="alert error">${esc(e.message)}</div></div>`; return; }
  }
  if (sub === "tong-ket") {
    stopRun();
    return (!S.sess.report || S.dirty) && (Object.keys(S.turns).length || Object.keys(S.dict).length) ? finishSession(false) : renderSummary();
  }
  if (!$("#runRoot")) renderRun();
  goTo(Math.max(0, (+sub || 1) - 1));
}
const backBtn = id => `<button class="btn btn-sm run-back" id="${id}" data-tip="Quay lại (Esc)">${ico("left", 16)}${esc(pageLabel(backTarget()))}</button>`;

function renderRun() {
  const m = MODES[S.sess.mode], wb = isWB();
  view().innerHTML = `<div class="run" id="runRoot">
    <div class="run-top">
      <div class="row">${backBtn("runBack")}<span class="run-title" title="${esc(m.name + (S.sess.topic ? " · " + S.sess.topic : ""))}">${ico(m.icon, 16)} ${esc(m.name)}${S.sess.topic ? ` <span class="mute">· ${esc(S.sess.topic)}</span>` : ""}</span><span class="spacer"></span>
        <span class="run-count" id="runCount"></span>
        <button class="btn btn-ghost btn-sm icon-btn" id="runKeys" aria-label="Phím tắt" data-tip="Space: nói / dừng · ← →: ${wb ? "đổi từ" : "đổi câu"} · R: nói lại · Esc: thoát">?</button></div>
      <div class="bar"><i id="runBar"></i></div>
      <div class="dots" id="dots" role="tablist" aria-label="${wb ? "Các từ" : "Các câu"}"></div>
    </div>
    <div class="card q-card">
      <div class="steps${wb ? "" : " hidden"}" id="qSteps"></div>
      <div class="xs mute" id="qLabel" style="text-transform:uppercase;letter-spacing:.6px;font-weight:700">${isQA() ? "Câu hỏi" : "Đọc theo câu mẫu"}</div>
      <div class="q-text" id="qText"></div>
      <div id="qHint"></div>
      <div class="q-actions${isReview() ? " hidden" : ""}">
        <button class="btn btn-sm" id="qListen">${ico("speaker", 16)} Nghe</button>
        <button class="btn btn-sm" id="qSlow">${ico("speaker", 16)} Nghe chậm 0.7x</button>
      </div>
    </div>
    <div id="result" class="result"></div>
  </div>
  <div class="dock" id="dock"><div class="dock-in">
    <div class="dock-left">
      <button class="btn" id="dPrev" aria-label="Câu trước" data-tip="Câu trước (←)">${ico("left", 18)}<span class="lbl">Câu trước</span></button>
      <button class="btn" id="dAgain" aria-label="Nói lại" data-tip="Nói lại (R)">${ico("redo", 18)}<span class="lbl">Nói lại</span></button>
      <div class="dock-state" id="dockState" aria-live="polite"></div>
    </div>
    <button class="mic" id="dMic" aria-label="Bắt đầu nói">${ico("mic", 28)}</button>
    <div class="dock-right">
      <button class="btn" id="dMine" aria-label="Nghe lại tôi nói" data-tip="Nghe lại tôi nói">${ico("play", 16)}<span class="lbl">Nghe lại tôi nói</span></button>
      <button class="btn" id="dNext" aria-label="Câu sau" data-tip="Câu sau (→)"><span class="lbl">Câu sau</span>${ico("right", 18)}</button>
      <button class="btn btn-ghost" id="dEnd" aria-label="Kết thúc buổi" data-tip="Kết thúc buổi">${ico("flag", 18)}<span class="lbl">Kết thúc buổi</span></button>
    </div>
  </div></div>`;
  if (wb) {  // buổi luyện từ: thanh dưới là Từ trước, Đọc lại, mic, Nghe mẫu, Từ sau
    $("#qListen").innerHTML = `${ico("speaker", 16)} Nghe mẫu`;
    $("#dAgain .lbl").textContent = "Đọc lại"; $("#dAgain").dataset.tip = "Đọc lại (R)"; $("#dAgain").setAttribute("aria-label", "Đọc lại");
    $("#dPrev .lbl").textContent = "Từ trước"; $("#dPrev").dataset.tip = "Từ trước (←)"; $("#dPrev").setAttribute("aria-label", "Từ trước");
    $("#dMine").innerHTML = `${ico("speaker", 16)}<span class="lbl">Nghe mẫu</span>`; $("#dMine").dataset.tip = "Nghe mẫu"; $("#dMine").setAttribute("aria-label", "Nghe mẫu");
    $("#qSteps").onclick = e => { const b = e.target.closest("[data-step]"); if (b) goTo(+b.dataset.step); };
  }
  $("#runBack").onclick = exitRun;
  $("#qListen").onclick = () => playTTS(S.items[S.idx]);
  $("#qSlow").onclick = () => playTTS(S.items[S.idx], "0.7");
  $("#dPrev").onclick = goPrev;
  $("#dNext").onclick = goNext;
  $("#dAgain").onclick = () => { if (!Rec.active) doRecord(); };
  $("#dMic").onclick = doRecord;
  $("#dMine").onclick = () => { if (wb) return playTTS(S.items[S.idx]); const t = viewedTurn(S.idx); if (t?.wav) Player.play("/api/recording/" + t.id); };
  $("#dEnd").onclick = finishSession;
  $("#runKeys").onclick = () => toast(`Phím tắt khi luyện: Space nói / dừng · ← → ${wb ? "từ" : "câu"} trước / sau · R nói lại · Esc quay lại trang trước.`);
  $("#dots").onclick = e => { const d = e.target.closest(".dot"); if (d) goTo(+d.dataset.q); };
  $("#qHint").onclick = e => { const x = e.target.closest(".sent[data-q]"); if (x) goTo(+x.dataset.q); else if (e.target.closest("#dictCheck")) checkDict(); };
  $("#result").onclick = e => {
    const b = e.target.closest("[data-att],[data-retry],[data-fix]");
    if (!b) return;
    if (b.dataset.att) { S.view[S.idx] = +b.dataset.att; renderResult(); renderDock(); }
    else if (b.dataset.fix) recordTurn(+b.dataset.fix);
    else retryClaude(+b.dataset.retry);
  };
}

function goTo(i, auto = false) {
  if (Rec.active || !S.sess || i < 0 || i >= S.items.length) return;
  S.idx = i; S.autoMsg = null;
  setHash(`${runBase()}/${i + 1}`);
  const text = S.items[i];
  $("#qText").textContent = text;
  $("#qText").className = "q-text" + (text.length > 220 ? " long" : text.length > 90 ? " mid" : "");
  $("#runCount").textContent = `Câu ${i + 1}/${S.items.length}`;
  if (isReview()) {
    const it = S.sess.settings.review[i], [label, how] = REVIEW_KINDS[it.kind];
    $("#qLabel").textContent = label;
    $("#qHint").innerHTML = `<p class="mute" style="margin:8px 0 0">${how}${it.kind === "c" ? "" : ` Cấu trúc: <b>${esc(it.pattern)}</b>`}</p>`;
  }
  if (S.sess.mode === "read") $("#qLabel").textContent = "Đọc to câu này";
  if (isListen()) renderDict();
  const wi = wbItem(i);
  if (wi) {
    $("#runCount").textContent = `Từ ${wbW(i) + 1}/${wbN()}`;
    $("#qLabel").textContent = wi.kind === "word" ? "Bước 1: đọc từ đơn" : "Bước 2: đọc từ trong câu";
    if (wi.kind === "word") $("#qText").style.fontSize = "56px";
    else { $("#qText").style.fontSize = ""; $("#qText").innerHTML = markWord(text, wi.word); }
    $("#qHint").innerHTML = wbHint(wi);
  }
  renderDots(); renderResult(); renderDock();
  if (auto && !isReview() && S.sess.mode !== "read" && !(S.turns[i] || []).length && !S.dict[i])  // câu mới: đọc câu hỏi xong mới thu, tránh thu tiếng loa
    playTTS(text).then(ok => { if (!isListen() && ok && S.idx === i && $("#runRoot") && !Rec.active && !S.phase) setTimeout(doRecord, 250); });
}

// Bài Nghe: chưa kiểm tra thì giấu câu, hiện ô gõ; kiểm tra rồi thì hiện câu gốc và từng từ đúng / sai / thiếu.
function renderDict() {
  const d = S.dict[S.idx];
  $("#qLabel").textContent = "Nghe và chép lại";
  if (!d) {
    $("#qText").innerHTML = `<span class="mute">Câu ${S.idx + 1}: bấm Nghe, gõ lại câu nghe được</span>`;
    $("#qHint").innerHTML = `<div class="row" style="max-width:820px;margin:0 auto"><input id="dictIn" class="grow" placeholder="Gõ câu anh nghe được rồi bấm Enter" autocomplete="off" spellcheck="false">
      <button class="btn btn-primary" id="dictCheck">${ico("check", 16)} Kiểm tra</button></div>`;
    $("#dictIn").onkeydown = e => { if (e.key === "Enter") checkDict(); };
    return;
  }
  const c = d.claude, cl = { ok: "ok", wrong: "bad", miss: "Omission", extra: "Insertion" };
  const tip = x => ({ ok: "Đúng", wrong: `Anh gõ: ${x.typed}`, miss: "Anh gõ thiếu từ này", extra: "Anh gõ thừa" }[x.t]);
  $("#qHint").innerHTML = `<div class="said" style="text-align:left;max-width:820px;margin:12px auto 0"><h4>Anh gõ: ${esc(d.recognized_text)}</h4>
    <div class="score-line">${ring(c.score)}<div><div class="words">${c.words.map(x => `<span class="w ${cl[x.t]}" data-tip="${esc(tip(x))}">${esc(x.w)}</span>`).join(" ")}</div>
    <p class="small mute" style="margin:6px 0 0">Đúng ${c.correct}/${c.total} từ · đỏ = gõ sai (rê chuột xem anh gõ gì) · gạch ngang = thiếu · viền đứt = thừa</p></div></div>
    <p class="mute" style="margin:10px 0 0">Giờ bấm mic (hoặc <kbd>Space</kbd>) nói lại câu này để chấm phát âm.</p></div>`;
}
async function checkDict() {
  const inp = $("#dictIn"), q = S.idx, sessId = S.sess.id;
  if (!inp || !inp.value.trim()) return toast("Anh gõ câu nghe được trước đã.", "warn");
  $("#dictCheck").disabled = true;
  try {
    const t = await api("/api/dictation", { method: "POST", json: { session_id: sessId, q_idx: q, typed: inp.value } });
    if (S.sess?.id !== sessId) return;
    S.dict[q] = t; S.dirty = true;
    if (S.idx === q && $("#runRoot")) { $("#qText").textContent = S.items[q]; renderDict(); renderDots(); renderResult(); renderDock(); }
  } catch (e) { toast(e.message, "error"); if ($("#dictCheck")) $("#dictCheck").disabled = false; }
}
const wordSpans = ws => (ws || []).map(w => {
  const et = w.error_type && w.error_type !== "None" ? w.error_type : "";
  const ph = (w.bad_phonemes || []).map(p => `/${p.ipa}/ ${Math.round(p.score)}`).join(", ");
  const ub = (w.prosody || []).includes("UnexpectedBreak");
  const tip = [`${w.word}: ${fmt(w.accuracy)} điểm`, et === "Omission" ? "Bỏ sót từ này" : et === "Insertion" ? "Nói thêm, không có trong câu mẫu" : et === "Mispronunciation" ? "Phát âm sai" : "",
    ph ? "Âm sai: " + ph : "", ub ? `Ngắt sai chỗ trước từ này (${w.pause} giây)` : ""].filter(Boolean).join("\n");
  return `<span class="w ${et === "Omission" || et === "Insertion" ? et : cls(w.accuracy)}${ub ? " ub" : ""}" data-tip="${esc(tip)}">${esc(w.word)}</span>`;
}).join(" ");
// Bài Đọc to: cả đoạn, câu đã đọc tô theo lần đọc tốt nhất, câu đang đọc có khung
const passageHtml = (cur = S.idx) => `<div class="passage">${S.items.map((s, q) => { const b = bestTurn(q);
  return `<span class="sent${q === cur ? " cur" : ""}" data-q="${q}" title="Câu ${q + 1}">${b ? wordSpans(b.azure.words) : esc(s)}</span>`; }).join(" ")}</div>`;

function renderDots() {
  if (S.sess.mode === "read" && $("#qHint")) $("#qHint").innerHTML = passageHtml();
  if (isWB()) {  // một chấm mỗi từ: xanh = xong 2 bước, vàng = xong bước 1, đỏ = đọc câu chưa đạt
    $("#qSteps").innerHTML = wbSteps(S.idx);
    const N = wbN();
    $("#runBar").style.width = (Array.from({ length: N }, (_, w) => wbPassed(2 * w + 1)).filter(Boolean).length * 100 / N) + "%";
    $("#dots").innerHTML = Array.from({ length: N }, (_, w) => {
      const done = wbPassed(2 * w + 1), half = wbStepDone(2 * w), tried = (S.turns[2 * w + 1] || []).length;
      const c = done ? "ok" : tried ? "bad" : half ? "mid" : "", tip = `Từ ${w + 1}: ${S.sess.settings.wb[2 * w].word}` + (done ? " · xong" : half ? " · xong bước 1" : "");
      return `<button class="dot ${c}${w === wbW() ? " cur" : ""}" data-q="${wbLand(w)}" title="${esc(tip)}" aria-label="${esc(tip)}" role="tab" aria-selected="${w === wbW()}">${w + 1}</button>`;
    }).join("");
    return;
  }
  const done = S.items.filter((_, q) => (S.turns[q] || []).length || S.dict[q]).length;
  $("#runBar").style.width = (done * 100 / S.items.length) + "%";
  $("#dots").innerHTML = S.items.map((_, q) => {
    const ts = S.turns[q] || [], sc = qScore(q);
    const tip = `Câu ${q + 1}` + (sc != null ? ` · ${fmt(sc)} điểm` : ts.length ? " · quá ngắn" : " · chưa nói") + (ts.length > 1 ? ` (${ts.length} lần)` : "");
    return `<button class="dot ${sc != null ? cls(sc) : ts.length ? "short" : ""}${q === S.idx ? " cur" : ""}" data-q="${q}" title="${tip}" aria-label="${tip}" role="tab" aria-selected="${q === S.idx}">${q + 1}</button>`;
  }).join("");
}

function renderResult() {
  const box = $("#result"), ts = S.turns[S.idx] || [];
  const mine = S.phase && S.phaseQ === S.idx;  // đang thu/chấm đúng câu đang xem
  box.classList.toggle("dim", !!mine);
  if (!ts.length) {
    box.innerHTML = mine ? "" : isListen() && !S.dict[S.idx] ? "" : `<div class="card">${empty("mic", isListen() ? "Chưa nói lại câu này" : isWB() ? "Chưa đọc bước này" : "Chưa trả lời câu này", `Bấm nút mic ở dưới hoặc phím <kbd>Space</kbd> để nói. Im khoảng ${S.sess.settings.whole ? 4 : 2} giây là tự dừng.`)}</div>`;
    return;
  }
  const t = viewedTurn(S.idx), best = bestTurn(S.idx);
  const tabs = ts.length > 1 ? `<div class="attempts"><span class="small mute">Các lần nói:</span>${ts.map((x, k) =>
    `<button class="chip ${x.id === t.id ? "on" : ""}" data-att="${x.id}">Lần ${k + 1} · ${x.status === "ok" ? fmt(turnScore(x)) : "ngắn"}${best && x.id === best.id ? " ★" : ""}</button>`).join("")}
    <span class="xs mute">★ lần cao nhất, dùng tính điểm buổi</span></div>` : "";
  box.innerHTML = tabs + turnHtml(t, { retry: true, review: isReview() && S.sess.settings.review[S.idx] });
}

function renderDock() {
  if (!$("#dock")) return;
  const wb = isWB(), ts = S.turns[S.idx] || [], t = viewedTurn(S.idx), rec = S.phase === "rec";
  const last = wb ? wbW() >= wbN() - 1 : S.idx >= S.items.length - 1;
  $("#dPrev").disabled = rec || (wb ? wbW() === 0 : S.idx === 0);
  $("#dAgain").disabled = rec || !!S.phase || !ts.length;
  $("#dMine").disabled = rec || (!wb && !t?.wav);
  $("#dNext").disabled = rec || S.waitFollow;
  const nextLbl = last ? "Tổng kết" : wb ? "Từ sau" : "Câu sau";
  $("#dNext").innerHTML = `<span class="lbl">${nextLbl}</span>${ico(last ? "check" : "right", 18)}`;
  $("#dNext").dataset.tip = last ? "Xem tổng kết buổi (→)" : nextLbl + " (→)";
  $("#dNext").setAttribute("aria-label", nextLbl);
  $("#dEnd").disabled = rec;
  const mic = $("#dMic");
  mic.classList.toggle("rec", rec);
  mic.disabled = S.phase === "azure" || (isListen() && !S.dict[S.idx]);  // bài Nghe: chép xong mới nói lại
  mic.innerHTML = ico(rec ? "stop" : "mic", rec ? 22 : 28);
  mic.setAttribute("aria-label", rec ? "Dừng nói" : "Bắt đầu nói");
  const st = $("#dockState");
  const setState = (html, tip) => { st.innerHTML = html; st.title = tip || st.textContent.trim(); };
  if (rec) {
    if (!$("#wave")) setState(`<span class="wave" id="wave">${"<i></i>".repeat(16)}</span><span class="timer" id="timer">0,0 s</span>
      <span class="txt">Đang nghe, im ${S.sess.settings.whole ? 4 : 2} giây là tự dừng</span>`, `Đang nghe. Im ${S.sess.settings.whole ? 4 : 2} giây là tự dừng, hoặc bấm mic để dừng.`);
  } else if (S.phase === "azure") setState(`<span class="spin"></span><span class="txt">Đang chấm phát âm (Azure)...</span>`);
  else if (S.waitFollow) setState(`<span class="spin"></span><span class="txt">Claude đang viết câu nối tiếp...</span>`);
  else if (S.autoMsg) setState(`<span class="spin"></span><span class="txt c-ok"><b>${esc(S.autoMsg)}</b></span>`);
  else if (t?.claude_status === "pending") setState(`<span class="spin"></span><span class="txt">Claude đang phân tích...</span>`, "Claude đang phân tích câu trả lời. Anh cứ sang câu tiếp.");
  else if (Player.playing) setState(`${ico("speaker", 16)}<span class="txt">Đang phát...</span>`);
  else if (isListen() && !S.dict[S.idx]) setState(`<span class="txt mute">Gõ câu nghe được rồi Enter</span>`, "Nghe câu, gõ lại vào ô rồi bấm Enter. Kiểm tra xong mới nói lại được.");
  else setState(`<span class="txt mute">${ts.length ? (last ? `${wb ? "Từ" : "Câu"} cuối: bấm Tổng kết` : `→ ${wb ? "từ" : "câu"} sau, R ${wb ? "đọc" : "nói"} lại`) : "Bấm mic hoặc Space để nói"}</span>`);
}

const levels = [];
function onLevel(rms, t) {
  levels.push(levelPct(rms)); if (levels.length > 28) levels.shift();
  const w = $("#wave");
  if (w) [...w.children].forEach((b, k) => b.style.height = (4 + 22 * (levels[k - (28 - levels.length)] || 0)) + "px");
  const tm = $("#timer"); if (tm) tm.textContent = t.toFixed(1).replace(".", ",") + " s";
}

function doRecord() { return recordTurn(null); }
// fixOf = id lượt Claude đã chấm: nói lại CÂU ĐÃ SỬA của lượt đó (Azure chấm theo câu mẫu, không gọi Claude)
async function recordTurn(fixOf) {
  if (Rec.active) { Rec.stopNow = true; return; }
  if (S.phase || !S.sess || (isListen() && !S.dict[S.idx])) return;
  const sessId = S.sess.id, qIdx = S.idx, prompt = S.items[qIdx];
  const whole = !!S.sess.settings.whole;  // đọc cả đoạn: cho ngắt hơi lâu hơn và thu dài hơn
  S.phase = "rec"; S.phaseQ = qIdx; levels.length = 0;
  renderDock(); renderResult();
  let r;
  try {
    r = await Rec.record({ noSpeechSec: isQA() || isReview() ? 20 : 12, silenceStop: whole ? 4 : 2, maxSec: whole ? 300 : 180, onLevel });
  } catch (e) { toast(e.message, "error", 9000); }
  S.phase = null;
  const here = () => S.sess?.id === sessId && $("#runRoot");
  if (!r || r.cancelled) { if (here()) { renderDock(); renderResult(); } return; }
  if (r.rawPeakDb < -35) toast(`Mic thu rất nhỏ (${r.rawPeakDb.toFixed(0)} dBFS, đã tự khuếch đại x${r.gain.toFixed(0)}). Nên tăng Input volume: Settings › System › Sound › Input, kéo lên 80 đến 100%.`, "warn", 9000);
  if (!r.started) {
    toast(`Không nghe thấy tiếng nói trong ${r.secs.toFixed(0)} giây (chưa gửi Azure, không tốn hạn mức). Bấm mic để thử lại.`, "warn");
    if (here()) { renderDock(); renderResult(); }
    return;
  }
  S.phase = "azure"; renderDock(); renderResult();
  const fd = new FormData();
  fd.append("session_id", sessId); fd.append("q_idx", qIdx); fd.append("prompt", prompt);
  fd.append("reference_text", isQA() || isReview() ? "" : prompt);  // bài ôn, câu đã sửa: server tự lấy câu mẫu
  if (fixOf) fd.append("fix_of", fixOf);
  fd.append("audio", r.blob, "rec.wav");
  let turn = null;
  try { turn = await api("/api/assess", { method: "POST", body: fd }); }
  catch (e) { toast(e.message, "error", 9000); }
  if (S.sess?.id === sessId) S.phase = null;
  refreshUsage();
  if (!turn) return;
  const away = !here();
  if (away) autoFinish(sessId);  // anh đã thoát trong lúc chấm: tổng kết lại để tính cả lượt này
  if (S.sess?.id !== sessId) return;
  if (!away) S.dirty = true;
  if (fixOf) {
    (S.fixes[fixOf] ||= []).push(turn);
    if (here()) { renderResult(); renderDock(); revealResult(); }
    return;
  }
  (S.turns[qIdx] ||= []).push(turn);
  S.view[qIdx] = turn.id;  // kết quả mới thay vào chỗ cũ
  if (turn.status === "too_short") toast(`Câu trả lời quá ngắn (dưới ${isReview() ? 3 : 5} từ). Mời anh nói lại đầy đủ hơn.`, "warn");
  else maybeFollowup(qIdx, prompt, turn.recognized_text);
  if (turn.claude_status === "pending") pollTurn(turn);
  if (turn.claude?.srs) refreshBadges();  // vừa tính lượt cho một từ / cấu trúc: cập nhật số còn lại của hạn mức
  if (here()) { renderDots(); renderResult(); renderDock(); revealResult(); if (isWB() && S.idx === qIdx) wbAuto(qIdx, turn); }
}
// Chấm xong: nếu khối kết quả nằm ngoài vùng nhìn thấy (khuất sau thanh dính đáy) thì cuộn mượt tới, không nhảy về đầu trang
function revealResult() {
  const el = $("#result"), top = $(".run-top"), dock = $("#dock");
  if (!el || !top || !dock) return;
  const y = el.getBoundingClientRect().top, minY = top.getBoundingClientRect().bottom, maxY = innerHeight - dock.offsetHeight - 120;
  if (y < minY || y > maxY) scrollBy({ top: y - minY - 8, behavior: "smooth" });
}

function pollTurn(t) {
  const sessId = S.sess.id;
  setTimeout(async () => {
    if (S.sess?.id !== sessId) return;
    let n;
    try { n = await api("/api/turns/" + t.id); } catch { return pollTurn(t); }
    const list = S.turns[n.q_idx] || [], k = list.findIndex(x => x.id === n.id);
    if (k >= 0) list[k] = n;
    if (n.claude_status === "pending") return pollTurn(n);
    if ($("#runRoot")) { renderDots(); if (S.idx === n.q_idx) { renderResult(); renderDock(); } }
  }, 2500);
}
async function retryClaude(tid) {
  try {
    await api(`/api/turns/${tid}/claude`, { method: "POST" });
    const t = viewedTurn(S.idx);
    if (t?.id === tid) { t.claude_status = "pending"; renderResult(); renderDock(); pollTurn(t); }
  } catch (e) { toast(e.message, "error"); }
}

// hỏi nối tiếp (Giao tiếp): Claude viết lại câu kế tiếp dựa trên câu trả lời vừa rồi
function maybeFollowup(qIdx, question, answer) {
  if (S.sess.mode !== "free" || !S.sess.settings.followup || qIdx >= S.items.length - 1 || (S.turns[qIdx + 1] || []).length) return;
  const f = { started: Date.now() };
  f.p = api("/api/followup", { method: "POST", json: { session_id: S.sess.id, question, answer, planned: S.planned[qIdx + 1] } })
    .then(d => { if (S.followups[qIdx + 1] === f) S.items[qIdx + 1] = d.question; })
    .catch(() => {});  // lỗi thì dùng câu đã sinh sẵn
  S.followups[qIdx + 1] = f;
}
const goPrev = () => goTo(isWB() ? wbLand(wbW() - 1) : S.idx - 1);
async function goNext() {
  if (Rec.active || S.waitFollow) return;
  if (isWB()) return wbW() >= wbN() - 1 ? finishSession() : goTo(wbLand(wbW() + 1));
  if (S.idx >= S.items.length - 1) return finishSession();
  const next = S.idx + 1, f = S.followups[next];
  if (f) {
    const left = 15000 - (Date.now() - f.started);
    if (left > 0) {
      S.waitFollow = true; renderDock();
      await Promise.race([f.p, new Promise(r => setTimeout(r, left))]);
      S.waitFollow = false;
    }
    delete S.followups[next];  // quá 15 giây thì dùng câu sinh sẵn, kết quả về muộn bị bỏ
    if (!$("#runRoot")) return;
  }
  goTo(next, true);
}

// ============================================================ kết quả một lần nói
function wordsHtml(words, qa) {
  const ws = words || [];
  return `<div class="words">${wordSpans(ws)}</div>
  <div class="legend"><span><i style="background:var(--ok)"></i>≥ 80</span><span><i style="background:var(--mid)"></i>60–79</span><span><i style="background:var(--bad)"></i>&lt; 60</span>
    ${qa ? "" : "<span>gạch ngang = bỏ sót</span><span>viền đứt = nói thêm</span>"}${ws.some(w => (w.prosody || []).includes("UnexpectedBreak")) ? "<span>vạch đỏ bên trái = ngắt sai chỗ</span>" : ""}
    <span>Rê chuột vào từ để xem điểm và âm sai</span></div>`;
}
function prosodyWhyHtml(a) {
  const f = a.prosody_feedback, p = (a.sentence || {}).prosody;
  if (!f || p == null) return "";
  const list = ws => ws.slice(0, 6).map(esc).join(", ") + (ws.length > 6 ? "..." : "");
  const why = [];
  if (f.monotone) why.push("<b>Giọng đều đều</b>: cao độ ít lên xuống. Nhấn từ khoá (tên riêng, con số, động từ chính) bằng cách nói cao hơn và dài hơn; hơi lên giọng ở dấu phẩy, xuống giọng ở cuối câu.");
  if (f.unexpected_break.length) why.push(`<b>Ngắt giữa cụm từ</b> trước: ${list(f.unexpected_break)}. Đọc liền cả cụm, chỉ dừng ở dấu câu.`);
  if (f.missing_break.length) why.push(`<b>Không dừng ở dấu câu</b> quanh: ${list(f.missing_break)}. Dừng khoảng nửa giây ở dấu phẩy, dấu chấm.`);
  if (f.long_pauses.length) why.push(`<b>Im lâu</b> (từ 1 giây) trước: ${list(f.long_pauses)}.`);
  if (f.wpm) why.push(f.wpm < 110 ? `<b>Nói chậm</b>: ${f.wpm} từ/phút (tự nhiên khoảng 130 đến 160).`
    : f.wpm > 180 ? `<b>Nói nhanh</b>: ${f.wpm} từ/phút (tự nhiên khoảng 130 đến 160).` : `Tốc độ ${f.wpm} từ/phút, vừa phải.`);
  if (p < 80 && !f.monotone && !f.unexpected_break.length && !f.missing_break.length)
    why.push("Azure không chỉ ra lỗi ngắt nghỉ hay giọng đều; điểm thấp thường do trọng âm và nhịp đọc đều từng tiếng như tiếng Việt. Nghe mẫu 0.85x rồi nhại đúng chỗ nhấn.");
  return why.length ? `<div class="said small"><h4>${p < 80 ? "Vì sao ngữ điệu thấp" : "Ngữ điệu"}</h4><ul class="tight">${why.map(x => `<li>${x}</li>`).join("")}</ul></div>` : "";
}
function badWordsHtml(words) {
  const bad = (words || []).filter(w => (w.accuracy ?? 100) < 80 && w.error_type !== "Omission" && w.error_type !== "Insertion")
    .sort((a, b) => a.accuracy - b.accuracy).slice(0, 8);
  return bad.length ? `<div class="said small"><h4>Từ cần sửa</h4><div class="row">${bad.map(w => `<button class="chip ${cls(w.accuracy)}" data-tts="${esc(w.word)}" data-speed="0.7" title="Bấm để nghe mẫu chậm">
    ${esc(w.word)} ${fmt(w.accuracy)}${w.bad_phonemes.length ? " · " + w.bad_phonemes.map(p => "/" + esc(p.ipa) + "/").join(" ") : ""}</button>`).join("")}</div></div>` : "";
}
// Câu trả lời mẫu hoàn hảo (Claude viết dựa trên ho-so.md + ý anh nói): nghe, nghe chậm, mở bài Nhại giọng ở tab mới để tập nói theo
function modelAnswerHtml(t, retry) {
  const m = t.claude.model_answer;
  if (!m) return retry ? `<div class="said"><h4>Câu trả lời mẫu</h4><p class="mute small" style="margin:0 0 8px">Lượt này chấm trước khi có câu trả lời mẫu.</p>
    <button class="btn btn-sm" data-retry="${t.id}">${ico("sparkle", 16)} Chấm lại để có câu trả lời mẫu</button></div>` : "";
  return `<div class="said"><h4>Câu trả lời mẫu (bài mẫu tham khảo, không phải đáp án để chấm)</h4><div class="fix"><p>${esc(m)}</p>
      <button class="btn btn-sm" data-tts="${esc(m)}" title="Nghe câu trả lời mẫu">${ico("speaker", 16)}</button><button class="btn btn-sm" data-tts="${esc(m)}" data-speed="0.85" title="Nghe chậm">0.85x</button></div>
    <div class="row" style="margin-top:8px"><button class="btn btn-sm btn-primary" data-practice="${esc(m)}" data-topic="${esc((t.prompt || "").slice(0, 80))}">${ico("mic", 16)} Tập nói câu này</button>
      <span class="mute small">Mở bài Nhại giọng ở tab mới (Azure chấm theo câu mẫu, ngữ pháp mặc định 100, không gọi Claude); buổi này vẫn giữ nguyên.</span></div></div>`;
}
document.addEventListener("click", async e => {  // nút "Tập nói câu này": tạo buổi Nhại giọng từ câu trả lời mẫu, mỗi câu một màn
  const b = e.target.closest("[data-practice]");
  if (!b) return;
  const m = b.dataset.practice;
  if (!m) return;
  const tab = window.open("about:blank", "_blank");  // mở ngay trong lúc bấm để trình duyệt không chặn popup
  try {
    const { id } = await api("/api/sessions", { method: "POST", json: { mode: "shadow", items: splitSentences(m), topic: "Trả lời mẫu · " + (b.dataset.topic || ""), settings: { whole: false } } });
    const url = `${location.pathname}#/${MODES.shadow.base}/buoi/${id}/1`;
    if (tab) tab.location.href = url; else location.hash = url.split("#")[1];
  } catch (err) { if (tab) tab.close(); toast(err.message, "error"); }
});
function claudeBlock(t, retry) {
  const head = `<div class="block-head">${ico("sparkle")}<h3>Ngôn ngữ (Claude)</h3></div>`;
  if (t.status === "too_short") return head + `<p class="mute">Câu quá ngắn nên không gửi Claude chấm.</p>`;
  if (t.claude_status === "pending") return head + `<div class="row mute small"><span class="spin"></span> Claude đang phân tích... anh cứ sang câu tiếp.</div><div class="skel w-80"></div><div class="skel w-60"></div><div class="skel box"></div>`;
  if (t.claude_status !== "done") return head + `<p class="mute">Chưa có nhận xét của Claude.${t.claude && t.claude.error ? " (" + esc(t.claude.error) + ")" : ""} Điểm phát âm vẫn đúng.</p>
    ${retry ? `<button class="btn btn-sm" data-retry="${t.id}">${ico("redo", 16)} Thử lại</button>` : ""}`;
  const c = t.claude, neu = Array.isArray(c.style_tips);  // neu = chấm theo cách mới (điểm ngữ pháp do app tính từ danh sách lỗi)
  const ms = c.mistakes || [], tipG = neu || c.grammar_by_code ? SCALES.grammar : "Điểm ngữ pháp cũ do Claude tự cho. Bấm 'Tính lại điểm ngữ pháp các lượt cũ' trong Cài đặt để tính theo cách mới.";
  const cmp = c.compare;
  return head + `<div class="score-line">${ring(langScore(t))}<div class="subscores">${subscore("Ngữ pháp", c.grammar, tipG)}${subscore("Từ vựng, độ tự nhiên", c.vocab, SCALES.vocab)}${subscore("Nội dung", c.content, SCALES.content)}</div></div>
    ${cmp ? compareHtml(cmp, c) : ""}
    ${c.n_saved ? `<div class="alert info">Đã ghi ${c.n_saved} lỗi vào <a href="#/cau-truc/so">Sổ cấu trúc câu</a> để ôn lại.</div>` : ""}
    ${(neu ? ms : c.errors).length ? `<div class="said"><h4>Lỗi ngữ pháp</h4><ul class="tight err-list">${(neu ? ms : c.errors).map(e => {
        const sev = e.severity || "vừa", w = e.original ?? e.wrong, r = e.corrected ?? e.right, note = e.note ?? (e.explanation_vi || "").split(". ")[0];
        return `<li><s>${esc(w)}</s> → <b>${esc(r)}</b> <span class="chip ${SEV_CLS[sev] || ""} xs" title="Mỗi lỗi ${sev} trừ ${SEV_PTS[sev] ?? 8} điểm ngữ pháp">${esc(sev)} −${SEV_PTS[sev] ?? 8}</span> <span class="mute small">${esc(note)}</span></li>`; }).join("")}</ul></div>`
      : `<div class="alert info">Câu này đúng ngữ pháp.</div>`}
    ${neu && !ms.length ? "" : `<div class="said"><h4>${neu ? "Câu đã sửa (chỉ sửa lỗi, giữ cách nói của anh)" : "Câu sửa lại tự nhiên"}</h4><div class="fix"><p>${esc(c.corrected)}</p>
      <button class="btn btn-sm" data-tts="${esc(c.corrected)}" title="Nghe câu sửa">${ico("speaker", 16)}</button><button class="btn btn-sm" data-tts="${esc(c.corrected)}" data-speed="0.85" title="Nghe chậm">0.85x</button></div>
      ${neu && retry ? `<div class="row" style="margin-top:8px"><button class="btn btn-sm btn-primary" data-fix="${t.id}">${ico("mic", 16)} Nói lại câu đã sửa</button>
        <span class="mute small">Azure chấm theo câu này; ngữ pháp mặc định 100 vì câu mẫu đã đúng.</span></div>` : ""}${fixHtml(t)}</div>`}
    ${c.misheard?.length ? `<div class="said"><h4>Azure nghe nhầm (không tính lỗi ngữ pháp)</h4><ul class="tight">${c.misheard.map(m =>
        `<li>Azure nghe thành <b>"${esc(m.heard)}"</b>, có thể anh nói <b>"${esc(m.likely)}"</b>: nên phát âm rõ hơn. <button class="chip" data-tts="${esc(m.likely)}" data-speed="0.7">${ico("speaker", 12)} ${esc(m.likely)}</button></li>`).join("")}</ul></div>` : ""}
    ${c.style_tips?.length ? `<div class="said"><h4>Cách nói hay hơn (không bắt buộc)</h4><ul class="tight">${c.style_tips.map(x =>
        `<li>${x.instead ? `<s>${esc(x.instead)}</s> → ` : ""}<b>${esc(x.better)}</b> <span class="mute small">${esc(x.note_vi)}</span></li>`).join("")}</ul></div>` : ""}
    ${modelAnswerHtml(t, retry)}
    ${c.comment ? `<div class="said"><h4>Nội dung</h4><p style="margin:0">${esc(c.comment)}</p></div>` : ""}
    ${c.pron_tips.length ? `<div class="said"><h4>Mẹo phát âm</h4><ul class="tight">${c.pron_tips.map(p => `<li><b>${esc(p.word)}</b> ${esc(p.ipa)}: ${esc(p.tip)}</li>`).join("")}</ul></div>` : ""}`;
}
const SEV_PTS = { "nặng": 15, "vừa": 8, "nhẹ": 3 };
const pts = (a, b) => a == null || b == null ? "" : ` <span class="${b >= a ? "c-ok" : "c-bad"}">(${b >= a ? "+" : ""}${Math.round(b - a)})</span>`;
// So với lần nói trước của đúng câu hỏi này (server so lỗi bằng code): điểm tăng giảm, lỗi đã sửa được, lỗi còn lại
function compareHtml(m, c) {
  const p = m.prev || {}, row = (label, k) => p[k] == null ? "" : `<span>${label} ${fmt(p[k])} → <b>${fmt(c[k])}</b>${pts(p[k], c[k])}</span>`;
  return `<div class="said"><h4>So với lần nói trước</h4><div class="row small" style="gap:16px">${row("Ngữ pháp", "grammar")}${row("Từ vựng", "vocab")}${row("Nội dung", "content")}</div>
    <ul class="tight" style="margin-top:6px">${m.fixed.map(x => `<li class="c-ok">✓ Đã sửa được: <s>${esc(x)}</s></li>`).join("")}
    ${m.remaining.map(x => `<li class="c-bad">✗ Còn lỗi: <b>${esc(x)}</b></li>`).join("")}${m.new.map(x => `<li class="c-mid">+ Lỗi mới: <b>${esc(x)}</b></li>`).join("")}
    ${m.fixed.length + m.remaining.length + m.new.length ? "" : `<li class="mute">Lần trước và lần này đều không có lỗi để so.</li>`}</ul></div>`;
}
// Kết quả các lần nói lại câu đã sửa (lần mới nhất): phát âm, trôi chảy, đầy đủ; từ bỏ sót, đọc sai, chèn thêm hiện trên câu mẫu
function fixHtml(t) {
  const list = S.fixes[t.id] || [], f = list[list.length - 1];
  if (!f) return "";
  const a = f.azure || {}, s = a.sentence || {};
  return `<div style="margin-top:10px"><h4>Nói lại câu đã sửa${list.length > 1 ? ` (lần ${list.length})` : ""}</h4>
    <div class="row small" style="gap:16px"><span>Ngữ pháp <b class="c-ok">100</b> (câu mẫu đã đúng)</span><span>Phát âm <b class="c-${cls(s.pron_score)}">${fmt(s.pron_score)}</b>${pts(t.pron, s.pron_score)}</span>
      <span>Trôi chảy <b class="c-${cls(s.fluency)}">${fmt(s.fluency)}</b></span><span>Đầy đủ <b class="c-${cls(s.completeness)}">${fmt(s.completeness)}</b></span></div>
    <div class="words" style="margin-top:6px">${wordSpans(a.words || [])}</div>${badWordsHtml(a.words)}
    <p class="xs mute" style="margin:6px 0 0">Gạch ngang = bỏ sót, viền đứt = nói thêm. Lần nói lại này không tính vào điểm buổi.</p></div>`;
}
function reviewBlock(t, it, retry) {
  const head = `<div class="block-head">${ico("blocks")}<h3>Cấu trúc câu</h3></div>`;
  if (t.status === "too_short") return head + `<p class="mute">Câu quá ngắn nên chưa chấm. Mời anh nói lại.</p>`;
  if (t.claude_status === "pending") return head + `<div class="row mute small"><span class="spin"></span> Claude đang chấm cấu trúc...</div><div class="skel w-80"></div><div class="skel w-60"></div>`;
  if (t.claude_status !== "done") return head + `<p class="mute">Chưa chấm được cấu trúc.${t.claude?.error ? " (" + esc(t.claude.error) + ")" : ""}</p>
    ${retry ? `<button class="btn btn-sm" data-retry="${t.id}">${ico("redo", 16)} Thử lại</button>` : ""}`;
  const c = t.claude, pron = (t.azure?.sentence || {}).pron_score;
  const srs = c.srs ? `Lịch ôn: ${c.srs.status === "known" ? `<b class="c-ok">đã Thuộc</b>, ` : ""}lần sau ngày <b>${dayFmt(c.srs.due)}</b>`
    + (c.passed ? ` (đạt ${c.srs.streak}/4 ngày liên tiếp)` : "") : "Lần nói lại trong buổi không đổi lịch ôn.";
  const answer = c.corrected || it.ref_en;
  return head + `<div class="alert ${c.passed ? "info" : "error"}" style="margin-top:0"><b>${c.passed ? "Đạt" : "Chưa đạt"}</b>:
      ${c.structure_ok ? "đúng cấu trúc" : "chưa đúng cấu trúc"}, phát âm ${fmt(pron)}${(pron ?? 0) < 70 ? " (cần từ 70)" : ""}.</div>
    ${c.feedback ? `<p style="margin:0 0 12px">${esc(c.feedback)}</p>` : ""}
    <div class="said"><h4>Cấu trúc</h4><p style="margin:0"><b>${esc(it.pattern)}</b></p></div>
    ${answer ? `<div class="said"><h4>Câu đúng</h4><div class="fix"><p>${esc(answer)}</p>
      <button class="btn btn-sm" data-tts="${esc(answer)}" title="Nghe">${ico("speaker", 16)}</button><button class="btn btn-sm" data-tts="${esc(answer)}" data-speed="0.85" title="Nghe chậm">0.85x</button></div></div>` : ""}
    <p class="small mute" style="margin:12px 0 0">${srs} · <a href="#/cau-truc/so/${it.pattern_id}">Xem thẻ cấu trúc</a></p>`;
}
function turnHtml(t, { retry = false, review = null } = {}) {
  const a = t.azure || {}, s = a.sentence || {}, qa = !t.reference_text;
  const azure = `<div class="card"><div class="block-head">${ico("wave")}<h3>Phát âm (Azure)</h3>${t.status === "too_short" ? `<span class="chip mid">Quá ngắn</span>` : ""}</div>
    <div class="score-line">${ring(s.pron_score)}<div class="subscores">${subscore("Chính xác", s.accuracy)}${subscore("Trôi chảy", s.fluency)}
      ${s.prosody == null ? `<div class="subscore"><span>Ngữ điệu</span><b class="mute">–</b></div>` : subscore("Ngữ điệu", s.prosody)}${s.completeness == null ? "" : subscore("Đầy đủ", s.completeness)}</div></div>
    <div class="said"><h4>${qa ? "Anh đã nói" : "Câu mẫu, tô theo cách anh đọc"}</h4>${wordsHtml(a.words, qa)}</div>
    ${badWordsHtml(a.words)}${prosodyWhyHtml(a)}</div>`;
  if (review) return `<div class="grid-2">${azure}<div class="card">${reviewBlock(t, review, retry)}</div></div>`;
  if (t.claude?.wb) return `<div class="grid-2">${azure}<div class="card">${wbBlock(t)}</div></div>`;
  return qa ? `<div class="grid-2">${azure}<div class="card">${claudeBlock(t, retry)}</div></div>` : azure;
}

// ============================================================ tổng kết buổi
async function finishSession(push = true) {
  stopRun();
  S.dirty = false;
  try {
    const s = await api(`/api/sessions/${S.sess.id}/finish`, { method: "POST" });
    S.sess.report = s.report; S.sess.grammar_top = s.grammar_top || [];
    setHash(`${runBase()}/tong-ket`, push);
    renderSummary();
  } catch (e) { toast(e.message, "error"); }
}
// Cuối buổi luyện từ: mỗi từ một dòng, điểm cao nhất từng bước, trạng thái trước → sau buổi (lấy từ lượt được tính)
function wbTable() {
  const info = S.sess.settings.info || {};
  const best = q => { const xs = (S.turns[q] || []).map(t => t.claude?.score).filter(x => x != null); return xs.length ? Math.max(...xs) : null; };
  const cell = (q, viaSent) => { const b = best(q);
    return b != null ? `<b class="c-${cls(b)}">${fmt(b)}</b>${wbPassed(q) ? " ✓" : ""}` : viaSent ? `<span class="c-ok">✓ theo câu</span>` : `<span class="mute">chưa đọc</span>`; };
  const st = k => { const [n, c] = WST[k] || WST.learning; return `<span class="chip ${c}">${n}</span>`; };
  const rows = Array.from({ length: wbN() }, (_, w) => {
    const it = S.sess.settings.wb[2 * w], before = info[it.word_id]?.status || "learning";
    const srs = [...(S.turns[2 * w + 1] || [])].reverse().find(t => t.claude?.srs)?.claude.srs;
    const up = srs && srs.status !== before;
    return `<tr class="click${up ? " hl" : ""}" data-q="${wbLand(w)}"><td><b>${esc(it.word)}</b></td><td>${cell(2 * w, wbPassed(2 * w + 1))}</td><td>${cell(2 * w + 1)}</td>
      <td>${srs ? `${st(before)}${up ? ` → ${st(srs.status)}` : ""}${srs.status === "near" ? ` <span class="mute small">${srs.streak}/3</span>` : ""}` : `<span class="mute small">chưa tính lượt</span>`}</td></tr>`;
  }).join("");
  const n = Array.from({ length: wbN() }, (_, w) => wbPassed(2 * w + 1)).filter(Boolean).length;
  return `<div class="card"><div class="card-title">${ico("target")}<h3>Các từ vừa luyện</h3><span class="chip ${n === wbN() ? "ok" : ""}">xong ${n}/${wbN()} từ</span></div>
    <table><tr><th>Từ</th><th>Bước 1: từ đơn</th><th>Bước 2: trong câu</th><th>Trạng thái trong sổ</th></tr>${rows}</table>
    <p class="small mute" style="margin:8px 0 0">Dòng tô màu: từ vừa lên trạng thái mới. Bấm một từ để xem lại. Đạt cần từ 85.</p></div>`;
}
function weakItems() {
  if (isReview() || S.sess.settings.wb) return S.items.map((text, q) => ({ text, q })).filter(x => !(S.turns[x.q] || []).some(t => t.claude?.passed));
  return S.items.map((text, q) => ({ text, q, sc: qScore(q) })).filter(x => x.sc == null || x.sc < 80);
}
function renderSummary() {
  const s = S.sess, r = s.report, m = MODES[s.mode], weak = weakItems();
  const rows = S.items.map((text, q) => {
    const ts = S.turns[q] || [], sc = qScore(q), d = S.dict[q];
    return `<tr class="click" data-q="${q}"><td><span class="dot ${sc != null ? cls(sc) : ts.length ? "short" : ""}" style="display:inline-grid;place-items:center">${q + 1}</span></td>
      <td>${esc(text.length > 140 ? text.slice(0, 140) + "..." : text)}</td><td>${d ? `chép ${fmt(d.claude.score)} · ` : ""}${ts.length ? ts.length + " lần nói" : `<span class="mute">chưa nói</span>`}</td>
      <td>${sc != null ? `<b class="c-${cls(sc)}">${fmt(sc)}</b>` : "–"}</td></tr>`;
  }).join("");
  let rep;
  if (!r) rep = `<div class="card">${empty("flag", "Buổi này chưa tổng kết", "Bấm để tính điểm buổi và nhờ Claude viết nhận xét tổng thể.", `<button class="btn btn-primary" id="sumFinish">Tổng kết buổi này</button>`)}</div>`;
  else {
    const a = r.avg, c = r.claude || {}, gt = s.grammar_top || [];
    const grammar = r.claude_status === "done" ? c.top_grammar : r.grammar_local;
    const claudePart = r.claude_status === "pending" ? `<div class="row mute"><span class="spin"></span> Claude đang viết nhận xét tổng thể...</div>`
      : r.claude_status === "done" ? `<div class="said"><h4>Nhận xét tổng thể (Claude)</h4><p style="margin:0">${esc(c.overall)}</p></div>
          <div class="said"><h4>Buổi sau nên luyện</h4><ul class="tight">${c.next_steps.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`
      : r.claude_status === "error" ? `<p class="mute small">Chưa có nhận xét tổng thể của Claude (${esc(c.error || "lỗi")}). Phần điểm vẫn đúng.</p>` : "";
    rep = `<div class="card"><div class="score-line" style="gap:32px">${ring(r.score, "lg")}
        <div style="flex:1"><h2>Điểm buổi ${fmt(r.score)}/100</h2><p class="mute small" style="margin:6px 0 0">${esc(r.formula)}.</p>
          <p class="small" style="margin:6px 0 0">Đã làm <b>${r.n_done}/${r.n_items}</b> câu${r.wpm && s.mode === "read" ? ` · tốc độ đọc <b>${r.wpm} từ/phút</b> (tự nhiên khoảng 130 đến 160)` : ""}</p></div></div>
      <div class="grid-2"><div><h4 style="margin-bottom:8px">Phát âm (Azure)</h4><div class="subscores">${[["Chép chính tả", a.dict], ["Điểm tổng", a.pron], ["Chính xác", a.accuracy], ["Trôi chảy", a.fluency], ["Ngữ điệu", a.prosody], ["Đầy đủ", a.completeness]]
          .filter(x => x[1] != null).map(x => subscore(...x)).join("")}</div></div>
        ${m.qa ? `<div><h4 style="margin-bottom:8px">Ngôn ngữ (Claude)</h4><div class="subscores">${subscore("Ngữ pháp", a.grammar)}${subscore("Từ vựng, độ tự nhiên", a.vocab)}${subscore("Nội dung", a.content)}</div></div>` : ""}</div>
      ${r.pron_errors.length ? `<div class="said"><h4>Lỗi phát âm lặp lại nhiều nhất</h4><ul class="tight">${r.pron_errors.map(p => `<li><b>/${esc(p.ipa)}/</b> sai ${p.count} lần, trong: ${p.words.map(esc).join(", ")}</li>`).join("")}</ul></div>` : ""}
      ${m.qa && (gt.length || grammar?.length) ? `<div class="said"><h4>Lỗi ngữ pháp lặp lại nhiều nhất</h4><ul class="tight">${gt.length
        ? gt.map(g => `<li><a href="#/cau-truc/so/${g.id}" title="Mở thẻ cấu trúc trong sổ">${mono(g.pattern)}</a>${g.n > 1 ? ` <span class="chip">${g.n} lần</span>` : ""}:
            <s class="c-bad">${esc(g.original)}</s> → <b>${esc(g.corrected)}</b></li>`).join("")
        : grammar.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      ${r.wb_words?.length ? `<div class="said"><h4>Từ đọc sai, đã tự ghi vào <a href="#/phat-am/so-tu">Sổ từ phát âm</a> (${r.wb_words.length})</h4>
        <div class="row">${r.wb_words.map(w => `<button class="chip" data-tts="${esc(w)}" data-speed="0.7" title="Bấm để nghe mẫu chậm">${esc(w)}</button>`).join("")}</div></div>` : ""}
      ${claudePart}</div>`;
  }
  if (s.mode === "read") rep += `<div class="card"><div class="card-title">${ico("book")}<h3>Đoạn văn, tô theo cách anh đọc</h3><span class="mute small">Bấm một câu để xem chi tiết</span></div>${passageHtml(-1)}</div>`;
  const each = s.settings.wb ? wbTable() : `<div class="card"><div class="card-title">${ico("list")}<h3>Từng câu</h3><span class="mute small">Bấm vào câu để xem các lần nói</span></div>
      <table><tr><th></th><th>${m.qa ? "Câu hỏi" : "Câu mẫu"}</th><th>Số lần</th><th>Điểm cao nhất</th></tr>${rows}</table></div>`;
  view().innerHTML = `<div class="page" id="sumRoot" data-id="${s.id}"><div class="back-row">${backBtn("sumBack")}</div>${pageHead("Tổng kết buổi",`${esc(m.name)}${s.topic ? " · " + esc(s.topic) : ""}`,
      `<a class="btn" href="#/${runBase()}/1">${ico("list", 18)} Xem lại từng ${s.settings.wb ? "từ" : "câu"}</a>`)}
    ${s.settings.wb ? each + rep : rep + each}
    <div class="row" style="justify-content:flex-end">
      <a class="btn" href="#/">Về trang chủ</a>
      <button class="btn btn-primary btn-lg" id="sumRetry" ${weak.length ? "" : "disabled"}>${ico("redo", 18)} Luyện lại các câu yếu${weak.length ? ` (${weak.length})` : ""}</button>
    </div>${weak.length ? "" : `<p class="small mute" style="text-align:right">Câu nào cũng đạt từ 80 trở lên.</p>`}</div>`;
  $$("#sumRoot tr[data-q], #sumRoot .sent[data-q]").forEach(tr => tr.onclick = () => { location.hash = `#/${runBase()}/${+tr.dataset.q + 1}`; });
  $("#sumBack").onclick = exitRun;
  $("#sumRetry").onclick = () => s.settings.wb ? startWordbook({ word_ids: [...new Set(weak.map(x => s.settings.wb[x.q].word_id))] }).catch(e => toast(e.message, "error"))
    : isReview() ? startReview({ pattern_ids: weak.map(x => s.settings.review[x.q].pattern_id) }).catch(e => toast(e.message, "error")) : startSession(s.mode, weak.map(x => x.text), (s.topic ? s.topic + " · " : "") + "luyện lại câu yếu",
    { ...s.settings, followup: false, retry_of: s.id }).catch(e => toast(e.message, "error"));
  if ($("#sumFinish")) $("#sumFinish").onclick = finishSession;
  if (r && r.claude_status === "pending") setTimeout(async () => {
    if ($("#sumRoot")?.dataset.id != s.id) return;
    try { const n = await api("/api/sessions/" + s.id); if (S.sess?.id === s.id) { S.sess.report = n.report; S.sess.grammar_top = n.grammar_top || []; } } catch {}
    if ($("#sumRoot")?.dataset.id == s.id) renderSummary();
  }, 3000);
}

// ============================================================ Sổ cấu trúc câu
const STATUS = { new: ["Mới", "cyan"], learning: ["Đang học", "mid"], known: ["Thuộc", "ok"] };
const SEV_CLS = { "nặng": "bad", "vừa": "mid", "nhẹ": "" };
const dayFmt = d => new Date(d).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" });
const dueText = (p, today) => !p.due ? "" : p.due <= today ? "Cần ôn hôm nay" : "Ôn ngày " + dayFmt(p.due);
const mono = x => `<span style="font-family:ui-monospace,Consolas,monospace">${esc(x)}</span>`;
const sayBtns = x => `<button class="btn btn-sm" data-tts="${esc(x)}" title="Nghe">${ico("speaker", 16)}</button><button class="btn btn-sm" data-tts="${esc(x)}" data-speed="0.85" title="Nghe chậm">0.85x</button>`;
async function startReview(json) {
  const { id } = await api("/api/grammar/review", { method: "POST", json });
  location.hash = `#/cau-truc/on-tap/buoi/${id}/1`;
}

const G = { q: "", date: "", day: "", topic: "", cat: "", status: "", group: "", more: false, open: [] };  // bộ lọc, mục đang mở giữ nguyên khi quay lại sổ
async function renderGrammar() {
  view().innerHTML = `<div class="page">${subTabs("cau-truc/so")}${pageHead("Sổ cấu trúc câu")}${skeleton(3)}</div>`;
  const [{ patterns: ps, today }, h] = await Promise.all([api("/api/grammar"), api("/api/home")]);
  if (curPath() !== "cau-truc/so") return;
  const due = ps.filter(p => p.due && p.due <= today).length, left = quotaLeft(h).g;
  const head = pageHead("Sổ cấu trúc câu", "Mỗi lần anh nói sai cấu trúc trong Phỏng vấn hoặc Giao tiếp, Claude tự ghi vào đây.",
    `<a class="btn btn-primary" href="#/cau-truc/on-tap">${ico("redo", 18)} ${left ? `Ôn ${left} cấu trúc hôm nay` : "Ôn tập"}</a>`);
  if (!ps.length) {
    view().innerHTML = `<div class="page">${subTabs("cau-truc/so")}${head}<div id="gBackfill"></div><div class="card">${empty("blocks", "Sổ đang trống", "Luyện một buổi Phỏng vấn hoặc Giao tiếp. Lỗi cấu trúc câu Claude tìm thấy sẽ tự ghi vào đây.",
      `<a class="btn btn-primary" href="#/phong-van">Luyện phỏng vấn</a>`)}</div></div>`;
    return drawBackfill();
  }
  const uniq = f => Object.fromEntries([...new Set(ps.flatMap(f))].filter(Boolean).sort().map(x => [x, x]));
  const sel = (k, label, o) => `<select id="g-${k}" aria-label="${label}" title="${label}">${opts(o, G[k])}</select>`;
  view().innerHTML = `<div class="page">${subTabs("cau-truc/so")}${head}<div id="gBackfill"></div>
    <div class="card tight"><p class="small mute" style="margin:0 0 10px">Hôm nay ${left ? `còn <b>${left}/${Quota.grammar}</b> cấu trúc cần ôn` : `<b class="c-ok">xong hạn mức ${Quota.grammar} cấu trúc</b>`}
        · sổ có ${ps.length} cấu trúc: ${due} đến hạn ôn, ${ps.filter(p => p.status === "known").length} đã thuộc</p>
      <div class="filters">
        <input id="g-q" class="grow" placeholder="Tìm công thức, câu sai, câu đúng..." value="${esc(G.q)}" aria-label="Tìm">
        ${sel("status", "Trạng thái", { "": "Mọi trạng thái", due: "Cần ôn hôm nay", new: "Mới", learning: "Đang học", known: "Thuộc" })}
        ${sel("cat", "Nhóm lỗi", { "": "Mọi nhóm lỗi", ...uniq(p => [p.category]) })}
        ${sel("group", "Nhóm theo", { "": "Không nhóm", category: "Nhóm theo nhóm lỗi", status: "Nhóm theo trạng thái", topic: "Nhóm theo chủ đề", day: "Nhóm theo ngày mắc" })}
        <button class="btn btn-sm" id="gMore" aria-expanded="false">Lọc thêm<span id="gMoreN"></span></button>
      </div>
      <div class="filters hidden" id="gMoreRow">
        ${sel("date", "Ngày mắc", { "": "Mọi ngày mắc", today: "Mắc hôm nay", week: "Mắc tuần này", day: "Mắc vào ngày..." })}
        <input type="date" id="g-day" class="hidden" value="${esc(G.day)}" aria-label="Ngày">
        ${sel("topic", "Chủ đề buổi", { "": "Mọi chủ đề", ...uniq(p => p.mistakes.map(m => m.topic)) })}
      </div>
    </div><div id="gList"></div></div>`;
  const monday = new Date(today); monday.setDate(monday.getDate() - (monday.getDay() + 6) % 7);
  const weekStart = monday.toISOString().slice(0, 10);
  const draw = () => {
    for (const k of ["q", "date", "day", "topic", "cat", "status", "group"]) G[k] = $("#g-" + k).value;
    const nMore = !!G.date + !!G.topic;
    $("#g-day").classList.toggle("hidden", G.date !== "day");
    $("#gMoreRow").classList.toggle("hidden", !G.more && !nMore);
    $("#gMore").setAttribute("aria-expanded", String(G.more || !!nMore));
    $("#gMoreN").textContent = nMore ? ` (${nMore})` : "";
    const inDate = m => { const d = m.created.slice(0, 10); return G.date === "today" ? d === today : G.date === "week" ? d >= weekStart : G.date === "day" ? !G.day || d === G.day : true; };
    const q = G.q.trim().toLowerCase();
    const list = ps.map(p => ({ ...p, ms: p.mistakes.filter(m => inDate(m) && (!G.topic || m.topic === G.topic)) }))
      .filter(p => (!(G.date || G.topic) || p.ms.length) && (!G.cat || p.category === G.cat)
        && (!G.status || (G.status === "due" ? p.due && p.due <= today : p.status === G.status))
        && (!q || [p.pattern, p.pattern_key, p.explanation_vi, ...p.mistakes.flatMap(m => [m.original, m.corrected])].join(" ").toLowerCase().includes(q)));
    // một dòng gọn mỗi cấu trúc, bấm để mở rộng: các lần nói sai gần nhất, giải thích, nút mở thẻ / ôn ngay
    const item = p => {
      const [st, sc] = STATUS[p.status] || STATUS.new, ms = (p.ms.length ? p.ms : p.mistakes).slice(0, 3), isDue = p.due && p.due <= today;
      return `<details class="gitem" data-pid="${p.id}"${G.open.includes(p.id) ? " open" : ""}><summary>
          <span class="g-pat">${mono(p.pattern)}</span>${ms[0] ? `<span class="g-ex small"><s class="c-bad">${esc(ms[0].original)}</s> → <b>${esc(ms[0].corrected)}</b></span>` : `<span class="g-ex"></span>`}
          <span class="chip ${sc}">${st}</span><span class="chip" title="Số lần mắc">${p.n_mistakes}×</span>
          <span class="chip ${isDue ? "bad" : ""}" title="${esc(dueText(p, today))}">${isDue ? "Ôn hôm nay" : p.due ? "Ôn " + dm(p.due) : "–"}</span></summary>
        <div class="g-body"><div class="row small" style="gap:6px;margin-top:0"><span class="chip">${esc(p.category)}</span>${p.severity ? `<span class="chip ${SEV_CLS[p.severity] || ""}">lỗi ${esc(p.severity)}</span>` : ""}
            <span class="mute">${esc(dueText(p, today))}</span></div>
          ${p.explanation_vi ? `<p class="small" style="margin:6px 0">${esc(p.explanation_vi)}</p>` : ""}
          <ul class="tight small">${ms.map(m => `<li><s class="c-bad">${esc(m.original)}</s> → <b>${esc(m.corrected)}</b> <span class="mute">· ${dayFmt(m.created)}${m.topic ? " · " + esc(m.topic) : ""}</span></li>`).join("")}</ul>
          <div class="row"><a class="btn btn-sm" href="#/cau-truc/so/${p.id}">Mở thẻ</a><button class="btn btn-sm btn-primary" data-review="${p.id}">${ico("mic", 14)} Ôn cấu trúc này</button></div></div></details>`;
    };
    const key = { category: p => p.category, status: p => (STATUS[p.status] || STATUS.new)[0],
                  topic: p => (p.ms[0] || p.mistakes[0])?.topic || "Khác", day: p => (p.last_mistake || "").slice(0, 10) }[G.group];
    const groups = key ? Object.entries(list.reduce((a, p) => ((a[key(p)] ||= []).push(p), a), {}))
      .sort((a, b) => G.group === "day" ? b[0].localeCompare(a[0]) : a[0].localeCompare(b[0])) : [["", list]];
    $("#gList").innerHTML = !list.length ? `<div class="card">${empty("blocks", "Không có cấu trúc nào khớp bộ lọc", "Thử bỏ bớt điều kiện lọc.")}</div>`
      : groups.map(([g, xs]) => `${g ? `<h3 class="g-group">${esc(G.group === "day" ? dayFmt(g) : g)} <span class="mute small">(${xs.length})</span></h3>` : ""}
        <div class="card tight glist">${xs.map(item).join("")}</div>`).join("");
  };
  $$("#view select, #view input").forEach(el => el.oninput = draw);
  $("#gMore").onclick = () => { G.more = !G.more; draw(); };
  $("#gList").addEventListener("toggle", e => { const id = +e.target.dataset.pid; G.open = G.open.filter(x => x !== id).concat(e.target.open ? [id] : []); }, true);
  $("#gList").onclick = e => {
    const b = e.target.closest("[data-review]");
    if (b) busy(b, "Đang soạn bài ôn...", () => startReview({ pattern_ids: [+b.dataset.review] }).catch(err => toast(err.message, "error")));
  };
  draw();
  drawBackfill();
}
// Câu trả lời cũ (chấm trước khi có sổ) chưa phân tích lỗi cấu trúc: một dòng nhỏ, ẩn được (hiện lại khi số câu đổi).
// Anh bấm mới chạy, Claude phân tích lại chạy nền.
let bfWatching = false;
async function drawBackfill() {
  let b;
  try { b = await api("/api/grammar/backfill"); } catch { return; }
  const box = $("#gBackfill");
  if (!box) return;
  if (b.running) {
    bfWatching = true;
    box.innerHTML = `<div class="note-line">${ico("sparkle", 16)}<span>Đang nạp câu trả lời cũ vào sổ: <b>${b.done}/${b.total}</b>${b.failed ? ` (${b.failed} câu lỗi, lần sau thử lại)` : ""}.
      Anh cứ dùng app bình thường.</span><div class="grow">${bar(b.done, b.total)}</div></div>`;
    setTimeout(drawBackfill, 2500);
    return;
  }
  if (bfWatching) {  // vừa nạp xong: vẽ lại sổ với các cấu trúc mới
    bfWatching = false;
    toast(`Đã nạp xong ${b.done - b.failed}/${b.total} câu trả lời cũ vào sổ.`);
    return renderGrammar();
  }
  box.innerHTML = b.pending && store.get("bfHide") !== String(b.pending) ? `<div class="note-line">${ico("clock", 16)}
    <span class="grow" title="Các câu này được chấm trước khi có Sổ cấu trúc câu. Claude phân tích lại từng câu (tốn lượt gói Max, khoảng 10 giây mỗi câu) rồi ghi vào sổ với ngày giờ gốc.">
      Có ${b.pending} câu trả lời cũ chưa đưa vào sổ.</span>
    <button class="btn btn-sm" id="gBfStart">${ico("sparkle", 14)} Nạp vào sổ</button><button class="btn btn-sm btn-ghost" id="gBfHide">Ẩn</button></div>` : "";
  if ($("#gBfHide")) $("#gBfHide").onclick = () => { store.set("bfHide", String(b.pending)); box.innerHTML = ""; };
  if ($("#gBfStart")) $("#gBfStart").onclick = async () => {
    try { await api("/api/grammar/backfill", { method: "POST" }); } catch (e) { return toast(e.message, "error"); }
    drawBackfill();
  };
}

async function renderPattern(id) {
  view().innerHTML = `<div class="page">${skeleton(3)}${skeleton(3)}</div>`;
  const { patterns, today } = await api("/api/grammar");
  if (curPath() !== "cau-truc/so/" + id) return;
  const p = patterns.find(x => x.id === id);
  if (!p) { view().innerHTML = `<div class="page"><div class="card">${empty("blocks", "Không thấy cấu trúc này", "Đường dẫn không đúng.", `<a class="btn" href="#/cau-truc/so">Về sổ</a>`)}</div></div>`; return; }
  const [st, sc] = STATUS[p.status] || STATUS.new;
  view().innerHTML = `<div class="page">${pageHead(mono(p.pattern), `${esc(p.category)} · mắc ${p.n_mistakes} lần · ${dueText(p, today)}`,
      `<a class="btn" href="#/cau-truc/so">${ico("left", 18)} Về sổ</a><button class="btn btn-primary" id="pReview">${ico("mic", 18)} Ôn cấu trúc này</button>`)}
    <div class="grid-2">
      <div class="card"><div class="card-title">${ico("book")}<h3>Giải thích</h3><span class="chip ${sc}">${st}</span>${p.severity ? `<span class="chip ${SEV_CLS[p.severity] || ""}">lỗi ${esc(p.severity)}</span>` : ""}</div>
        <p style="margin:0">${esc(p.explanation_vi)}</p>
        <p class="small mute" style="margin:12px 0 0">Đã ôn ${p.n_reviews} lần · đạt liên tiếp ${p.streak}/4 ngày khác nhau${p.status === "known" ? "" : " (đủ 4 là Thuộc)"}</p></div>
      <div class="card"><div class="card-title">${ico("speaker")}<h3>Ví dụ</h3></div>
        ${(p.examples || []).map(x => `<div class="fix" style="margin-bottom:8px"><p>${esc(x)}</p>${sayBtns(x)}</div>`).join("") || `<p class="mute">Chưa có ví dụ.</p>`}</div>
    </div>
    <div class="card"><div class="card-title">${ico("clock")}<h3>Các lần anh nói sai</h3></div>
      <table><tr><th>Ngày giờ</th><th>Chủ đề, câu hỏi</th><th>Anh nói → câu đúng</th><th></th></tr>
      ${p.mistakes.map(m => `<tr><td class="small">${dtFmt(m.created)}</td><td class="small"><span class="chip">${esc(m.topic)}</span><br><span class="mute">${esc(m.prompt)}</span></td>
        <td><s class="c-bad">${esc(m.original)}</s><br><b>${esc(m.corrected)}</b></td>
        <td style="white-space:nowrap">${sayBtns(m.corrected)}${m.has_wav ? `<button class="btn btn-sm" data-rec="${m.turn_id}" title="Nghe lại giọng anh lúc nói sai">${ico("play", 14)} Giọng tôi</button>` : ""}</td></tr>`).join("")}</table></div></div>`;
  $("#pReview").onclick = () => busy($("#pReview"), "Đang soạn bài ôn...", () => startReview({ pattern_ids: [p.id] }).catch(e => toast(e.message, "error")));
}

SETUP.review = async body => {
  const [{ patterns: ps, today }, h] = await Promise.all([api("/api/grammar"), api("/api/home")]);
  const due = ps.filter(p => p.due && p.due <= today).length, left = quotaLeft(h).g;
  if (!due) {
    body.innerHTML = empty("check", ps.length ? "Hôm nay không có cấu trúc nào đến hạn" : "Sổ cấu trúc câu đang trống",
      ps.length ? "Anh có thể mở một thẻ trong sổ và bấm Ôn cấu trúc này để ôn sớm." : "Luyện Phỏng vấn hoặc Giao tiếp, lỗi cấu trúc sẽ tự ghi vào sổ.",
      `<a class="btn btn-primary" href="#/cau-truc/so">Mở Sổ cấu trúc câu</a>`);
    return;
  }
  body.innerHTML = `<div class="alert info" style="margin-top:0">${left ? `<b>Hôm nay còn ${left}/${Quota.grammar} cấu trúc</b> trong hạn mức` : `<b>Đã xong hạn mức ${Quota.grammar} cấu trúc hôm nay</b>, ôn thêm nếu anh muốn`}
      (${due} cấu trúc đến hạn). Ưu tiên lỗi nặng và mắc nhiều.</div>
    <p class="mute">Mỗi câu ôn một cấu trúc, đổi kiểu bài để không học vẹt: <b>nói lại câu đúng</b> (Azure chấm theo câu mẫu), <b>dịch nói</b> từ câu tiếng Việt,
    hoặc <b>tự đặt câu</b> theo công thức (Claude chấm). Đạt khi đúng cấu trúc và phát âm từ 70: lịch ôn giãn 1, 3, 7, 14, 30 ngày; sai thì ôn lại sau 1 ngày. Đạt 4 ngày khác nhau liên tiếp là Thuộc.</p>
    <div class="form-grid"><label class="field">Số cấu trúc<input id="rvCount" type="number" min="1" max="30" value="${Math.min(left || 5, due)}"></label></div>
    <div class="row" style="margin-top:16px"><button class="btn btn-primary btn-lg" id="rvStart">${ico("mic")} Bắt đầu ôn</button></div>`;
  $("#rvStart").onclick = () => busy($("#rvStart"), "Đang soạn bài ôn (Claude viết câu dịch, khoảng 20 giây)...", () => startReview({ count: +$("#rvCount").value || 10 }));
};

// ============================================================ lịch sử
async function renderHistory() {
  const mode = store.get("histMode", "");
  const chips = [["", "Tất cả"], ...Object.entries(MODES).map(([k, m]) => [k, m.name])]
    .map(([k, n]) => `<button class="chip ${k === mode ? "on" : ""}" data-mode="${k}">${esc(n)}</button>`).join("");
  view().innerHTML = `<div class="page">${pageHead("Lịch sử", "Bấm một buổi để xem tổng kết, nghe lại từng lần nói hoặc luyện tiếp.")}
    <div class="row" style="margin-bottom:16px" id="histChips">${chips}</div><div id="histList">${skeleton(4)}</div></div>`;
  $("#histChips").onclick = e => { const b = e.target.closest("[data-mode]"); if (b) { store.set("histMode", b.dataset.mode); renderHistory(); } };
  const rows = await api("/api/sessions?mode=" + mode);
  if (!$("#histList")) return;
  $("#histList").innerHTML = rows.length ? `<div class="card tight"><table><tr><th>Thời gian</th><th>Chế độ</th><th>Chủ đề</th><th>Số lượt</th><th>Phát âm TB</th><th>Điểm buổi</th></tr>
    ${rows.map(r => `<tr class="click" data-sid="${r.id}" data-href="#/${MODES[r.mode].base}/buoi/${r.id}/tong-ket"><td>${dtFmt(r.started)}</td><td><span class="chip">${esc(MODES[r.mode].name)}</span></td>
      <td>${esc(r.topic)}</td><td>${r.n_turns} lượt / ${r.n_items} câu</td><td class="c-${cls(r.pron)}">${fmt(r.pron)}</td>
      <td>${r.score == null ? `<span class="mute">chưa tổng kết</span>` : `<b class="c-${cls(r.score)}">${fmt(r.score)}</b>`}</td></tr>`).join("")}</table></div>`
    : `<div class="card">${empty("clock", "Chưa có buổi luyện nào", "Các buổi anh luyện sẽ hiện ở đây để xem lại.", `<a class="btn btn-primary" href="#/phong-van">Luyện phỏng vấn</a>`)}</div>`;
  $$("#histList tr[data-href]").forEach(tr => tr.onclick = () => { location.hash = tr.dataset.href; });
}

// ============================================================ tiến độ: ngày / tuần / tháng (biểu đồ SVG tự vẽ, màu lấy từ biến CSS)
const PG = { mode: "day", date: "", full: false };  // giữ nguyên khi quay lại màn; full = lịch 12 tháng thay vì 3 tháng
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parseIso = s => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const addDays = (s, n) => { const d = parseIso(s); d.setDate(d.getDate() + n); return iso(d); };
const addMonths = (s, n) => { const d = parseIso(s); return iso(new Date(d.getFullYear(), d.getMonth() + n, 1)); };
const mondayOf = s => addDays(s, -((parseIso(s).getDay() + 6) % 7));
const dm = s => s.slice(8, 10) + "/" + s.slice(5, 7);
const WD = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];
const wdOf = s => WD[(parseIso(s).getDay() + 6) % 7];
const heatLevel = m => !m ? 0 : m < 5 ? 1 : m < 15 ? 2 : m < 30 ? 3 : 4;  // phút luyện trong ngày
function pgRange() {  // [đầu, hết) của kỳ đang xem
  const d = PG.date;
  if (PG.mode === "week") { const a = mondayOf(d); return [a, addDays(a, 7)]; }
  if (PG.mode === "month") { const a = d.slice(0, 8) + "01"; return [a, addMonths(a, 1)]; }
  return [d, addDays(d, 1)];
}

// Lịch luyện tập 53 tuần, mỗi cột một tuần (T2 trên cùng), màu đậm theo số phút.
function heatmap(days, today, [a, b]) {
  const C = 13, G = 3, L = 26, T = 18, start = addDays(mondayOf(today), -52 * 7);
  let g = "", lastMonth = "";
  for (const r of [0, 2, 4]) g += `<text x="${L - 6}" y="${T + r * (C + G) + 10}" text-anchor="end">${WD[r]}</text>`;
  for (let w = 0; w < 53; w++) for (let r = 0; r < 7; r++) {
    const d = addDays(start, w * 7 + r);
    if (d > today) continue;
    const x = L + w * (C + G), y = T + r * (C + G), v = days[d];
    if (r === 0 && d.slice(5, 7) !== lastMonth && w < 51) { lastMonth = d.slice(5, 7); g += `<text x="${x}" y="${T - 6}">Th${+lastMonth}</text>`; }
    g += `<rect x="${x}" y="${y}" width="${C}" height="${C}" rx="3" class="hm hm-${heatLevel(v?.minutes)}${d >= a && d < b ? " sel" : ""}" data-pg-day="${d}">`
      + `<title>${dayFmt(d)}: ${v ? `${v.minutes} phút, ${v.sessions} buổi, ${v.sentences} câu` : "không luyện"}</title></rect>`;
  }
  const W = L + 53 * (C + G), H = T + 7 * (C + G);
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Lịch luyện tập 12 tháng, màu đậm theo số phút luyện">${g}</svg>
    <div class="legend" style="justify-content:flex-end">Ít ${[0, 1, 2, 3, 4].map(i => `<svg width="12" height="12" class="chart"><rect width="12" height="12" rx="3" class="hm hm-${i}"/></svg>`).join("")} Nhiều
      <span class="mute">· 0, dưới 5, dưới 15, dưới 30, từ 30 phút</span></div>`;
}

// Lịch 3 tháng gần nhất (mặc định): mỗi tháng một lưới 7 cột, ô to bấm dễ, màu đậm theo số phút; rê chuột thấy số phút.
function calMonths(days, today, [a, b]) {
  const m0 = today.slice(0, 8) + "01";
  return `<div class="cal3">${[-2, -1, 0].map(k => {
    const first = addMonths(m0, k), d0 = parseIso(first), n = new Date(d0.getFullYear(), d0.getMonth() + 1, 0).getDate();
    const cells = Array.from({ length: n }, (_, i) => {
      const d = addDays(first, i), v = days[d], fut = d > today;
      const tip = `${wdOf(d)} ${dayFmt(d)}: ${v ? `${v.minutes} phút, ${v.sessions} buổi, ${v.sentences} câu` : fut ? "chưa tới" : "không luyện"}`;
      return `<button class="cal3-d hm-bg-${heatLevel(v?.minutes)}${d >= a && d < b ? " sel" : ""}${d === today ? " today" : ""}" data-pg-day="${d}" title="${tip}" aria-label="${tip}"${fut ? " disabled" : ""}>${i + 1}</button>`;
    });
    return `<div><h4>Tháng ${d0.getMonth() + 1}/${d0.getFullYear()}</h4><div class="cal3-g">${WD.map(w => `<span class="cal3-wd">${w}</span>`).join("")}
      ${"<span></span>".repeat((d0.getDay() + 6) % 7)}${cells.join("")}</div></div>`;
  }).join("")}</div>
  <div class="legend" style="justify-content:flex-end">Ít ${[0, 1, 2, 3, 4].map(i => `<span class="cal-key hm-bg-${i}"></span>`).join("")} Nhiều
    <span class="mute">· 0, dưới 5, dưới 15, dưới 30, từ 30 phút</span></div>`;
}
function drawHeat() {
  const today = $("#pgRoot").dataset.today;
  $("#pgHeat").innerHTML = (PG.full ? heatmap : calMonths)(PG_DATA.days, today, pgRange());
  $("#pgHeatSpan").textContent = PG.full ? "12 tháng gần nhất" : "3 tháng gần nhất";
  $("#pgFull").textContent = PG.full ? "Xem 3 tháng" : "Xem 12 tháng";
}

// Cột = số phút (trục trái), đường = điểm TB phát âm Azure và ngôn ngữ Claude (trục phải 0-100). Bấm cột để mở kỳ đó.
function comboChart(pts, label, openMode = "day") {
  const W = 900, H = 250, L = 40, R = 36, T = 14, B = 28, n = pts.length, bw = (W - L - R) / n;
  const top = Math.max(10, Math.ceil(Math.max(...pts.map(p => p.minutes)) / 10) * 10);
  const xc = i => L + bw * (i + .5), ym = v => T + (1 - v / top) * (H - T - B), ys = v => T + (100 - v) * (H - T - B) / 100;
  let g = "";
  for (let v = 0; v <= 100; v += 25) g += `<line x1="${L}" x2="${W - R}" y1="${ys(v)}" y2="${ys(v)}" class="grid"/><text x="${W - R + 6}" y="${ys(v) + 4}">${v}</text>`;
  for (const v of [0, top / 2, top]) g += `<text x="${L - 6}" y="${ym(v) + 4}" text-anchor="end">${v}′</text>`;
  const step = Math.ceil(n / 16);
  pts.forEach((p, i) => {
    const h = ym(0) - ym(p.minutes), w = Math.min(44, bw * .62);
    g += `<rect x="${xc(i) - w / 2}" y="${ym(p.minutes)}" width="${w}" height="${Math.max(h, 0)}" rx="4" class="bar-m" data-pg-day="${p.date}" data-pg-mode="${openMode}">`
      + `<title>${label(p, true)}: ${p.minutes} phút, ${p.sessions} buổi · phát âm ${fmt(p.pron)} · ngôn ngữ ${fmt(p.lang)}</title></rect>`;
    if (i % step === 0) g += `<text x="${xc(i)}" y="${H - 8}" text-anchor="middle">${label(p)}</text>`;
  });
  for (const k of ["pron", "lang"]) {
    const xy = pts.map((p, i) => p[k] == null ? null : [xc(i), ys(p[k]), p]).filter(Boolean);
    if (xy.length > 1) g += `<polyline class="ln ln-${k}" points="${xy.map(p => p[0] + "," + p[1]).join(" ")}"/>`;
    g += xy.map(([x, y, p]) => `<circle cx="${x}" cy="${y}" r="4" class="pt ln-${k}"><title>${k === "pron" ? "Phát âm" : "Ngôn ngữ"} ${fmt(p[k])} · ${label(p, true)}</title></circle>`).join("");
  }
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Số phút luyện và điểm trung bình">${g}</svg>
    <div class="legend"><span><i class="sw-m"></i>Số phút (trục trái)</span><span><i class="sw-pron"></i>Phát âm Azure</span><span><i class="sw-lang"></i>Ngôn ngữ Claude</span><span>trục phải: điểm 0–100</span></div>`;
}

const pgTile = (label, v, sub = "", c = "") => `<div class="card pg-tile"><span>${label}</span><b class="${c}">${v}</b>${sub}</div>`;
function delta(cur, prev, unit, than) {  // chip tăng/giảm so với kỳ trước, cao hơn là tốt
  if (cur == null || prev == null) return `<small class="mute">${than}: ${prev == null ? "chưa có" : fmt(prev)}</small>`;
  const d = Math.round((cur - prev) * 10) / 10;
  return `<small class="chip ${d > 0 ? "ok" : d < 0 ? "bad" : ""}">${d > 0 ? "↑ +" : d < 0 ? "↓ " : "= "}${d}${unit} so với ${than}</small>`;
}
const sessScore = s => s.score == null ? `<span class="mute">chưa tổng kết</span>` : `<b class="c-${cls(s.score)}">${fmt(s.score)}</b>`;

function dayDetail(d) {
  const s = d.stats;
  const tiles = `<div class="pg-tiles">${pgTile("Phút luyện", s.minutes)}${pgTile("Số buổi", s.sessions)}${pgTile("Câu đã nói", s.sentences, `<small class="mute">${s.turns} lượt nói</small>`)}
    ${pgTile("Phát âm (Azure)", fmt(s.pron), "", "c-" + cls(s.pron))}${pgTile("Ngôn ngữ (Claude)", fmt(s.lang), "", "c-" + cls(s.lang))}</div>`;
  if (!s.turns) return tiles + `<div class="card">${empty("clock", "Ngày này anh chưa luyện", "Bấm một ô màu trên lịch để xem ngày có luyện.")}</div>`;
  const sess = `<div class="card"><div class="card-title">${ico("list")}<h3>Các buổi trong ngày</h3><span class="mute small">Bấm một buổi để xem lại từng câu</span></div>
    <table><tr><th>Giờ</th><th>Chế độ</th><th>Chủ đề</th><th>Lượt nói</th><th>Phát âm TB</th><th>Điểm buổi</th></tr>
    ${d.sessions.map(x => `<tr class="click" data-sess="${x.id}" data-sid="${x.id}"><td>${x.started.slice(11, 16)}</td><td><span class="chip">${esc(MODES[x.mode]?.name || x.mode)}</span></td>
      <td>${esc(x.topic)}</td><td>${x.n_turns}</td><td class="c-${cls(x.pron)}">${fmt(x.pron)}</td><td>${sessScore(x)}</td></tr>
      <tr class="hidden" id="pgS${x.id}"><td colspan="6" class="pg-turns"></td></tr>`).join("")}</table></div>`;
  const pat = (id, name) => `<a href="#/cau-truc/so/${id}">${mono(name)}</a>`;
  const grammar = `<div class="card"><div class="card-title">${ico("blocks")}<h3>Cấu trúc câu</h3></div>
    <h4 class="pg-h">Lỗi mới ghi trong ngày (${d.mistakes.length})</h4>
    ${d.mistakes.length ? `<ul class="tight">${d.mistakes.map(m => `<li><s class="c-bad">${esc(m.original)}</s> → <b>${esc(m.corrected)}</b><br>
      <span class="small">${pat(m.pattern_id, m.pattern)} ${m.is_new ? `<span class="chip cyan">cấu trúc mới</span>` : `<span class="chip">mắc lại</span>`}</span></li>`).join("")}</ul>`
      : `<p class="mute small">Không có lỗi cấu trúc mới.</p>`}
    <h4 class="pg-h">Cấu trúc đã ôn (${d.reviews.length})</h4>
    ${d.reviews.length ? `<ul class="tight">${d.reviews.map(e => `<li>${pat(e.id, e.name)} <span class="chip ${e.passed ? "ok" : "bad"}">${e.passed ? "Đạt" : "Chưa đạt"}</span>
      ${e.became ? `<span class="chip ok">Thuộc</span>` : ""}</li>`).join("")}</ul>` : `<p class="mute small">Không ôn cấu trúc nào.</p>`}</div>`;
  const wchip = (w, extra = "") => `<button class="chip ${extra}" data-tts="${esc(w)}" title="Bấm để nghe">${esc(w)}</button>`;
  const words = `<div class="card"><div class="card-title">${ico("target")}<h3>Từ phát âm</h3><a class="btn btn-sm" href="#/phat-am/so-tu">Mở sổ</a></div>
    <h4 class="pg-h">Từ sai mới vào sổ (${d.new_words.length})</h4>
    ${d.new_words.length ? `<div class="row">${d.new_words.map(w => wchip(w.word)).join("")}</div>` : `<p class="mute small">Không có từ sai mới.</p>`}
    <h4 class="pg-h">Từ đã luyện đạt (${d.words_passed.length})</h4>
    ${d.words_passed.length ? `<div class="row">${d.words_passed.map(e => wchip(e.name, e.status === "mastered" ? "ok" : "")).join("")}</div>
      <p class="small mute" style="margin:0">Xanh: đã lên Đã đúng.</p>` : `<p class="mute small">Chưa luyện đạt từ nào.</p>`}</div>`;
  return tiles + sess + `<div class="grid-2">${grammar}${words}</div>`;
}

async function toggleSession(id) {
  const tr = $("#pgS" + id), cell = $("td", tr);
  tr.classList.toggle("hidden");
  if (tr.classList.contains("hidden") || cell.dataset.loaded) return;
  cell.innerHTML = '<div class="skel w-80"></div>';
  try {
    const s = await api("/api/sessions/" + id);
    cell.dataset.loaded = "1";
    cell.innerHTML = s.turns.map(t => { const l = langScore(t);
      return `<div class="pg-turn"><div class="row" style="margin:0 0 4px"><b>Câu ${t.q_idx + 1}</b><span class="mute small">${t.created.slice(11, 16)}</span><span class="spacer"></span>
        ${t.status === "dict" ? `<span class="chip ${cls(t.claude.score)}">Chép chính tả ${fmt(t.claude.score)}</span>` : `<span class="chip ${cls(t.pron)}">Phát âm ${fmt(t.pron)}</span>`}${l != null ? `<span class="chip ${cls(l)}">Ngôn ngữ ${fmt(l)}</span>` : ""}
        ${t.status === "too_short" ? `<span class="chip mid">quá ngắn</span>` : ""}
        ${t.wav ? `<button class="btn btn-sm" data-rec="${t.id}" title="Nghe lại giọng anh">${ico("play", 14)} Nghe lại</button>` : ""}</div>
        <p class="small mute" style="margin:0">${esc(t.prompt || t.reference_text || "")}</p><p style="margin:2px 0 0">${esc(t.recognized_text || "")}</p></div>`; }).join("")
      + `<a class="btn btn-sm" href="#/${MODES[s.mode]?.base}/buoi/${s.id}/tong-ket" style="margin-top:8px">Mở tổng kết buổi</a>`;
  } catch (e) { cell.innerHTML = `<div class="alert error">${esc(e.message)}</div>`; }
}

function rangeDetail(r) {
  const c = r.cur, p = r.prev, week = r.kind === "week", than = week ? "tuần trước" : "tháng trước";
  const tiles = `<div class="pg-tiles">${pgTile("Phút luyện", c.minutes, delta(c.minutes, p.minutes, " phút", than))}
    ${pgTile("Phát âm (Azure)", fmt(c.pron), delta(c.pron, p.pron, " điểm", than), "c-" + cls(c.pron))}
    ${pgTile("Ngôn ngữ (Claude)", fmt(c.lang), delta(c.lang, p.lang, " điểm", than), "c-" + cls(c.lang))}
    ${pgTile("Cấu trúc thuộc thêm", c.known_new, `<small class="mute">${than}: ${p.known_new}</small>`)}
    ${pgTile("Từ đã đúng thêm", c.mastered_new, `<small class="mute">${than}: ${p.mastered_new}</small>`)}</div>
    <p class="small mute" style="margin:-4px 0 16px">${c.sessions} buổi · ${c.sentences} câu · ${c.turns} lượt nói (${than}: ${p.sessions} buổi, ${p.minutes} phút).</p>`;
  const chart = `<div class="card"><div class="card-title">${ico("chart")}<h3>${week ? "Từng ngày trong tuần" : "Từng ngày trong tháng"}</h3><span class="mute small">Bấm cột để xem chi tiết ngày</span></div>
    ${comboChart(r.days, (x, long) => long ? `${wdOf(x.date)} ${dayFmt(x.date)}` : week ? `${wdOf(x.date)} ${dm(x.date)}` : String(+x.date.slice(8)))}</div>`;
  const top = `<div class="grid-2"><div class="card"><div class="card-title">${ico("blocks")}<h3>Top 5 lỗi cấu trúc</h3></div>
      ${r.top_grammar.length ? `<table><tr><th>Cấu trúc</th><th>Nhóm</th><th>Lần mắc</th></tr>${r.top_grammar.map(g => `<tr class="click" data-href="#/cau-truc/so/${g.id}">
        <td>${mono(g.pattern)}</td><td class="small">${esc(g.category)}</td><td><b>${g.n}</b></td></tr>`).join("")}</table>` : `<p class="mute small">Không mắc lỗi cấu trúc nào.</p>`}</div>
    <div class="card"><div class="card-title">${ico("target")}<h3>Top 5 từ sai</h3></div>
      ${r.top_words.length ? `<table><tr><th>Từ</th><th>IPA</th><th>Lần sai</th><th>Điểm TB</th></tr>${r.top_words.map(w => `<tr><td><button class="chip" data-tts="${esc(w.word)}" title="Bấm để nghe">${esc(w.word)}</button></td>
        <td class="mute">${esc(w.ipa || "")}</td><td><b>${w.n}</b></td><td class="c-${cls(w.score)}">${fmt(w.score)}</td></tr>`).join("")}</table>` : `<p class="mute small">Không đọc sai từ nào.</p>`}</div></div>`;
  const note = !week ? "" : `<div class="card"><div class="card-title">${ico("sparkle")}<h3>Nhận xét tuần (Claude)</h3>
      ${r.note ? `<button class="btn btn-sm" id="pgNote">Viết lại</button>` : `<button class="btn btn-sm btn-primary" id="pgNote" ${c.turns ? "" : "disabled"}>Nhận xét tuần</button>`}</div>
    ${r.note ? `<p style="margin:0">${esc(r.note.text)}</p><p class="small mute" style="margin:8px 0 0">Viết lúc ${dtFmt(r.note.created)}. Đã lưu, mở lại không gọi Claude nữa.</p>`
      : `<p class="mute small" style="margin:0">${c.turns ? "Bấm để Claude đọc số liệu tuần này và viết vài câu nhận xét (khoảng 20 giây)." : "Tuần này chưa có lượt nói nào."}</p>`}</div>`;
  return tiles + note + chart + top;
}

let pgToken = 0;
async function drawPeriod() {
  const [a, b] = pgRange(), today = $("#pgRoot").dataset.today, token = ++pgToken;
  $$("#pgSeg button").forEach(x => x.classList.toggle("on", x.dataset.mode === PG.mode));
  $("#pgLabel").textContent = PG.mode === "day" ? `${wdOf(a) === "CN" ? "Chủ nhật" : "Thứ " + (+wdOf(a).slice(1))}, ${dayFmt(a)}`
    : PG.mode === "week" ? `Tuần ${dm(a)} – ${dayFmt(addDays(b, -1))}` : `Tháng ${+a.slice(5, 7)}/${a.slice(0, 4)}`;
  $("#pgDate").value = PG.date;
  $("#pgNext").disabled = b > today;
  drawHeat();
  $("#pgDetail").innerHTML = skeleton(2);
  try {
    const d = PG.mode === "day" ? await api("/api/progress/day?date=" + a) : await api(`/api/progress/range?kind=${PG.mode}&date=${a}`);
    if (token !== pgToken || !$("#pgDetail")) return;  // anh đã chọn kỳ khác hoặc rời màn
    $("#pgDetail").innerHTML = PG.mode === "day" ? dayDetail(d) : rangeDetail(d);
    if ($("#pgNote")) $("#pgNote").onclick = async () => {
      const btn = $("#pgNote");
      btn.disabled = true; btn.innerHTML = `<span class="spin"></span> Claude đang viết...`;
      try { await api("/api/progress/week-note", { method: "POST", json: { date: a } }); } catch (e) { toast(e.message, "error"); }
      if (token === pgToken) drawPeriod();
    };
  } catch (e) { if (token === pgToken) $("#pgDetail").innerHTML = `<div class="alert error">${esc(e.message)}</div>`; }
}

let PG_DATA = null;
async function renderProgress() {
  view().innerHTML = `<div class="page">${pageHead("Tiến độ")}${skeleton(2)}${skeleton(3)}</div>`;
  const p = await api("/api/progress");
  if (curPath() !== "tien-do") return;
  if (!Object.keys(p.days).length) { view().innerHTML = `<div class="page">${pageHead("Tiến độ")}<div class="card">${empty("chart", "Chưa có dữ liệu", "Luyện vài buổi rồi quay lại đây để xem điểm lên xuống thế nào.")}</div></div>`; return; }
  PG_DATA = p;
  PG.date ||= p.today;
  const trend = x => x.old_rate == null ? "–" : x.new_rate < x.old_rate ? `<span class="chip ok">↓ giảm ${x.old_rate} → ${x.new_rate}</span>`
    : x.new_rate > x.old_rate ? `<span class="chip bad">↑ tăng ${x.old_rate} → ${x.new_rate}</span>` : `<span class="chip">= ${x.new_rate}</span>`;
  view().innerHTML = `<div class="page" id="pgRoot" data-today="${p.today}">${pageHead("Tiến độ", "Chọn ngày, tuần hoặc tháng để xem chi tiết. Bấm một ô trên lịch để mở ngày đó.")}
    <div class="card tight pg-bar">
      <div class="seg" id="pgSeg" role="group" aria-label="Xem theo">${[["day", "Ngày"], ["week", "Tuần"], ["month", "Tháng"]].map(([k, n]) => `<button data-mode="${k}">${n}</button>`).join("")}</div>
      <button class="btn icon-btn" id="pgPrev" title="Kỳ trước" aria-label="Kỳ trước">${ico("left", 18)}</button>
      <b id="pgLabel" class="pg-label" aria-live="polite"></b>
      <button class="btn icon-btn" id="pgNext" title="Kỳ sau" aria-label="Kỳ sau">${ico("right", 18)}</button>
      <span class="spacer"></span>
      <label class="small mute" for="pgDate">Chọn ngày</label><input type="date" id="pgDate" max="${p.today}">
      <button class="btn btn-sm" id="pgToday">Hôm nay</button>
    </div>
    <div class="card"><div class="card-title">${ico("clock")}<h3>Lịch luyện tập</h3><span class="mute small" id="pgHeatSpan"></span><button class="btn btn-sm" id="pgFull"></button></div><div id="pgHeat"></div></div>
    <div id="pgDetail"></div>
    <h2 style="margin:28px 0 14px">Tổng quan dài hạn</h2>
    <div class="pg-tiles">${pgTile("Chuỗi ngày hiện tại", p.streak + " ngày")}${pgTile("Chuỗi dài nhất", p.longest_streak + " ngày")}
      ${pgTile("Tổng phút luyện", p.minutes, `<small class="mute">${Object.keys(p.days).length} ngày, ${p.sessions} buổi</small>`)}
      ${pgTile("Cấu trúc đã thuộc", p.grammar.known, `<small class="mute">đang học ${p.grammar.learning}</small>`, "c-ok")}
      ${pgTile("Từ đã đúng", p.words.mastered, `<small class="mute">cần luyện ${p.words.learning}</small>`, "c-ok")}</div>
    <div class="card"><div class="card-title">${ico("chart")}<h3>Điểm theo tuần</h3><span class="mute small">Bấm cột để mở tuần đó</span></div>
      ${comboChart(p.weeks, (x, long) => long ? "Tuần " + dayFmt(x.date) : dm(x.date), "week")}</div>
    <div class="grid-2">
      <div class="card"><div class="card-title"><h3>Âm sai nhiều nhất</h3></div><p class="mute small" style="margin-top:0">Xu hướng: số lần sai trên 100 từ, nửa lịch sử cũ so với nửa mới.</p>
        <table><tr><th>Âm</th><th>Lần sai</th><th>Ví dụ</th><th>Xu hướng</th></tr>
        ${p.phonemes.map(x => `<tr><td><b>/${esc(x.ipa)}/</b></td><td>${x.count}</td><td>${x.words.map(esc).join(", ")}</td><td>${trend(x)}</td></tr>`).join("") || `<tr><td colspan="4" class="mute">Chưa có âm sai.</td></tr>`}</table></div>
      <div class="card"><div class="card-title"><h3>Từ hay sai nhất</h3></div>
        <table><tr><th>Từ</th><th>Lần sai</th><th>Chính xác TB</th></tr>
        ${p.weak_words.map(w => `<tr><td><button class="chip" data-tts="${esc(w.word)}" title="Bấm để nghe">${esc(w.word)}</button></td><td>${w.count}</td><td class="c-${cls(w.avg_accuracy)}"><b>${fmt(w.avg_accuracy)}</b></td></tr>`).join("") || `<tr><td colspan="3" class="mute">Chưa có.</td></tr>`}</table></div>
    </div></div>`;
  const go = (mode, date) => { PG.mode = mode; PG.date = date > p.today ? p.today : date; drawPeriod(); };
  $("#pgSeg").onclick = e => { const b = e.target.closest("[data-mode]"); if (b) go(b.dataset.mode, PG.date); };
  const shift = n => go(PG.mode, PG.mode === "month" ? addMonths(PG.date, n) : addDays(PG.mode === "week" ? mondayOf(PG.date) : PG.date, PG.mode === "week" ? 7 * n : n));
  $("#pgPrev").onclick = () => shift(-1);
  $("#pgNext").onclick = () => shift(1);
  $("#pgDate").onchange = e => e.target.value && go(PG.mode, e.target.value);
  $("#pgToday").onclick = () => go(PG.mode, p.today);
  $("#pgFull").onclick = () => { PG.full = !PG.full; drawHeat(); };
  $("#pgRoot").addEventListener("click", e => {
    const t = e.target.closest("[data-pg-day]"), s = e.target.closest("tr[data-sess]"), h = e.target.closest("tr[data-href]");
    if (t) { go(t.dataset.pgMode || "day", t.dataset.pgDay); $("#pgRoot .pg-bar").scrollIntoView({ behavior: "smooth", block: "start" }); }
    else if (s) toggleSession(+s.dataset.sess);
    else if (h) location.hash = h.dataset.href;
  });
  drawPeriod();
}

// ============================================================ cài đặt
async function renderSettings() {
  view().innerHTML = `<div class="page">${pageHead("Cài đặt", "Lưu trên trình duyệt này.")}
    <div class="grid-2">
      <div class="card"><div class="card-title">${ico("speaker")}<h3>Giọng đọc</h3></div>
        <label class="field">Giọng<select id="stVoice"></select></label>
        <label class="field" style="margin-top:12px">Tốc độ khi bấm "Nghe"<select id="stSpeed">${opts(SPEEDS, Settings.speed)}</select></label>
        <div class="row" style="margin-top:12px"><button class="btn" id="stTry">${ico("play", 16)} Nghe thử</button></div></div>
      <div class="card"><div class="card-title">${ico("mic")}<h3>Micro</h3></div>
        <label class="field">Mic dùng để thu<select id="stMic"><option value="">Mặc định của Windows</option></select></label>
        <div class="row" style="margin-top:12px"><button class="btn" id="stMicTest">${ico("mic", 16)} Thử mic 5 giây</button><div style="flex:1">${bar(0, 100, "ok")}</div></div>
        <p class="mute small" id="stMicMsg" style="margin:4px 0 0">Nói thử vài câu, thanh xanh nên lên quá nửa.</p></div>
    </div>
    <div class="grid-2"><div class="card"><div class="card-title">${ico("target")}<h3>Hạn mức luyện mỗi ngày</h3></div>
        <p class="mute small" style="margin:0 0 8px">Trang chủ và menu chỉ hiện số còn lại của hạn mức hôm nay (ví dụ 7/10), làm xong thì hiện dấu tích. Tổng số trong sổ vẫn xem ở trang sổ.</p>
        <div class="form-grid" style="grid-template-columns:1fr 1fr;margin-bottom:0">
          <label class="field">Từ phát âm mỗi ngày<input id="stQW" type="number" min="1" max="30" value="${Quota.words}"></label>
          <label class="field">Cấu trúc câu mỗi ngày<input id="stQG" type="number" min="1" max="30" value="${Quota.grammar}"></label></div></div>
      <div class="card"><div class="card-title">${ico("flag")}<h3>Tổng kết buổi cũ</h3></div>
        <p class="mute small" style="margin:0 0 8px">Từ nay buổi nào có lượt nói đều tự tổng kết khi anh thoát. Các buổi cũ chưa tổng kết: bấm để tính điểm buổi (chỉ tính số liệu, không gọi Claude).</p>
        <div class="row"><button class="btn" id="stFinishOld">${ico("check", 16)} Tổng kết các buổi cũ chưa tổng kết</button></div></div></div>
    <div class="card"><div class="card-title">${ico("chart")}<h3>Hạn mức Azure tháng này (gói F0)</h3></div><div id="stUsage">${'<div class="skel w-80"></div>'.repeat(2)}</div></div>
    <div class="card"><div class="card-title">${ico("wave")}<h3>Từ riêng cho Azure nghe đúng</h3></div>
      <p class="mute small" style="margin:0 0 8px">Khi nói tự do, Azure hay chép sai tên riêng ("Claude" thành "Cloud", "n8n" thành "end it end"). Danh sách này gợi ý cho Azure trước khi nghe. Mỗi dòng một cụm; áp dụng từ lần chấm sau.</p>
      <div id="stPhrases"><div class="skel w-80"></div></div></div>
    <div class="card"><div class="card-title">${ico("blocks")}<h3>Điểm ngữ pháp</h3></div>
      <p class="mute small" style="margin:0 0 8px">Điểm ngữ pháp do app tính từ danh sách lỗi: 100 trừ 15 / 8 / 3 cho mỗi lỗi nặng / vừa / nhẹ (thấp nhất 20). Các lượt chấm trước đây dùng điểm Claude tự cho; bấm nút dưới để tính lại theo cách mới (không gọi Claude). Lượt cũ chưa có mức nặng/vừa/nhẹ thì coi mỗi lỗi là "vừa". Điểm buổi, tiến độ và nhận xét tuần dùng điểm mới.</p>
      <div class="row"><button class="btn" id="stRescore">${ico("redo", 16)} Tính lại điểm ngữ pháp các lượt cũ theo cách mới</button><span class="mute small" id="stRescoreMsg"></span></div></div>
    <div class="card"><div class="card-title">${ico("list")}<h3>Phím tắt khi luyện</h3></div>
      <div class="row"><kbd>Space</kbd> bắt đầu / dừng nói <span class="spacer"></span><kbd>←</kbd> <kbd>→</kbd> câu trước / sau <span class="spacer"></span><kbd>R</kbd> nói lại câu đang xem <span class="spacer"></span><kbd>Esc</kbd> thoát về trang trước</div></div></div>`;
  for (const [id, k] of [["#stQW", "words"], ["#stQG", "grammar"]]) $(id).onchange = e => {
    const v = Math.max(1, Math.min(30, Math.round(+e.target.value) || 1));
    e.target.value = v; Quota[k] = v; refreshBadges(); toast("Đã lưu hạn mức mỗi ngày.");
  };
  $("#stFinishOld").onclick = e => busy(e.currentTarget, "Đang tổng kết...", async () => {
    try {
      const r = await api("/api/sessions/finish-old", { method: "POST" });
      toast(r.n ? `Đã tổng kết ${r.n} buổi cũ.` : "Không còn buổi nào chưa tổng kết.");
    } catch (err) { toast(err.message, "error"); }
  });
  const vs = await api("/api/voices");
  $("#stVoice").innerHTML = vs.map(v => `<option value="${v.voice}">${v.voice.replace("en-US-", "").replace("Neural", "")} (${v.gender}, ${esc(v.note)})</option>`).join("");
  $("#stVoice").value = Settings.voice;
  $("#stVoice").onchange = () => { Settings.voice = $("#stVoice").value; toast("Đã đổi giọng đọc."); };
  $("#stSpeed").onchange = () => { Settings.speed = $("#stSpeed").value; };
  $("#stTry").onclick = () => playTTS("Hi, thanks for having me. I'll keep it short.");
  const listMics = async () => {
    const ds = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "audioinput" && d.deviceId !== "default" && d.deviceId !== "communications");
    $("#stMic").innerHTML = `<option value="">Mặc định của Windows</option>` + ds.map((d, k) => `<option value="${esc(d.deviceId)}">${esc(d.label || "Mic " + (k + 1) + " (bấm Thử mic để hiện tên)")}</option>`).join("");
    $("#stMic").value = ds.some(d => d.deviceId === Settings.mic) ? Settings.mic : "";
  };
  listMics().catch(() => {});
  $("#stMic").onchange = () => { Settings.mic = $("#stMic").value; toast("Đã chọn mic."); };
  $("#stMicTest").onclick = async () => {
    const b = $("#stMicTest"), lvl = $(".bar > i", b.parentElement);
    if (Rec.active) { Rec.stopNow = true; return; }
    b.innerHTML = `${ico("stop", 16)} Dừng`;
    let peak = 0;
    try {
      const r = await Rec.record({ noSpeechSec: 5, maxSec: 5, silenceStop: 99, onLevel: rms => { const p = levelPct(rms); peak = Math.max(peak, p); if (lvl) lvl.style.width = p * 100 + "%"; } });
      $("#stMicMsg").innerHTML = !r.started ? `<span class="c-bad">Không nghe thấy tiếng. Chọn mic khác hoặc tăng Input volume trong Windows.</span>`
        : r.rawPeakDb < -35 ? `<span class="c-mid">Mic thu nhỏ (${r.rawPeakDb.toFixed(0)} dBFS). App vẫn tự khuếch đại, nhưng nên tăng Input volume lên 80 đến 100%.</span>`
        : `<span class="c-ok">Mic tốt (đỉnh ${r.rawPeakDb.toFixed(0)} dBFS).</span>`;
      listMics().catch(() => {});
    } catch (e) { toast(e.message, "error"); }
    if (document.body.contains(b)) b.innerHTML = `${ico("mic", 16)} Thử mic 5 giây`;
  };
  api("/api/phrases").then(p => {
    if (!$("#stPhrases")) return;
    const chips = (xs, none) => xs.length ? xs.map(x => `<span class="chip">${esc(x)}</span>`).join(" ") : `<span class="mute small">${none}</span>`;
    $("#stPhrases").innerHTML = `<label class="field">Cụm từ của anh (thêm vào danh sách mặc định)<textarea id="stPhraseText" rows="4" placeholder="Ví dụ:\nTri Khoi Group\nHomePack">${esc(p.custom.join("\n"))}</textarea></label>
      <div class="row" style="margin-top:8px"><button class="btn" id="stPhraseSave">Lưu danh sách</button></div>
      <p class="xs mute" style="margin:10px 0 4px">Có sẵn trong app</p><div class="row" style="gap:4px">${chips(p.defaults, "")}</div>
      <p class="xs mute" style="margin:10px 0 4px">Lấy tự động từ ho-so.md (tên riêng, đoán theo chữ hoa)</p><div class="row" style="gap:4px">${chips(p.profile, "Chưa có ho-so.md.")}</div>`;
    $("#stPhraseSave").onclick = () => api("/api/phrases", { method: "PUT", json: { text: $("#stPhraseText").value } })
      .then(r => { $("#stPhraseText").value = r.custom.join("\n"); toast(`Đã lưu ${r.custom.length} cụm từ.`); }).catch(e => toast(e.message, "error"));
  }).catch(() => {});
  const showRescore = r => { if ($("#stRescoreMsg")) $("#stRescoreMsg").textContent = r.changed ? `${r.changed} lượt cần tính lại (${r.legacy} lượt cũ chưa có mức lỗi).` : "Tất cả lượt đã theo cách mới."; };
  api("/api/grammar/rescore").then(showRescore).catch(() => {});
  $("#stRescore").onclick = async () => {
    try {
      const r = await api("/api/grammar/rescore", { method: "POST" });
      toast(r.changed ? `Đã tính lại ${r.changed} lượt và điểm của ${r.sessions} buổi.` : "Không có lượt nào cần tính lại.");
      showRescore({ changed: 0, legacy: 0 });
    } catch (e) { toast(e.message, "error"); }
  };
  const u = await refreshUsage();
  if (u && $("#stUsage")) {
    const m = u.stt_seconds / 60, ml = u.stt_limit / 60;
    $("#stUsage").innerHTML = `<div class="subscores">
      <div class="subscore"><span>Chấm phát âm: ${m.toFixed(1)} / ${ml} phút</span><b>${Math.round(m * 100 / ml)}%</b>${bar(m, ml, m / ml > .8 ? "bad" : "")}</div>
      <div class="subscore"><span>Đọc thành tiếng: ${u.tts_chars.toLocaleString("vi-VN")} / ${u.tts_limit.toLocaleString("vi-VN")} ký tự</span><b>${Math.round(u.tts_chars * 100 / u.tts_limit)}%</b>${bar(u.tts_chars, u.tts_limit, u.tts_chars / u.tts_limit > .8 ? "bad" : "")}</div></div>
      <p class="mute small" style="margin:12px 0 0">Tháng ${esc(u.month)}. Câu đã đọc được lưu cache nên nghe lại không tốn hạn mức.</p>`;
  }
}

// ============================================================ phím tắt màn luyện
const typing = e => e.target.closest("input, textarea, select, [contenteditable]");
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && ($("#runRoot") || $("#sumRoot")) && !e.repeat) { e.preventDefault(); return exitRun(); }  // Esc = nút ← ở góc trái
  if (!$("#runRoot") || e.ctrlKey || e.metaKey || e.altKey || typing(e)) return;
  if (e.code === "Space") { e.preventDefault(); if (!e.repeat) doRecord(); }
  else if (e.key === "ArrowLeft") { e.preventDefault(); goPrev(); }
  else if (e.key === "ArrowRight") { e.preventDefault(); goNext(); }
  else if (e.key === "r" || e.key === "R") { if (!Rec.active && (S.turns[S.idx] || []).length) doRecord(); }
});
document.addEventListener("keyup", e => { if (e.code === "Space" && $("#runRoot") && !typing(e)) e.preventDefault(); });  // không để Space bấm luôn nút đang focus

// ============================================================ khởi động
api("/api/scales").then(x => { SCALES = x; }).catch(() => {});
renderNav();
applySide();
refreshUsage();
route();
