# Third-party notices

FretLab itself is under the MIT License (see `LICENSE`). It also contains code and files by others, listed here
with their licenses. Python packages installed from `requirements.txt` are not part of this repository and come
with their own licenses.

## Bundled files (`src/gui/static/`)

| What | Where | License |
|---|---|---|
| [alphaTab](https://github.com/CoderLine/alphaTab) 1.9.0: draws and plays the sheet music / tab | `alphatab/` | Mozilla Public License 2.0 (`alphatab/LICENSE`) |
| [Bravura](https://github.com/steinbergmedia/bravura) music font (Steinberg), used by alphaTab | `alphatab/font/` | SIL Open Font License 1.1 (`alphatab/font/Bravura-OFL.txt`) |
| Sonivox SoundFont (Sonic Network Inc.), alphaTab's player sounds | `alphatab/soundfont/` | Apache License 2.0 (`alphatab/soundfont/LICENSE`) |
| [spessasynth_lib](https://github.com/spessasus/spessasynth_lib) 4.4.12 + spessasynth_core 4.4.15: the players' synth (bundled with esbuild) | `spessasynth/` | Apache License 2.0 (`spessasynth/LICENSE`) |
| [GeneralUser GS](https://github.com/mrbumpy409/GeneralUser-GS) 2.0.3 SoundFont by S. Christian Collins | `soundfont/` | GeneralUser GS License v2.0 (`soundfont/LICENSE.txt`): free to use and redistribute |

## Code copied into FretLab (`src/core/notes/`)

Each file's header says what was copied and from where.

| File | Copied from | License |
|---|---|---|
| `hft_model.py` | [hFT-Transformer](https://github.com/sony/hFT-Transformer), `model/model_spec2midi.py`, Copyright (c) 2023 Sony Group Corporation | MIT (below) |
| `gaps_model.py` | [piano_transcription_inference](https://github.com/qiuqiangkong/piano_transcription_inference), Copyright (c) Qiuqiang Kong | MIT (below) |
| `yourmt3_t5_legacy.py` | [Hugging Face transformers](https://github.com/huggingface/transformers) 4.44.2, T5 attention layers, Copyright 2018 Mesh TensorFlow authors, T5 Authors and HuggingFace Inc. team | Apache License 2.0 (full text: `src/gui/static/spessasynth/LICENSE`) |

The MIT License, as it applies to the two MIT-licensed files above (with their copyright lines):

```
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Models (downloaded, not in the repository)

The note extraction, separation and rhythm models are downloaded by the app into `models/` (git-ignored) from
their own pages. Each keeps its own license, shown in the app's Models manager. Some are **non-commercial
only**: the hFT-Transformer weights (CC BY-NC-SA 4.0) and the MuScriptor weights (CC BY-NC 4.0). Several
separation models don't state a license.
