"""Every model the Models manager can download (and delete again): note, processing (separation) and rhythm models.
The ones marked default are downloaded on the app's first start (gui/jobs.py). A model that comes inside its
Python package (CREPE) is installed with pip instead.

Files land in MODELS_FOLDER. Separation models use audio-separator's own file names and sources (its
mirror first, then the original), so audio-separator finds them there and doesn't download them again.
Adding a model = one CatalogModel here + its id on the step / note model that uses it.
"""

from dataclasses import dataclass, field

NOTES = "notes"  # kinds: the manager's tabs
SEPARATION = "separation"  # the Processing tab
RHYTHM = "rhythm"

# separation groups, in the order shown
STEMS = "Stems"
CLEAN_UP = "Clean-up"
GUITAR = "Guitar"
SEPARATION_GROUPS = [STEMS, CLEAN_UP, GUITAR]

# what a note model is good for (picker / manager: an icon each, with 0-3 dots)
GUITAR_MUSIC = "guitar"
PIANO_MUSIC = "piano"
VOICE_MUSIC = "voice"
MIX_MUSIC = "mix"  # full mixes, many instruments
GOOD_FOR = {GUITAR_MUSIC: "Guitar", PIANO_MUSIC: "Piano", VOICE_MUSIC: "Voice / one melody", MIX_MUSIC: "Full mixes"}

_MT3_WEIGHTS_HF = "https://huggingface.co/gudgud1014/MR-MT3/resolve/main/mt3.pth"
_MT3_SHA256 = "b8a3807ed265059abd25ad7f68142c06c35e8f6144dcaa45bd55946a3745398f"  # MR-MT3 + MT3-PyTorch: same file
YOURMT3_CHECKPOINT = "mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops"  # its folder name = its variant

_MIRROR = "https://github.com/nomadkaraoke/python-audio-separator/releases/download/model-configs"
_UVR = "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models"


@dataclass(frozen=True)
class ModelFile:
    name: str  # file name in MODELS_FOLDER
    urls: tuple[str, ...]  # tried in order
    size_mb: float  # approximate, shown before installing
    sha256: str = ""  # checked after downloading, if given
    zip_member: str = ""  # the download is a zip: this file inside it is kept (as `name`), the rest dropped


@dataclass(frozen=True)
class CatalogModel:
    id: str
    kind: str  # NOTES | SEPARATION | RHYTHM
    name: str
    description: str
    licence: str
    files: tuple[ModelFile, ...]
    group: str = ""  # separation: STEMS / CLEAN_UP / GUITAR
    default: bool = False  # downloaded on the app's first start (and again if missing when it starts)
    pip_package: str = ""  # comes with this Python package (pinned, e.g. "torchcrepe==0.0.24"): installed with pip
    pip_size_mb: float = 0  # the package's size (with what only it needs)
    gated: str = ""  # Hugging Face page where access must be requested first (needs the token)
    good_for: dict[str, int] = field(default_factory=dict)  # note models: GOOD_FOR key -> 0..3 (first guesses)
    speed_sec: float = 0  # note models: seconds for a 3-minute song, measured here (0 = not measured)

    @property
    def speed(self) -> str:
        """Fast / Medium / Slow ("" if not measured)."""
        if not self.speed_sec:
            return ""
        return "Fast" if self.speed_sec < 30 else "Medium" if self.speed_sec < 120 else "Slow"

    @property
    def size_mb(self) -> float:
        return sum(f.size_mb for f in self.files) + self.pip_size_mb

    @property
    def pip_name(self) -> str:
        """The pip package's name (without its version)."""
        return self.pip_package.split("==")[0]


def _separator_files(model: str, size_mb: float, config: str = "", mdxc: bool = True) -> tuple[ModelFile, ...]:
    """An audio-separator model (+ its config): its mirror first, then the original UVR release."""
    files = [ModelFile(model, (f"{_MIRROR}/{model}", f"{_UVR}/{model}"), size_mb)]
    if config:
        upstream = f"{_UVR}/mdx_model_data/mdx_c_configs/{config}" if mdxc else f"{_UVR}/{config}"
        files.append(ModelFile(config, (f"{_MIRROR}/{config}", upstream), 0.01))
    return tuple(files)


