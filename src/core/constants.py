from pathlib import Path

PROJECT_METADATA_FILENAME: str = "project.json"

TRACKS_FOLDER_NAME: str = "tracks"

TRACK_METADATA_FILENAME: str = "track.json"
TRACK_AUDIO_FILENAME: str = "audio.wav"

TRACK_REGIONS_FILENAME: str = "regions.json"
TRACK_PROCESSING_FILENAME: str = "processing.json"  # the saved processing chain of a track
TRACK_NOTES_CLEANUP_FILENAME: str = "notes_cleanup.json"  # the track's note cleanup settings
TRACK_NOTES_INSTRUMENTS_FILENAME: str = "notes_instruments.json"  # instruments switched on / off in the notes
TRACK_NOTES_GENERATION_FILENAME: str = "notes_generation.json"  # per note model: its last used generation settings

PROCESSING_SAMPLE_RATE: int = 44100  # everything in the processing chain runs at this rate

# separation models are downloaded here (repo root /models, gitignored)
MODELS_FOLDER: Path = Path(__file__).resolve().parents[2] / "models"

TRACK_NOTES_FOLDER_NAME: str = "notes"  # tracks/<id>/notes/
NOTES_RAW_FILENAME: str = "raw.npz"  # the transcription model's raw output, in notes/
NOTES_REGIONS_FOLDER_NAME: str = "regions"  # notes/regions/<region guid>.json: each region's own notes
NOTES_MERGED_FILENAME: str = "notes.json"  # notes/notes.json: the final, merged notes

TRACK_RHYTHM_FILENAME: str = "rhythm.json"  # tracks/<id>/rhythm.json: the track's beats and bars
TRACK_QUANTIZED_FILENAME: str = "quantized.json"  # tracks/<id>/quantized.json: the notes in bars and beats
TRACK_QUANTIZE_PARTS_FILENAME: str = "quantize_parts.json"  # how the quantized notes are split into parts
TRACK_QUANTIZE_HARMONICS_FILENAME: str = "quantize_harmonics.json"  # notes marked as natural harmonics
TRACK_QUANTIZE_HIDDEN_FILENAME: str = "quantize_hidden.json"  # notes hidden by hand (left out of the later steps)
TRACK_QUANTIZE_STROKES_FILENAME: str = "quantize_strokes.json"  # stroke directions: each strum measured in the audio

TRACK_SHEET_MUSIC_FILENAME: str = "sheet_music.musicxml"  # parts/<part id>/sheet_music.musicxml: the score
TRACK_SHEET_MUSIC_SETTINGS_FILENAME: str = "sheet_music.json"  # parts/<part id>/sheet_music.json: what it was made with

TRACK_FRETTING_FILENAME: str = "fretting.json"  # parts/<part id>/fretting.json: string + fret of every note

TRACK_TAB_FILENAME: str = "tab.musicxml"  # parts/<part id>/tab.musicxml: the tab (from the fretting)
TRACK_TAB_SETTINGS_FILENAME: str = "tab.json"  # parts/<part id>/tab.json: what it was made with
TRACK_PARTS_FOLDER_NAME: str = "parts"  # tracks/<id>/parts/<part id>/: that part's sheet music, fretting, tab
