"""Every step and slot (card), in processing order.

Adding a step = its function + settings dataclass (in steps/) + one StepDef here.
"""

from core.processing.models import BEFORE, PER_STEM, SEPARATION, SlotDef, StepDef
from core.processing.steps.channel import (
    LRSplitSettings,
    MidSideSettings,
    MonoMixSettings,
    lr_split,
    mid_side,
    mono_mix,
)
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
        "channel_mode",
        "Channel mode",
        BEFORE,
        pick_one=True,
        options=[
            StepDef("lr_split", "L / R split", LRSplitSettings, lr_split, outputs=["left", "right"]),
            StepDef("mid_side", "Mid / Side", MidSideSettings, mid_side, outputs=["mid", "side"]),
            StepDef("mono_mix", "Mono mix", MonoMixSettings, mono_mix),
        ],
    ),
    SlotDef("crowd_removal", "Crowd removal", BEFORE, options=[]),  # phase 7
    # ----- separation -----
    SlotDef(
        "separation",
        "Separation",
        SEPARATION,
        pick_one=True,
        options=[
            StepDef(
                "bs_roformer_sw",
                "BS-Roformer SW (6 stems)",
                BSRoformerSWSettings,
                bs_roformer_sw,
                outputs=BS_ROFORMER_SW_STEMS,
            ),
            StepDef(
                "mel_roformer_kim",
                "Mel-Roformer Kim (vocals / instrumental)",
                MelRoformerKimSettings,
                mel_roformer_kim,
                outputs=MEL_ROFORMER_KIM_STEMS,
            ),
        ],
    ),
    # ----- per stem -----
    SlotDef("dereverb", "Dereverb", PER_STEM, pick_one=True, options=[]),  # phase 7
    SlotDef("noise_bleed", "Noise / bleed", PER_STEM, pick_one=True, options=[]),  # phase 7
    SlotDef(
        "noise_gate",
        "Noise gate",
        PER_STEM,
        options=[StepDef("noise_gate", "Noise gate", NoiseGateSettings, noise_gate)],
    ),
    SlotDef(
        "normalize",
        "Normalize",
        PER_STEM,
        options=[StepDef("normalize", "Normalize", NormalizeSettings, normalize)],
    ),
]

SLOTS_BY_ID: dict[str, SlotDef] = {slot.id: slot for slot in SLOTS}
