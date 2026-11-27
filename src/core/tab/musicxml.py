"""The last step of a tab's MusicXML, after music21 exported it: what music21 can't write itself."""

import xml.etree.ElementTree as ET

from music21 import pitch

from core.fretting.settings import FrettingSetup
from core.fretting.tunings import parse_note
from core.sheet_music.notation import TAB_MARK

# the <attributes> children that come before <staff-details> (MusicXML order)
_BEFORE_STAFF_DETAILS = {"footnote", "level", "divisions", "key", "time", "staves", "part-symbol", "instruments", "clef"}


def finish_tab_xml(xml: bytes, setup: FrettingSetup) -> bytes:
    """The string / fret marks (TAB_MARK fingerings) -> <technical><string>/<fret>; the instrument (number
    of lines, the tuning of every string, the capo) -> <staff-details> in the first bar."""
    start = xml.index(b"<score-partwise")
    head = xml[:start]  # the XML declaration and the DOCTYPE (ElementTree drops them)
    root = ET.fromstring(xml[start:])

    for technical in root.iter("technical"):
        for i, mark in reversed(list(enumerate(technical))):
            if mark.tag != "fingering" or not (mark.text or "").startswith(TAB_MARK):
                continue
            string, fret = mark.text[len(TAB_MARK) :].split(":")
            technical.remove(mark)
            for offset, (tag, text) in enumerate((("string", string), ("fret", fret))):
                element = ET.Element(tag)
                element.text = text
                technical.insert(i + offset, element)

    for part in root.iter("part"):
        _fill_tied(part)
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
    first piece: the others get the string / fret of the note they are tied from."""
    last: dict[tuple, tuple[str, str]] = {}  # (voice, pitch) -> (string, fret) of the latest note
    for measure in part.iter("measure"):
        for note in measure.iter("note"):
            p = note.find("pitch")
            if p is None:
                continue
            spot = (note.findtext("voice"), p.findtext("step"), p.findtext("alter"), p.findtext("octave"))
            string = note.find("notations/technical/string")
            if string is not None:
                last[spot] = (string.text, note.findtext("notations/technical/fret"))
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
            ET.SubElement(technical, "string").text, ET.SubElement(technical, "fret").text = last[spot]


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
