// Wrapper around the channel lanes: owns the shared view (time at the center line + zoom)
// and the playback.
// - drag with the left mouse button to pan, mouse wheel to zoom
// - play/pause button and slider below show / set the same time
// - the audio track plays through an <audio> element (pitch kept at any speed), routed through Web Audio:
//   element -> splitter -> one gain per channel (mute) -> speakers
// - speed (0.25x - 1.5x) for the audio track and the synth, live; times stay track time
// - one timeline: the playhead is the playing source's time; the metronome follows it
// - optional synth (notes, quantized, fretting tabs): a live SoundFont synth plays the notes; a toggle
//   left of play / pause switches between the audio track and the synth, a picker chooses its instrument
// - optional metronome: a click on every beat (higher on bar starts), scheduled live a little ahead
//   from the playhead, with its own on / off and volume
// - right mouse button on a note in a roll plays it; keep it down and move over notes to play them too: the
//   press is sent to what is under the mouse as a "rollpress" event ({clientX, clientY, hit}), the moves as
//   "rollsweep" events; a roll plays a note with a "playnote" event ({pitch, seconds, velocity}) on this
//   element, played on its own synth channel (works while playing too). The left button only pans.
// Lanes (waveform.js) inside it listen to its "viewchange" event, so everything stays in
// sync in the browser without a round trip to Python.

// ---------- synth ----------
// A SoundFont synth (spessasynth, vendored in gui/static/spessasynth) with the GeneralUser GS General MIDI
// SoundFont (gui/static/soundfont). The notes are turned into a MIDI sequence (one channel, the chosen instrument) that its
// sequencer plays live: nothing is rendered up front.

const SPESSA_BASE = "/spessasynth/";
const SOUNDFONT_URL = "/soundfont/GeneralUser-GS.sf2";
const MIDI_DIVISION = 960; // ticks per quarter note; at 120 bpm: 1920 ticks per second
const TICKS_PER_SEC = MIDI_DIVISION * 2;
const MIN_NOTE_SEC = 0.03;
const SILENT_CHANNEL = 15;
const FILLER_SEC = 0.01;
// General MIDI programs (all in GeneralUser GS)
const INSTRUMENTS = [
  { program: 0, label: "Piano" },
  { program: 24, label: "Nylon guitar" },
  { program: 25, label: "Steel guitar" },
  { program: 27, label: "Electric guitar (clean)" },
  { program: 33, label: "Bass (fingered)" },
  { program: 81, label: "Synth" },
];
const DEFAULT_INSTRUMENT = 24;
const INSTRUMENT_EVENT = "fretlab-instrument"; // tells the other players on the page about a new choice

const prefixed = (url) => (window.path_prefix || "") + url;
let spessaLoading = null; // the library, loaded once per page
let soundFontLoading = null; // the SoundFont's bytes, fetched once per page
function loadSpessa() {
  spessaLoading = spessaLoading || import(prefixed(SPESSA_BASE + "spessasynth.min.js"));
  return spessaLoading;
}
function loadSoundFont() {
  soundFontLoading =
    soundFontLoading ||
    fetch(prefixed(SOUNDFONT_URL)).then((r) => {
      if (!r.ok) throw new Error(`SoundFont: HTTP ${r.status}`);
      return r.arrayBuffer();
    });
  return soundFontLoading;
}

