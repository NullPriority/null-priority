from __future__ import annotations

"""Compile one Aura's exact non-targeting attached-departure return."""

from dataclasses import replace

from ..ability_fragments import ability_fragment_to_dict
from ..aura import parse_enchant_line
from ..replacement.immutable import FrozenMap
from ..rules.enchanted_departure_events import (
    ENCHANTED_DEPARTURE_EVENT, ENCHANTED_DEPARTURE_VARIANT, enchanted_departure_condition, coin_departure_condition,
)
from . import regex_working_set as re
from .ir_model import append_residual


_TRIGGER = re.compile(
    r"when enchanted permanent dies or is put into exile, "
    r"(?P<body>return that card to the battlefield under your control\.)",
    re.IGNORECASE,
)
_TEMPLATE = "fixed-counter-enchanted-departure-linked-return-v1"
_COIN_TEMPLATE = "fixed-counter-coin-departure-linked-return-v1"
_COIN_BODY = "return that card to the battlefield under your control."
_ENCHANT_HANDLER = "ability.static.enchant.typed.v2"
_ENCHANT = "Enchant creature or planeswalker you control"


def enchanted_departure_return_binding(material_line):
    from .fixed_public_event_trigger_bindings import _spec

    if material_line.casefold().startswith("whenever a creature with a coin counter"):
        from ..native_rules import native
        native_coin_creature_departure_return = native.native_coin_creature_departure_return
        from .qualified_zone_event_bindings import QUALIFIED_ZONE_VARIANT

        if native_coin_creature_departure_return(" ".join(material_line.split())):
            return _spec(
                ENCHANTED_DEPARTURE_EVENT, QUALIFIED_ZONE_VARIANT, _COIN_BODY,
                _COIN_TEMPLATE, "trigger-event-normalized-zone-change", condition=coin_departure_condition(),
                capabilities=("trigger.event.qualified_zone_change", "trigger.event.counter_qualified_zone_change"),
            )
    match = _TRIGGER.fullmatch(material_line)
    if match is None:
        return None
    return _spec(
        ENCHANTED_DEPARTURE_EVENT, ENCHANTED_DEPARTURE_VARIANT, match["body"],
        _TEMPLATE, "trigger-event-normalized-zone-change",
        condition=enchanted_departure_condition(),
        capabilities=("attachment.reference.current_or_lki",),
    )


def enchanted_departure_return_template(binding, body):
    from ..rules.enchanted_departure_return import (
        ENCHANTED_DEPARTURE_RETURN_MECHANIC, enchanted_departure_return_effect,
        COIN_DEPARTURE_RETURN_MECHANIC, coin_departure_return_effect,
    )

    if (binding.template_id == _COIN_TEMPLATE and binding.event.value == ENCHANTED_DEPARTURE_EVENT
            and binding.active_zone == "battlefield" and body == binding.body == _COIN_BODY
            and FrozenMap(binding.event_condition or {}) == FrozenMap(coin_departure_condition())):
        return (_COIN_TEMPLATE, (coin_departure_return_effect(),), None, (COIN_DEPARTURE_RETURN_MECHANIC,))
    if (
        binding.event.value != ENCHANTED_DEPARTURE_EVENT or binding.variant != ENCHANTED_DEPARTURE_VARIANT
        or binding.active_zone != "battlefield" or binding.template_id != _TEMPLATE or body != binding.body
        or FrozenMap(binding.event_condition or {}) != FrozenMap(enchanted_departure_condition())
    ):
        return None
    return (binding.template_id, (enchanted_departure_return_effect(),), None, (ENCHANTED_DEPARTURE_RETURN_MECHANIC,))


def attached_death_reattachment_template(body, *, card_name):
    from ..rules.attached_death_reattachment import MECHANIC, TEMPLATE, attached_death_return_effect
    from ..rules.source_references import SourceReferenceSpec

    match = re.fullmatch(
        r"return that card to the battlefield under its owner['’]s control\. "
        r"return (?P<aura>.+?) to the battlefield attached to that creature at the beginning of the next end step\.",
        " ".join(body.split()), flags=re.I,
    )
    if match is None or (match["aura"].casefold() != "this card" and not SourceReferenceSpec(card_name).matches(match["aura"])):
        return None
    return TEMPLATE, (attached_death_return_effect(),), None, (MECHANIC,)


def require_enchanted_departure_restriction(nodes, residuals):
    from ..rules.enchanted_departure_return import ENCHANTED_DEPARTURE_RETURN_MECHANIC

    from ..rules.attached_death_reattachment import MECHANIC as REATTACHMENT_MECHANIC

    expected_restrictions = {
        ENCHANTED_DEPARTURE_RETURN_MECHANIC: (_ENCHANT_HANDLER, _ENCHANT),
        REATTACHMENT_MECHANIC: ("ability.static.enchant.v1", "Enchant creature"),
    }
    matched = {mechanic for node in nodes for mechanic in node.mechanics if mechanic in expected_restrictions}
    if not matched:
        return nodes
    declarations = [
        (node, handler) for node in nodes for handler in node.handlers
        if handler.get("handler_id", "").startswith("ability.static.enchant.")
    ]
    result = []
    for node in nodes:
        mechanic = next((value for value in node.mechanics if value in matched), None)
        if mechanic is not None:
            owner, enchant = expected_restrictions[mechanic]
            expected = ability_fragment_to_dict(parse_enchant_line(enchant))
            if len(declarations) != 1 or not (
                declarations[0][0].exact and declarations[0][1].get("handler_id") == owner
                and declarations[0][1].get("fragment") == expected
            ):
                residual = append_residual(
                    residuals, kind="trigger_source_restriction", text=node.text, span=node.span,
                    reason="Enchanted departure requires its exact compiled Aura restriction", blockers=(enchant,),
                )
                node = replace(node, exact=False, lowerable=False, effects=(), residual_ids=(*node.residual_ids, residual))
        result.append(node)
    return result
