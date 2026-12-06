"""The last step of a tab's MusicXML, after music21 exported it: what music21 can't write itself."""

import copy
import xml.etree.ElementTree as ET

from music21 import pitch

from core.fretting.settings import FrettingSetup
from core.fretting.tunings import parse_note
from core.sheet_music.notation import HARMONIC_FRETTED, HARMONIC_NATURAL, LEGATO_MARK, TAB_MARK

# the <attributes> children that come before <staff-details> (MusicXML order)
_BEFORE_STAFF_DETAILS = {"footnote", "level", "divisions", "key", "time", "staves", "part-symbol", "instruments", "clef"}


def finish_tab_xml(xml: bytes, setup: FrettingSetup) -> bytes:
    """The string / fret marks (TAB_MARK fingerings) -> <technical><string>/<fret>, with harmonics before them:
    natural ones <harmonic><natural/></harmonic> (alphaTab draws <fret> as the node and plays the harmonic's
    pitch), fretted ones <harmonic><artificial/><base-pitch/></harmonic> plus a chord note an octave up marked
    <touching-pitch/> (alphaTab plays the fret an octave up). Hammer-ons / pull-offs / slides -> <hammer-on> /
    <pull-off> in <technical>, <slide> in <notations>: start on the note before on the string, stop on the
    note itself. The instrument (number of lines, the tuning of
    every string, the capo) -> <staff-details> in the first bar."""
    start = xml.index(b"<score-partwise")
    head = xml[:start]  # the XML declaration and the DOCTYPE (ElementTree drops them)
    root = ET.fromstring(xml[start:])

    legato: dict[int, str] = {}  # id(<note>) -> "h" / "p" / "s"
    for note in root.iter("note"):
        technical = note.find("notations/technical")
        if technical is None:
            continue
        for mark in technical.findall("fingering"):
            if (mark.text or "").startswith(TAB_MARK):
                kind = next((f[1:] for f in mark.text.split(":")[3:] if f.startswith(LEGATO_MARK)), None)
                if kind:
                    legato[id(note)] = kind

    for technical in root.iter("technical"):
        for i, mark in reversed(list(enumerate(technical))):
            if mark.tag != "fingering" or not (mark.text or "").startswith(TAB_MARK):
                continue
            string, fret, *flags = mark.text[len(TAB_MARK) :].split(":")
            technical.remove(mark)
            elements = []
            if HARMONIC_NATURAL in flags:
                harmonic = ET.Element("harmonic")
                ET.SubElement(harmonic, "natural")
                elements.append(harmonic)
            elif HARMONIC_FRETTED in flags:
                harmonic = ET.Element("harmonic")
                ET.SubElement(harmonic, "artificial")
                ET.SubElement(harmonic, "base-pitch")
                elements.append(harmonic)
            for tag, text in (("string", string), ("fret", fret)):
                element = ET.Element(tag)
                element.text = text
                elements.append(element)
            for offset, element in enumerate(elements):
                technical.insert(i + offset, element)

    for part in root.iter("part"):
        _fill_tied(part)
        _add_legato(part, legato)
        _add_touching_notes(part)
        measure = part.find("measure")
        if measure is None:
            continue
        attributes = measure.find("attributes")
        if attributes is None:
            attributes = ET.Element("attributes")
            measure.insert(0, attributes)
        index = 0
        for i, child in enumerate(attributes):
            if child.tag in _BEFORE_STAFF_DETAILS:
                index = i + 1
        attributes.insert(index, _staff_details(setup))

    return head + ET.tostring(root, encoding="utf-8", xml_declaration=False)


