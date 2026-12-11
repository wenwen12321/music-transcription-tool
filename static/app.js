const $ = (id) => document.getElementById(id);
const statusEl = $("status"), progressEl = $("progress");

function setBusy(busy, text) {
  $("analyzeBtn").disabled = busy;
  $("uploadBtn").disabled = busy;
  progressEl.classList.toggle("hidden", !busy);
  if (text) statusEl.textContent = text;
}

async function handleResponse(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `分析失敗（${res.status}）`);
  return data;
}

function render(data) {
  $("results").classList.remove("hidden");
  $("genre").textContent = `${data.genre.label}（信心度 ${data.genre.confidence}）`;
  $("genreNote").textContent = data.genre.note || "";
  $("key").textContent = data.key;
  $("keyNote").textContent = `信心度 ${data.key_confidence}`;
  $("bpm").textContent = `${data.bpm} BPM`;
  document.querySelectorAll("#results .grid .card")[2].querySelector(".note").textContent =
    data.bpm_note || "BPM（每分鐘拍數）";
  const mins = Math.floor(data.duration / 60), secs = Math.round(data.duration % 60);
  $("duration").textContent = `${mins}:${String(secs).padStart(2, "0")}`;
  $("durationNote").textContent = data.truncated ? "只分析前 3 分鐘" : "完整分析";

  $("chords").innerHTML = data.chords.length
    ? data.chords.map(c => `<span class="chord">${c.chord}<small> ${fmt(c.start)}–${fmt(c.end)}</small></span>`).join("")
    : "沒有偵測到穩定的和弦。";

  const method = data.piano_method === "basic-pitch" ? "Basic Pitch 模型" : "chroma 估計（fallback）";
  $("pianoMethod").textContent = method;
  $("pianoNote").textContent = data.piano_method === "basic-pitch"
    ? "由 Basic Pitch 模型轉譜，仍可能有錯音，僅供練習參考。"
    : "未使用轉譜模型：由音高頻譜推估音符，有人聲或多樂器時會比較亂，只能當練習參考。";
  $("noteCount").textContent = `共 ${data.piano_note_count} 個音符`;
  $("midiLink").href = data.midi_url;

  renderPianoRoll(data.piano_notes, data.duration);
  renderStaff(data.piano_notes);
  statusEl.textContent = "分析完成。";
}

function fmt(s) {
  const m = Math.floor(s / 60), sec = Math.round(s % 60);
  return `${m}:${String(sec).padStart(2, "0")}`;
}

function renderPianoRoll(notes, duration) {
  const el = $("pianoroll");
  el.innerHTML = "";
  if (!notes.length) { el.textContent = "沒有音符。"; return; }
  const lo = 48, hi = 84, H = 220;
  const pxPerSec = Math.max(120, 700 / Math.max(duration, 1));
  el.style.width = "100%";
  const inner = document.createElement("div");
  inner.style.position = "relative";
  inner.style.width = `${Math.ceil(duration * pxPerSec)}px`;
  inner.style.height = `${H}px`;
  for (let t = 0; t <= duration; t += 5) {
    const line = document.createElement("div");
    line.className = "gridline"; line.style.left = `${t * pxPerSec}px`;
    inner.appendChild(line);
  }
  for (const n of notes) {
    const d = document.createElement("div");
    d.className = "note"; d.title = `${n.note} ${fmt(n.start)}`;
    const h = H / (hi - lo + 1);
    d.style.left = `${n.start * pxPerSec}px`;
    d.style.width = `${Math.max(2, (n.end - n.start) * pxPerSec)}px`;
    d.style.top = `${(hi - n.midi) * h}px`;
    d.style.height = `${Math.max(2, h - 1)}px`;
    inner.appendChild(d);
  }
  el.appendChild(inner);
}

function renderStaff(notes) {
  const el = $("staff");
  el.innerHTML = "";
  // Melody: highest note in each 0.5s slice, first 16 notes.
  const melody = [];
  for (let t = 0; t < (notes.length ? notes[notes.length - 1].end : 0) && melody.length < 16; t += 0.5) {
    const inSlice = notes.filter(n => n.start >= t && n.start < t + 0.5);
    if (inSlice.length) melody.push(inSlice.reduce((a, b) => (a.midi > b.midi ? a : b)));
  }
  if (!melody.length) { el.textContent = "沒有可顯示的旋律音符。"; return; }
  if (typeof Vex === "undefined" || !Vex.Flow) {
    el.textContent = "五線譜需要連網載入 VexFlow，目前無法載入；請看下方鋼琴捲軸與下載的 MIDI。";
    return;
  }
  try {
    const { Renderer, Stave, StaveNote, Voice, Formatter } = Vex.Flow;
    const div = document.createElement("div");
    el.appendChild(div);
    const renderer = new Renderer(div, Renderer.Backends.SVG);
    renderer.resize(720, 160);
    const ctx = renderer.getContext();
    const stave = new Stave(10, 20, 700);
    stave.addClef("treble").setContext(ctx).draw();
    const vfNotes = melody.map(n => {
      const name = n.note.slice(0, -1).toLowerCase().replace("#", "#");
      const octave = n.note.slice(-1);
      return new StaveNote({ clef: "treble", keys: [`${name}/${octave}`], duration: "q" });
    });
    const voice = new Voice({ numBeats: vfNotes.length, beatValue: 4 }).setStrict(false);
    voice.addTickables(vfNotes);
    new Formatter().joinVoices([voice]).format([voice], 620);
    voice.draw(ctx, stave);
  } catch (e) {
    el.textContent = "五線譜顯示失敗，請看下方鋼琴捲軸與下載的 MIDI。";
  }
}

$("analyzeBtn").addEventListener("click", async () => {
  const url = $("url").value.trim();
  if (!url) { statusEl.textContent = "請先貼上 YouTube 連結。"; return; }
  setBusy(true, "下載音訊並分析中，請稍等（可能需要數十秒）…");
  try {
    const res = await fetch("/api/analyze", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    render(await handleResponse(res));
  } catch (e) {
    statusEl.textContent = `失敗：${e.message}`;
  } finally { setBusy(false); }
});

$("uploadBtn").addEventListener("click", async () => {
  const file = $("file").files[0];
  if (!file) { statusEl.textContent = "請先選擇音檔。"; return; }
  setBusy(true, "分析音檔中，請稍等…");
  try {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch("/api/analyze-file", { method: "POST", body: form });
    render(await handleResponse(res));
  } catch (e) {
    statusEl.textContent = `失敗：${e.message}`;
  } finally { setBusy(false); }
});
