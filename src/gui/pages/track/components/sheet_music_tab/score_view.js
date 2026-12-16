// The score (MusicXML) rendered and played by alphaTab, with its toolbar (player + view) above it and the
// score in a scrolling box below. Plays what is written (alphaTab's synthesizer with the SoundFont), not
// the recording. alphaTab's files are served by the app from /alphatab (gui/static/alphatab, the ES module
// build: its web worker renders, its audio worklet plays), so it works offline.
const ALPHATAB_BASE = "/alphatab/";
const ZOOMS = [0.5, 0.75, 1, 1.25, 1.5, 2];
// alphaTab's NotationElement.GuitarTabRests (rests on the tab staff), by number: this build's exported
// NotationElement doesn't have it (undefined, which breaks the settings sent to the render worker)
const TAB_RESTS_ELEMENT = 12;
// when following the cursor, keep this much (px) above the playing system in view: also keeps the title
// visible when alphaTab scrolls to bar 1 after drawing
const SCROLL_ABOVE = 150;
const MIN_HEIGHT = 300; // px: smaller windows scroll the page instead

let alphaTabLoading = null; // one module load shared by every score view
function loadAlphaTab() {
  if (!alphaTabLoading) {
    alphaTabLoading = import(ALPHATAB_BASE + "alphaTab.min.mjs").catch((e) => {
      alphaTabLoading = null;
      throw new Error("Could not load alphaTab: " + e.message);
    });
  }
  return alphaTabLoading;
}

// alphaTab draws its cursors / selection as plain elements and leaves their look to the page (theme colours,
// gui/theme.py)
const CURSOR_CSS = `
  .at-cursor-bar { background: var(--q-score-bar); }
  .at-selection div { background: var(--q-score-selection); }
  .at-cursor-beat { background: var(--q-score-beat); width: 3px; }
  .at-highlight * { fill: var(--q-score-highlight); stroke: var(--q-score-highlight); }
`;
function addCursorStyle() {
  if (document.getElementById("alphatab-cursor-style")) return;
  const style = document.createElement("style");
  style.id = "alphatab-cursor-style";
  style.textContent = CURSOR_CSS;
  document.head.appendChild(style);
}

// Export PDF: a print copy of the score is drawn into this box (off screen) and only it is printed: in the
// app's window straight into a PDF file (gui/pdf_export.py), in a normal browser through its print dialog.
// (alphaTab's own print() opens a popup window, which the app's window doesn't allow.) Settings as alphaTab's print view: A4, scale 0.8, systems not split over pages.
const PRINT_ID = "score-print";
const PRINT_WIDTH = "180mm"; // A4 (210 mm) minus the page margins
const PRINT_CSS = `
  #${PRINT_ID} { position: fixed; left: -10000px; top: 0; width: ${PRINT_WIDTH}; background: white; }
  @media print {
    @page { size: A4 portrait; margin: 15mm; }
    body > *:not(#${PRINT_ID}) { display: none !important; }
    #${PRINT_ID} { position: static !important; left: auto !important; }
    #${PRINT_ID} .at-surface { width: auto !important; height: auto !important; }
    #${PRINT_ID} .at-surface > div {
      position: relative !important; left: auto !important; top: auto !important; break-inside: avoid;
    }
  }
`;
function addPrintStyle() {
  if (document.getElementById("alphatab-print-style")) return;
  const style = document.createElement("style");
  style.id = "alphatab-print-style";
  style.textContent = PRINT_CSS;
  document.head.appendChild(style);
}

function formatTime(ms) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