// notes: flat [start_sec, end_sec, pitch, velocity 0..1, ...] -> a MIDI sequence (MIDIBuilder), or null
// if there are no notes. A note sounding again before its previous one ended cuts that one there.
function buildMidi(lib, notes, program) {
  const byPitch = new Map();
  for (let i = 0; i + 3 < notes.length; i += 4) {
    const pitch = Math.min(127, Math.max(0, Math.round(notes[i + 2])));
    const on = Math.max(0, Math.round(notes[i] * TICKS_PER_SEC));
    const off = Math.round(Math.max(notes[i + 1], notes[i] + MIN_NOTE_SEC) * TICKS_PER_SEC);
    const velocity = Math.min(127, Math.max(1, Math.round(40 + 87 * notes[i + 3])));
    if (!byPitch.has(pitch)) byPitch.set(pitch, []);
    byPitch.get(pitch).push({ on, off, velocity });
  }
  if (!byPitch.size) return null;
  const midi = new lib.MIDIBuilder({ timeDivision: MIDI_DIVISION, initialTempo: 120, name: "FretLab" });
  midi.programChange(0, 0, 0, program);
  // silent filler events (volume 0 on an unused channel) every FILLER_SEC: after a seek the sequencer plays
  // the next event at once and shifts everything after it earlier by the gap; with these the gap is tiny
  let last = 0;
  for (const list of byPitch.values()) for (const n of list) last = Math.max(last, n.off);
  const fillerTicks = Math.round(FILLER_SEC * TICKS_PER_SEC);
  for (let tick = 0; tick <= last; tick += fillerTicks) midi.controllerChange(tick, 0, SILENT_CHANNEL, 7, 0);
  const ons = [];
  for (const [pitch, list] of byPitch) {
    list.sort((a, b) => a.on - b.on);
    for (let k = 0; k < list.length; k++) {
      const next = list[k + 1];
      const off = Math.max(list[k].on + 1, next ? Math.min(list[k].off, next.on) : list[k].off);
      midi.noteOff(off, 0, 0, pitch); // all note-offs first: at the same tick, an off comes before an on
      ons.push([list[k].on, pitch, list[k].velocity]);
    }
  }
  for (const [tick, pitch, velocity] of ons) midi.noteOn(tick, 0, 0, pitch, velocity);
  midi.flush();
  return midi;
}

// ---------- metronome sound ----------
// A short sine "tick" per beat with a fast decay; bar starts are higher and louder.

const CLICK_RATE = 22050;
const CLICK_SEC = 0.04; // length of one click
const CLICK_DECAY_SEC = 0.008; // decay time constant
const CLICK_BEAT = { freq: 1000, amp: 0.55 };
const CLICK_BAR = { freq: 1600, amp: 0.9 };

const CLICK_AHEAD_SEC = 0.15; // clicks are scheduled this far ahead (real time)
const CLICK_TIMER_MS = 25; // how often the scheduler looks ahead

// one click as an AudioBuffer
function renderClick({ freq, amp }) {
  const length = Math.round(CLICK_SEC * CLICK_RATE);
  const out = new Float32Array(length);
  for (let n = 0; n < length; n++) {
    out[n] = amp * Math.sin((2 * Math.PI * freq * n) / CLICK_RATE) * Math.exp(-n / (CLICK_DECAY_SEC * CLICK_RATE));
  }
  const buffer = new AudioBuffer({ length, sampleRate: CLICK_RATE, numberOfChannels: 1 });
  buffer.copyToChannel(out, 0);
  return buffer;
}

// ---------- speed ----------

const SPEED_MIN = 0.25;
const SPEED_MAX = 1.5;
const SPEED_STEP = 0.05;
const SPEED_MARKS = { 0.25: "0.25x", 0.5: "0.5x", 0.75: "0.75x", 1: "1x", 1.25: "1.25x", 1.5: "1.5x" }; // under the slider, clickable
const SPEED_EVENT = "fretlab-speed"; // tells the other players on the page about a new speed
const RESYNC_SEC = 0.04; // the playhead snaps to the audio element's time when this far off

// ---------- click to hear ----------

const CLICK_MOVE_PX = 4; // a press becomes a drag (pan) once the mouse moved this far
const SWEEP_STEP_PX = 3; // moving with the button down over notes: checked every this many px along the way
const PREVIEW_MAX_SEC = 2; // a clicked note sounds at most this long (track time)
const PREVIEW_CHANNEL = 1; // the sequence plays on channel 0

