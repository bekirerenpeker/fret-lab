// Piano roll: the notes as bars (time left to right, pitch bottom to top), keys on the left.
// Lives inside an AudioView (audio_view.js) and follows its "viewchange" event like the
// waveforms do, so it pans / zooms with them without a round trip to Python.
// Its time area lines up exactly with the waveform canvases below it (measured), and the
// strip left of it (where the lanes have their mute buttons) shows the keys.
// Right-click a note to hear it (or keep the right button down and move over notes): it lights up with its
// name next to it while it sounds.
// With editMarks (Quantized tab): hold the harmonic key (H by default) and move over notes to mark them as
// harmonics, the hide key (X) to hide them; with Shift held as well, the marks are taken off. The keys are set
// in the app's Settings (markKeys). Python saves them when the key is let go.
const BLACK_KEYS = new Set([1, 3, 6, 8, 10]); // pitch classes of the black keys (C = 0)
const MIN_SPAN = 12; // show at least an octave
const MARGIN = 2; // extra semitones above / below the notes found
const PITCH_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const STROKE_MIN_PX = 6; // closer together than this: no stroke arrows (zoomed too far out)
const LIT_FADE_MS = 300; // fades out over its last this many ms
const HIT_PX = 6; // a press / sweep hits the closest note within this distance of the mouse
const HIDDEN_ALPHA = 0.3; // hidden notes are drawn see-through
const PAINT_STEP_PX = 3; // painting checks for notes every this many px along the mouse's path

// colours come from the theme (gui/theme.py), read when drawing; redrawn when it changes
const theme = (name) => window.fretlabColor(name);

// a clicked note's name: a dark box with white text, its bottom left at (x, y), kept inside the canvas
function litLabel(ctx, text, x, y, width) {
  ctx.font = "bold 11px sans-serif";
  ctx.textBaseline = "middle";
  ctx.textAlign = "left";
  const w = ctx.measureText(text).width + 10;
  const bx = Math.min(Math.max(0, x), width - w);
  const by = Math.max(0, y - 18);
  ctx.fillStyle = theme("tooltip-bg");
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(bx, by, w, 16, 4); else ctx.rect(bx, by, w, 16);
  ctx.fill();
  ctx.fillStyle = theme("tooltip-text");
  ctx.fillText(text, bx + 5, by + 8.5);
}

