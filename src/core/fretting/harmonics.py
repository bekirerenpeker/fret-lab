"""Natural harmonics on the neck: which (string, node) sound a pitch. Which notes are harmonics is marked by
hand in the Quantized tab (core/quantize/harmonics.py). See HARMONICS_PLAN.md.

A natural harmonic at node fret n (counted from the capo) sounds above the open string by OFFSETS[n].
"""

# node (from the capo) -> semitones above the open string it sounds at
OFFSETS = {12: 12, 7: 19, 19: 19, 5: 24, 24: 24, 4: 28, 9: 28, 16: 28}
OFFERED_NODES = [12, 7, 5, 19, 24, 4, 9, 16]  # in the order the dialog lists them
DEFAULT_NODES = [12, 7, 5]


def offered_nodes(capo: int, max_fret: int) -> list[int]:
    """The nodes that fit on the neck (counted from the capo), in OFFERED_NODES order."""
    return [n for n in OFFERED_NODES if capo + n <= max_fret]


def harmonic_options(pitch: int, open_pitches: list[int], nodes: list[int]) -> list[tuple[int, int]]:
    """Every (string index, low first; node) where a natural harmonic sounds this pitch. open_pitches: with
    the capo; nodes: the allowed ones that fit (counted from the capo). The lowest node for a string first."""
    options = []
    for s, open_pitch in enumerate(open_pitches):
        for node in sorted(nodes):
            if open_pitch + OFFSETS[node] == pitch:
                options.append((s, node))
                break  # same pitch from two nodes (7 / 19, 5 / 24): the lower one
    return options
