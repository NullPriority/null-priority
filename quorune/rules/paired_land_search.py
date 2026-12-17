"""Adapt current private library characteristics to the native role matcher."""

from ..characteristic_evaluation import type_parts
from ..errors import GameRuleError
from ..native_rules import native


def _roles(host, cards):
    rows = []
    for card in cards:
        data = host._effective_card_data(card)
        types, subtypes, _ = type_parts(str(data.get("type_line") or ""))
        if card.zone != "library" or "land" not in types:
            raise GameRuleError("Expected a current library land")
        rows.append((card.ref, sorted(subtypes)))
    return native.paired_land_search_roles(rows)


def paired_land_choice(host, effect, seat, options):
    if effect.get("paired_land_subtypes") is not True:
        return {}
    refs = [option["id"] for option in options]
    roles, _ = _roles(host, (host._resolve_object(seat, ref, zones={"library"}, owned_only=True)
                             for ref in refs))
    return {"label": "Find a Forest and a Plains on distinct cards",
            "pair_constraint": {"kind": "paired_land_subtypes", "land_types": dict(zip(refs, roles, strict=True))}}


def validate_paired_land_search(host, effect, selected):
    if effect.get("paired_land_subtypes") is True and not _roles(host, selected)[1]:
        raise GameRuleError("Choose distinct cards for the Forest and Plains slots")
