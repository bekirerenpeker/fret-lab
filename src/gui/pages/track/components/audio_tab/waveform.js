// Draws one channel's waveform on a canvas, centered on a time (the playhead line).
// Props come from waveform.py; peaks are ints in -127..127, one min/max pair per chunk.
// Inside an AudioView (audio_view.js) the view (time + zoom) comes from the wrapper instead
// of the time/zoom props, so all lanes stay in sync without going through Python.
// colours come from the theme (gui/theme.py), read when drawing; redrawn when it changes
const theme = (name) => window.fretlabColor(name);

export default {
  template: `
    <div ref="box" data-waveform :style="{ position: 'relative', width: '100%', minWidth: 0, height: height + 'px' }">
      <canvas ref="canvas" style="position: absolute; inset: 0; width: 100%; height: 100%"></canvas>
    </div>
  `,
  props: {
    mins: Array,
    maxs: Array,
    duration: Number, // seconds
    time: Number, // seconds at the center line (used when not inside an AudioView)
    zoom: Number, // 1 = whole track fits the width (used when not inside an AudioView)
    height: Number, // pixels
  },
  data() {
    return { viewTime: this.time, viewZoom: this.zoom, viewSegments: [] };
  },
  watch: {
    mins() { this.draw(); },
    time(value) { if (!this.host) { this.viewTime = value; this.draw(); } },
    zoom(value) { if (!this.host) { this.viewZoom = value; this.draw(); } },
    height() { this.$nextTick(this.draw); },
  },
  mounted() {
    // follow the surrounding AudioView, if there is one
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
    }
    this.resizeObserver = new ResizeObserver(() => this.draw());
    this.resizeObserver.observe(this.$refs.box);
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
    draw() {
      const canvas = this.$refs.canvas;
      if (!canvas) return;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (width === 0 || height === 0) return; // not visible yet (e.g. inside a hidden tab)

      // sharp on high-DPI screens: real pixel size = CSS size * devicePixelRatio
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      if (!this.duration) return;

      const mid = height / 2;
      const scale = mid / 127;
      const color = theme("primary");
      const visible = this.duration / this.viewZoom; // seconds across the width
      const start = this.viewTime - visible / 2; // seconds at the left edge (can be < 0)
      const secPerPx = visible / width;

      // shade the parts of the view that are before the start / after the end of the track
      ctx.fillStyle = theme("outside");
      const songStartX = (0 - start) / secPerPx;
      const songEndX = (this.duration - start) / secPerPx;
      if (songStartX > 0) ctx.fillRect(0, 0, Math.min(songStartX, width), height);
      if (songEndX < width) ctx.fillRect(Math.max(songEndX, 0), 0, width - Math.max(songEndX, 0), height);

      // region overlay: the pieces never overlap (only the topmost region per moment is sent),
      // so every spot gets exactly one see-through color; rounding to whole pixels makes
      // neighbouring pieces touch without a gap or a double-tinted line
      ctx.globalAlpha = 0.25;
      for (const segment of this.viewSegments || []) {
        const x0 = Math.max(0, Math.round((segment.start - start) / secPerPx));
        const x1 = Math.min(width, Math.round((segment.end - start) / secPerPx));
        if (x1 <= x0) continue;
        ctx.fillStyle = segment.color;
        ctx.fillRect(x0, 0, x1 - x0, height);
      }
      ctx.globalAlpha = 1;

      // center line of the waveform
      ctx.fillStyle = color;
      ctx.globalAlpha = 0.3;
      ctx.fillRect(Math.max(songStartX, 0), mid, Math.min(songEndX, width) - Math.max(songStartX, 0), 1);
      ctx.globalAlpha = 1;

      // one vertical line per pixel column: from the lowest to the highest peak under it
      const count = this.mins.length;
      const chunksPerSec = count / this.duration;
      for (let x = 0; x < width; x++) {
        const t0 = start + x * secPerPx;
        const first = Math.floor(t0 * chunksPerSec);
        const last = Math.max(first + 1, Math.floor((t0 + secPerPx) * chunksPerSec));
        if (first >= count) break; // past the end of the track
        if (last <= 0) continue; // before the start of the track
        let lo = 127;
        let hi = -127;
        for (let i = Math.max(first, 0); i < Math.min(last, count); i++) {
          if (this.mins[i] < lo) lo = this.mins[i];
          if (this.maxs[i] > hi) hi = this.maxs[i];
        }
        ctx.fillRect(x, mid - hi * scale, 1, Math.max(1, (hi - lo) * scale));
      }

      // playhead: the current time is always at the center
      ctx.fillStyle = theme("playhead");
      ctx.fillRect(Math.round(width / 2), 0, 2, height);
    },
  },
};
