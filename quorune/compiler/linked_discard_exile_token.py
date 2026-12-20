"""Pair Currency Converter's optional discard exile with its linked token activation."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from ..rules.currency_converter_linked import (
    EXILE_DEPENDENCIES,
    EXILE_TEMPLATE,
    SPEND_DEPENDENCIES,
    SPEND_TEMPLATE,
    linked_discard_exile_effect,
    spend_linked_exile_effect,
)
from ..rules.discarded_card_exile import (
    DISCARD_EVENT,
    DISCARD_EXILE_MECHANIC,
    controller_discard_condition,
)
from ..semantic_runtime.activated_abilities import (
    ACTIVATED_ABILITY_CATALOG_HANDLER_ID,
    activated_abilities_from_descriptors,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import append_residual

_TRIGGER_TEXT = "whenever you discard a card, you may exile that card from your graveyard."
_ACTIVATE_TEXT = (
    "{t}: put a card exiled with this artifact into its owner's graveyard. "
    "if it's a land card, create a treasure token. "
    "if it's a nonland card, create a 2/2 black rogue creature token."
)


def _norm(value: str) -> str:
    return " ".join(value.replace("\u2019", "'").casefold().split())


def _apply_gate(node, gate, residuals, *, kind, reason, **changes):
    residuals[:] = [r for r in residuals if r.residual_id not in node.residual_ids]
    if gate.blockers or gate.closure is None:
        rid = append_residual(
            residuals, kind=kind, text=node.text, span=node.span, reason=reason, blockers=gate.blockers,
        )
        return replace(
            node,
            exact=False,
            lowerable=True,
            residual_ids=(rid,),
            capability_dependencies=gate.capabilities,
            capability_closure=(),
            capability_profile=None,
            capability_fingerprint=None,
            runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE))),
            **changes,
        )
    return replace(
        node,
        exact=True,
        lowerable=True,
        residual_ids=(),
        capability_dependencies=gate.capabilities,
        capability_closure=gate.closure.reachable,
        capability_profile=gate.closure.profile,
        capability_fingerprint=gate.closure.fingerprint,
        runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE))),
        **changes,
    )


def _is_plain_tap_ability(node) -> bool:
    if node.kind != "activated_ability" or node.active_zone != "battlefield":
        return False
    cost = node.cost or {}
    return (
        cost.get("text") == "{T}"
        and cost.get("tap_source") is True
        and not cost.get("uncompiled_costs")
        and not cost.get("choices")
        and sum((cost.get("mana") or {}).values()) == 0
    )


def _build_tap_catalog_handler(node):
    from ..abilities import ActivatedAbility
    from ..semantic_runtime.activated_abilities import activated_ability_catalog_descriptor
    from ..util import mana_cost_to_vector

    if any(h.get("handler_id") == ACTIVATED_ABILITY_CATALOG_HANDLER_ID for h in node.handlers):
        try:
            abilities = activated_abilities_from_descriptors(node.handlers)
            if len(abilities) == 1 and abilities[0].tap_source and abilities[0].cost_text == "{T}":
                return node.handlers
        except ValueError:
            pass
    mana, _ = mana_cost_to_vector("{T}")
    ability = ActivatedAbility(
        ability_id=f"ab{node.span.line}",
        line_index=node.span.line - 1,
        oracle_line=node.text,
        cost_text="{T}",
        effect_text=node.text.partition(": ")[2],
        zones=("battlefield",),
        mana=mana,
        tap_source=True,
    )
    return (activated_ability_catalog_descriptor(ability),)


def paired_linked_discard_exile_token(nodes, residuals, *, oracle_id, face_id, registry, profile):
    if len(nodes) != 3:
        return nodes
    trigger, middle, spend = nodes
    if (
        trigger.kind != "triggered_ability"
        or _norm(trigger.text) != _TRIGGER_TEXT
        or not middle.exact
        or _norm(spend.text) != _ACTIVATE_TEXT
        or spend.kind != "activated_ability"
    ):
        return nodes
    identity = f"{oracle_id}:{face_id}:{trigger.span.line}:{spend.span.line}:linked-discard-token"
    binding = LINKED_ABILITY_BINDING_PREFIX + sha256(identity.encode("utf-8")).hexdigest()[:24]

    trigger_gate = explicit_capabilities_gate(
        EXILE_DEPENDENCIES, capability_registry=registry, capability_profile=profile,
    )
    spend_gate = explicit_capabilities_gate(
        SPEND_DEPENDENCIES, capability_registry=registry, capability_profile=profile,
    )

    cost = spend.cost or {
        "text": "{T}",
        "mana": {k: 0 for k in ("B", "C", "G", "GENERIC", "R", "U", "W")},
        "complex_symbols": [],
        "tap_source": True,
        "untap_source": False,
        "discard_source": False,
        "sacrifice_source": False,
        "exile_source": False,
        "life_payment": 0,
        "energy_payment": 0,
        "loyalty_delta": None,
        "source_counter_removal_cost": None,
        "choices": [],
        "uncompiled_costs": [],
    }
    if spend.cost is None or not _is_plain_tap_ability(spend):
        spend_cost = {
            "text": "{T}",
            "mana": {k: 0 for k in ("B", "C", "G", "GENERIC", "R", "U", "W")},
            "complex_symbols": [],
            "tap_source": True,
            "untap_source": False,
            "discard_source": False,
            "sacrifice_source": False,
            "exile_source": False,
            "life_payment": 0,
            "energy_payment": 0,
            "loyalty_delta": None,
            "source_counter_removal_cost": None,
            "choices": [],
            "uncompiled_costs": [],
        }
    else:
        spend_cost = cost

    old_ids = set(trigger.residual_ids) | set(spend.residual_ids)
    residuals[:] = [r for r in residuals if r.residual_id not in old_ids]
    new_trigger = _apply_gate(
        trigger,
        trigger_gate,
        residuals,
        kind="dependency_contract",
        reason="Linked discarded-card exile requires its trusted capability closure",
        active_zone="battlefield",
        event=DISCARD_EVENT,
        event_condition=controller_discard_condition(),
        template_id=EXILE_TEMPLATE,
        effects=(linked_discard_exile_effect(binding),),
        target_schema=None,
        mechanics=tuple(dict.fromkeys((*trigger.mechanics, DISCARD_EXILE_MECHANIC))),
    )
    new_spend = _apply_gate(
        spend,
        spend_gate,
        residuals,
        kind="dependency_contract",
        reason="Linked exile graveyard-return token activation requires its trusted capability closure",
        active_zone="battlefield",
        event="activate",
        event_condition=None,
        cost=spend_cost,
        handlers=_build_tap_catalog_handler(spend),
        template_id=SPEND_TEMPLATE,
        effects=(spend_linked_exile_effect(binding),),
        target_schema=None,
        mechanics=tuple(dict.fromkeys((*spend.mechanics, "cr-111-tokens"))),
    )
    return [new_trigger, middle, new_spend]