// a stroke direction arrow: a stem from y0 to y1 with the head at the end it points to (down = towards y1)
function strokeArrow(ctx, x, y0, y1, down, sure) {
  ctx.save();
  ctx.globalAlpha = sure ? 0.9 : 0.35;
  ctx.strokeStyle = theme("stroke-arrow");
  ctx.fillStyle = theme("stroke-arrow");
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(x, y0);
  ctx.lineTo(x, y1);
  ctx.stroke();
  const tip = down ? y1 : y0;
  const back = down ? -4 : 4;
  ctx.beginPath();
  ctx.moveTo(x, tip);
  ctx.lineTo(x - 3, tip + back);
  ctx.lineTo(x + 3, tip + back);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

export default {
  template: `
    <div ref="box" :style="{ position: 'relative', width: '100%', minWidth: 0, height: height + 'px' }">
      <canvas ref="canvas" style="position: absolute; inset: 0; width: 100%; height: 100%"
        @mousemove="hover" @mouseleave="leave"></canvas>
    </div>
  `,
  props: {
    notes: Array, // flat: [start_sec, end_sec, pitch, velocity, start_sec, ...]
    duration: Number, // seconds
    height: Number, // pixels
    instruments: Array, // optional: [{name, color}], with noteInstruments: notes drawn in their instrument's
    noteInstruments: Array, // colour (only when there are several), hover shows the instrument
    strokes: Array, // optional, flat: [start_sec, 1 down / -1 up, from the audio (0/1), ...]: arrows at the top
    harmonics: Array, // optional: per note 0/1, marked as a harmonic (drawn with a bright frame)
    hidden: Array, // optional: per note 0/1, hidden (drawn see-through)
    editMarks: Boolean, // hold a mark key (+ Shift) over notes to paint marks: emits "paint_marks" {kind, on, notes}
    markKeys: Object, // the letter of each mark's key: {harmonics: "H", hidden: "X"}
  },
  data() {
    return { viewTime: 0, viewZoom: 1, viewSegments: [], hovered: null, marks: [], hides: [] };
  },
  watch: {
    notes() { this.lit = []; this.fitPitchRange(); this.draw(); },
    harmonics: { handler(value) { this.marks = [...(value || [])]; this.repaint(); this.draw(); }, immediate: true },
    hidden: { handler(value) { this.hides = [...(value || [])]; this.repaint(); this.draw(); }, immediate: true },
    noteInstruments() { this.draw(); },
    strokes() { this.draw(); },
    height() { this.$nextTick(this.draw); },
  },
  mounted() {
    this.fitPitchRange();
    this.host = this.$el.closest("[data-audio-view]");
    if (this.host) {
      this.onView = (e) => {
        this.viewTime = e.detail.time;
        this.viewZoom = e.detail.zoom;
        this.viewSegments = e.detail.segments;
        this.draw();
      };
      this.host.addEventListener("viewchange", this.onView);
      if (this.host.audioView) {
        this.viewTime = this.host.audioView.time;
        this.viewZoom = this.host.audioView.zoom;
        this.viewSegments = this.host.audioView.segments;
      }
      // the waveforms can move (layout changes): redraw so the time area stays aligned
      this.resizeObserver = new ResizeObserver(() => this.draw());
      this.resizeObserver.observe(this.host);
    } else {
      this.resizeObserver = new ResizeObserver(() => this.draw());
    }
    this.resizeObserver.observe(this.$refs.box);
    this.painting = null; // while a mark key is held: {kind, code, on, changed: Set of note indexes}
    this.mouse = null; // last mouse position over the canvas (client coordinates)
    this.onKeyDown = (e) => {
      const keys = this.markKeys || {};
      const kind = Object.keys(keys).find((k) => e.code === "Key" + keys[k]); // the marks this key paints
      if (!this.editMarks || !kind || e.repeat || this.painting || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.target.closest("input, textarea, [contenteditable='true']")) return;
      if (!this.$el.offsetParent) return; // hidden tab
      this.painting = { kind, code: e.code, on: !e.shiftKey, changed: new Set() };
      if (this.mouse) this.paintAt(this.mouse.x, this.mouse.y);
    };
    this.onKeyUp = (e) => {
      if (this.painting && e.code === this.painting.code) this.finishPaint();
    };
    this.onBlur = () => this.finishPaint();
    window.addEventListener("keydown", this.onKeyDown);
    window.addEventListener("keyup", this.onKeyUp);
    window.addEventListener("blur", this.onBlur);
    this.lit = []; // clicked notes sounding now: [{i, until (ms, performance.now)}]
    this.onRollPress = (e) => {
      if (this.playAt(e.detail.clientX, e.detail.clientY, true)) e.detail.hit = true;
    };
    this.onRollSweep = (e) => this.playAt(e.detail.clientX, e.detail.clientY, false);
    this.$el.addEventListener("rollpress", this.onRollPress);
    this.$el.addEventListener("rollsweep", this.onRollSweep);
    this.onTheme = () => this.draw();
    window.addEventListener("fretlab-theme", this.onTheme);
    this.draw();
  },
  unmounted() {
    window.removeEventListener("fretlab-theme", this.onTheme);
    window.removeEventListener("keydown", this.onKeyDown);
    window.removeEventListener("keyup", this.onKeyUp);
    window.removeEventListener("blur", this.onBlur);
    this.$el.removeEventListener("rollpress", this.onRollPress);
    this.$el.removeEventListener("rollsweep", this.onRollSweep);
    cancelAnimationFrame(this.litFrame);
    this.resizeObserver.disconnect();
    if (this.host) this.host.removeEventListener("viewchange", this.onView);
  },
  methods: {
    // the note closest to a screen point within HIT_PX of its bar (index into notes), or null
    noteNear(clientX, clientY) {
      const l = this.layout;
      if (!l) return null;
      const rect = this.$refs.canvas.getBoundingClientRect();
      const x = clientX - rect.left;
      const y = clientY - rect.top;
      if (x < l.x0 || x > l.x0 + l.areaWidth) return null;
      const notes = this.notes || [];
      const tFrom = l.start + (x - l.x0 - HIT_PX) * l.secPerPx;
      const tTo = l.start + (x - l.x0 + HIT_PX) * l.secPerPx;
      let best = null;
      let bestD = HIT_PX;
      for (let i = 0; i < notes.length; i += 4) {
        if (notes[i + 1] < tFrom || notes[i] > tTo) continue;
        const x1 = l.x0 + (notes[i] - l.start) / l.secPerPx;
        const x2 = x1 + Math.max(2, (notes[i + 1] - notes[i]) / l.secPerPx - 1);
        const y1 = (l.hi - notes[i + 2]) * l.rowHeight + (l.rowHeight - l.barHeight) / 2;
        const y2 = y1 + l.barHeight;
        const d = Math.hypot(Math.max(x1 - x, 0, x - x2), Math.max(y1 - y, 0, y - y2));
        if (d <= bestD) { best = i; bestD = d; }
      }
      return best;
    },
    // play the note near a screen point and light it up while it sounds; a sweep (again = false) skips a
    // note that is still sounding from before. Returns whether a note was played.
    playAt(clientX, clientY, again) {
      const i = this.noteNear(clientX, clientY);
      if (i === null || !this.host) return false;
      if (!again && this.lit.some((l) => l.i === i && l.until > performance.now())) return false;
      const notes = this.notes;
      const seconds = notes[i + 1] - notes[i];
      this.host.dispatchEvent(new CustomEvent("playnote", { detail: { pitch: notes[i + 2], seconds, velocity: notes[i + 3] } }));
      const speed = (this.host.audioView && this.host.audioView.speed) || 1;
      const ms = (Math.max(0.1, Math.min(seconds, 2)) / speed) * 1000;
      this.lit = this.lit.filter((l) => l.i !== i);
      this.lit.push({ i, until: performance.now() + ms });
      this.animateLit();
      return true;
    },
    // while a mark key is held: set the mark of the note near a screen point (shown at once)
    paintAt(clientX, clientY) {
      const p = this.painting;
      const i = this.noteNear(clientX, clientY);
      if (!p || i === null) return;
      const flags = p.kind === "harmonics" ? this.marks : this.hides;
      const value = p.on ? 1 : 0;
      if ((flags[i / 4] || 0) === value) return;
      flags[i / 4] = value;
      p.changed.add(i);
      this.draw();
    },
    // paint along the mouse's path from (x0, y0) to (x1, y1), so fast moves don't skip notes
    paintAlong(x0, y0, x1, y1) {
      const steps = Math.max(1, Math.ceil(Math.hypot(x1 - x0, y1 - y0) / PAINT_STEP_PX));
      for (let k = 1; k <= steps; k++) this.paintAt(x0 + ((x1 - x0) * k) / steps, y0 + ((y1 - y0) * k) / steps);
    },
    // the key was let go: send the notes changed to Python
    finishPaint() {
      const p = this.painting;
      this.painting = null;
      if (!p || !p.changed.size) return;
      const notes = [...p.changed].map((i) => [this.notes[i], this.notes[i + 2]]);
      this.$emit("paint_marks", { kind: p.kind, on: p.on, notes });
    },
    // new marks came from Python while painting: put this stroke's changes back on top
    repaint() {
      const p = this.painting;
      if (!p) return;
      const flags = p.kind === "harmonics" ? this.marks : this.hides;
      for (const i of p.changed) flags[i / 4] = p.on ? 1 : 0;
    },
    // redraw every frame while a clicked note is lit (it fades out at the end)
    animateLit() {
      cancelAnimationFrame(this.litFrame);
      const now = performance.now();
      this.lit = this.lit.filter((l) => l.until > now);
      this.draw();
      if (this.lit.length) this.litFrame = requestAnimationFrame(() => this.animateLit());
    },
    leave() {
      this.$refs.canvas.title = "";
      this.hovered = null;
      this.mouse = null;
    },
    // the note under the mouse; tooltip: its name with its instrument (when instruments are given) and its
    // marks. Paints while a mark key is held.
    hover(event) {
      const canvas = this.$refs.canvas;
      const l = this.layout;
      if (this.painting && this.mouse) this.paintAlong(this.mouse.x, this.mouse.y, event.clientX, event.clientY);
      this.mouse = { x: event.clientX, y: event.clientY };
      if (!l) return;
      const rect = canvas.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      this.hovered = null;
      if (x >= l.x0 && x <= l.x0 + l.areaWidth) {
        const pitch = l.hi - Math.floor(y / l.rowHeight);
        const t = l.start + (x - l.x0) * l.secPerPx;
        const notes = this.notes || [];
        for (let i = 0; i < notes.length; i += 4) {
          if (notes[i + 2] === pitch && t >= notes[i] && t <= notes[i + 1]) { this.hovered = i; break; }
        }
      }
      let text = "";
      const instruments = this.instruments || [];
      if (this.hovered !== null && (instruments.length || this.editMarks)) {
        const i = this.hovered;
        const pitch = this.notes[i + 2];
        text = PITCH_NAMES[((pitch % 12) + 12) % 12] + (Math.floor(pitch / 12) - 1);
        const instrument = instruments[(this.noteInstruments || [])[i / 4]];
        if (instrument) text += ` · ${instrument.name}`;
        if (this.marks[i / 4]) text += " · harmonic";
        if (this.hides[i / 4]) text += " · hidden";
        const keys = this.markKeys || {};
        if (this.editMarks) text += ` (hold ${keys.harmonics}: harmonic, ${keys.hidden}: hide; with Shift: undo)`;
      }
      if (canvas.title !== text) canvas.title = text;
    },
    // lowest / highest pitch shown: the notes found + a margin
    fitPitchRange() {
      const notes = this.notes || [];
      let lo = Infinity;
      let hi = -Infinity;
      for (let i = 2; i < notes.length; i += 4) {
        lo = Math.min(lo, notes[i]);
        hi = Math.max(hi, notes[i]);
      }
      if (lo === Infinity) { lo = 40; hi = 76; } // no notes: guitar range (E2..E5)
      lo -= MARGIN;
      hi += MARGIN;
      const missing = MIN_SPAN - (hi - lo);
      if (missing > 0) { lo -= Math.floor(missing / 2); hi += Math.ceil(missing / 2); }
      this.lowPitch = lo;
      this.highPitch = hi;
    },
    // [left x, width] of the time area: where the waveforms below are drawn
    timeArea(width) {
      const wave = this.host && this.host.querySelector("[data-waveform] canvas");
      if (wave) {
        const own = this.$refs.canvas.getBoundingClientRect();
        const r = wave.getBoundingClientRect();
        if (r.width > 0) return [r.left - own.left, r.width];
      }
      return [40, width - 40];
    },
    draw() {
      const canvas = this.$refs.canvas;
      if (!canvas) return;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (width === 0 || height === 0) return; // not visible yet (e.g. inside a hidden tab)

      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      if (!this.duration) return;

      const [x0, areaWidth] = this.timeArea(width);
      const lo = this.lowPitch;
      const hi = this.highPitch;
      const rowHeight = height / (hi - lo + 1);
      const rowY = (pitch) => (hi - pitch) * rowHeight;
      const color = theme("primary");
      const instruments = this.instruments || [];
      const noteInstruments = instruments.length > 1 ? this.noteInstruments || [] : [];

      // ----- keys (left strip) -----
      const keysWidth = Math.max(0, x0 - 4);
      if (keysWidth > 0) {
        ctx.font = `${Math.min(10, Math.max(7, rowHeight - 1))}px sans-serif`;
        ctx.textBaseline = "middle";
        ctx.fillStyle = theme("key-white");
        ctx.fillRect(0, 0, keysWidth, height);
        for (let p = lo; p <= hi; p++) {
          const pitchClass = ((p % 12) + 12) % 12;
          if (BLACK_KEYS.has(pitchClass)) { // black keys: shorter, like on a real keyboard
            ctx.fillStyle = theme("key-black");
            ctx.fillRect(0, rowY(p), keysWidth * 0.6, rowHeight);
          } else if (pitchClass === 0 || pitchClass === 5) { // border under C and F (no black key between)
            ctx.fillStyle = theme("key-border");
            ctx.fillRect(0, rowY(p) + rowHeight - 0.5, keysWidth, 0.5);
          }
          if (pitchClass === 0 && rowHeight >= 6) { // label every C: C2, C3, ...
            ctx.fillStyle = theme("muted");
            ctx.textAlign = "right";
            ctx.fillText(`C${p / 12 - 1}`, keysWidth - 2, rowY(p) + rowHeight / 2);
            ctx.textAlign = "left";
          }
        }
        ctx.fillStyle = theme("label-border");
        ctx.fillRect(keysWidth - 1, 0, 1, height);
      }

      // ----- time area -----
      ctx.save();
      ctx.beginPath();
      ctx.rect(x0, 0, areaWidth, height);
      ctx.clip();

      const visible = this.duration / this.viewZoom; // seconds across the width
      const start = this.viewTime - visible / 2; // seconds at the left edge (can be < 0)
      const secPerPx = visible / areaWidth;
      const toX = (t) => x0 + (t - start) / secPerPx;
      const barHeight = Math.max(1, rowHeight - 2);
      this.layout = { x0, areaWidth, start, secPerPx, rowHeight, hi, barHeight }; // for hover / clicks

      // rows: black-key rows a bit darker, a line under every B (octave border)
      for (let p = lo; p <= hi; p++) {
        if (BLACK_KEYS.has(((p % 12) + 12) % 12)) {
          ctx.fillStyle = theme("row-shade");
          ctx.fillRect(x0, rowY(p), areaWidth, rowHeight);
        }
        if (p % 12 === 0) {
          ctx.fillStyle = theme("octave-line");
          ctx.fillRect(x0, rowY(p) + rowHeight - 1, areaWidth, 1);
        }
      }

      // before the start / after the end of the track
      ctx.fillStyle = theme("outside");
      const songStartX = toX(0);
      const songEndX = toX(this.duration);
      if (songStartX > x0) ctx.fillRect(x0, 0, songStartX - x0, height);
      if (songEndX < x0 + areaWidth) ctx.fillRect(songEndX, 0, x0 + areaWidth - songEndX, height);

      // region tint (same "topmost wins" pieces as the waveforms)
      ctx.globalAlpha = 0.15;
      for (const segment of this.viewSegments || []) {
        const a = Math.max(x0, Math.round(toX(segment.start)));
        const b = Math.min(x0 + areaWidth, Math.round(toX(segment.end)));
        if (b <= a) continue;
        ctx.fillStyle = segment.color;
        ctx.fillRect(a, 0, b - a, height);
      }
      ctx.globalAlpha = 1;

      // notes: full-height blue bars; a white line at each note's start and a 1 px gap at its end,
      // so notes that touch each other are split by a clear white line
      const notes = this.notes || [];
      const tFirst = start;
      const tLast = start + visible;
      for (let i = 0; i < notes.length; i += 4) {
        const s = notes[i];
        const e = notes[i + 1];
        if (e < tFirst || s > tLast) continue;
        const x = toX(s);
        const w = Math.max(2, (e - s) / secPerPx - 1);
        const y = rowY(notes[i + 2]) + (rowHeight - barHeight) / 2;
        const own = noteInstruments[i / 4];
        ctx.globalAlpha = this.hides[i / 4] ? HIDDEN_ALPHA : 1;
        ctx.fillStyle = own === undefined ? color : instruments[own].color;
        ctx.fillRect(x, y, w, barHeight);
        if (w > 4) {
          ctx.fillStyle = theme("note-edge");
          ctx.fillRect(x, y, 2, barHeight); // start line
        }
        if (this.marks[i / 4]) { // a harmonic: a bright frame with a dark rim, clear on any background
          ctx.lineWidth = 3;
          ctx.strokeStyle = theme("harmonic-rim");
          ctx.strokeRect(x - 1.5, y - 1.5, w + 3, barHeight + 3);
          ctx.lineWidth = 2;
          ctx.strokeStyle = theme("harmonic-edge");
          ctx.strokeRect(x - 1, y - 1, w + 2, barHeight + 2);
        }
      }
      ctx.globalAlpha = 1;

      // stroke directions: arrows along the top (faint: from the pendulum rule)
      const strokes = this.strokes || [];
      let lastX = -Infinity;
      for (let i = 0; i < strokes.length; i += 3) {
        const s = strokes[i];
        if (s < tFirst - 1 || s > tLast) continue;
        const x = toX(s) + 4;
        if (x - lastX < STROKE_MIN_PX) continue;
        lastX = x;
        strokeArrow(ctx, x, 2, 14, strokes[i + 1] > 0, strokes[i + 2]);
      }

      // playhead: the current time is always at the center
      ctx.fillStyle = theme("playhead");
      ctx.fillRect(Math.round(x0 + areaWidth / 2), 0, 2, height);

      // clicked notes sounding now: a glowing outline + their name
      const now = performance.now();
      for (const { i, until } of this.lit || []) {
        if (i + 3 >= notes.length) continue;
        ctx.save();
        ctx.globalAlpha = Math.min(1, (until - now) / LIT_FADE_MS);
        const x = toX(notes[i]);
        const w = Math.max(2, (notes[i + 1] - notes[i]) / secPerPx - 1);
        const y = rowY(notes[i + 2]) + (rowHeight - barHeight) / 2;
        ctx.shadowColor = theme("lit");
        ctx.shadowBlur = 10;
        ctx.fillStyle = theme("lit");
        ctx.fillRect(x, y, w, barHeight);
        ctx.shadowBlur = 0;
        ctx.lineWidth = 2;
        ctx.strokeStyle = theme("lit-text");
        ctx.strokeRect(x - 1, y - 1, w + 2, barHeight + 2);
        const pitch = notes[i + 2];
        litLabel(ctx, PITCH_NAMES[((pitch % 12) + 12) % 12] + (Math.floor(pitch / 12) - 1), x, y - 2, x0 + areaWidth);
        ctx.restore();
      }
      ctx.restore();
    },
  },
};
