"""Lower one entire optional opposing-creature exchange and its fallback."""

from . import regex_working_set as re
from ..rules.entry_creature_exchange_fallback import MECHANICS, exchange_target_schema, instruction
from ..rules.source_references import SourceReferenceSpec


_EXCHANGE_OR_SACRIFICE = re.compile(
    r"Exchange control of (?P<source>.+?) and up to one target creature "
    r"(?:an opponent|one of your opponents) controls\. "
    r"(?:If you don['’]t(?: or can['’]t)? make an exchange|If you do not make an exchange|If the exchange fails), "
    r"sacrifice (?P<fallback>.+?)\. "
    r"(?:This ability still resolves if its target becomes illegal|"
    r"Resolve this ability even if its target is illegal)\.",
    re.IGNORECASE,
)


def entry_creature_exchange_fallback_template(body, *, card_name):
    match = _EXCHANGE_OR_SACRIFICE.fullmatch(" ".join(body.split()))
    if match is None:
        return None
    source = SourceReferenceSpec(card_name)
    for name in (match["source"], match["fallback"]):
        if name.casefold() != "this creature" and not source.matches(name):
            return None
    return (
        "entry-creature-exchange-or-source-sacrifice-v1", (instruction(),),
        exchange_target_schema(), MECHANICS,
    )
