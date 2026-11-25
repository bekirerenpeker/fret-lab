// Wrapper around the channel lanes: owns the shared view (time at the center line + zoom)
// and the playback.
// - drag with the left mouse button to pan, mouse wheel to zoom
// - play/pause button and slider below show / set the same time
// - playback uses Web Audio: source -> splitter -> one gain per channel (mute) -> speakers
// Lanes (waveform.js) inside it listen to its "viewchange" event, so everything stays in
// sync in the browser without a round trip to Python.
export default {
  template: `
    <div data-audio-view style="width: 100%">
      <div
        :style="{ cursor: dragging ? 'grabbing' : 'grab', userSelect: 'none', touchAction: 'none' }"
        @pointerdown="onPointerDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerUp"
        @wheel.prevent="onWheel"
      >
        <slot />
      </div>
      <div class="row items-center no-wrap q-mt-sm" style="gap: 1rem">
        <q-btn round flat dense :icon="playing ? 'pause' : 'play_arrow'"
               :loading="!ready" :disable="!ready" @click="togglePlay" />
        <span>{{ format(time) }}</span>
        <q-slider class="col" :model-value="time" @update:model-value="seek"
                  :min="0" :max="duration" :step="0" />
        <span>{{ format(duration) }}</span>
      </div>
    </div>
  `,
  props: {
    duration: Number, // seconds
    initial_time: Number,
    initial_zoom: Number,
    min_visible: Number, // smallest number of seconds the view can zoom in to
    audio_url: String,
    segments: Array, // regions after "topmost wins": [{start, end, color}], non-overlapping
  },
  data() {
    return {
      time: this.initial_time,
      zoom: this.initial_zoom,
      dragging: null,
      playing: false,
      ready: false, // audio downloaded and decoded
    };
  },
  watch: {
    time() { this.publish(); },
    zoom() { this.publish(); },
    segments() { this.publish(); },
  },
  mounted() {
    this.muted = []; // muted[channel] = true/false (not reactive: only used by the audio graph)
    this.publish();
    this.loadAudio();
    // spacebar = play / pause, except while typing in a text field
    this.onKeyDown = (e) => {
      if (e.code !== "Space" || e.repeat) return;
      const target = e.target;
      if (target.closest("input, textarea, [contenteditable='true']")) return;
      e.preventDefault(); // no page scroll, no "click" on a focused button
      this.togglePlay();
    };
    window.addEventListener("keydown", this.onKeyDown);
  },
  unmounted() {
    window.removeEventListener("keydown", this.onKeyDown);
    this.stopSource();
    if (this.audioContext) this.audioContext.close();
  },
  methods: {
    // called from Python (AudioView.get_time): the time at the center line
    getTime() {
      return this.time;
    },
    // ---------- view ----------

    // tell the lanes about the current view
    publish() {
      this.$el.audioView = { time: this.time, zoom: this.zoom, segments: this.segments || [] };
      this.$el.dispatchEvent(new CustomEvent("viewchange", { detail: this.$el.audioView }));
    },
    clampTime(value) {
      return Math.min(Math.max(value, 0), this.duration);
    },
    // width (px) of the waveform area, to convert mouse pixels to seconds
    laneWidth() {
      const canvas = this.$el.querySelector("canvas");
      return (canvas && canvas.clientWidth) || this.$el.clientWidth;
    },
    onPointerDown(e) {
      if (e.button !== 0) return; // left mouse button only
      if (e.target.closest("button")) return; // let the mute buttons be clicked
      // pause while dragging, continue from the new position afterwards
      this.dragging = { x: e.clientX, time: this.time, wasPlaying: this.playing };
      if (this.playing) this.pause();
      e.currentTarget.setPointerCapture(e.pointerId); // keep dragging even outside the view
    },
    onPointerMove(e) {
      if (!this.dragging) return;
      const secPerPx = this.duration / this.zoom / this.laneWidth();
      // dragging right pulls the waveform right, so the time at the center goes back
      this.time = this.clampTime(this.dragging.time - (e.clientX - this.dragging.x) * secPerPx);
    },
    onPointerUp() {
      if (!this.dragging) return;
      const wasPlaying = this.dragging.wasPlaying;
      this.dragging = null;
      if (wasPlaying) this.play();
    },
    onWheel(e) {
      // scroll up = zoom in, down = zoom out; zooms around the center line
      const step = e.deltaMode === 0 ? e.deltaY * 0.002 : e.deltaY * 0.05; // pixels vs lines
      const maxZoom = Math.max(1, this.duration / this.min_visible);
      this.zoom = Math.min(Math.max(this.zoom * Math.exp(-step), 1), maxZoom);
    },
    // slider moved by the user: jump there (and keep playing from there if playing)
    seek(value) {
      this.time = this.clampTime(value);
      if (this.playing) this.startSource(this.time);
    },
    format(seconds) {
      const s = Math.floor(seconds || 0);
      return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    },

    // ---------- playback ----------

    async loadAudio() {
      try {
        this.audioContext = new AudioContext();
        const response = await fetch((window.path_prefix || "") + this.audio_url);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        this.buffer = await this.audioContext.decodeAudioData(await response.arrayBuffer());
      } catch (error) {
        console.error("FretLab: could not load audio", error);
        return; // button stays disabled
      }
      // audio graph: splitter -> one gain per channel -> (merger) -> speakers
      const ctx = this.audioContext;
      const channels = this.buffer.numberOfChannels;
      this.splitter = ctx.createChannelSplitter(channels);
      const merger = channels > 1 ? ctx.createChannelMerger(channels) : null;
      this.gains = [];
      for (let c = 0; c < channels; c++) {
        const gain = ctx.createGain();
        gain.gain.value = this.muted[c] ? 0 : 1;
        this.splitter.connect(gain, c);
        if (merger) gain.connect(merger, 0, c); // channel c stays channel c (left/right)
        else gain.connect(ctx.destination); // mono plays on both speakers
        this.gains.push(gain);
      }
      if (merger) merger.connect(ctx.destination);
      this.ready = true;
    },
    // called from Python (AudioView.set_muted)
    setMuted(channel, muted) {
      this.muted[channel] = muted;
      const gain = this.gains && this.gains[channel];
      // short fade instead of an instant jump, to avoid a click
      if (gain) gain.gain.setTargetAtTime(muted ? 0 : 1, this.audioContext.currentTime, 0.01);
    },
    togglePlay() {
      if (this.playing) this.pause();
      else this.play();
    },
    async play() {
      if (!this.ready) return;
      await this.audioContext.resume(); // browsers start audio suspended until a click
      if (this.time >= this.duration) this.time = 0; // at the end: start over
      this.playing = true;
      this.startSource(this.time);
      this.tick();
    },
    pause() {
      this.playing = false;
      this.stopSource();
      cancelAnimationFrame(this.frame);
    },
    // (re)start the audio at `offset` seconds; a buffer source can only be started once,
    // so every play / seek makes a new one
    startSource(offset) {
      this.stopSource();
      const source = this.audioContext.createBufferSource();
      source.buffer = this.buffer;
      source.connect(this.splitter);
      source.onended = () => {
        // only the current source reaching the end stops playback (not a replaced one)
        if (this.source === source && this.playing) {
          this.playing = false;
          this.source = null;
          this.time = this.duration;
        }
      };
      source.start(0, offset);
      this.source = source;
      this.startedAt = this.audioContext.currentTime;
      this.startOffset = offset;
    },
    stopSource() {
      if (!this.source) return;
      const source = this.source;
      this.source = null; // set first, so its onended doesn't count as reaching the end
      source.stop();
      source.disconnect();
    },
    // every animation frame while playing: move the time to where the audio is
    tick() {
      if (!this.playing) return;
      const elapsed = this.audioContext.currentTime - this.startedAt;
      this.time = this.clampTime(this.startOffset + elapsed);
      this.frame = requestAnimationFrame(() => this.tick());
    },
  },
};
