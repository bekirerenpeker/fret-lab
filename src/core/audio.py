import math
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

# On Windows, keep ffmpeg from flashing a console window when the GUI runs it
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def convert_to_wav(
    input_file: str | Path, output_wav: str | Path, start_sec: float | None = None, end_sec: float | None = None
) -> None:
    """Convert any audio/video file ffmpeg can read into a 16-bit PCM WAV.

    Video is dropped; sample rate and channels are kept as in the original.
    start_sec / end_sec: only keep that part (None = from the beginning / to the end).
    Raises RuntimeError with ffmpeg's error message if the conversion fails.
    """
    # seeking before -i is fast, and exact for audio; -t = how long the kept part is
    seek = ["-ss", f"{start_sec:.3f}"] if start_sec else []
    length = ["-t", f"{end_sec - (start_sec or 0):.3f}"] if end_sec is not None else []
    result = subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),  # the ffmpeg bundled with the pip package
            "-y",  # overwrite output if it exists
            *seek,
            "-i", str(input_file),
            *length,
            "-vn",  # no video
            "-c:a", "pcm_s16le",  # 16-bit PCM WAV
            str(output_wav),
        ],
        capture_output=True,
        text=True,
        creationflags=_NO_WINDOW,
    )
    if result.returncode != 0:
        # the last lines of ffmpeg's output hold the actual error
        error = "\n".join(result.stderr.strip().splitlines()[-3:])
        raise RuntimeError(f"ffmpeg could not convert {input_file}:\n{error}")


def compute_peaks(
    wav_file: str | Path, chunks_per_sec: int = 100
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Min/max of every small chunk of audio, per channel: [(mins, maxs), ...].

    One chunk = 1/chunks_per_sec seconds. Values are in -1..1.
    Mono gives a list of 1, stereo a list of 2.
    Reads the file in blocks so long songs don't need to fit in memory at once.
    """
    info = sf.info(str(wav_file))
    chunk = max(1, info.samplerate // chunks_per_sec)
    mins: list[np.ndarray] = []
    maxs: list[np.ndarray] = []
    for block in sf.blocks(
        str(wav_file), blocksize=chunk * 4096, dtype="float32", always_2d=True
    ):
        n = -(-len(block) // chunk)  # number of chunks, rounding up
        pad = n * chunk - len(block)
        if pad:  # last block: fill the final partial chunk by repeating its last sample
            block = np.pad(block, ((0, pad), (0, 0)), mode="edge")
        chunks = block.reshape(n, chunk, info.channels)  # (chunks, samples, channels)
        mins.append(chunks.min(axis=1))
        maxs.append(chunks.max(axis=1))
    all_mins = np.concatenate(mins)
    all_maxs = np.concatenate(maxs)
    return [(all_mins[:, c], all_maxs[:, c]) for c in range(info.channels)]


def resample(samples: np.ndarray, from_rate: int, to_rate: int) -> np.ndarray:
    """Resample (frames, channels) audio to another sample rate. No-op if the rates match."""
    if from_rate == to_rate:
        return samples
    g = math.gcd(from_rate, to_rate)
    return resample_poly(samples, to_rate // g, from_rate // g, axis=0).astype(np.float32)
