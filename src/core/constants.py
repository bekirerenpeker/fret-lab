from pathlib import Path

PROJECT_METADATA_FILENAME: str = "project.json"

TRACKS_FOLDER_NAME: str = "tracks"

TRACK_METADATA_FILENAME: str = "track.json"
TRACK_AUDIO_FILENAME: str = "audio.wav"

TRACK_REGIONS_FILENAME: str = "regions.json"
TRACK_PROCESSING_FILENAME: str = "processing.json"  # the saved processing chain of a track

PROCESSING_SAMPLE_RATE: int = 44100  # everything in the processing chain runs at this rate

# separation models are downloaded here (repo root /models, gitignored)
MODELS_FOLDER: Path = Path(__file__).resolve().parents[2] / "models"
