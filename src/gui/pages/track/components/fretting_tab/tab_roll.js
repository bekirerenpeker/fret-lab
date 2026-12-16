// Tab roll: the fretting over time. One lane per string (highest on top, its tuning on the left), each note
// its fret number at its start on its string + a faint bar for how long it sounds, a hand-position lane
// below the strings, notes that were left out as red marks in a strip above them. Hover a note for what it is.
// Above it a fretboard: the hand at the current time (the playhead) as the fretting thinks it is: the hand's
// frets shaded, the pressed frets as dots with the finger pressing them (held ones fainter), barres / partial
// barres as bars, the strings sounding in color (just played brighter than still ringing).
// Lives inside an AudioView (audio_view.js) and follows its "viewchange" event like the piano roll, lining
// up with the waveform canvases below it (measured).
// Right-click a note to hear it (or keep the right button down and move over notes): it lights up (on its
// string and on the fretboard) with its name while it sounds.
const LEFT_STRIP = 14; // px above the strings: left-out notes
const STRING_LANE = 24; // px per string
const HAND_LANE = 20; // px below the strings: the hand position
const NUMBERS_MIN_PX_PER_SEC = 50; // zoomed out further: fret numbers become small marks
const HOVER_PX = 8; // how close to a fret number / mark counts as on it
const NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const STROKE_MIN_PX = 6; // closer together than this: no stroke arrows (zoomed too far out)

// colours come from the theme (gui/theme.py), read when drawing; redrawn when it changes
const theme = (name) => window.fretlabColor(name);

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

// ----- the fretboard -----
const BOARD_PAD = 9; // px above the highest / below the lowest string
const BOARD_STRING = 12; // px between strings
const BOARD_NUMBERS = 14; // px under the board: fret numbers
const BOARD_OPEN_ROOM = 18; // px left of the nut: open-string marks
const INLAYS = [3, 5, 7, 9, 12, 15, 17, 19, 21, 24];
const LIT_FADE_MS = 300; // fades out over its last this many ms
const LIT_VELOCITY = 0.8; // the roll has no velocities: clicked notes play at this one
const HIT_PX = 6; // a press / sweep hits the closest fret number within this distance of its box

function noteName(midi) {
  return `${NAMES[((midi % 12) + 12) % 12]}${Math.floor(midi / 12) - 1}`;
}

