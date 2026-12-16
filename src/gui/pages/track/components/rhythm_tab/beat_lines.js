// Beat / bar lines over the lanes inside it (the lanes go in its slot), bar numbers in a strip on top,
// and an info line below. Lives inside an AudioView (audio_view.js) and follows its "viewchange" event
// like the waveforms do; it draws only over the waveforms' time area (measured), not the mute buttons.
const NUMBER_STRIP = 18; // px above the lanes for the bar numbers
const MIN_BEAT_GAP = 4; // px: closer beat lines are not drawn (zoomed far out)
const MIN_BAR_GAP = 10; // px: closer bar lines are thinned out (every 2nd, 4th, ... one)
const MIN_LABEL_GAP = 28; // px between bar numbers
const TEMPO_WINDOW = 8; // beat intervals looked at for the tempo around the playhead
// bar fit tint (quantized tab): how far notes were moved / how many merged before a bar is fully tinted
const FIT_ERROR_OK = 0.05; // beats of average movement that are still fine (no tint)
const FIT_ERROR_BAD = 0.15; // beats: full tint
const FIT_MERGED_BAD = 4; // merged notes in a bar: full tint
const FIT_MIN_TINT = 0.15; // weaker than this: not tinted
const FIT_TINT_ALPHA = 0.28; // at full strength
// problem tint (fretting tab): bars with left-out notes / big stretches / hard jumps
const PROBLEM_TINT_ALPHA = 0.22; // at full strength
const PROBLEM_FULL = 3; // problems in a bar for the full tint (a left-out note counts double)

// colours come from the theme (gui/theme.py), read when drawing; redrawn when it changes
const theme = (name) => window.fretlabColor(name);

