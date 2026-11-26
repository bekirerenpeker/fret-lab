# Processing — implementation plan

Separation and cleanup of a track's audio, producing new tracks.
Status: **planned, not built yet.** Work through the phases at the bottom in order.

---

## 1. Naming

- Header button on the track page: **"Process audio…"**. The page: **"Processing"**, route `/track/{id}/process`.
- One operation (L/R split, BS-Roformer, dereverb, …) = a **step**.
- The whole configuration on the page = the **chain**.

## 2. The page (UI)

Top to bottom:

1. **Player**: the same `AudioView` as the audio tab (waveform, slider, play/pause). Its playhead time is the center of every preview.
2. **Before separation** (one card per slot):
   - **Channel mode** (pick one): L/R split · Mid/Side · Mono mix
   - **Crowd removal**
3. **Separation** (one card, pick one model, with its settings).
   Shows a checkbox per stem the model produces, so unwanted stems can be discarded.
4. **Per stem**: tabs, one per stem the chosen separator produces
   (e.g. vocals / guitar / drums / …). With separation disabled there is a single **"Mix"** tab.
   Every tab has the same cards for now (stem-specific cards can come later):
   - **Dereverb** (pick one): Dereverb Roformer (anvuew) · UVR DeEcho-DeReverb
   - **Noise / bleed** (pick one): Denoise Roformer · Denoise/Debleed (Gabox)
   - **Noise gate** (own step)
   - **Normalize** (own step, always last)
5. **Run** button at the bottom → running view (see section 7).

Every step can be **enabled / disabled**. Every card has **Calculate preview** and **Play preview** (section 6).
Splitting steps (L/R, Mid/Side, separation) show a **checkbox per output** to discard some
(e.g. keep only `left`, drop `side`, drop `drums`). The last remaining output can't be unchecked.

## 3. Core model (`core/processing/`)

### AudioItem: one audio flowing through the chain
```python
@dataclass
class AudioItem:
    samples: np.ndarray   # (frames, channels), float32
    sample_rate: int
    labels: list[str]     # what it has become so far, e.g. ["left", "guitar"]
```
Step functions only see samples + sample rate; never where the audio came from.

### One interface for every step
```python
def run(samples, sample_rate, settings: XSettings) -> list[StepOutput]
# StepOutput = (samples, label | None)
```
- 1→1 steps (dereverb, normalize): one output, no label.
- Splitting steps (L/R, Mid/Side, separation): several outputs, each with a label.

### Settings schema: one dataclass per step
The dataclass is the step's input, its defaults, and the UI description, all in one place:
```python
@dataclass
class NoiseGateSettings:
    threshold_db: float = field(default=-50.0, metadata=ui(label="Threshold (dB)", min=-90, max=0, step=1))
    release_ms: float = field(default=100.0, metadata=ui(label="Release (ms)", min=1, max=1000))
```
- The UI builds controls by reading the fields (number with min/max, choice dropdown, toggle).
- Saved / loaded with `class_from_dict` / `dict_from_class`.

### Step registry (`registry.py`)
Every step defined once, in processing order:
```python
StepDef(id="lr_split", name="L / R split", slot="channel_mode",
        settings=LRSplitSettings, outputs=["left", "right"], run=lr_split)
SeparatorDef(id="bs_roformer_sw", ..., stems=["vocals", "guitar", "drums", "bass", "piano", "other"])
```
- **Slots** = cards. A slot is either *pick one* (channel mode, separation, dereverb, noise/bleed)
  or a single independent step (crowd removal, noise gate, normalize).
- Splitting steps / separators **declare their outputs up front** (the page needs them for the
  discard checkboxes and stem tabs before anything runs).
- Stem names are normalized: `vocals`, `instrumental`, `guitar`, `drums`, `bass`, `piano`, `other`,
  `lead_vocals`, `backing_vocals`, …
- Adding a step later = write its function + settings dataclass + one registry entry. No UI code.

### Runner (`runner.py`)
```
Start:      the track's audio, resampled once to 44.1 kHz → [item]
Phase 1:    flat list. Each enabled step maps every item → its outputs, flattened;
            discarded outputs are dropped right away.
            [stereo] → L/R → [left, right]
Separation: each item → its stems, regrouped by stem name (in the separator's declared order):
            [[vocals·left, vocals·right], [instrumental·left, instrumental·right]]
            Separation disabled → one group "mix" with every item.
Phase 2:    each stem group runs its own tab's chain, item by item.
```
- **Progress callback**: `(step name, step index, step count)`, e.g. `("Dereverb, left, guitar", 5, 9)`.
- **Cancel check** between steps: stops after the current step (not mid-model).
- **Target** option: "stop after this card, only this stem", used by previews.
- **Mono → stereo adapter** inside the separation wrappers: models expect stereo, so mono items
  (after L/R or Mid/Side) are duplicated to stereo going in and folded back to mono coming out.

### Names
Track name + labels joined with commas, in the order the steps added them:
`Asturias Guitar, left, guitar`. Built in one place (easy to change later).

## 4. Saving the chain

The chain config is saved per track as `processing.json` in the track folder
(reopening the page keeps the settings). Each step entry: `enabled`, chosen option (for pick-one slots),
settings, discarded outputs.

## 5. Results → new tracks

- Every final item becomes a new track (WAV written straight from memory, no ffmpeg).
- Each new track gets a **copy of the parent's `regions.json`** (timing stays sample-aligned).
- `source`:
  - `"separated"` if the chain had a separation step, `"processed"` otherwise;
  - holds the parent track guid, the stem, and a summary of the chain.
