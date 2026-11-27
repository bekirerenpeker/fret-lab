"""The GAPS guitar transcription network: Kong et al.'s high-resolution transcription CRNN
("High-resolution Piano Transcription with Pedals by Regressing Onset and Offset Times", 2020),
fine-tuned on classical guitar by Riley, Guo, Edwards & Dixon ("GAPS: A Large and Diverse Classical
Guitar Dataset and Benchmark Transcription Model", ISMIR 2024).

The layers are copied from piano_transcription_inference (MIT licence, Qiuqiang Kong), only what
inference needs: no weight init (the checkpoint replaces it) and no dropout (inference only).
Checkpoint: models/guitar-gaps.pth from huggingface.co/xavriley/midi-transcription-models (MIT).
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
from torchlibrosa.stft import LogmelFilterBank, Spectrogram

SAMPLE_RATE = 16000
FRAMES_PER_SEC = 100
N_PITCHES = 88  # column 0 = MIDI 21 (A0)
LOWEST_PITCH = 21

_WINDOW = 2048
_MEL_BINS = 229
_MIDFEAT = 1792
_MOMENTUM = 0.01


class _ConvBlock(nn.Module):
    def __init__(self, in_channels: int, out_channels: int) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(in_channels, out_channels, kernel_size=(3, 3), padding=(1, 1), bias=False)
        self.conv2 = nn.Conv2d(out_channels, out_channels, kernel_size=(3, 3), padding=(1, 1), bias=False)
        self.bn1 = nn.BatchNorm2d(out_channels, _MOMENTUM)
        self.bn2 = nn.BatchNorm2d(out_channels, _MOMENTUM)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = F.relu_(self.bn1(self.conv1(x)))
        x = F.relu_(self.bn2(self.conv2(x)))
        return F.avg_pool2d(x, kernel_size=(1, 2))


class _AcousticModel(nn.Module):
    """Conv blocks + bidirectional GRU -> one value per pitch per frame (AcousticModelCRnn8Dropout)."""

    def __init__(self) -> None:
        super().__init__()
        self.conv_block1 = _ConvBlock(1, 48)
        self.conv_block2 = _ConvBlock(48, 64)
        self.conv_block3 = _ConvBlock(64, 96)
        self.conv_block4 = _ConvBlock(96, 128)
        self.fc5 = nn.Linear(_MIDFEAT, 768, bias=False)
        self.bn5 = nn.BatchNorm1d(768, momentum=_MOMENTUM)
        self.gru = nn.GRU(768, 256, num_layers=2, bias=True, batch_first=True, bidirectional=True)
        self.fc = nn.Linear(512, N_PITCHES, bias=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv_block4(self.conv_block3(self.conv_block2(self.conv_block1(x))))
        x = x.transpose(1, 2).flatten(2)
        x = F.relu(self.bn5(self.fc5(x).transpose(1, 2)).transpose(1, 2))
        x, _ = self.gru(x)
        return torch.sigmoid(self.fc(x))


class GapsModel(nn.Module):
    """Audio (batch, samples) at 16 kHz -> per frame (100 / s) and pitch: onset, offset, frame, velocity
    (Regress_onset_offset_frame_velocity_CRNN)."""

    def __init__(self) -> None:
        super().__init__()
        self.spectrogram_extractor = Spectrogram(
            n_fft=_WINDOW, hop_length=SAMPLE_RATE // FRAMES_PER_SEC, win_length=_WINDOW, window="hann",
            center=True, pad_mode="reflect", freeze_parameters=True,
        )
        self.logmel_extractor = LogmelFilterBank(
            sr=SAMPLE_RATE, n_fft=_WINDOW, n_mels=_MEL_BINS, fmin=30, fmax=SAMPLE_RATE // 2, ref=1.0,
            amin=1e-10, top_db=None, freeze_parameters=True,
        )
        self.bn0 = nn.BatchNorm2d(_MEL_BINS, _MOMENTUM)
        self.frame_model = _AcousticModel()
        self.reg_onset_model = _AcousticModel()
        self.reg_offset_model = _AcousticModel()
        self.velocity_model = _AcousticModel()
        self.reg_onset_gru = nn.GRU(N_PITCHES * 2, 256, num_layers=1, bias=True, batch_first=True, bidirectional=True)
        self.reg_onset_fc = nn.Linear(512, N_PITCHES, bias=True)
        self.frame_gru = nn.GRU(N_PITCHES * 3, 256, num_layers=1, bias=True, batch_first=True, bidirectional=True)
        self.frame_fc = nn.Linear(512, N_PITCHES, bias=True)

    def forward(self, audio: torch.Tensor) -> dict[str, torch.Tensor]:
        x = self.logmel_extractor(self.spectrogram_extractor(audio))  # (batch, 1, frames, mel bins)
        x = self.bn0(x.transpose(1, 3)).transpose(1, 3)

        frame = self.frame_model(x)
        onset = self.reg_onset_model(x)
        offset = self.reg_offset_model(x)
        velocity = self.velocity_model(x)

        # velocities sharpen the onsets; onsets and offsets sharpen the frames
        onset, _ = self.reg_onset_gru(torch.cat((onset, (onset**0.5) * velocity), dim=2))
        onset = torch.sigmoid(self.reg_onset_fc(onset))
        frame, _ = self.frame_gru(torch.cat((frame, onset, offset), dim=2))
        frame = torch.sigmoid(self.frame_fc(frame))
        return {"onset": onset, "offset": offset, "frame": frame, "velocity": velocity}
