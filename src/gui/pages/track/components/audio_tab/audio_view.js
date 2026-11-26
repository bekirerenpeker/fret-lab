// Wrapper around the channel lanes: owns the shared view (time at the center line + zoom)
// and the playback.
// - drag with the left mouse button to pan, mouse wheel to zoom
// - play/pause button and slider below show / set the same time
// - playback uses Web Audio: source -> splitter -> one gain per channel (mute) -> speakers
// - optional synth (notes tab): the notes are rendered into a second buffer and a toggle
//   left of play / pause switches between the audio track and that buffer
// - optional metronome (rhythm tab): a click on every beat (higher on bar starts) rendered into a
//   third buffer, played together with the audio (or synth), with its own on / off and volume
// Lanes (waveform.js) inside it listen to its "viewchange" event, so everything stays in
// sync in the browser without a round trip to Python.

// ---------- synth sound ----------
// One plucked, guitar-like tone per note: a quick attack, then a decay (longer for low notes),
// with a few overtones; released quickly at the note's end.
// Computed directly into a sample array (one wavetable lookup per sample): a full song takes well
// under a second, where the Web Audio OfflineAudioContext with one node per note took minutes.

const SYNTH_RATE = 22050; // plenty for these tones, and half the work of 44.1 kHz
const HARMONICS = [0, 1, 0.55, 0.35, 0.22, 0.12, 0.07, 0.04]; // overtone strengths (index = harmonic)
const TABLE_SIZE = 4096; // one cycle of the tone (power of 2: wraps with a bit mask)
const ATTACK_SEC = 0.004;
const RELEASE_SEC = 0.03; // fade-out time constant after the note's end
const NOTES_PER_CHUNK = 300; // let the page breathe between chunks of notes

const WAVETABLE = (() => {
  const table = new Float32Array(TABLE_SIZE);
  for (let h = 1; h < HARMONICS.length; h++) {
    for (let i = 0; i < TABLE_SIZE; i++) table[i] += HARMONICS[h] * Math.sin((2 * Math.PI * h * i) / TABLE_SIZE);
  }
  const peak = table.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
  return table.map((v) => v / peak);
})();

// notes: flat [start_sec, end_sec, pitch, velocity, ...]. isStale(): stop early (newer notes came in).
// Returns an AudioBuffer as long as the track, or null if stopped early.
async function renderNotes(notes, duration, isStale) {
  const length = Math.max(1, Math.ceil(duration * SYNTH_RATE));
  const out = new Float32Array(length);
  const attack = ATTACK_SEC * SYNTH_RATE;
  const releaseFactor = Math.exp(-1 / (RELEASE_SEC * SYNTH_RATE));
  for (let i = 0; i < notes.length; i += 4) {
    if (i % (NOTES_PER_CHUNK * 4) === 0 && i > 0) {
      await new Promise((resolve) => setTimeout(resolve, 0));
      if (isStale()) return null;
    }
    const first = Math.round(notes[i] * SYNTH_RATE);
    const endSample = Math.round(Math.max(notes[i + 1], notes[i] + 0.03) * SYNTH_RATE);
    if (first >= length) continue;
    const pitch = notes[i + 2];
    const peak = 0.25 * (0.4 + 0.6 * notes[i + 3]);
    const lowness = Math.min(1, Math.max(0, (88 - pitch) / 48)); // 1 for the low E, 0 for very high notes
    const decayFactor = Math.exp(-1 / ((0.15 + 0.6 * lowness) * SYNTH_RATE)); // low strings ring longer
    const step = ((440 * Math.pow(2, (pitch - 69) / 12)) * TABLE_SIZE) / SYNTH_RATE;
    let phase = 0;
    let amp = peak;
    for (let s = first; s < length; s++) {
      const n = s - first;
      if (n < attack) {
        out[s] += WAVETABLE[(phase | 0) & (TABLE_SIZE - 1)] * peak * (n / attack);
      } else {
        amp *= s < endSample ? decayFactor : releaseFactor;
        if (amp < 0.0005) break; // inaudible: done with this note
        out[s] += WAVETABLE[(phase | 0) & (TABLE_SIZE - 1)] * amp;
      }
      phase += step;
    }
  }
  // many notes at once could clip: scale down if needed
  let max = 0;
  for (let s = 0; s < length; s++) max = Math.max(max, Math.abs(out[s]));
  if (max > 0.9) for (let s = 0; s < length; s++) out[s] *= 0.9 / max;
  const buffer = new AudioBuffer({ length, sampleRate: SYNTH_RATE, numberOfChannels: 1 });
  buffer.copyToChannel(out, 0);
  return buffer;
}

