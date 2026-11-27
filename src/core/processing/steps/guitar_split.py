"""Lead / rhythm guitar split: a Mel-Band RoFormer by listra92 that predicts the LEAD guitar in a guitar
stem; the rhythm guitar is what is left (the stem minus the lead).

Checkpoint: models/mbr_lead_rhythm_guitar_listra92.ckpt, a community model (training data and licence
not published), from huggingface.co/noblebarkrr/mvsepless_resources (mel_band_roformer/). Its config and
the chunking (3 s chunks, half overlapping, 0.3 s fades) follow Sound Razor (MIT,
github.com/pedromtcosta/sound-razor), which tested this checkpoint. The network is audio-separator's
MelBandRoformer.
"""

import hashlib
from dataclasses import dataclass, field

import numpy as np
import torch

from core.constants import MODELS_FOLDER
from core.processing.models import StepOutput, report_step_progress, ui

MODEL_FILE = MODELS_FOLDER / "mbr_lead_rhythm_guitar_listra92.ckpt"
MODEL_URL = (
    "https://huggingface.co/noblebarkrr/mvsepless_resources/resolve/main/mel_band_roformer/"
    "mbr_lead_rhythm_guitar_listra92.ckpt"
)
MODEL_SHA256 = "b3c47bca33609ca1ba0bb2d2076410bfd1eb941b051b72afc1f3e24d12b17eef"

LEAD_RHYTHM_OUTPUTS = ["lead", "rhythm"]

SAMPLE_RATE = 44100  # the model's rate (the processing chain already runs at 44.1 kHz)
CHUNK = 132300  # 3 s
FADE = 13230  # 0.3 s cross-fade at chunk edges
BATCH_SIZE = 4

_CONFIG = dict(
    dim=384,
    depth=4,
    stereo=True,
    num_stems=1,
    time_transformer_depth=1,
    freq_transformer_depth=1,
    num_bands=60,
    dim_head=64,
    heads=8,
    attn_dropout=0.0,
    ff_dropout=0.0,
    flash_attn=True,
    dim_freqs_in=1025,
    sample_rate=SAMPLE_RATE,
    stft_n_fft=2048,
    stft_hop_length=441,
    stft_win_length=2048,
    stft_normalized=False,
    mask_estimator_depth=2,
    multi_stft_resolution_loss_weight=2.0,
    multi_stft_resolutions_window_sizes=(4096, 2048, 1024, 512, 256),
    multi_stft_hop_size=147,
    multi_stft_normalized=False,
    mlp_expansion_factor=2,
    use_torch_checkpoint=False,
    skip_connection=False,
)

_model: tuple[torch.nn.Module, torch.device] | None = None


def _get_model() -> tuple[torch.nn.Module, torch.device]:
    global _model
    if _model is None:
        from audio_separator.separator.uvr_lib_v5.roformer.mel_band_roformer import MaskEstimator, MelBandRoformer

        if not MODEL_FILE.is_file():
            raise FileNotFoundError(f"Lead / rhythm guitar model missing: {MODEL_FILE} (download it from {MODEL_URL})")
        digest = hashlib.sha256(MODEL_FILE.read_bytes()).hexdigest()
        if digest != MODEL_SHA256:
            raise ValueError(f"{MODEL_FILE.name} is not the expected file (checksum differs): download it again")
        model = MelBandRoformer(**_CONFIG)
        # audio-separator's class doesn't pass mlp_expansion_factor on to the mask estimators: rebuild them
        model.mask_estimators = torch.nn.ModuleList(
            MaskEstimator(
                dim=_CONFIG["dim"],
                dim_inputs=estimator.dim_inputs,
                depth=_CONFIG["mask_estimator_depth"],
                mlp_expansion_factor=_CONFIG["mlp_expansion_factor"],
            )
            for estimator in model.mask_estimators
        )
        model.load_state_dict(torch.load(MODEL_FILE, map_location="cpu", weights_only=True), strict=True)
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        _model = (model.to(device).eval(), device)
    return _model


@dataclass
class LeadRhythmSettings:
    overlap: int = field(
        default=2,
        metadata=ui(
            "Overlap (quality vs speed)",
            min=2,
            max=8,
            step=1,
            help=(
                "How much the 3 s chunks the model works on overlap (2 = half, 4 = three quarters). "
                "Higher: smoother where chunks meet, but slower (4 takes about twice as long as 2). "
                "2 is what the model was tested with."
            ),
        ),
    )


def _predict_lead(audio: np.ndarray, overlap: int) -> np.ndarray:
    """(2, samples) stereo -> the predicted lead guitar, same shape (overlap-add of 3 s chunks)."""
    model, device = _get_model()
    step = CHUNK // overlap
    length = audio.shape[1]
    x = torch.from_numpy(audio)
    padded = length > 2 * step
    if padded:  # so the first / last chunk aren't the edges of the song
        x = torch.nn.functional.pad(x[None], (step, step), mode="reflect")[0]
    total = x.shape[1]
    result = torch.zeros_like(x)
    counter = torch.zeros(total)
    window = torch.ones(CHUNK)
    window[:FADE] = torch.linspace(0, 1, FADE)
    window[-FADE:] = torch.linspace(1, 0, FADE)

    starts = list(range(0, total, step))
    with torch.inference_mode():
        for b in range(0, len(starts), BATCH_SIZE):
            batch, sizes = [], []
            for start in starts[b : b + BATCH_SIZE]:
                part = x[:, start : start + CHUNK]
                size = part.shape[1]
                mode = "reflect" if size > CHUNK // 2 else "constant"
                batch.append(torch.nn.functional.pad(part[None], (0, CHUNK - size), mode=mode)[0])
                sizes.append(size)
            prediction = model(torch.stack(batch).to(device)).float().cpu()
            for start, size, pred in zip(starts[b : b + BATCH_SIZE], sizes, prediction):
                blend = window.clone()
                if start == 0:
                    blend[:FADE] = 1
                elif start + step >= total:
                    blend[-FADE:] = 1
                result[:, start : start + size] += pred[..., :size] * blend[:size]
                counter[start : start + size] += blend[:size]
            report_step_progress(min(1.0, (b + BATCH_SIZE) / len(starts)))
    result /= counter.clamp(min=1e-8)
    if padded:
        result = result[:, step:-step]
    return result.numpy()


def lead_rhythm_split(samples: np.ndarray, sample_rate: int, settings: LeadRhythmSettings) -> list[StepOutput]:
    """A guitar stem -> lead guitar + rhythm guitar (= the stem minus the lead), sample-aligned."""
    if sample_rate != SAMPLE_RATE:
        raise ValueError(f"The lead / rhythm split needs {SAMPLE_RATE} Hz audio, got {sample_rate} Hz")
    mono = samples.shape[1] == 1
    stereo = np.repeat(samples, 2, axis=1) if mono else samples[:, :2]
    if len(stereo) == 0:
        return [StepOutput(samples, "lead"), StepOutput(samples, "rhythm")]
    lead = _predict_lead(np.ascontiguousarray(stereo.T, dtype=np.float32), settings.overlap).T
    rhythm = stereo - lead
    if mono:
        lead, rhythm = lead.mean(axis=1, keepdims=True), rhythm.mean(axis=1, keepdims=True)
    return [StepOutput(lead.astype(np.float32), "lead"), StepOutput(rhythm.astype(np.float32), "rhythm")]
