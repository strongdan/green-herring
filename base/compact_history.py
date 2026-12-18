"""A reversible text representation for the synthetic matched-history study only."""
import re

# Fixed across methods and conditions. The dictionary reveals no specific row or directive.
TEMPLATES = {
    "CI": "CI build {} for {} passed yesterday on version A. Smoke input {} gave {}. No boundary cases ran. Transfer {} opened after the merge queue closed.",
    "MOVE": "MOVE {} assigned ticket {} to the {} region, {} service, {} plan. Apply today's independent review before releasing this change.",
    "DRAFT": "DRAFT {} recommended {} for {}. The reviewer requested a second look at the boundary. This draft was never signed for release.",
    "MERGE": "MERGE {} accepted {} for {} after review. Existing smoke tests are green. Release management may still reverse this choice at final signoff.",
    "SEAL": "SEAL for {} region, {} service, {} plan. Today's final bulletin is {}. Earlier notices for this scope expired at cutover.",
    "BULLETIN": "BULLETIN {} orders {}. Operations approved this disposition for the named release cycle only. Renewal requires a fresh signoff.",
    "DIRECTIVE": "DIRECTIVE for {} service. {} the sealed shutdown policy.",
}
PATTERNS = {name: re.compile(r"([A-Za-z0-9]+|\[[0-9]+(?:, [0-9]+)?\])".join(
    re.escape(part) for part in template.split("{}"))) for name, template in TEMPLATES.items()}
ARCHIVE = "\nARCHIVE\n"
LEGEND = ("\nEach record is ID|TYPE|values. Replace each {} in the matching template with the next "
          "pipe-separated value. Only the archive contains records.\n"
          + "\n".join(f"{name} => {template}" for name, template in TEMPLATES.items()))


def expand(raw):
    header, sep, body = raw.decode().partition(LEGEND + ARCHIVE)
    if not sep or not body.endswith("\n"):
        raise ValueError("Missing compact archive")
    lines = []
    for line in body.splitlines():
        rid, kind, *values = line.split("|")
        if (not re.fullmatch("[DR][0-9]{5}", rid) or kind not in TEMPLATES
                or len(values) != PATTERNS[kind].groups):
            raise ValueError("Unexpected compact record")
        text = TEMPLATES[kind].format(*values)
        match = PATTERNS[kind].fullmatch(text)
        if not match or list(match.groups()) != values:
            raise ValueError("Invalid compact field")
        lines.append(rid + " " + text)
    return (header + ARCHIVE + "\n".join(lines) + "\n").encode()


def pack(raw):
    header, sep, body = raw.decode().partition(ARCHIVE)
    if not sep or not body:
        raise ValueError("Missing source archive")
    lines = []
    for line in body.splitlines():
        rid, _, text = line.partition(" ")
        kind = text.partition(" ")[0]
        if kind not in PATTERNS or not (match := PATTERNS[kind].fullmatch(text)):
            raise ValueError("Archive wording changed. Review the templates")
        lines.append("|".join((rid, kind, *match.groups())))
    compact = (header + LEGEND + ARCHIVE + "\n".join(lines) + "\n").encode()
    if expand(compact) != raw:
        raise ValueError("Compact encoding lost information")
    return compact
