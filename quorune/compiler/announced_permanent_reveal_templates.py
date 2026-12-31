"""Compile a public X-prefix and optional permanent entry with a graveyard remainder."""

from . import regex_working_set as re
from ..rules.announced_permanent_reveal import MECHANIC, announced_permanent_reveal_effect

_INSTRUCTION = re.compile(
    r"Reveal the top X cards of your library\. You may put any number of (?P<kind>permanent|artifact) cards with mana value "
    r"X or less from among them onto the battlefield\. Then put all cards revealed this way that weren['’]t "
    r"put onto the battlefield into your graveyard\.",
    re.IGNORECASE,
)


def announced_permanent_reveal_template(text):
    # The declared-X compiler probes the whole face before compiling each
    # material row. Improvise is lowered independently by the keyword owner.
    material = re.sub(r"^Improvise(?: \([^()\n]*\))?\r?\n", "", text.strip(), flags=re.I)
    match = _INSTRUCTION.fullmatch(" ".join(material.split()))
    if match is None:
        return None
    artifacts = match["kind"].casefold() == "artifact"
    template = "announced-revealed-artifacts-v2" if artifacts else "announced-revealed-permanents-v1"
    return template, (announced_permanent_reveal_effect(artifacts_only=artifacts),), None, (MECHANIC,)