def _fill_tied(part: ET.Element) -> None:
    """Notes music21 split itself (tied, e.g. a length no single note can write) only keep the marks on the
    first piece: the others get the string / fret (and harmonic) of the note they are tied from."""
    last: dict[tuple, tuple[str, str, bool]] = {}  # (voice, pitch) -> (string, fret, harmonic) of the latest note
    for measure in part.iter("measure"):
        for note in measure.iter("note"):
            p = note.find("pitch")
            if p is None:
                continue
            spot = (note.findtext("voice"), p.findtext("step"), p.findtext("alter"), p.findtext("octave"))
            string = note.find("notations/technical/string")
            if string is not None:
                harmonic = note.find("notations/technical/harmonic/natural") is not None  # fretted: on the first only
                last[spot] = (string.text, note.findtext("notations/technical/fret"), harmonic)
                continue
            tied = any(t.get("type") == "stop" for t in note.findall("tie"))
            if not tied or spot not in last:
                continue
            notations = note.find("notations")
            if notations is None:
                notations = ET.SubElement(note, "notations")
            technical = notations.find("technical")
            if technical is None:
                technical = ET.SubElement(notations, "technical")
            string_text, fret_text, harmonic = last[spot]
            if harmonic:
                ET.SubElement(ET.SubElement(technical, "harmonic"), "natural")
            ET.SubElement(technical, "string").text = string_text
            ET.SubElement(technical, "fret").text = fret_text


def _add_legato(part: ET.Element, legato: dict[int, str]) -> None:
    """The hammer-ons / pull-offs / slides (legato: id(<note>) -> kind): a start mark on the note before on the
    same string (in its voice; the last piece if tied), a stop mark on the note."""
    last: dict[tuple, ET.Element] = {}  # (voice, string) -> the latest note there
    number = 0
    for note in part.iter("note"):
        string = note.findtext("notations/technical/string")
        if string is None:
            continue
        spot = (note.findtext("voice"), string)
        kind = legato.get(id(note))
        before = last.get(spot)
        last[spot] = note
        if kind is None or before is None:
            continue
        number = number % 6 + 1
        for target, type_ in ((before, "start"), (note, "stop")):
            notations = target.find("notations")
            if kind == "s":
                ET.SubElement(notations, "slide", type=type_, number=str(number), attrib={"line-type": "solid"})
            else:
                tag = "hammer-on" if kind == "h" else "pull-off"
                mark = ET.SubElement(notations.find("technical"), tag, type=type_, number=str(number))
                if type_ == "start":
                    mark.text = "H" if kind == "h" else "P"


def _add_touching_notes(part: ET.Element) -> None:
    """After every fretted harmonic (its first piece, if tied): the touching pitch, an octave up, as a chord
    note with a diamond head (MusicXML's way; alphaTab takes it as the harmonic of the note before it)."""
    for measure in part.iter("measure"):
        for i, note in reversed(list(enumerate(measure))):
            if note.tag != "note" or note.find("notations/technical/harmonic/base-pitch") is None:
                continue
            if any(t.get("type") == "stop" for t in note.findall("tie")):
                continue
            touch = copy.deepcopy(note)
            for child in list(touch):
                if child.tag in ("chord", "tie", "accidental", "notehead", "notations", "lyric"):
                    touch.remove(child)
            octave = touch.find("pitch/octave")
            if octave is None:
                continue
            octave.text = str(int(octave.text or "0") + 1)
            touch.insert(0, ET.Element("chord"))
            head = ET.Element("notehead")
            head.text = "diamond"
            after = next((j for j, c in enumerate(touch) if c.tag in ("staff", "beam")), len(touch))
            touch.insert(after, head)
            harmonic = ET.SubElement(ET.SubElement(ET.SubElement(touch, "notations"), "technical"), "harmonic")
            ET.SubElement(harmonic, "artificial")
            ET.SubElement(harmonic, "touching-pitch")
            measure.insert(i + 1, touch)


def _staff_details(setup: FrettingSetup) -> ET.Element:
    details = ET.Element("staff-details")
    ET.SubElement(details, "staff-lines").text = str(setup.strings)
    for line, name in enumerate(setup.tuning, start=1):  # line 1 = the lowest string
        p = pitch.Pitch(midi=parse_note(name))
        tuning = ET.SubElement(details, "staff-tuning", line=str(line))
        ET.SubElement(tuning, "tuning-step").text = p.step
        if p.accidental is not None and p.accidental.alter:
            ET.SubElement(tuning, "tuning-alter").text = str(int(p.accidental.alter))
        ET.SubElement(tuning, "tuning-octave").text = str(p.octave)
    if setup.capo:
        ET.SubElement(details, "capo").text = str(setup.capo)
    return details
