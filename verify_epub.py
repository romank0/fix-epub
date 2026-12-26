"""Verify a deterministic correction against its original EPUB and rule profile."""
import argparse
from collections import Counter
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED
from epub_ocr_fix import DeterministicCorrector, fragments, reading_order, xml


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(source, corrected, rules):
    profile = DeterministicCorrector(rules)
    counts = Counter()
    changed = unchanged = 0
    with ZipFile(source) as a, ZipFile(corrected) as b:
        require(a.namelist() == b.namelist(), "ZIP member list differs")
        require(b.testzip() is None, "ZIP CRC check failed")
        first = b.infolist()[0]
        require(first.filename == "mimetype" and first.compress_type == ZIP_STORED,
                "Invalid EPUB mimetype entry")
        eligible = reading_order(a)
        require(eligible == reading_order(b), "EPUB reading order differs")
        for path in a.namelist():
            old, new = a.read(path), b.read(path)
            if path not in eligible:
                require(old == new, f"Non-content resource changed: {path}")
            else:
                expected, actual = xml(old), xml(new)
                fs = fragments(expected, 1 << 30)
                edits = profile(fs)
                counts.update(e["kind"] for e in edits)
                for f in fs:
                    setattr(f.slot.element, f.slot.attribute, "".join(f.slot.parts))
                # Includes all text and tails, even those skipped for correction.
                for i,j in zip(expected.iter(),actual.iter(),strict=True):
                    require(i.tag == j.tag and dict(i.attrib) == dict(j.attrib)
                            and len(i) == len(j) and i.text == j.text and i.tail == j.tail,
                            f"Unexpected semantic XHTML change in {path}")
                require(not profile(fragments(actual, 1 << 30)), f"Non-idempotent rules in {path}")
            if old == new:
                unchanged += 1
            else:
                changed += 1
        print(f"Verified {len(eligible)} XHTML documents; {changed} changed, {unchanged} byte-identical ZIP entries.")
    print(f"Character replacements: {counts['character']}; dehyphenations: {counts['dehyphenation']}")
    print("XML structure, text/tails, attributes, resources, CRC, and no remaining rule matches verified.")


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("original",type=Path)
    p.add_argument("corrected",type=Path)
    p.add_argument("--rules",type=Path,required=True)
    args=p.parse_args()
    verify(args.original,args.corrected,args.rules)