BASIC_PITCH = "basic_pitch"
GAPS = "gaps"
TORCHCREPE = "torchcrepe"
KONG = "kong"
BEAT_THIS = "beat_this"
HFT = "hft"
MR_MT3 = "mr_mt3"
MT3_PYTORCH = "mt3_pytorch"
YOURMT3 = "yourmt3"
MUSCRIPTOR_SIZES = ["small", "medium", "large"]
MUSCRIPTOR = {size: f"muscriptor_{size}" for size in MUSCRIPTOR_SIZES}  # size -> catalogue id
BS_ROFORMER_SW = "bs_roformer_sw"
MEL_ROFORMER_KIM = "mel_roformer_kim"
CROWD_ROFORMER = "crowd_roformer"
DEREVERB_ROFORMER = "dereverb_roformer"
UVR_DEECHO_DEREVERB = "uvr_deecho_dereverb"
DENOISE_ROFORMER = "denoise_roformer"
DENOISE_DEBLEED_GABOX = "denoise_debleed_gabox"
LEAD_RHYTHM_LISTRA92 = "lead_rhythm_listra92"

CATALOG: dict[str, CatalogModel] = {
    m.id: m
    for m in [
        # ----- note extraction -----
        CatalogModel(
            BASIC_PITCH,
            NOTES,
            "Basic Pitch",
            "Spotify's small general note model for any instrument. Installed on the first start.",
            "Apache 2.0",
            (
                ModelFile(
                    "basic_pitch_nmp.onnx",
                    ("https://github.com/spotify/basic-pitch/raw/main/basic_pitch/saved_models/icassp_2022/nmp.onnx",),
                    0.2,
                    "2c3c1d144bfa61ad236e92e169c13535c880469a12a047d4e73451f2c059a0ec",
                ),
            ),
            default=True,
            good_for={GUITAR_MUSIC: 1, PIANO_MUSIC: 2, VOICE_MUSIC: 1, MIX_MUSIC: 1},
            speed_sec=1,
        ),
        CatalogModel(
            GAPS,
            NOTES,
            "GAPS guitar model",
            "Note model trained on classical guitar: the most accurate for solo guitar.",
            "MIT",
            (
                ModelFile(
                    "guitar-gaps.pth",
                    ("https://huggingface.co/xavriley/midi-transcription-models/resolve/main/guitar-gaps.pth",),
                    99,
                ),
            ),
            good_for={GUITAR_MUSIC: 3, PIANO_MUSIC: 0, VOICE_MUSIC: 0, MIX_MUSIC: 0},
            speed_sec=5,
        ),
        CatalogModel(
            TORCHCREPE,
            NOTES,
            "CREPE melody (torchcrepe)",
            "Follows one melody line (voice, a solo instrument) very precisely. Installed as a Python package "
            "(torchcrepe, with pip).",
            "MIT",
            (),
            pip_package="torchcrepe==0.0.24",
            pip_size_mb=90,
            good_for={GUITAR_MUSIC: 1, PIANO_MUSIC: 0, VOICE_MUSIC: 3, MIX_MUSIC: 0},
            speed_sec=13,  # full; tiny: about 3 s
        ),
        CatalogModel(
            KONG,
            NOTES,
            "Kong piano model",
            "High-resolution piano transcription by Kong et al. (ByteDance): exact starts, ends and loudness.",
            "CC BY 4.0 (weights), MIT (code)",
            (
                ModelFile(
                    "kong-piano.pth",
                    ("https://zenodo.org/records/4034264/files/CRNN_note_F1%3D0.9677_pedal_F1%3D0.9186.pth?download=1",),
                    172,
                ),
            ),
            good_for={GUITAR_MUSIC: 1, PIANO_MUSIC: 3, VOICE_MUSIC: 0, MIX_MUSIC: 0},
            speed_sec=5,
        ),
        CatalogModel(
            HFT,
            NOTES,
            "hFT-Transformer piano model",
            "Sony's piano transcription (ISMIR 2023), among the most accurate on piano recordings.",
            "CC BY-NC-SA 4.0 (weights, non-commercial), MIT (code)",
            (
                ModelFile(
                    "hft/model_016_003.pkl",
                    ("https://github.com/sony/hFT-Transformer/releases/download/ismir2023/checkpoint.zip",),
                    21,
                    zip_member="checkpoint/MAESTRO-V3/model_016_003.pkl",
                ),
            ),
            good_for={GUITAR_MUSIC: 1, PIANO_MUSIC: 3, VOICE_MUSIC: 0, MIX_MUSIC: 0},
            speed_sec=6,
        ),
        CatalogModel(
            MR_MT3,
            NOTES,
            "MR-MT3",
            "Multi-instrument transcription of full mixes, names each instrument. A faster MT3 variant.",
            "MIT",
            (ModelFile("mt3/mr_mt3/mt3.pth", (_MT3_WEIGHTS_HF,), 184, _MT3_SHA256),),
            good_for={GUITAR_MUSIC: 1, PIANO_MUSIC: 2, VOICE_MUSIC: 0, MIX_MUSIC: 2},
            speed_sec=40,
        ),
        CatalogModel(
            MT3_PYTORCH,
            NOTES,
            "MT3 (PyTorch)",
            "Google's MT3 multi-instrument model for full mixes, names each instrument.",
            "Not stated (the weights are Google's MT3: Apache 2.0)",
            (
                ModelFile(
                    "mt3/mt3_pytorch/mt3.pth",
                    (
                        "https://media.githubusercontent.com/media/kunato/mt3-pytorch/master/pretrained/mt3.pth",
                        _MT3_WEIGHTS_HF,
                    ),
                    184,
                    _MT3_SHA256,
                ),
                ModelFile(
                    "mt3/mt3_pytorch/config.json",
                    ("https://raw.githubusercontent.com/kunato/mt3-pytorch/master/pretrained/config.json",),
                    0.01,
                ),
            ),
            good_for={GUITAR_MUSIC: 1, PIANO_MUSIC: 2, VOICE_MUSIC: 0, MIX_MUSIC: 2},
            speed_sec=330,
        ),
        CatalogModel(
            YOURMT3,
            NOTES,
            "YourMT3+",
            "Newer multi-instrument model for full mixes (MoE), names each instrument, singing voice included.",
            "Apache 2.0",
            (
                ModelFile(
                    f"mt3/yourmt3/{YOURMT3_CHECKPOINT}/last.ckpt",
                    (
                        "https://huggingface.co/spaces/mimbres/YourMT3/resolve/main/amt/logs/2024/"
                        f"{YOURMT3_CHECKPOINT}/checkpoints/last.ckpt",
                    ),
                    562,
                    "ae38e415c79efd5592dcb9b658cdb99ddb11d4c4e1eaa364cab04a052473fc25",
                ),
            ),
            good_for={GUITAR_MUSIC: 2, PIANO_MUSIC: 2, VOICE_MUSIC: 2, MIX_MUSIC: 3},
            speed_sec=90,
        ),
        *[
            CatalogModel(
                MUSCRIPTOR[size],
                NOTES,
                f"MuScriptor ({size})",
                f"The newest multi-instrument model (Kyutai & Mirelo, 2026) for full mixes, {about}. Needs "
                "a free Hugging Face account: accept its licence on its page, then enter your token above.",
                "CC BY-NC 4.0 (weights, non-commercial), MIT (code)",
                (
                    ModelFile(
                        f"muscriptor/{size}/model.safetensors",
                        (f"https://huggingface.co/MuScriptor/muscriptor-{size}/resolve/main/model.safetensors",),
                        size_mb,
                    ),
                    ModelFile(
                        f"muscriptor/{size}/config.json",
                        (f"https://huggingface.co/MuScriptor/muscriptor-{size}/resolve/main/config.json",),
                        0.01,
                    ),
                ),
                gated=f"https://huggingface.co/MuScriptor/muscriptor-{size}",
                good_for={GUITAR_MUSIC: 2, PIANO_MUSIC: 2, VOICE_MUSIC: 2, MIX_MUSIC: 3},
                speed_sec=speed_sec,
            )
            for size, size_mb, about, speed_sec in [
                ("small", 412, "the fastest size", 0),
                # medium: "a couple of minutes" for the 6-minute Entre Dos Aguas, so about 1 min per 3 minutes
                ("medium", 1228, "the size its authors recommend", 70),
                ("large", 5466, "the most accurate and slowest size", 0),
            ]
        ],
        # ----- separation: stems -----
        CatalogModel(
            BS_ROFORMER_SW,
            SEPARATION,
            "BS-Roformer SW (6 stems)",
            "6 stems (vocals, guitar, bass, drums, piano, other) by jarredou; the best guitar stem.",
            "Not stated",
            _separator_files("BS-Roformer-SW.ckpt", 699, "BS-Roformer-SW.yaml"),
            group=STEMS,
        ),
        CatalogModel(
            MEL_ROFORMER_KIM,
            SEPARATION,
            "Mel-Roformer Kim (vocals / instrumental)",
            "Vocals apart from everything else, by Kimberley Jensen.",
            "Not stated",
            _separator_files("vocals_mel_band_roformer.ckpt", 913, "vocals_mel_band_roformer.yaml"),
            group=STEMS,
        ),
        # ----- separation: clean-up -----
        CatalogModel(
            CROWD_ROFORMER,
            SEPARATION,
            "Crowd Mel-Roformer",
            "Removes audience noise from live recordings (aufr33 & viperx).",
            "Not stated",
            _separator_files(
                "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt",
                913,
                "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144_config.yaml",
            ),
            group=CLEAN_UP,
        ),
        CatalogModel(
            DEREVERB_ROFORMER,
            SEPARATION,
            "Dereverb Roformer (anvuew)",
            "Strong reverb and echo removal.",
            "Not stated",
            _separator_files(
                "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt", 913, "dereverb_mel_band_roformer_anvuew.yaml"
            ),
            group=CLEAN_UP,
        ),
        CatalogModel(
            UVR_DEECHO_DEREVERB,
            SEPARATION,
            "UVR DeEcho-DeReverb",
            "Gentler, lighter echo and reverb removal (FoxJoy).",
            "Not stated",
            _separator_files("UVR-DeEcho-DeReverb.pth", 224),
            group=CLEAN_UP,
        ),
        CatalogModel(
            DENOISE_ROFORMER,
            SEPARATION,
            "Denoise Roformer",
            "Removes hiss, hum and background noise (aufr33).",
            "Not stated",
            _separator_files(
                "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt",
                913,
                "denoise_mel_band_roformer_aufr33_sdr_27.9959_config.yaml",
            ),
            group=CLEAN_UP,
        ),
        CatalogModel(
            DENOISE_DEBLEED_GABOX,
            SEPARATION,
            "Denoise / Debleed (Gabox)",
            "Removes noise and leftover bleed of other instruments after separation.",
            "Not stated",
            _separator_files(
                "mel_band_roformer_denoise_debleed_gabox.ckpt", 913, "config_mel_band_roformer_instrumental_gabox.yaml"
            ),
            group=CLEAN_UP,
        ),
        # ----- rhythm -----
        CatalogModel(
            BEAT_THIS,
            RHYTHM,
            "Beat This!",
            "Finds the beats and bars (CPJKU, ISMIR 2024): used by Calculate rhythm. Installed on the first start.",
            "MIT",
            (
                ModelFile(
                    "beat_this-final0.ckpt",
                    ("https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt",),
                    81,
                    "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331",
                ),
            ),
            default=True,
        ),
        # ----- separation: guitar -----
        CatalogModel(
            LEAD_RHYTHM_LISTRA92,
            SEPARATION,
            "Lead / rhythm guitar (listra92, experimental)",
            "Splits two guitars playing together into lead and rhythm.",
            "Not published",
            (
                ModelFile(
                    "mbr_lead_rhythm_guitar_listra92.ckpt",
                    (
                        "https://huggingface.co/noblebarkrr/mvsepless_resources/resolve/main/mel_band_roformer/"
                        "mbr_lead_rhythm_guitar_listra92.ckpt",
                    ),
                    337,
                    "b3c47bca33609ca1ba0bb2d2076410bfd1eb941b051b72afc1f3e24d12b17eef",
                ),
            ),
            group=GUITAR,
        ),
    ]
}