export default {
  template: `
    <div style="width: 100%; min-width: 0">
      <canvas ref="board" :style="{ display: 'block', width: '100%', height: boardHeight + 'px' }"></canvas>
      <div ref="box" :style="{ position: 'relative', width: '100%', minWidth: 0, height: totalHeight + 'px' }"
           @mousemove="onMove" @mouseleave="hover = null">
        <canvas ref="canvas" style="position: absolute; inset: 0; width: 100%; height: 100%"></canvas>
        <div v-if="hover" class="text-caption"
             :style="{ position: 'absolute', left: hover.x + 'px', top: hover.y + 'px', pointerEvents: 'none',
                       background: 'var(--q-tooltip-bg)', color: 'var(--q-tooltip-text)', padding: '2px 6px', borderRadius: '4px',
                       whiteSpace: 'nowrap', zIndex: 10 }">{{ hover.text }}</div>
      </div>
    </div>
  `,
  props: {
    duration: Number, // seconds
    strings: Array, // open strings' names, low -> high (without the capo)
    capo: Number,
    notes: Array, // flat: [start_sec, end_sec, string (1 = highest), fret, pitch, flags (1 bass, 2 harmonic: fret = node, 4 fretted harmonic: touched 12 above,
    //               8 / 16 / 32 hammer-on / pull-off / slide from the note before on its string), ...]
    left_out: Array, // flat: [start_sec, end_sec, pitch, out of range (0/1), ...]
    hand: Array, // flat per step: [start_sec, position, reach, fretted (0/1), ...]
    shapes: Array, // per step: [barre [fret, from, to] or [], partials [[fret, from, to], ...], held [[string, fret], ...],
    //                            fingers [[finger 1-4, fret, from string, to string], ...]]
    max_fret: Number, // the highest fret on the neck (not counted from the capo)
    strokes: Array, // flat: [start_sec, 1 down / -1 up, from the audio (0/1), ...]: arrows in the top strip
  },
  data() {
    return { viewTime: 0, viewZoom: 1, viewSegments: [], hover: null };
  },
  computed: {
    count() { return (this.strings || []).length || 6; },
    totalHeight() { return LEFT_STRIP + this.count * STRING_LANE + HAND_LANE; },
    boardHeight() { return 2 * BOARD_PAD + (this.count - 1) * BOARD_STRING + BOARD_NUMBERS; },
  },
  watch: {
    notes() { this.lit = []; this.draw(); },
    left_out() { this.draw(); },
    hand() { this.draw(); },
    shapes() { this.draw(); },
    strokes() { this.draw(); },
    max_fret() { this.draw(); },
    strings() { this.$nextTick(this.draw); },
    capo() { this.draw(); },
  },
  mounted() {
    this.host = this.$el.closest("[data-audio-view]");
    this.resizeObserver = new ResizeObserver(() => this.draw());
    if (this.host) {
      this.onView = (e) => {
        this.viewTime = e.detail.time;
        this.viewZoom = e.detail.zoom;
        this.viewSegments = e.detail.segments;
        this.hover = null;
        this.draw();
      };
      this.host.addEventListener("viewchange", this.onView);
      if (this.host.audioView) {
        this.viewTime = this.host.audioView.time;
        this.viewZoom = this.host.audioView.zoom;
        this.viewSegments = this.host.audioView.segments;
      }
      this.resizeObserver.observe(this.host); // the waveforms can move: stay aligned
    }
    this.resizeObserver.observe(this.$refs.box);
    this.lit = []; // clicked notes sounding now: [{i, until (ms, performance.now)}]
    this.onRollPress = (e) => {
      if (this.playAt(e.detail.clientX, e.detail.clientY, true)) e.detail.hit = true;
    };
    this.onRollSweep = (e) => this.playAt(e.detail.clientX, e.detail.clientY, false);
    this.$refs.box.addEventListener("rollpress", this.onRollPress);
    this.$refs.box.addEventListener("rollsweep", this.onRollSweep);
    this.onTheme = () => this.draw();
    window.addEventListener("fretlab-theme", this.onTheme);
    this.draw();
  },
  unmounted() {
    window.removeEventListener("fretlab-theme", this.onTheme);
    this.resizeObserver.disconnect();
    this.$refs.box.removeEventListener("rollpress", this.onRollPress);
    this.$refs.box.removeEventListener("rollsweep", this.onRollSweep);
    cancelAnimationFrame(this.litFrame);
    if (this.host) this.host.removeEventListener("viewchange", this.onView);
  },
  methods: {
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
    // seconds <-> x for the current view
    mapping(width) {
      const [x0, areaWidth] = this.timeArea(width);
      const visible = this.duration / this.viewZoom;
      const start = this.viewTime - visible / 2;
      const secPerPx = visible / areaWidth;
      return { x0, areaWidth, start, visible, secPerPx, toX: (t) => x0 + (t - start) / secPerPx };
    },
    laneY(string) { // middle of a string's lane (1 = highest, on top)
      return LEFT_STRIP + (string - 0.5) * STRING_LANE;
    },
    draw() {
      this.drawRoll();
      this.drawBoard();
    },
    drawRoll() {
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

      const { x0, areaWidth, start, visible, secPerPx, toX } = this.mapping(width);
      const n = this.count;
      const names = this.strings || [];
      const stringsBottom = LEFT_STRIP + n * STRING_LANE;
      const color = theme("primary");

      // ----- labels (left strip): tuning per string, "hand", the capo -----
      const labelWidth = Math.max(0, x0 - 4);
      if (labelWidth > 0) {
        ctx.fillStyle = theme("label-bg");
        ctx.fillRect(0, 0, labelWidth, height);
        ctx.font = "11px sans-serif";
        ctx.textBaseline = "middle";
        ctx.textAlign = "right";
        ctx.fillStyle = theme("soft");
        for (let s = 1; s <= n; s++) {
          const name = names[n - s];
          if (name) ctx.fillText(name, labelWidth - 4, this.laneY(s));
        }
        ctx.fillStyle = theme("faint");
        ctx.fillText("hand", labelWidth - 4, stringsBottom + HAND_LANE / 2);
        if (this.capo) ctx.fillText(`capo ${this.capo}`, labelWidth - 4, LEFT_STRIP / 2 + 1);
        ctx.fillStyle = theme("label-border");
        ctx.fillRect(labelWidth - 1, 0, 1, height);
      }

      // ----- time area -----
      ctx.save();
      ctx.beginPath();
      ctx.rect(x0, 0, areaWidth, height);
      ctx.clip();
      const tFirst = start;
      const tLast = start + visible;

      // before the start / after the end of the track
      ctx.fillStyle = theme("outside");
      const songStartX = toX(0);
      const songEndX = toX(this.duration);
      if (songStartX > x0) ctx.fillRect(x0, 0, songStartX - x0, height);
      if (songEndX < x0 + areaWidth) ctx.fillRect(songEndX, 0, x0 + areaWidth - songEndX, height);

      // region tint (same "topmost wins" pieces as the waveforms)
      ctx.globalAlpha = 0.12;
      for (const segment of this.viewSegments || []) {
        const a = Math.max(x0, Math.round(toX(segment.start)));
        const b = Math.min(x0 + areaWidth, Math.round(toX(segment.end)));
        if (b <= a) continue;
        ctx.fillStyle = segment.color;
        ctx.fillRect(a, 0, b - a, height);
      }
      ctx.globalAlpha = 1;

      // string lines (lower strings a bit thicker, like real strings)
      for (let s = 1; s <= n; s++) {
        ctx.fillStyle = theme("string");
        const thick = 1 + (s - 1) / Math.max(1, n - 1);
        ctx.fillRect(x0, Math.round(this.laneY(s) - thick / 2), areaWidth, thick);
      }
      // the hand lane's border
      ctx.fillStyle = theme("lane-border");
      ctx.fillRect(x0, stringsBottom, areaWidth, 1);

      const notes = this.notes || [];
      const numbers = 1 / secPerPx >= NUMBERS_MIN_PX_PER_SEC;

      // how long each note sounds: a faint bar on its string
      ctx.globalAlpha = 0.28;
      ctx.fillStyle = color;
      for (let i = 0; i < notes.length; i += 6) {
        const s = notes[i];
        const e = notes[i + 1];
        if (e < tFirst || s > tLast) continue;
        const x = toX(s);
        ctx.fillRect(x, this.laneY(notes[i + 2]) - 4, Math.max(1, (e - s) / secPerPx), 8);
      }
      ctx.globalAlpha = 1;

      // fret numbers (or small marks when zoomed far out)
      ctx.font = "bold 12px sans-serif";
      ctx.textBaseline = "middle";
      ctx.textAlign = "center";
      for (let i = 0; i < notes.length; i += 6) {
        const s = notes[i];
        if (s < tFirst - 1 || s > tLast) continue;
        const x = toX(s);
        const y = this.laneY(notes[i + 2]);
        if (!numbers) {
          ctx.fillStyle = color;
          ctx.fillRect(x - 1, y - 5, 2, 10);
          continue;
        }
        const text = notes[i + 5] & 6 ? `<${notes[i + 3]}>` : String(notes[i + 3]);
        const w = ctx.measureText(text).width + 4;
        ctx.fillStyle = theme("fret-box");
        ctx.fillRect(x - w / 2, y - 8, w, 16);
        ctx.fillStyle = notes[i + 5] & 4 ? theme("fret-harmonic") : theme("fret-text"); // fretted harmonics in blue
        ctx.fillText(text, x, y + 1);
      }

      // hammer-ons, pull-offs, slides: "h" / "p" / "/" / "\" between the two notes, just above their string
      if (numbers) {
        ctx.font = "italic bold 11px sans-serif";
        ctx.fillStyle = theme("legato");
        for (let i = 0; i < notes.length; i += 6) {
          const kind = notes[i + 5] & 56;
          if (!kind || notes[i] < tFirst - 1 || notes[i] > tLast + 1) continue;
          const j = this.noteBefore(i);
          if (j === null) continue;
          const mark = kind & 8 ? "h" : kind & 16 ? "p" : notes[i + 3] > notes[j + 3] ? "/" : "\\";
          ctx.fillText(mark, (toX(notes[j]) + toX(notes[i])) / 2, this.laneY(notes[i + 2]) - 8);
        }
      }

      // stroke directions: arrows in the strip above the strings, just right of the strum (faint: pendulum rule)
      const strokes = this.strokes || [];
      let lastX = -Infinity;
      for (let i = 0; i < strokes.length; i += 3) {
        const s = strokes[i];
        if (s < tFirst - 1 || s > tLast) continue;
        const x = toX(s) + 9;
        if (x - lastX < STROKE_MIN_PX) continue;
        lastX = x;
        strokeArrow(ctx, x, 1, LEFT_STRIP - 1, strokes[i + 1] > 0, strokes[i + 2]);
      }

      // left-out notes: red marks in the strip above the strings
      const leftOut = this.left_out || [];
      ctx.fillStyle = theme("left-out");
      for (let i = 0; i < leftOut.length; i += 4) {
        const s = leftOut[i];
        if (s < tFirst - 1 || s > tLast) continue;
        const x = toX(s);
        ctx.beginPath(); // a small triangle pointing down at the strings
        ctx.moveTo(x - 4, 2);
        ctx.lineTo(x + 4, 2);
        ctx.lineTo(x, LEFT_STRIP - 2);
        ctx.closePath();
        ctx.fill();
      }

      // hand lane: one block per stretch of steps at the same position, "5-8" in it
      const hand = this.hand || [];
      ctx.font = "11px sans-serif";
      let b = 0;
      while (b < hand.length) {
        let e = b + 4;
        let fretted = hand[b + 3];
        while (e < hand.length && hand[e + 1] === hand[b + 1]) {
          fretted = fretted || hand[e + 3];
          e += 4;
        }
        const a = hand[b];
        const z = e < hand.length ? hand[e] : this.duration;
        if (z >= tFirst && a <= tLast) {
          const xa = toX(a);
          const xb = toX(z);
          ctx.fillStyle = fretted ? theme("hand") : theme("hand-open");
          ctx.fillRect(xa, stringsBottom + 2, Math.max(1, xb - xa - 1), HAND_LANE - 4);
          ctx.fillStyle = theme("hand-edge");
          ctx.fillRect(xa, stringsBottom + 2, 1, HAND_LANE - 4);
          const label = fretted ? `${hand[b + 1]}-${hand[b + 2]}` : "open";
          if (xb - xa > ctx.measureText(label).width + 8) {
            ctx.fillStyle = fretted ? theme("soft") : theme("subtle");
            ctx.textAlign = "left";
            ctx.fillText(label, Math.max(xa, x0) + 4, stringsBottom + HAND_LANE / 2);
          }
        }
        b = e;
      }

      // playhead: the current time is always at the center
      ctx.fillStyle = theme("playhead");
      ctx.fillRect(Math.round(x0 + areaWidth / 2), 0, 2, height);

      // clicked notes sounding now: their fret number glowing + their name above it
      const now = performance.now();
      ctx.font = "bold 12px sans-serif";
      for (const { i, until } of this.lit || []) {
        if (i + 5 >= notes.length) continue;
        ctx.save();
        ctx.globalAlpha = Math.min(1, (until - now) / LIT_FADE_MS);
        const x = toX(notes[i]);
        const y = this.laneY(notes[i + 2]);
        const text = notes[i + 5] & 6 ? `<${notes[i + 3]}>` : String(notes[i + 3]);
        const w = Math.max(16, ctx.measureText(text).width + 8);
        ctx.shadowColor = theme("lit");
        ctx.shadowBlur = 10;
        ctx.fillStyle = theme("lit");
        this.roundRect(ctx, x - w / 2, y - 9, w, 18, 4);
        ctx.shadowBlur = 0;
        ctx.fillStyle = theme("lit-text");
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(text, x, y + 1);
        this.litLabel(ctx, this.litText(i), x - w / 2, y - 10, x0 + areaWidth);
        ctx.restore();
      }
      ctx.restore();
    },
    // a clicked note's name: a dark box with white text, its bottom left at (x, y), kept inside the area
    litLabel(ctx, text, x, y, right) {
      ctx.font = "bold 11px sans-serif";
      ctx.textBaseline = "middle";
      ctx.textAlign = "left";
      const w = ctx.measureText(text).width + 10;
      const bx = Math.min(x, right - w);
      const by = Math.max(0, y - 16);
      ctx.fillStyle = theme("tooltip-bg");
      this.roundRect(ctx, bx, by, w, 16, 4);
      ctx.fillStyle = theme("tooltip-text");
      ctx.fillText(text, bx + 5, by + 8.5);
    },
    litText(i) { // "A3 · string 3, fret 2"
      const notes = this.notes;
      const fret = notes[i + 3];
      const flags = notes[i + 5];
      const where = flags & 2 ? `<${fret}>` : flags & 4 ? `fret ${fret}, touched at ${fret + 12}` : fret === 0 ? "open" : `fret ${fret}`;
      return `${noteName(notes[i + 4])} · string ${notes[i + 2]}, ${where}`;
    },
    // the note closest to a point (px in the box) within HIT_PX of its fret number's box, or null
    noteNear(mx, my, toX) {
      const notes = this.notes || [];
      let best = null;
      let bestD = HIT_PX;
      const dist = (x1, x2, y1, y2) => Math.hypot(Math.max(x1 - mx, 0, mx - x2), Math.max(y1 - my, 0, my - y2));
      for (let i = 0; i < notes.length; i += 6) {
        const xs = toX(notes[i]);
        if (Math.abs(xs - mx) > HIT_PX + 12) continue;
        const y = this.laneY(notes[i + 2]);
        const d = dist(xs - 8, xs + 8, y - 8, y + 8);
        if (d <= bestD) { best = i; bestD = d; }
      }
      return best;
    },
    // play the note near a screen point and light it up while it sounds; a sweep (again = false) skips a
    // note that is still sounding from before. Returns whether a note was played.
    playAt(clientX, clientY, again) {
      const box = this.$refs.box.getBoundingClientRect();
      const mx = clientX - box.left;
      const my = clientY - box.top;
      const { x0, areaWidth, toX } = this.mapping(this.$refs.canvas.clientWidth);
      if (mx < x0 || mx > x0 + areaWidth || my < LEFT_STRIP - HIT_PX / 2) return false;
      const i = this.noteNear(mx, my, toX);
      if (i === null || !this.host) return false;
      if (!again && this.lit.some((l) => l.i === i && l.until > performance.now())) return false;
      const notes = this.notes;
      const seconds = notes[i + 1] - notes[i];
      this.host.dispatchEvent(new CustomEvent("playnote", { detail: { pitch: notes[i + 4], seconds, velocity: LIT_VELOCITY } }));
      const speed = (this.host.audioView && this.host.audioView.speed) || 1;
      const ms = (Math.max(0.1, Math.min(seconds, 2)) / speed) * 1000;
      this.lit = this.lit.filter((l) => l.i !== i);
      this.lit.push({ i, until: performance.now() + ms });
      this.animateLit();
      return true;
    },
    // redraw every frame while a clicked note is lit (it fades out at the end)
    animateLit() {
      cancelAnimationFrame(this.litFrame);
      const now = performance.now();
      this.lit = this.lit.filter((l) => l.until > now);
      this.draw();
      if (this.lit.length) this.litFrame = requestAnimationFrame(() => this.animateLit());
    },

    // ---------- the fretboard ----------

    // the step sounding at time t (the last one started), -1 before the first
    stepAt(t) {
      const hand = this.hand || [];
      let lo = 0;
      let hi = hand.length / 4 - 1;
      let found = -1;
      while (lo <= hi) {
        const mid = (lo + hi) >> 1;
        if (hand[mid * 4] <= t + 1e-6) { found = mid; lo = mid + 1; } else hi = mid - 1;
      }
      return found;
    },
    drawBoard() {
      const canvas = this.$refs.board;
      const rollCanvas = this.$refs.canvas;
      if (!canvas || !rollCanvas) return;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (width === 0 || height === 0) return;
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      const n = this.count;
      const names = this.strings || [];
      const capo = this.capo || 0;
      const maxFret = Math.max(this.max_fret || 19, capo + 1);
      const [x0, areaWidth] = this.timeArea(rollCanvas.clientWidth);
      const left = x0 + BOARD_OPEN_ROOM; // the nut
      const right = x0 + areaWidth - 8; // the end of the board (a bit past the last fret)
      const scale = (right - left) / (1 - Math.pow(2, -(maxFret + 0.6) / 12));
      const wire = (f) => left + (1 - Math.pow(2, -f / 12)) * scale; // fret f's wire (0 = the nut)
      const middle = (f) => (wire(f - 1) + wire(f)) / 2; // where a finger presses fret f
      const y = (s) => BOARD_PAD + (s - 1) * BOARD_STRING; // string s (1 = highest, on top)
      const top = y(1) - BOARD_PAD / 2;
      const bottom = y(n) + BOARD_PAD / 2;

      // labels: the tuning, as the roll below
      const labelWidth = Math.max(0, x0 - 4);
      if (labelWidth > 0) {
        ctx.fillStyle = theme("label-bg");
        ctx.fillRect(0, 0, labelWidth, height);
        ctx.font = "10px sans-serif";
        ctx.textBaseline = "middle";
        ctx.textAlign = "right";
        ctx.fillStyle = theme("soft");
        for (let s = 1; s <= n; s++) {
          const name = names[n - s];
          if (name) ctx.fillText(name, labelWidth - 4, y(s));
        }
        ctx.fillStyle = theme("label-border");
        ctx.fillRect(labelWidth - 1, 0, 1, height);
      }

      // the board, inlays, frets, nut, fret numbers
      ctx.fillStyle = theme("board");
      ctx.fillRect(left, top, right - left, bottom - top);
      ctx.fillStyle = theme("inlay");
      for (const f of INLAYS) {
        if (f > maxFret) continue;
        const cy = (top + bottom) / 2;
        for (const dy of f % 12 === 0 ? [-BOARD_STRING, BOARD_STRING] : [0]) {
          ctx.beginPath();
          ctx.arc(middle(f), cy + dy, 3.5, 0, 2 * Math.PI);
          ctx.fill();
        }
      }
      ctx.fillStyle = theme("fret-wire");
      for (let f = 1; f <= maxFret; f++) ctx.fillRect(Math.round(wire(f)), top, 1.5, bottom - top);
      ctx.fillStyle = theme("nut");
      ctx.fillRect(left - 3, top, 3, bottom - top);
      ctx.font = "10px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = theme("faint");
      for (const f of INLAYS) if (f <= maxFret) ctx.fillText(String(f), middle(f), bottom + BOARD_NUMBERS / 2 + 1);

      // what the hand does now
      const t = this.viewTime;
      const index = this.stepAt(t);
      const hand = this.hand || [];
      const shape = (this.shapes || [])[index] || [[], [], [], []];
      const fingerOn = new Map(); // "string:fret" -> the finger pressing it
      for (const [finger, fret, from, to] of shape[3] || []) {
        for (let s = from; s <= to; s++) if (!fingerOn.has(`${s}:${fret}`)) fingerOn.set(`${s}:${fret}`, finger);
      }
      const fingerLabel = (string, fret, x, yy, color) => {
        const finger = fingerOn.get(`${string}:${fret}`);
        if (!finger) return;
        ctx.save();
        ctx.globalAlpha = 1;
        ctx.font = "bold 8px sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = color;
        ctx.fillText(String(finger), x, yy + 0.5);
        ctx.restore();
      };
      const stepStart = index >= 0 ? hand[index * 4] : Infinity;
      if (index >= 0 && hand[index * 4 + 3]) { // the hand: from the index finger's fret to the highest it reaches
        const a = wire(hand[index * 4 + 1] + capo - 1);
        const b = wire(Math.min(hand[index * 4 + 2] + capo, maxFret));
        ctx.fillStyle = theme("hand-area");
        ctx.fillRect(a, top, b - a, bottom - top);
        ctx.strokeStyle = theme("hand-area-edge");
        ctx.lineWidth = 1;
        ctx.strokeRect(a + 0.5, top + 0.5, b - a - 1, bottom - top - 1);
      }
      if (capo) { // the capo: a bar across every string just behind its fret
        ctx.fillStyle = theme("capo");
        this.roundRect(ctx, wire(capo) - 6, top - 2, 5, bottom - top + 4, 2);
      }

      // the notes sounding now: just played (this step) or still ringing from before (fretted ones only while
      // the fretting holds them down)
      const notes = this.notes || [];
      const held = new Set((shape[2] || []).map(([s, f]) => `${s}:${f}`));
      const sounding = new Map(); // string -> { fret, played }
      if (index >= 0) {
        for (let i = 0; i < notes.length; i += 6) {
          const start = notes[i];
          if (start > t + 1e-6 || notes[i + 1] <= t) continue;
          const string = notes[i + 2];
          const fret = notes[i + 3];
          const harmonic = (notes[i + 5] & 2) > 0; // touched at its node, nothing pressed: rings like an open string
          const played = Math.abs(start - stepStart) < 1e-4;
          if (!played && fret > 0 && !harmonic && !held.has(`${string}:${fret}`)) continue;
          const touched = (notes[i + 5] & 4) > 0; // a fretted harmonic: pressed, touched 12 frets above
          if (!sounding.has(string) || played) sounding.set(string, { fret, played, harmonic, touched });
        }
      }

      // strings: idle grey; the sounding part (from the fret / the nut / the capo to the bridge) in color
      for (let s = 1; s <= n; s++) {
        const thick = 1 + (s - 1) / Math.max(1, n - 1);
        ctx.fillStyle = theme("string");
        ctx.fillRect(left, Math.round(y(s) - thick / 2), right - left, thick);
        const sound = sounding.get(s);
        if (!sound) continue;
        const from = sound.fret > 0 && !sound.harmonic ? wire(sound.fret + capo) : wire(capo);
        ctx.save();
        ctx.fillStyle = sound.played ? theme("played") : theme("ringing");
        ctx.globalAlpha = sound.played ? 1 : 0.7;
        if (sound.played) { ctx.shadowColor = theme("played"); ctx.shadowBlur = 6; }
        ctx.fillRect(from, y(s) - (thick + 1.5) / 2, right - from, thick + 1.5);
        ctx.restore();
      }

      // barres (the index finger) and partial barres (another finger across adjacent strings)
      const bar = (fret, from, to, w, color) => {
        ctx.fillStyle = color;
        this.roundRect(ctx, middle(fret + capo) - w / 2, y(from) - w / 2 - 1, w, y(to) - y(from) + w + 2, w / 2);
      };
      const barre = shape[0] || [];
      if (barre.length === 3) {
        bar(barre[0], barre[1], barre[2], 12, theme("barre"));
        fingerLabel(barre[1], barre[0], middle(barre[0] + capo), y(barre[1]), theme("finger-text"));
      }
      for (const p of shape[1] || []) bar(p[0], p[1], p[2], 9, theme("partial-barre"));

      // pressed frets: dots (just played solid, ringing from before fainter); open strings: a ring at the nut
      for (const [string, sound] of sounding) {
        ctx.beginPath();
        ctx.globalAlpha = sound.played ? 1 : 0.75;
        if (sound.harmonic) { // a diamond on the node's fret wire
          const x = wire(sound.fret + capo);
          const yy = y(string);
          ctx.moveTo(x, yy - 5.5); ctx.lineTo(x + 5.5, yy); ctx.lineTo(x, yy + 5.5); ctx.lineTo(x - 5.5, yy); ctx.closePath();
          ctx.strokeStyle = sound.played ? theme("played") : theme("ringing");
          ctx.lineWidth = 2;
          ctx.stroke();
        } else if (sound.fret > 0) {
          ctx.arc(middle(sound.fret + capo), y(string), 5.5, 0, 2 * Math.PI);
          ctx.fillStyle = sound.played ? theme("played") : theme("ringing");
          ctx.fill();
          fingerLabel(string, sound.fret, middle(sound.fret + capo), y(string), theme("finger-text"));
          if (sound.touched && sound.fret + 12 + capo <= maxFret) { // the touch point: a diamond on the wire 12 frets up
            const x = wire(sound.fret + 12 + capo);
            const yy = y(string);
            ctx.beginPath();
            ctx.moveTo(x, yy - 5.5); ctx.lineTo(x + 5.5, yy); ctx.lineTo(x, yy + 5.5); ctx.lineTo(x - 5.5, yy); ctx.closePath();
            ctx.strokeStyle = sound.played ? theme("played") : theme("ringing");
            ctx.lineWidth = 2;
            ctx.stroke();
          }
        } else {
          ctx.arc(capo ? wire(capo) - 12 : left - 9, y(string), 3.5, 0, 2 * Math.PI);
          ctx.strokeStyle = sound.played ? theme("played") : theme("ringing");
          ctx.lineWidth = 2;
          ctx.stroke();
        }
        ctx.globalAlpha = 1;
      }
      // the rest of the shape (held, not sounding now; also what it grips for its next notes, and a finger staying
      // down behind a sounding fret on its string, as in a hammer-on): faint dots (not on the barre's own strings:
      // the bar shows them)
      const restOfShape = [];
      for (const [, fret, from, to] of shape[3] || []) {
        for (let s = from; s <= to; s++) restOfShape.push([s, fret]);
      }
      for (const [string, fret] of restOfShape) {
        const sound = sounding.get(string);
        if (sound && (sound.harmonic || sound.fret <= fret)) continue; // drawn as sounding (or not pressing it)
        if (barre.length === 3 && fret === barre[0] && string >= barre[1] && string <= barre[2]) continue;
        ctx.beginPath();
        ctx.arc(middle(fret + capo), y(string), 5.5, 0, 2 * Math.PI);
        ctx.fillStyle = theme("held");
        ctx.fill();
        fingerLabel(string, fret, middle(fret + capo), y(string), theme("held-text"));
      }

      // clicked notes sounding now: their string from the fret to the bridge + the fret (or the node) lit up
      const now = performance.now();
      for (const { i, until } of this.lit || []) {
        if (i + 5 >= notes.length) continue;
        const string = notes[i + 2];
        const fret = notes[i + 3];
        const harmonic = (notes[i + 5] & 2) > 0;
        const thick = 1 + (string - 1) / Math.max(1, n - 1);
        ctx.save();
        ctx.globalAlpha = Math.min(1, (until - now) / LIT_FADE_MS);
        ctx.shadowColor = theme("lit");
        ctx.shadowBlur = 8;
        ctx.fillStyle = theme("lit");
        const from = fret > 0 && !harmonic ? wire(fret + capo) : wire(capo);
        ctx.fillRect(from, y(string) - (thick + 2) / 2, right - from, thick + 2);
        ctx.beginPath();
        if (harmonic) {
          const x = wire(fret + capo);
          const yy = y(string);
          ctx.moveTo(x, yy - 6.5); ctx.lineTo(x + 6.5, yy); ctx.lineTo(x, yy + 6.5); ctx.lineTo(x - 6.5, yy); ctx.closePath();
          ctx.fill();
        } else if (fret > 0) {
          ctx.arc(middle(fret + capo), y(string), 6.5, 0, 2 * Math.PI);
          ctx.fill();
        } else {
          ctx.arc(capo ? wire(capo) - 12 : left - 9, y(string), 4.5, 0, 2 * Math.PI);
          ctx.fill();
        }
        ctx.restore();
      }
    },
    roundRect(ctx, x, y, w, h, r) {
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, y, w, h, r); else ctx.rect(x, y, w, h);
      ctx.fill();
    },

    // ---------- hover ----------

    onMove(e) {
      if (e.buttons) { this.hover = null; return; } // dragging the view
      const box = this.$refs.box.getBoundingClientRect();
      const mx = e.clientX - box.left;
      const my = e.clientY - box.top;
      const { x0, areaWidth, start, secPerPx, toX } = this.mapping(this.$refs.canvas.clientWidth);
      if (mx < x0 || mx > x0 + areaWidth) { this.hover = null; return; }
      const text = my < LEFT_STRIP ? this.leftOutAt(mx, toX) : this.noteAt(mx, my, start + (mx - x0) * secPerPx, toX);
      if (!text) { this.hover = null; return; }
      const flip = mx > box.width - 260; // near the right edge: show it left of the mouse
      this.hover = { text, x: flip ? mx - 250 : mx + 12, y: Math.max(0, my - 26) };
    },
    leftOutAt(mx, toX) {
      const leftOut = this.left_out || [];
      let best = null;
      for (let i = 0; i < leftOut.length; i += 4) {
        const d = Math.abs(toX(leftOut[i]) - mx);
        if (d <= HOVER_PX && (!best || d < best.d)) best = { d, i };
      }
      if (!best) return null;
      const i = best.i;
      const why = leftOut[i + 3] ? "out of range of the strings / frets" : "didn't fit the hand with the others";
      return `Left out: ${noteName(leftOut[i + 2])} (${why})`;
    },
    noteBefore(i) { // the note played before notes[i] on its string (index into notes), or null
      const notes = this.notes || [];
      for (let j = i - 6; j >= 0; j -= 6) if (notes[j + 2] === notes[i + 2] && notes[j] < notes[i]) return j;
      return null;
    },
    noteIndexAt(mx, my, t, toX) { // the note under the mouse (index into notes) or null; t: seconds there
      const string = Math.floor((my - LEFT_STRIP) / STRING_LANE) + 1;
      if (string < 1 || string > this.count) return null;
      const notes = this.notes || [];
      let near = null; // a fret number under the mouse
      let ringing = null; // else: the note sounding there
      for (let i = 0; i < notes.length; i += 6) {
        if (notes[i + 2] !== string) continue;
        const d = Math.abs(toX(notes[i]) - mx);
        if (d <= HOVER_PX && (!near || d < near.d)) near = { d, i };
        if (notes[i] <= t && t <= notes[i + 1]) ringing = i;
      }
      return near ? near.i : ringing;
    },
    noteAt(mx, my, t, toX) { // the hover text for the note under the mouse, or null
      const i = this.noteIndexAt(mx, my, t, toX);
      if (i === null) return null;
      const string = this.notes[i + 2];
      const notes = this.notes;
      const fret = notes[i + 3];
      const harmonic = notes[i + 5] & 2;
      const where = harmonic ? `natural harmonic at fret ${fret}`
        : notes[i + 5] & 4 ? `fretted harmonic: fret ${fret}, touched at fret ${fret + 12}` : fret === 0 ? (this.capo ? "open (at the capo)" : "open") : `fret ${fret}`;
      const neck = fret && this.capo ? ` (${fret + this.capo} on the neck)` : "";
      const voice = notes[i + 5] & 1 ? "bass" : "melody";
      const kind = notes[i + 5] & 56;
      const before = kind ? this.noteBefore(i) : null;
      const legato = before === null ? ""
        : ` · ${kind & 8 ? "hammer-on" : kind & 16 ? "pull-off" : "slide"} from ${notes[before + 3]}`;
      return `${noteName(notes[i + 4])}: string ${string}, ${where}${neck} · ${voice}${legato}`;
    },
  },
};