- New tracks are only created once the **whole run succeeded** (results stay in memory until then),
  so a failure, cancel or crash never leaves a half set of stems.

## 6. Previews

- **Calculate preview** on a card:
  1. cut 5 s around the player's playhead, plus 3 s padding on each side (models need context);
  2. run the chain up to that card, only for that card's stem (other stems skipped);
  3. crop the padding off;
  4. write the results as WAVs into a temporary folder for the session (overwritten each time).
- Shows a loading state until done.
- **Play preview**: one play button per output at that point (there can be several), each with a
  hover tooltip of its labels (e.g. `left, guitar`).
- Stale previews (settings changed after calculating) are ignored for now.

## 7. Background jobs (`gui/jobs.py`)

Jobs don't belong to a page; pages only watch them.
```python
@dataclass
class Job:
    track_id: str
    state: str            # "running" | "done" | "failed" | "cancelled"
    step_name: str
    step_index: int
    step_count: int
    error: str | None
    new_track_ids: list[str]
    cancel_requested: bool

jobs: dict[str, Job] = {}   # track_id -> its job
```
- **Run** creates a `Job` and starts the chain as an app-level background task (not tied to a page).
  The runner's progress callback updates the job; the runner checks `cancel_requested` between steps.
- Pages bind labels / progress bar to the job's attributes (NiceGUI binding keeps them updated).
- **Running view** on the processing page: current step name, step n of N, progress bar, **Cancel** button.
- **Home page**: the track being processed shows a "Processing n/N" badge with a spinner;
  its arrow opens `/track/{id}/process`, which shows the running view.
  When done, the track list refreshes (new tracks appear). On failure: red "Processing failed",
  error on hover.
- Rules:
  - One job at a time (Run is disabled while any job runs).
  - The source track can't be deleted while it is being processed.
  - Cancel stops after the current step; nothing is written.
  - Closing the app stops the job; nothing is written (no resume after restart).

## 8. Files

```
core/processing/
  models.py            AudioItem, StepOutput, StepDef, SeparatorDef, chain config, ui() metadata helper
  registry.py          every step + slot, in processing order
  runner.py            run_chain (full / preview target, progress callback, cancel check, stem grouping)
  steps/channel.py     L/R split, Mid/Side, mono mix
  steps/separation.py  audio-separator wrappers + mono↔stereo adapter
  steps/cleanup.py     crowd removal, dereverb, denoise/debleed
  steps/final.py       noise gate, normalize
core/actions/processing.py   load/save chain, full run → new tracks, preview → files
gui/jobs.py                  background job registry
gui/pages/process/
  page.py                    /track/{id}/process
  components/                player, step_card (built from the settings schema),
                             separation_card, stem_tabs, run_bar / running view
```

## 9. Phases

1. **Core + runner with the instant steps**: models, settings-schema mechanism, registry, runner
   (discards, stem grouping incl. no-separation, progress callback, cancel check, preview target,
   resampling to 44.1 kHz), and the steps L/R, Mid/Side, mono, noise gate, normalize.
   Tested on generated audio.
2. **Separation**: start with BS-Roformer SW and one vocals/instrumental model; stem-name mapping;
   mono adapter; where model files are downloaded to. (Needs PyTorch with CUDA + `audio-separator[gpu]`;
   check the GPU is actually used.)
3. **Full run → tracks** (names, source type, copied regions), driven from a script.
4. **Page UI**: route, header button, the three sections, settings cards built from the schema,
   discard checkboxes, stem tabs, saving `processing.json`.
5. **Background job + running view**: job registry, progress, cancel, home page badge and arrow.
6. **Previews**: player, calculate / play per card, padding, tooltips.
7. **Remaining steps with their real settings**: crowd removal, both dereverbs, denoise/debleed.

## Reference: step catalog (from the research chat)

- **Before separation**
  - Channel mode (pick one): L/R split (classic flamenco: voice and guitar on different sides),
    Mid/Side (center vs panned), Mono mix. Instant.
  - Crowd removal: Crowd Mel-Roformer, live recordings. Runs once on the full mix. Slow.
- **Separation** (pick one)
  - BS-Roformer SW: 6 stems incl. guitar. Best guitar stem. ~30–90 s on GPU.
  - BS-Roformer 4-stem: bass, drums, vocals, other.
  - BS-Roformer vocals (viperx) / Mel-Roformer vocals (Kim): vocals / instrumental.
  - HTDemucs 6s: 6 stems, reliable baseline, weaker guitar. ~10–30 s.
  - SCNet: 4 stems, small and fast.
  - MDX23C / MDX-Net / VR Arch: older, fast fallbacks.
  - (Later) stem-specific splits: Mel-Roformer Karaoke (lead / backing vocals),
    lead / rhythm guitar model.
- **Per stem**
  - Dereverb (pick one): Dereverb Roformer (anvuew), best; UVR DeEcho-DeReverb, faster.
  - Noise / bleed (pick one): Denoise Roformer (hiss, old recordings); Denoise/Debleed Gabox
    (leftover bleed after separation).
  - Noise gate: silences quiet bleed between phrases.
  - Normalize: consistent loudness. Always last.
- Typical chain on an RTX 4060 (SW + dereverb on the guitar stem + DSP): about 1–3 min for a 3-min song.
- GPU checklist: CUDA build of PyTorch (`torch.cuda.is_available()`), `onnxruntime-gpu` for ONNX
  models, keep everything at 44.1 kHz, fp16 where supported, watch Task Manager → GPU → "CUDA".