export default {
  template: `
    <div data-audio-view style="width: 100%">
      <div
        :style="{ cursor: dragging && !dragging.notes ? 'grabbing' : 'grab', userSelect: 'none', touchAction: 'none' }"
        @contextmenu.prevent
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
          <q-tooltip>{{ synthFailed ? "The synth could not be loaded" : useSynth ? "Playing: synth (notes)" : "Playing: audio track" }}</q-tooltip>
        </q-btn>
        <q-btn-dropdown v-if="synth_enabled" flat dense no-caps size="sm" :label="instrumentLabel">
          <q-list dense>
            <q-item v-for="item in instruments" :key="item.program" clickable v-close-popup
                    :active="item.program === instrument" @click="pickInstrument(item.program)">
              <q-item-section>{{ item.label }}</q-item-section>
            </q-item>
          </q-list>
          <q-tooltip>Synth instrument</q-tooltip>
        </q-btn-dropdown>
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
        <q-btn-dropdown flat dense no-caps size="sm" :label="speedLabel">
          <div class="q-pt-sm q-pb-xs" style="width: 320px; padding-left: 24px; padding-right: 24px">
            <q-slider :model-value="speed" @update:model-value="pickSpeed" label :label-value="speed + 'x'"
                      :min="${SPEED_MIN}" :max="${SPEED_MAX}" :step="${SPEED_STEP}" :marker-labels="speedMarks">
              <template v-slot:marker-label="{ marker }">
                <div :class="marker.classes" :style="[marker.style, { cursor: 'pointer' }]"
                     :data-speed="marker.value"
                     @mousedown.stop @touchstart.stop @click.stop="pickSpeed(marker.value)">{{ marker.label }}</div>
              </template>
            </q-slider>
          </div>
          <q-tooltip>Speed (pitch stays)</q-tooltip>
        </q-btn-dropdown>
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
    channels: Number, // of the audio track
    initial_speed: Number, // remembered app-wide
    segments: Array, // regions after "topmost wins": [{start, end, color}], non-overlapping
    synth_enabled: Boolean, // show the audio / synth toggle
    synth_notes: Array, // flat: [start_sec, end_sec, pitch, velocity, ...], played by the synth
    initial_instrument: Number, // General MIDI program of the synth (remembered app-wide)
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
      ready: false, // audio track can play
      speed: this.initial_speed >= SPEED_MIN && this.initial_speed <= SPEED_MAX ? this.initial_speed : 1,
      speedMarks: SPEED_MARKS,
      useSynth: false, // play the synth instead of the audio track
      hasSynth: false, // the synth is loaded and ready
      synthFailed: false,
      instrument: INSTRUMENTS.some((i) => i.program === this.initial_instrument) ? this.initial_instrument : DEFAULT_INSTRUMENT,
      instruments: INSTRUMENTS,
      useMetronome: false, // play the click track along
      metronomeVolume: 0.6,
    };
  },
  computed: {
    speedLabel() {
      return `${this.speed}x`;
    },
    instrumentLabel() {
      const item = INSTRUMENTS.find((i) => i.program === this.instrument);
      return item ? item.label : "Instrument";
    },
  },
  watch: {
    time() { this.publish(); },
    zoom() { this.publish(); },
    segments() { this.publish(); },
    synth_notes() { this.loadSequence(); },
    click_beats() { this.restartClicks(); },
    click_downbeats() { this.restartClicks(); },
  },
  mounted() {
    this.muted = []; // muted[channel] = true/false (not reactive: only used by the audio graph)
    this.publish();
    this.audioContext = new AudioContext();
    this.loadAudio();
    if (this.synth_enabled) this.initSynth();
    this.onInstrument = (e) => this.setInstrument(e.detail);
    window.addEventListener(INSTRUMENT_EVENT, this.onInstrument);
    this.onSpeed = (e) => this.setSpeed(e.detail);
    this.onPlayNote = (e) => this.playNote(e.detail);
    this.$el.addEventListener("playnote", this.onPlayNote);
    this.previewTimers = new Map(); // pitch -> the timer that ends its preview note
    window.addEventListener(SPEED_EVENT, this.onSpeed);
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
    window.removeEventListener(INSTRUMENT_EVENT, this.onInstrument);
    window.removeEventListener(SPEED_EVENT, this.onSpeed);
    this.$el.removeEventListener("playnote", this.onPlayNote);
    for (const timer of this.previewTimers.values()) clearTimeout(timer);
    this.stopSource();
    if (this.media) {
      this.media.pause();
      this.media.removeAttribute("src");
      this.media.load(); // lets go of the file
    }
    if (this.audioContext) this.audioContext.close();
  },
  methods: {
    // ---------- synth ----------

    toggleSynth() {
      if (this.synthFailed) return;
      this.useSynth = !this.useSynth;
      if (this.playing) this.startSource(this.currentOffset()); // switch right where we are
    },
    // load the library + SoundFont into a synth on this view's audio context, with a sequencer
    async initSynth() {
      try {
        const [lib, soundFont] = await Promise.all([loadSpessa(), loadSoundFont()]);
        const ctx = this.audioContext;
        await ctx.audioWorklet.addModule(prefixed(SPESSA_BASE + "spessasynth_processor.min.js"));
        const synth = new lib.WorkletSynthesizer(ctx);
        await synth.soundBankManager.addSoundBank(soundFont.slice(0), "main"); // a copy: it may be transferred
        await synth.isReady;
        synth.connect(ctx.destination); // not through the mute buttons: those are for the audio track
        this.lib = lib;
        this.synth = synth;
        this.sequencer = new lib.Sequencer(synth, { skipToFirstNoteOn: false, initialPlaybackRate: this.speed });
        this.hasSynth = true;
        this.loadSequence();
      } catch (error) {
        console.error("FretLab: could not load the synth", error);
        this.synthFailed = true;
        this.useSynth = false;
      }
    },
    // (re)build the sequence from the notes and the instrument; if the synth is playing, it carries on
    // from where it is
    loadSequence() {
      if (!this.sequencer) return;
      const midi = buildMidi(this.lib, this.synth_notes || [], this.instrument);
      const wasPlaying = this.synthPlaying;
      if (wasPlaying) this.sequencer.pause();
      this.hasSequence = !!midi;
      if (!midi) return;
      // as a MIDI file: the builder object itself can't be sent to the synth's audio thread
      this.sequencer.loadNewSongList([{ binary: midi.writeMIDI(), fileName: "fretlab.mid" }]);
      if (wasPlaying) {
        this.sequencer.currentTime = this.currentOffset();
        this.sequencer.play();
      }
    },
    // chosen in the picker: every player on the page takes it, Python remembers it
    pickInstrument(program) {
      this.$emit("instrument", program);
      window.dispatchEvent(new CustomEvent(INSTRUMENT_EVENT, { detail: program }));
    },
    setInstrument(program) {
      if (program === this.instrument) return;
      this.instrument = program;
      this.loadSequence();
    },

    // ---------- metronome ----------

    toggleMetronome() {
      this.useMetronome = !this.useMetronome;
      this.restartClicks();
    },
    setMetronomeVolume(value) {
      this.metronomeVolume = value;
      if (this.clickGain) this.clickGain.gain.setTargetAtTime(value, this.audioContext.currentTime, 0.01);
    },
    // (re)start scheduling clicks from the playhead (after play, seek, speed, new beats, on / off)
    restartClicks() {
      this.stopClicks();
      if (!this.playing || !this.useMetronome || !this.audioContext) return;
      const ctx = this.audioContext;
      if (!this.clickGain) {
        this.clickGain = ctx.createGain();
        this.clickGain.connect(ctx.destination); // not through the mute buttons: those are for the audio
        this.clickBuffers = { beat: renderClick(CLICK_BEAT), bar: renderClick(CLICK_BAR) };
      }
      this.clickGain.gain.value = this.metronomeVolume;
      this.barStarts = new Set((this.click_downbeats || []).map((t) => Math.round(t * 1000)));
      // first beat at or after the playhead
      const beats = this.click_beats || [];
      const from = this.currentOffset();
      let i = 0;
      while (i < beats.length && beats[i] < from - 0.001) i++;
      this.nextClick = i;
      this.clickSources = [];
      this.scheduleClicks();
      this.clickTimer = setInterval(() => this.scheduleClicks(), CLICK_TIMER_MS);
    },
    // every few ms: the beats due within the look-ahead window, at now + (beat - playhead) / speed
    scheduleClicks() {
      const ctx = this.audioContext;
      const beats = this.click_beats || [];
      const now = ctx.currentTime;
      const t = this.currentOffset();
      while (this.nextClick < beats.length) {
        const beat = beats[this.nextClick];
        const at = now + (beat - t) / this.speed;
        if (at > now + CLICK_AHEAD_SEC) break;
        this.nextClick++;
        if (at < now - 0.02) continue; // already past (e.g. after a stall): skip it
        const source = ctx.createBufferSource();
        source.buffer = this.barStarts.has(Math.round(beat * 1000)) ? this.clickBuffers.bar : this.clickBuffers.beat;
        source.connect(this.clickGain);
        source.start(Math.max(at, now));
        source.onended = () => {
          const k = this.clickSources.indexOf(source);
          if (k >= 0) this.clickSources.splice(k, 1);
        };
        this.clickSources.push(source);
      }
    },
    stopClicks() {
      clearInterval(this.clickTimer);
      this.clickTimer = null;
      for (const source of this.clickSources || []) {
        source.onended = null;
        source.stop();
        source.disconnect();
      }
      this.clickSources = [];
    },

    // ---------- speed ----------

    // chosen in the player: every player on the page takes it, Python remembers it
    pickSpeed(value) {
      const speed = Math.round(Math.min(Math.max(value, SPEED_MIN), SPEED_MAX) * 100) / 100;
      this.$emit("speed", speed);
      window.dispatchEvent(new CustomEvent(SPEED_EVENT, { detail: speed }));
    },
    setSpeed(speed) {
      if (speed === this.speed) return;
      if (this.playing) this.anchor(this.currentOffset()); // the clock goes on from here at the new speed
      this.speed = speed;
      this.publish(); // the rolls time their clicked-note highlights with it
      if (this.media) this.media.playbackRate = speed;
      if (this.sequencer) this.sequencer.playbackRate = speed;
      this.restartClicks(); // the scheduled ones were placed for the old speed
    },

    // called from Python (AudioView.get_time): the time at the center line
    getTime() {
      return this.time;
    },
    // ---------- view ----------

    // tell the lanes about the current view
    publish() {
      this.$el.audioView = { time: this.time, zoom: this.zoom, segments: this.segments || [], speed: this.speed };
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
    // left button: drag to pan; right button: play the note under it, and the notes passed over while held
    onPointerDown(e) {
      if (e.button !== 0 && e.button !== 2) return;
      if (e.target.closest("button")) return; // let the mute buttons be clicked
      const notes = e.button === 2;
      if (notes) {
        e.target.dispatchEvent(new CustomEvent("rollpress", { bubbles: true, detail: { clientX: e.clientX, clientY: e.clientY, hit: false } }));
      }
      this.dragging = {
        x: e.clientX, y: e.clientY, time: this.time, moved: false, wasPlaying: false,
        notes, lastX: e.clientX, lastY: e.clientY,
      };
      e.currentTarget.setPointerCapture(e.pointerId); // keep dragging even outside the view
    },
    onPointerMove(e) {
      const drag = this.dragging;
      if (!drag) return;
      if (drag.notes) { // playing notes: every few px along the way, the roll there plays what's under it
        const dx = e.clientX - drag.lastX;
        const dy = e.clientY - drag.lastY;
        const steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) / SWEEP_STEP_PX));
        for (let k = 1; k <= steps; k++) {
          const x = drag.lastX + (dx * k) / steps;
          const y = drag.lastY + (dy * k) / steps;
          const el = document.elementFromPoint(x, y);
          if (el && this.$el.contains(el)) el.dispatchEvent(new CustomEvent("rollsweep", { bubbles: true, detail: { clientX: x, clientY: y } }));
        }
        drag.lastX = e.clientX;
        drag.lastY = e.clientY;
        return;
      }
      if (!drag.moved) {
        if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < CLICK_MOVE_PX) return;
        drag.moved = true; // pause while dragging, continue from the new position afterwards
        drag.wasPlaying = this.playing;
        if (this.playing) this.pause();
      }
      const secPerPx = this.duration / this.zoom / this.laneWidth();
      // dragging right pulls the waveform right, so the time at the center goes back
      this.time = this.clampTime(drag.time - (e.clientX - drag.x) * secPerPx);
    },
    onPointerUp() {
      const drag = this.dragging;
      if (!drag) return;
      this.dragging = null;
      if (drag.moved && drag.wasPlaying) this.play();
    },
    // a clicked note (from a roll): sounds on its own channel with the chosen instrument, at most
    // PREVIEW_MAX_SEC of track time, stretched by the speed
    playNote({ pitch, seconds, velocity }) {
      if (!this.synth) return;
      this.audioContext.resume();
      const key = Math.min(127, Math.max(0, Math.round(pitch)));
      const vel = Math.min(127, Math.max(1, Math.round(40 + 87 * (velocity ?? 0.8))));
      const realSec = Math.max(0.1, Math.min(seconds, PREVIEW_MAX_SEC)) / this.speed;
      if (this.previewTimers.has(key)) { // the same note still sounding: start it again
        clearTimeout(this.previewTimers.get(key));
        this.synth.noteOff(PREVIEW_CHANNEL, key);
      }
      this.synth.programChange(PREVIEW_CHANNEL, this.instrument);
      this.synth.noteOn(PREVIEW_CHANNEL, key, vel);
      this.previewTimers.set(key, setTimeout(() => {
        this.previewTimers.delete(key);
        this.synth.noteOff(PREVIEW_CHANNEL, key);
      }, realSec * 1000));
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

    // the audio track: an <audio> element on the file (streamed, pitch kept when slowed down)
    loadAudio() {
      const media = new Audio();
      media.preload = "auto";
      media.preservesPitch = true;
      media.playbackRate = this.speed;
      media.addEventListener("canplay", () => (this.ready = true), { once: true });
      media.addEventListener("error", () => console.error("FretLab: could not load audio", media.error));
      media.addEventListener("ended", () => {
        if (this.mediaPlaying && this.playing) {
          this.pause();
          this.time = this.duration;
        }
      });
      media.src = prefixed(this.audio_url);
      this.media = media;
      // audio graph: element -> splitter -> one gain per channel -> (merger) -> speakers
      const ctx = this.audioContext;
      const channels = Math.max(1, this.channels || 2);
      const source = ctx.createMediaElementSource(media);
      this.splitter = ctx.createChannelSplitter(channels);
      source.connect(this.splitter);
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
    // the playhead's clock: track time `offset` now, running at the speed from here on
    anchor(offset) {
      this.startOffset = offset;
      this.startedAt = this.audioContext.currentTime;
    },
    // (re)start playing at `offset` seconds (track time) with the audio track or the synth
    startSource(offset) {
      this.stopSource();
      this.anchor(offset);
      if (this.useSynth && this.hasSynth) {
        // the synth (not loaded yet: the audio plays); no notes: silence, the time still runs
        if (this.hasSequence) {
          this.sequencer.playbackRate = this.speed;
          this.sequencer.currentTime = offset;
          this.sequencer.play();
        }
        this.synthPlaying = true;
      } else {
        this.media.playbackRate = this.speed;
        this.media.currentTime = offset;
        this.mediaPlaying = true;
        this.media.play().catch((error) => console.error("FretLab: could not play audio", error));
      }
      this.restartClicks();
    },
    // where playback is now (track seconds): the clock from the last anchor; with the audio track, snapped to
    // the element's own time when they drift apart (it starts late, stalls, ...). The synth starts on the clock.
    currentOffset() {
      if (this.startedAt === undefined) return this.time;
      let t = this.startOffset + (this.audioContext.currentTime - this.startedAt) * this.speed;
      if (this.mediaPlaying) {
        const real = this.media.currentTime;
        if (Math.abs(real - t) > RESYNC_SEC) {
          this.anchor(real);
          t = real;
        }
      }
      return this.clampTime(t);
    },
    stopSource() {
      this.stopClicks();
      if (this.synthPlaying) {
        this.synthPlaying = false;
        this.sequencer.pause();
      }
      if (this.mediaPlaying) {
        this.mediaPlaying = false;
        this.media.pause();
      }
    },
    // every animation frame while playing: move the time to where playback is
    tick() {
      if (!this.playing) return;
      this.time = this.currentOffset();
      if (this.synthPlaying && this.time >= this.duration) {
        this.pause(); // the synth has no end of its own: stop at the track's end
        return;
      }
      this.frame = requestAnimationFrame(() => this.tick());
    },
  },
};