// index of the first value >= t in a sorted array
function lowerBound(values, t) {
  let lo = 0;
  let hi = values.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (values[mid] < t) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

// average spacing (seconds) of sorted times, Infinity under 2
function averageGap(times) {
  return times.length > 1 ? (times[times.length - 1] - times[0]) / (times.length - 1) : Infinity;
}

export default {
  template: `
    <div style="width: 100%">
      <div ref="area" style="position: relative; width: 100%; padding-top: ${NUMBER_STRIP}px">
        <slot />
        <canvas ref="canvas"
                style="position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none"></canvas>
      </div>
      <div class="text-sm text-soft q-mt-xs">{{ info }}</div>
    </div>
  `,
  props: {
    duration: Number, // seconds
    beats: Array, // seconds
    downbeats: Array, // seconds, bar starts (bar 1, 2, 3, ...)
    beats_per_bar: Number, // most common, or null
    bar_fit: Array, // optional, flat per bar: [start_sec, end_sec, error_beats, merged, free (0/1), ...]
    problems: Array, // optional, flat per hard bar: [start_sec, end_sec, left_out, stretches, jumps, ...]
  },
  data() {
    return { viewTime: 0, viewZoom: 1 };
  },
  computed: {
    info() {
      const parts = [];
      if (this.beats_per_bar) parts.push(`${this.beats_per_bar} beats per bar`);
      const bpm = this.tempoAt(this.viewTime);
      if (bpm) parts.push(`${Math.round(bpm)} BPM here`);
      const fit = this.fitAt(this.viewTime);
      if (fit) parts.push(fit);
      const problem = this.problemAt(this.viewTime);
      if (problem) parts.push(problem);
      return parts.length ? parts.join(" · ") : "No beats found";
    },
  },
  watch: {
    beats() { this.draw(); },
    downbeats() { this.draw(); },
    bar_fit() { this.draw(); },
    problems() { this.draw(); },
  },
  mounted() {
    this.host = this.$el.closest("[data-audio-view]");
    if (this.host) {
      this.onView = (e) => {
        this.viewTime = e.detail.time;
        this.viewZoom = e.detail.zoom;
        this.draw();
      };
      this.host.addEventListener("viewchange", this.onView);
      if (this.host.audioView) {
        this.viewTime = this.host.audioView.time;
        this.viewZoom = this.host.audioView.zoom;
      }
    }
    this.resizeObserver = new ResizeObserver(() => this.draw());
    this.resizeObserver.observe(this.$refs.area);
    this.onTheme = () => this.draw();
    window.addEventListener("fretlab-theme", this.onTheme);
    this.draw();
  },
  unmounted() {
    window.removeEventListener("fretlab-theme", this.onTheme);
    this.resizeObserver.disconnect();
    if (this.host) this.host.removeEventListener("viewchange", this.onView);
  },
  methods: {
    // BPM from the median spacing of the beats around t (null under 2 beats)
    tempoAt(t) {
      const beats = this.beats || [];
      if (beats.length < 2) return null;
      const nearest = Math.min(lowerBound(beats, t), beats.length - 2);
      const first = Math.max(0, nearest - TEMPO_WINDOW / 2);
      const intervals = [];
      for (let i = first; i < Math.min(first + TEMPO_WINDOW, beats.length - 1); i++) {
        intervals.push(beats[i + 1] - beats[i]);
      }
      intervals.sort((a, b) => a - b);
      const mid = intervals.length >> 1;
      const median = intervals.length % 2 ? intervals[mid] : (intervals[mid - 1] + intervals[mid]) / 2;
      return median > 0 ? 60 / median : null;
    },
    // 0..1: how badly a bar fits the grid (0 = fine; free time is never tinted)
    fitStrength(error, merged, free) {
      if (free) return 0;
      const byError = (error - FIT_ERROR_OK) / (FIT_ERROR_BAD - FIT_ERROR_OK);
      const s = Math.min(1, Math.max(byError, merged / FIT_MERGED_BAD, 0));
      return s >= FIT_MIN_TINT ? s : 0;
    },
    // info text for the bar at time t (only when bar_fit is given)
    fitAt(t) {
      const fit = this.bar_fit || [];
      for (let i = 0; i < fit.length; i += 5) {
        if (fit[i] <= t && t < fit[i + 1]) {
          if (fit[i + 4]) return "free time here";
          let text = `notes moved ${fit[i + 2].toFixed(2)} beats on average here`;
          if (fit[i + 3]) text += `, ${fit[i + 3]} merged`;
          return text;
        }
      }
      return null;
    },
    // info text for a hard bar at time t (only when problems are given)
    problemAt(t) {
      const p = this.problems || [];
      for (let i = 0; i < p.length; i += 5) {
        if (p[i] <= t && t < p[i + 1]) {
          const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
          const parts = [];
          if (p[i + 2]) parts.push(plural(p[i + 2], "note left out", "notes left out"));
          if (p[i + 3]) parts.push(plural(p[i + 3], "big stretch", "big stretches"));
          if (p[i + 4]) parts.push(plural(p[i + 4], "hard jump", "hard jumps"));
          return parts.join(", ") + " here";
        }
      }
      return null;
    },
    // [left x, width] of the time area: where the waveforms are drawn
    timeArea(width) {
      const wave = this.$refs.area.querySelector("[data-waveform] canvas");
      if (wave) {
        const own = this.$refs.canvas.getBoundingClientRect();
        const r = wave.getBoundingClientRect();
        if (r.width > 0) return [r.left - own.left, r.width];
      }
      return [0, width];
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
      ctx.save();
      ctx.beginPath();
      ctx.rect(x0, 0, areaWidth, height);
      ctx.clip();

      const visible = this.duration / this.viewZoom; // seconds across the width
      const start = this.viewTime - visible / 2; // seconds at the left edge
      const end = start + visible;
      const pxPerSec = areaWidth / visible;
      const toX = (t) => x0 + (t - start) * pxPerSec;
      const beats = this.beats || [];
      const downbeats = this.downbeats || [];

      // bars that fit the grid badly: a warm tint behind the lines
      const fit = this.bar_fit || [];
      for (let i = 0; i < fit.length; i += 5) {
        if (fit[i + 1] < start || fit[i] > end) continue;
        const s = this.fitStrength(fit[i + 2], fit[i + 3], fit[i + 4]);
        if (!s) continue;
        ctx.fillStyle = theme("fit-tint");
        ctx.globalAlpha = s * FIT_TINT_ALPHA;
        const x = toX(fit[i]);
        ctx.fillRect(x, NUMBER_STRIP, toX(fit[i + 1]) - x, height - NUMBER_STRIP);
        ctx.globalAlpha = 1;
      }

      // bars that are hard to play: a red tint
      const problems = this.problems || [];
      for (let i = 0; i < problems.length; i += 5) {
        if (problems[i + 1] < start || problems[i] > end) continue;
        const count = 2 * problems[i + 2] + problems[i + 3] + problems[i + 4];
        const s = Math.min(1, 0.35 + (0.65 * (count - 1)) / (PROBLEM_FULL - 1));
        ctx.fillStyle = theme("problem-tint");
        ctx.globalAlpha = s * PROBLEM_TINT_ALPHA;
        const x = toX(problems[i]);
        ctx.fillRect(x, NUMBER_STRIP, toX(problems[i + 1]) - x, height - NUMBER_STRIP);
        ctx.globalAlpha = 1;
      }

      // beat lines (over the lanes only), left out when they would be a blur
      if (averageGap(beats) * pxPerSec >= MIN_BEAT_GAP) {
        ctx.fillStyle = theme("beat-line");
        for (let i = lowerBound(beats, start); i < beats.length && beats[i] <= end; i++) {
          ctx.fillRect(Math.round(toX(beats[i])), NUMBER_STRIP, 1, height - NUMBER_STRIP);
        }
      }

      // bar lines + numbers: every bar, or every 2nd / 4th / ... one when zoomed far out
      const barGap = averageGap(downbeats) * pxPerSec;
      let lineStep = 1;
      while (barGap * lineStep < MIN_BAR_GAP) lineStep *= 2;
      let labelStep = lineStep;
      while (barGap * labelStep < MIN_LABEL_GAP) labelStep *= 2;
      ctx.font = "11px sans-serif";
      ctx.textBaseline = "middle";
      ctx.textAlign = "left";
      // from one bar before the left edge, so its number shows while its line is just off screen
      for (let i = Math.max(0, lowerBound(downbeats, start) - 1); i < downbeats.length && downbeats[i] <= end; i++) {
        if (i % lineStep) continue;
        const x = Math.round(toX(downbeats[i]));
        ctx.fillStyle = theme("bar-line");
        ctx.fillRect(x, 2, 1.5, height - 2);
        if (i % labelStep === 0) {
          ctx.fillStyle = theme("soft");
          ctx.fillText(String(i + 1), x + 4, NUMBER_STRIP / 2);
        }
      }
      ctx.restore();
    },
  },
};