// ---------- metronome sound ----------
// A short sine "tick" per beat with a fast decay; bar starts are higher and louder.

const CLICK_RATE = 22050;
const CLICK_SEC = 0.04; // length of one click
const CLICK_DECAY_SEC = 0.008; // decay time constant
const CLICK_BEAT = { freq: 1000, amp: 0.55 };
const CLICK_BAR = { freq: 1600, amp: 0.9 };

// beats / downbeats: seconds (downbeats are also in beats). Returns an AudioBuffer as long as the track.
function renderClicks(beats, downbeats, duration) {
  const length = Math.max(1, Math.ceil(duration * CLICK_RATE));
  const out = new Float32Array(length);
  const barStarts = new Set(downbeats.map((t) => Math.round(t * 1000)));
  const clickLength = Math.round(CLICK_SEC * CLICK_RATE);
  for (const t of beats) {
    const { freq, amp } = barStarts.has(Math.round(t * 1000)) ? CLICK_BAR : CLICK_BEAT;
    const first = Math.round(t * CLICK_RATE);
    for (let n = 0; n < clickLength && first + n < length; n++) {
      out[first + n] += amp * Math.sin((2 * Math.PI * freq * n) / CLICK_RATE) * Math.exp(-n / (CLICK_DECAY_SEC * CLICK_RATE));
    }
  }
  const buffer = new AudioBuffer({ length, sampleRate: CLICK_RATE, numberOfChannels: 1 });
  buffer.copyToChannel(out, 0);
  return buffer;
}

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
        <q-btn v-if="synth_enabled" round flat dense :icon="useSynth ? 'piano' : 'graphic_eq'"
               :color="useSynth ? 'primary' : undefined"
               :loading="useSynth && !hasSynth" @click="toggleSynth">
          <q-tooltip>{{ useSynth ? "Playing: synth (notes)" : "Playing: audio track" }}</q-tooltip>
        </q-btn>
        <template v-if="metronome_enabled">
          <q-btn round flat dense icon="av_timer" :color="useMetronome ? 'primary' : 'grey-6'"
                 @click="toggleMetronome">
            <q-tooltip>{{ useMetronome ? "Metronome: on (click on every beat, higher on bar starts)" : "Metronome: off" }}</q-tooltip>
          </q-btn>
          <div style="width: 80px">
            <q-slider :model-value="metronomeVolume" @update:model-value="setMetronomeVolume"
                      :min="0" :max="1" :step="0.05" :disable="!useMetronome" />
            <q-tooltip>Metronome volume</q-tooltip>
          </div>
        </template>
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
    synth_enabled: Boolean, // show the audio / synth toggle
    synth_notes: Array, // flat: [start_sec, end_sec, pitch, velocity, ...], rendered for the synth
    metronome_enabled: Boolean, // show the metronome toggle + volume
    click_beats: Array, // seconds: a click on each
    click_downbeats: Array, // seconds: these clicks are the higher bar-start ones
  },
  data() {
    return {
      time: this.initial_time,
      zoom: this.initial_zoom,
      dragging: null,
      playing: false,
      ready: false, // audio downloaded and decoded
      useSynth: false, // play the synth buffer instead of the audio track
      hasSynth: false, // a synth buffer has been rendered
      useMetronome: false, // play the click track along
      metronomeVolume: 0.6,
    };
  },
  watch: {
    time() { this.publish(); },
    zoom() { this.publish(); },
    segments() { this.publish(); },
    synth_notes() { this.renderSynth(); },
    click_beats() { this.renderMetronome(); },
    click_downbeats() { this.renderMetronome(); },
  },
  mounted() {
    this.muted = []; // muted[channel] = true/false (not reactive: only used by the audio graph)
    this.publish();
    this.loadAudio();
    if (this.synth_enabled) this.renderSynth();
    if (this.metronome_enabled) this.renderMetronome();
    // spacebar = play / pause, except while typing in a text field
    this.onKeyDown = (e) => {
      if (e.code !== "Space" || e.repeat) return;
      const target = e.target;
      if (target.closest("input, textarea, [contenteditable='true']")) return;
      if (!this.$el.offsetParent) return; // hidden (e.g. in another tab): another view may be playing
      e.preventDefault(); // no page scroll, no "click" on a focused button
      this.togglePlay();
    };
    window.addEventListener("keydown", this.onKeyDown);
  },
  // inside a tab that was switched away from (keep-alive): stop playing
  deactivated() {
    if (this.playing) this.pause();
  },
  unmounted() {
    window.removeEventListener("keydown", this.onKeyDown);
    this.stopSource();
    if (this.audioContext) this.audioContext.close();
  },
  methods: {
    // ---------- synth ----------

    toggleSynth() {
      this.useSynth = !this.useSynth;
      if (this.playing) this.startSource(this.time); // switch right where we are
    },
    // render the notes into a buffer as long as the track; the old buffer keeps playing meanwhile.
    // One render at a time: notes that arrive during a render trigger one more render after it.
    async renderSynth() {
      if (this.synthRendering) {
        this.synthAgain = true;
        return;
      }
      this.synthRendering = true;
      try {
        do {
          this.synthAgain = false;
          const buffer = await renderNotes(this.synth_notes || [], this.duration, () => this.synthAgain);
          if (this.synthAgain || !buffer) continue; // newer notes came in: render those instead
          this.synthBuffer = buffer;
          this.hasSynth = true;
          if (this.playing && this.useSynth) this.startSource(this.time); // swap in the new sound
        } while (this.synthAgain);
      } catch (error) {
        console.error("FretLab: could not render the synth", error);
      } finally {
        this.synthRendering = false;
      }
    },

    // ---------- metronome ----------

    toggleMetronome() {
      this.useMetronome = !this.useMetronome;
      if (!this.playing) return;
      if (this.useMetronome) this.startClicks(this.audioContext.currentTime, this.currentOffset());
      else this.stopClicks();
    },
    setMetronomeVolume(value) {
      this.metronomeVolume = value;
      if (this.clickGain) this.clickGain.gain.setTargetAtTime(value, this.audioContext.currentTime, 0.01);
    },
    // render the clicks (fast: a few ms per minute of music); swapped in right away if playing
    renderMetronome() {
      this.clickBuffer = renderClicks(this.click_beats || [], this.click_downbeats || [], this.duration);
      if (this.playing && this.useMetronome) this.startClicks(this.audioContext.currentTime, this.currentOffset());
    },
    // start the click track at `offset` seconds, at audio-clock time `when` (= the main source's start)
    startClicks(when, offset) {
      this.stopClicks();
      if (!this.clickBuffer || !this.audioContext) return;
      const ctx = this.audioContext;
      if (!this.clickGain) {
        this.clickGain = ctx.createGain();
        this.clickGain.connect(ctx.destination); // not through the mute buttons: those are for the audio
      }
      this.clickGain.gain.value = this.metronomeVolume;
      const source = ctx.createBufferSource();
      source.buffer = this.clickBuffer;
      source.connect(this.clickGain);
      source.start(when, offset);
      this.clickSource = source;
    },
    stopClicks() {
      if (!this.clickSource) return;
      this.clickSource.stop();
      this.clickSource.disconnect();
      this.clickSource = null;
    },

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
      const canvas = this.$el.querySelector("[data-waveform] canvas"); // not e.g. a piano roll's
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
      const synth = this.useSynth && this.synthBuffer; // synth not rendered yet: the audio plays
      source.buffer = synth ? this.synthBuffer : this.buffer;
      // the synth skips the per-channel gains: the mute buttons are for the audio track only
      source.connect(synth ? this.audioContext.destination : this.splitter);
      source.onended = () => {
        // only the current source reaching the end stops playback (not a replaced one)
        if (this.source === source && this.playing) {
          this.playing = false;
          this.source = null;
          this.time = this.duration;
        }
      };
      const when = this.audioContext.currentTime; // the clicks start at the very same moment
      source.start(when, offset);
      this.source = source;
      this.startedAt = when;
      this.startOffset = offset;
      if (this.useMetronome) this.startClicks(when, offset);
    },
    // where the playing audio is now (seconds)
    currentOffset() {
      return this.clampTime(this.startOffset + this.audioContext.currentTime - this.startedAt);
    },
    stopSource() {
      this.stopClicks();
      if (!this.source) return;
      const source = this.source;
      this.source = null; // set first, so its onended doesn't count as reaching the end
      source.stop();
      source.disconnect();
    },
    // every animation frame while playing: move the time to where the audio is
    tick() {
      if (!this.playing) return;
      this.time = this.currentOffset();
      this.frame = requestAnimationFrame(() => this.tick());
    },
  },
};
