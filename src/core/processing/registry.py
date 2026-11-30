"""Every step and slot (card), in processing order.

Adding a step = its function + settings dataclass (in steps/) + one StepDef here.
"""

from core.model_store import catalog
from core.processing.models import BEFORE, PER_STEM, SEPARATION, SlotDef, StepDef
from core.processing.steps.channel import (
    LRSplitSettings,
    MidSideSettings,
    MonoMixSettings,
    lr_split,
    mid_side,
    mono_mix,
)
from core.processing.steps.cleanup import (
    CrowdRoformerSettings,
    DenoiseDebleedGaboxSettings,
    DenoiseRoformerSettings,
    DereverbRoformerSettings,
    UVRDeEchoDeReverbSettings,
    crowd_roformer,
    denoise_debleed_gabox,
    denoise_roformer,
    dereverb_roformer,
    uvr_deecho_dereverb,
)
from core.processing.steps.clip import ClipSettings, clip
from core.processing.steps.guitar_split import LEAD_RHYTHM_OUTPUTS, LeadRhythmSettings, lead_rhythm_split
from core.processing.steps.final import NoiseGateSettings, NormalizeSettings, noise_gate, normalize
from core.processing.steps.separation import (
    BS_ROFORMER_SW_STEMS,
    MEL_ROFORMER_KIM_STEMS,
    BSRoformerSWSettings,
    MelRoformerKimSettings,
    bs_roformer_sw,
    mel_roformer_kim,
)