export default {
  template: `
    <div style="display: flex; flex-direction: column; width: 100%; height: calc(100vh - 220px); gap: 8px">
      <div class="row items-center q-gutter-x-md" style="flex: none; row-gap: 4px">
        <div class="row items-center no-wrap">
          <q-btn flat round dense :icon="playing ? 'pause' : 'play_arrow'" :disable="!ready" @click="playPause">
            <q-tooltip>{{ ready ? (playing ? "Pause" : "Play") : "Loading the sounds…" }}</q-tooltip>
          </q-btn>
          <q-btn flat round dense icon="stop" :disable="!ready" @click="stop">
            <q-tooltip>Stop (back to the start, or to the start of the selected bars)</q-tooltip>
          </q-btn>
          <span class="text-sm text-soft q-ml-sm" style="min-width: 88px; font-variant-numeric: tabular-nums">
            {{ positionText }}
          </span>
        </div>
        <div class="row items-center no-wrap" style="width: 200px">
          <span class="text-sm text-soft q-mr-sm">Speed</span>
          <q-slider v-model="speed" :min="25" :max="200" :step="5" dense
                    @update:model-value="applyPlayer" style="flex: 1" />
          <span class="text-sm text-soft q-ml-sm" style="width: 40px">{{ speed }}%</span>
        </div>
        <div class="row items-center no-wrap">
          <q-toggle v-model="looping" label="Loop" dense @update:model-value="applyPlayer">
            <q-tooltip>Plays the selected bars over and over (all of it if nothing is selected).
              Select bars by dragging across the notes.</q-tooltip>
          </q-toggle>
          <q-btn v-if="hasRange" flat dense no-caps size="sm" icon="deselect" label="Clear selection"
                 class="q-ml-xs" @click="clearRange" />
        </div>
        <q-toggle v-model="metronome" label="Metronome" dense @update:model-value="applyPlayer" />
        <q-toggle v-model="countIn" label="Count-in" dense @update:model-value="applyPlayer">
          <q-tooltip>One bar of clicks before it starts playing</q-tooltip>
        </q-toggle>
        <div class="row items-center no-wrap" style="width: 150px">
          <q-icon name="volume_up" size="sm" color="soft" class="q-mr-sm" />
          <q-slider v-model="volume" :min="0" :max="100" :step="1" dense @update:model-value="applyPlayer"
                    style="flex: 1" />
        </div>
        <q-space />
        <q-btn-toggle v-if="tab" v-model="staves" dense no-caps unelevated toggle-color="primary"
                      @update:model-value="applyView"
                      :options="[{ label: 'Tab + notation', value: 'both' }, { label: 'Tab only', value: 'tab' }]">
          <q-tooltip>Tab + notation: the notes on a staff above the tab. Tab only: the tab with the rhythm
            (stems and beams) under the fret numbers. Export PDF saves what is shown.</q-tooltip>
        </q-btn-toggle>
        <q-toggle v-if="tab" v-model="rests" label="Rests" dense @update:model-value="applyView">
          <q-tooltip>Rest symbols on the tab staff (they can sit on top of the fret numbers).
            Export PDF saves what is shown.</q-tooltip>
        </q-toggle>
        <q-select v-model="zoom" :options="zoomOptions" emit-value map-options dense options-dense
                  label="Zoom" style="width: 90px" @update:model-value="applyView" />
        <q-btn-toggle v-model="layout" dense no-caps unelevated toggle-color="primary" @update:model-value="applyView"
                      :options="[{ label: 'Page', value: 'page' }, { label: 'Horizontal', value: 'horizontal' }]" />
        <q-btn flat dense no-caps icon="picture_as_pdf" :label="printing ? 'Preparing…' : 'Export PDF'"
               :loading="printing" :disable="!hasScore || printing" @click="exportPdf">
          <q-tooltip>Saves the score as a PDF (A4 pages): asks where to save it</q-tooltip>
        </q-btn>
      </div>
      <div class="text-xs text-muted" style="flex: none; margin-top: -4px">
        Click a note to play from there; drag across notes to select bars (for Loop).
      </div>
      <div style="position: relative; flex: 1; min-height: 0">
        <div ref="scroll"
             style="position: absolute; inset: 0; overflow: auto; scrollbar-gutter: stable; background: var(--q-score-paper)">
          <div ref="score"></div>
        </div>
        <div v-if="status" class="text-muted"
             style="position: absolute; top: 12px; left: 0; right: 0; text-align: center; pointer-events: none">
          {{ status }}
        </div>
      </div>
    </div>
  `,
  props: {
    url: String, // the MusicXML
    tab: Boolean, // a tab (string + fret on every note): the Tab + notation / Tab only switch
  },
  data() {
    return {
      status: "Loading the score…",
      ready: false, // the player can play (sounds + score loaded)
      playing: false,
      positionMs: 0,
      endMs: 0,
      speed: 100, // %
      looping: false,
      hasRange: false, // bars are selected (dragged across)
      metronome: false,
      countIn: false,
      volume: 100, // %
      zoom: 1,
      zoomOptions: ZOOMS.map((z) => ({ label: Math.round(z * 100) + "%", value: z })),
      layout: "page",
      staves: "both", // tabs only: "both" (Tab + notation) / "tab" (Tab only)
      rests: true, // tabs only: rest symbols on the tab staff
      hasScore: false, // a score is loaded (Export PDF can run)
      printing: false, // the print copy is being drawn / the print dialog is open
    };
  },
  computed: {
    positionText() {
      return `${formatTime(this.positionMs)} / ${formatTime(this.endMs)}`;
    },
  },
  watch: {
    url() { this.load(); },
  },
  async mounted() {
    this.onResize = () => this.fit();
    window.addEventListener("resize", this.onResize);
    this.fit();
    let at;
    try {
      at = await loadAlphaTab();
    } catch (e) {
      this.status = e.message;
      return;
    }
    if (this.destroyed) return;
    this.at = at;
    addCursorStyle();
    this.api = new at.AlphaTabApi(this.$refs.score, {
      core: {
        fontDirectory: ALPHATAB_BASE + "font/",
        scriptFile: ALPHATAB_BASE + "alphaTab.min.mjs",
      },
      display: {
        layoutMode: this.layoutMode(),
        staveProfile: this.staveProfile(),
        scale: this.zoom,
        resources: this.themeResources(),
      },
      notation: { rhythmMode: this.rhythmMode(), elements: this.restElements() },
      player: {
        playerMode: at.PlayerMode.EnabledSynthesizer, // plays the notes as written
        soundFont: ALPHATAB_BASE + "soundfont/sonivox.sf2",
        scrollElement: this.$refs.scroll,
        scrollMode: at.ScrollMode.Continuous, // the view follows the cursor while playing
        scrollOffsetY: -SCROLL_ABOVE,
        enableCursor: true,
        enableUserInteraction: true, // click a note: play from there; drag: select bars
      },
    });
    const api = this.api;
    api.renderStarted.on(() => { this.status = this.status || "Drawing the score…"; });
    api.renderFinished.on(() => { this.status = ""; });
    api.scoreLoaded.on(() => { this.hasScore = true; });
    api.error.on((e) => { this.status = "Could not show the score: " + (e && e.message ? e.message : e); });
    api.playerReady.on(() => { this.ready = true; this.applyPlayer(); });
    api.playerStateChanged.on((e) => { this.playing = e.state === at.synth.PlayerState.Playing; });
    api.playerPositionChanged.on((e) => {
      this.positionMs = e.currentTime;
      this.endMs = e.endTime;
    });
    api.playbackRangeChanged.on((e) => { this.hasRange = !!e.playbackRange; });
    this.onTheme = () => { // the theme changed: draw the score in its colours
      if (!this.api) return;
      this.api.settings.fillFromJson({ display: { resources: this.themeResources() } });
      this.api.updateSettings();
      if (this.hasScore) this.api.render();
    };
    window.addEventListener("fretlab-theme", this.onTheme);
    this.load();
  },
  unmounted() {
    this.destroyed = true;
    window.removeEventListener("resize", this.onResize);
    window.removeEventListener("fretlab-theme", this.onTheme);
    cancelAnimationFrame(this.fitFrame);
    this.endPrint();
    if (this.api) this.api.destroy();
  },
  methods: {
    // the score's colours from the theme (gui/theme.py); the PDF copy keeps alphaTab's black on white
    themeResources() {
      const theme = (name) => window.fretlabColor(name);
      return {
        mainGlyphColor: theme("score-glyph"),
        secondaryGlyphColor: theme("score-glyph-secondary"),
        staffLineColor: theme("score-staff-line"),
        barSeparatorColor: theme("score-bar-line"),
        barNumberColor: theme("score-bar-number"),
        scoreInfoColor: theme("score-info"),
      };
    },
    // Height: from where it starts down to the window's bottom (less what the page puts below it), so only
    // the score scrolls, not the page. Waits until it is shown (a hidden tab has no position yet).
    fit(tries = 0) {
      cancelAnimationFrame(this.fitFrame);
      this.fitFrame = requestAnimationFrame(() => {
        const el = this.$el;
        if (this.destroyed || !el) return;
        if (!el.getClientRects().length) { // not shown (hidden tab); offsetParent can't tell in a fixed layout
          if (tries < 60) this.fit(tries + 1);
          return;
        }
        const top = el.getBoundingClientRect().top + window.scrollY;
        el.style.height = Math.max(MIN_HEIGHT, window.innerHeight - top) + "px";
        const below = document.documentElement.scrollHeight - window.innerHeight; // padding under it
        if (below > 0) el.style.height = Math.max(MIN_HEIGHT, el.offsetHeight - below) + "px";
      });
    },
    layoutMode() {
      const modes = this.at.LayoutMode;
      return this.layout === "horizontal" ? modes.Horizontal : modes.Page;
    },
    // sheet music: standard notation only; tab: notation + tab, or the tab only
    staveProfile() {
      const profiles = this.at.StaveProfile;
      if (!this.tab) return profiles.Score;
      return this.staves === "tab" ? profiles.Tab : profiles.ScoreTab;
    },
    // the rhythm under the fret numbers: only without the notation staff (there it shows the rhythm)
    rhythmMode() {
      const modes = this.at.TabRhythmMode;
      return this.tab && this.staves === "tab" ? modes.ShowWithBeams : modes.Hidden;
    },
    // rest symbols on the tab staff (alphaTab's GuitarTabRests element), for the settings given when created
    restElements() {
      return { [TAB_RESTS_ELEMENT]: !this.tab || this.rests };
    },
    // ... the same on a running view; call updateSettings() after
    applyRests(api) {
      api.settings.notation.elements.set(TAB_RESTS_ELEMENT, !this.tab || this.rests);
    },
    load() {
      if (!this.api || !this.url) return;
      this.hasScore = false;
      if (this.api.score) { // a score was shown before: stop it and forget its selected bars
        this.api.stop();
        this.clearRange();
      }
      this.status = "Loading the score…";
      this.api.load(this.url);
    },
    applyView() {
      if (!this.api) return;
      this.api.settings.display.scale = this.zoom;
      this.api.settings.display.layoutMode = this.layoutMode();
      this.api.settings.display.staveProfile = this.staveProfile();
      this.api.settings.notation.rhythmMode = this.rhythmMode();
      this.applyRests(this.api);
      this.api.updateSettings();
      this.api.render();
    },
    applyPlayer() {
      if (!this.api) return;
      this.api.playbackSpeed = this.speed / 100;
      this.api.isLooping = this.looping;
      this.api.metronomeVolume = this.metronome ? 1 : 0;
      this.api.countInVolume = this.countIn ? 1 : 0;
      this.api.masterVolume = this.volume / 100;
    },
    playPause() {
      if (this.api && this.ready) this.api.playPause();
    },
    stop() {
      if (this.api) this.api.stop();
    },
    // Draws the print copy (off screen); resolves when it is fully drawn. endPrint() removes it.
    preparePrint() {
      this.endPrint();
      addPrintStyle();
      const box = document.createElement("div");
      box.id = PRINT_ID;
      document.body.appendChild(box);
      const at = this.at;
      const printApi = new at.AlphaTabApi(box, {
        core: {
          fontDirectory: ALPHATAB_BASE + "font/",
          scriptFile: ALPHATAB_BASE + "alphaTab.min.mjs",
          enableLazyLoading: false, // every page drawn, not only what is on screen
        },
        display: {
          layoutMode: at.LayoutMode.Page, // pages, also when the screen shows the horizontal layout
          staveProfile: this.staveProfile(), // what the screen shows
          scale: 0.8,
          stretchForce: 0.8,
        },
        notation: { rhythmMode: this.rhythmMode(), elements: this.restElements() }, // rests as the screen shows
        player: { playerMode: at.PlayerMode.Disabled, enableCursor: false },
      });
      this.printJob = { box, api: printApi, title: document.title };
      return new Promise((resolve, reject) => {
        printApi.postRenderFinished.on(() => resolve());
        printApi.error.on((e) => reject(e));
        printApi.renderTracks(this.api.tracks);
      });
    },
    endPrint() {
      const job = this.printJob;
      if (!job) return;
      this.printJob = null;
      job.api.destroy();
      job.box.remove();
      document.title = job.title;
      this.printing = false;
    },
    async exportPdf() {
      if (!this.api || !this.hasScore || this.printing) return;
      this.printing = true;
      try {
        await this.preparePrint();
      } catch (e) {
        this.endPrint();
        this.status = "Could not prepare the PDF: " + (e && e.message ? e.message : e);
        return;
      }
      const job = this.printJob;
      const score = this.api.score;
      const title = (score && score.title) || (this.tab ? "Tab" : "Sheet music");
      const exporter = window.pywebview && window.pywebview.api && window.pywebview.api.export_pdf;
      if (exporter) {
        // the app's window: "Save as" dialog, then WebView2 prints the page straight into that PDF file
        // (gui/pdf_export.py); the print CSS shows only the print copy
        let result;
        try {
          result = await window.pywebview.api.export_pdf(title);
        } catch (e) {
          result = { error: e && e.message ? e.message : String(e) };
        }
        if (this.printJob === job) this.endPrint();
        this.$emit("pdf_exported", result || {});
        return;
      }
      // a normal browser: its print dialog ("Save as PDF")
      document.title = title; // the PDF's suggested file name
      window.addEventListener("afterprint", () => { if (this.printJob === job) this.endPrint(); }, { once: true });
      window.print();
    },
    clearRange() {
      if (!this.api) return;
      this.api.playbackRange = null;
      this.api.clearPlaybackRangeHighlight();
      this.hasRange = false;
    },
  },
};