SLOTS: list[SlotDef] = [
    # ----- before separation -----
    SlotDef(
        "clip",
        "Clip",
        BEFORE,
        tip=(
            "Turn on to work on one section only: faster tries, or skipping a long intro / outro. Leave "
            "off to process the whole song."
        ),
        description=(
            "Keeps only part of the song, from start to end (pick the times with the player above). "
            "Runs first, so every other step only works on that part, which also makes them faster. "
            "Regions are shifted and trimmed to match. Instant."
        ),
        options=[StepDef("clip", "Clip", ClipSettings, clip)],
    ),
    SlotDef(
        "channel_mode",
        "Channel mode",
        BEFORE,
        tip=(
            "Turn on when the stereo mix pans instruments apart (many old flamenco records: voice on one "
            "side, guitar on the other): splitting first can beat AI separation. Leave off for normal "
            "modern mixes."
        ),
        pick_one=True,
        description="Splits or merges the stereo channels before anything else. Instant.",
        options=[
            StepDef(
                "lr_split",
                "L / R split",
                LRSplitSettings,
                lr_split,
                outputs=["left", "right"],
                description=(
                    "The left and right channels become two separate mono outputs. "
                    "Best when instruments are panned hard to different sides, like many classic "
                    "flamenco recordings (voice on one side, guitar on the other). Outputs: left, right."
                ),
            ),
            StepDef(
                "mid_side",
                "Mid / Side",
                MidSideSettings,
                mid_side,
                outputs=["mid", "side"],
                description=(
                    "Splits into what sits in the center (mid) and what is panned to the sides (side). "
                    "Best when the main voice or instrument is in the center and the accompaniment is "
                    "spread wide. Outputs: mid, side."
                ),
            ),
            StepDef(
                "mono_mix",
                "Mono mix",
                MonoMixSettings,
                mono_mix,
                description=(
                    "Averages both channels into one mono output. Use it when the stereo image "
                    "doesn't matter and you just want one simpler track. Output: one mono track."
                ),
            ),
        ],
    ),
    SlotDef(
        "crowd_removal",
        "Crowd removal",
        BEFORE,
        tip=(
            "Turn on only for live recordings with audience noise. On studio recordings it costs time and "
            "changes almost nothing."
        ),
        description=(
            "Removes audience noise (applause, cheering, talking) from live recordings. "
            "Runs once on the whole mix, before separation."
        ),
        options=[
            StepDef(
                "crowd_roformer",
                "Crowd Mel-Roformer",
                CrowdRoformerSettings,
                crowd_roformer,
                model=catalog.CROWD_ROFORMER,
                description=(
                    "Model by aufr33 & viperx that separates crowd sounds from the music and keeps "
                    "the music. Best on live recordings; on studio recordings it changes almost nothing. "
                    "About 5 s per 30 s of audio."
                ),
            ),
        ],
    ),
    # ----- separation -----
    SlotDef(
        "separation",
        "Separation",
        SEPARATION,
        tip=(
            "Turn on when the guitar plays together with voice or other instruments. Leave off for solo "
            "guitar recordings: there it can only lose a bit of the guitar."
        ),
        pick_one=True,
        description=(
            "Splits the audio into instrument stems with an AI model (runs on the GPU). "
            "Each stem gets its own tab below and becomes its own track. "
            "Uncheck stems you don't need."
        ),
        options=[
            StepDef(
                "bs_roformer_sw",
                "BS-Roformer SW (6 stems)",
                BSRoformerSWSettings,
                bs_roformer_sw,
                model=catalog.BS_ROFORMER_SW,
                outputs=BS_ROFORMER_SW_STEMS,
                description=(
                    "6-stem model by jarredou, with the best guitar stem currently available: "
                    "the main choice for guitar transcription. "
                    "Outputs: vocals, guitar, bass, drums, piano, other. "
                    "About 2 min for a 7 min song on this GPU."
                ),
            ),
            StepDef(
                "mel_roformer_kim",
                "Mel-Roformer Kim (vocals / instrumental)",
                MelRoformerKimSettings,
                mel_roformer_kim,
                model=catalog.MEL_ROFORMER_KIM,
                outputs=MEL_ROFORMER_KIM_STEMS,
                description=(
                    "Vocal model by Kimberley Jensen, one of the cleanest vocal / instrumental splits. "
                    "Best when you only need the voice apart from everything else, e.g. cante vs "
                    "guitar in flamenco. Outputs: vocals, instrumental. About as fast as SW."
                ),
            ),
            StepDef(
                "lead_rhythm_listra92",
                "Lead / rhythm guitar (listra92, experimental)",
                LeadRhythmSettings,
                lead_rhythm_split,
                model=catalog.LEAD_RHYTHM_LISTRA92,
                outputs=LEAD_RHYTHM_OUTPUTS,
                description=(
                    "Experimental: often doesn't split well, so don't expect good results. "
                    "Only for guitar-only tracks (e.g. the guitar track made with SW): splits two guitars "
                    "playing together into the lead guitar and the rhythm guitar. Community model by "
                    "listra92 that picks out the lead; the rhythm is what's left, so on a full mix the "
                    "rhythm would also hold every other instrument. Most likely trained on electric "
                    "guitars: on acoustic guitars results vary and some notes can end up in the wrong "
                    "part, so check with a preview. Outputs: lead, rhythm. About 3 s per 20 s of audio."
                ),
            ),
        ],
    ),
    # ----- per stem -----
    SlotDef(
        "dereverb",
        "Dereverb",
        PER_STEM,
        tip=(
            "Turn on for roomy or echoey recordings where notes smear into each other. Leave off for dry, "
            "close recordings. Always check with a preview: it can make the guitar sound thin."
        ),
        pick_one=True,
        description=(
            "Removes room reverb and echo, so notes sound dry and their starts and ends are "
            "clearer, which helps note detection. Check with a preview: on instruments it can "
            "also remove some of the natural note tails."
        ),
        options=[
            StepDef(
                "dereverb_roformer",
                "Dereverb Roformer (anvuew)",
                DereverbRoformerSettings,
                dereverb_roformer,
                model=catalog.DEREVERB_ROFORMER,
                description=(
                    "Mel-Roformer model by anvuew, the strongest and cleanest dereverb. Trained mostly "
                    "on vocals: on guitar it removes a lot, which can make notes sound thin. "
                    "About 5 s per 30 s of audio."
                ),
            ),
            StepDef(
                "uvr_deecho_dereverb",
                "UVR DeEcho-DeReverb",
                UVRDeEchoDeReverbSettings,
                uvr_deecho_dereverb,
                model=catalog.UVR_DEECHO_DEREVERB,
                description=(
                    "Older, lighter model by FoxJoy that removes echo and reverb more gently, so more "
                    "of the instrument's own sound is kept. Raise Aggression to remove more. "
                    "A bit faster (about 3.5 s per 30 s)."
                ),
            ),
        ],
    ),
    SlotDef(
        "noise_bleed",
        "Noise / bleed",
        PER_STEM,
        tip=(
            "Turn on for hissy or old recordings, or when the separated stem still has bits of voice or "
            "other instruments in it. Leave off if the stem already sounds clean."
        ),
        pick_one=True,
        description=(
            "Removes hiss and noise (old recordings), or leftover bits of other instruments "
            "that leaked into this stem during separation."
        ),
        options=[
            StepDef(
                "denoise_roformer",
                "Denoise Roformer",
                DenoiseRoformerSettings,
                denoise_roformer,
                model=catalog.DENOISE_ROFORMER,
                description=(
                    "Mel-Roformer model by aufr33 that removes hiss, hum and background noise. Best "
                    "for old or noisy recordings. About 5 s per 30 s of audio."
                ),
            ),
            StepDef(
                "denoise_debleed_gabox",
                "Denoise / Debleed (Gabox)",
                DenoiseDebleedGaboxSettings,
                denoise_debleed_gabox,
                model=catalog.DENOISE_DEBLEED_GABOX,
                description=(
                    "Mel-Roformer model by Gabox that removes noise and leftover bleed from other "
                    "instruments. Best right after separation, to clean what the separator left "
                    "behind. About 5 s per 30 s of audio."
                ),
            ),
        ],
    ),
    SlotDef(
        "noise_gate",
        "Noise gate",
        PER_STEM,
        tip=(
            "Turn on to silence low hiss or bleed between phrases, so it isn't picked up as notes. Leave "
            "off for soft, quiet playing: the gate can cut soft notes."
        ),
        description=(
            "Silences everything quieter than the threshold, then fades out over the release "
            "time so notes aren't cut off. Good for cleaning quiet bleed or hiss between "
            "phrases. Instant."
        ),
        options=[StepDef("noise_gate", "Noise gate", NoiseGateSettings, noise_gate)],
    ),
    SlotDef(
        "normalize",
        "Normalize",
        PER_STEM,
        tip=(
            "Turn on so every result track ends up at a similar loudness (easier to compare and listen "
            "to). Only the volume changes, not the sound or the notes."
        ),
        description=(
            "Turns the stem up or down so its loudest peak hits the target level, so every "
            "track ends up at a similar volume. Always runs last. Instant."
        ),
        options=[StepDef("normalize", "Normalize", NormalizeSettings, normalize)],
    ),
]

SLOTS_BY_ID: dict[str, SlotDef] = {slot.id: slot for slot in SLOTS}
