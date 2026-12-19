from __future__ import annotations

"""Read-only discovery of one complete current intrinsic Miracle declaration."""

from typing import Any, Protocol

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..card_program_faces import program_matches_face
from ..card_programs.admission import program_has_complete_card_program_admission
from ..model import CardInstance
from ..semantic_runtime.intrinsic_draw_reveals import MiracleIntrinsicRevealHandler
from .miracle_model import (
    FixedMiracleCost, MiracleDrawOpportunity, MIRACLE_REVEAL_EVENT, MIRACLE_REVEAL_HANDLER_ID,
)
from .restrictions import drawn_this_turn


class MiracleDiscoveryHost(Protocol):
    state: Any
    semantics: Any
    active_seats: list[str]

    def card_record(self, card: CardInstance) -> Any: ...
    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...
    def _effective_static_component_keys(self, card: CardInstance) -> tuple[str, ...]: ...


def current_miracle_declaration(
    host: MiracleDiscoveryHost, card: CardInstance,
) -> tuple[str, FixedMiracleCost] | None:
    if (not isinstance(card, CardInstance) or not card.is_card_object
            or card.zone not in {"library", "hand"}
            or card.annotations.get("copy_overrides") is not None):
        return None
    record = host.card_record(card)
    if record is None:
        return None
    result = []
    component_keys = None
    handler = MiracleIntrinsicRevealHandler()
    for program in host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id, active_zone="all", event=MIRACLE_REVEAL_EVENT,
    ):
        if (not host.semantic_program_is_current_trusted(program)
                or not program_has_complete_card_program_admission(program)
                or not program_matches_face(record, program, card)):
            continue
        if card.zone == "hand" and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage:
            if component_keys is None:
                component_keys = frozenset(host._effective_static_component_keys(card))
            if program.key not in component_keys:
                continue
        for descriptor in program.handlers:
            if descriptor.get("handler_id") == MIRACLE_REVEAL_HANDLER_ID:
                cost = handler.validate(descriptor)
                if isinstance(cost, FixedMiracleCost):
                    result.append((program.key, cost))
    if "Enchantment" in record.type_line.split():
        result.extend(_granted_declarations(host, card, record))
    # Multiple declarations require separate reveal/link semantics, not an
    # arbitrary choice of the first cost or a duplicate-trigger collapse.
    return result[0] if len(result) == 1 else None


def _granted_declarations(host, card, record):
    from .miracle_model import EnchantmentMiracleGrant
    if not any("miracle_hand_grant" in p.coverage
               for p in host.semantics.programs_for_event(MIRACLE_REVEAL_EVENT)):
        return
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if (source.controller != card.owner or source.zone != "battlefield"
                or source.phased_out or source.face_down):
            continue
        for program in host.semantics.runtime_handler_programs_for_oracle(
            source.oracle_id, active_zone="battlefield", event=MIRACLE_REVEAL_EVENT,
        ):
            if ("miracle_hand_grant" not in program.coverage or len(program.handlers) != 1
                    or not host.semantic_program_is_current_trusted(program)
                    or not program_has_complete_card_program_admission(program)
                    or not program_matches_face(host.card_record(source), program, source)
                    or program.key not in host._effective_static_component_keys(source)):
                continue
            grant = MiracleIntrinsicRevealHandler().validate(program.handlers[0])
            if isinstance(grant, EnchantmentMiracleGrant) and (cost := grant.price(record)):
                yield program.key, cost


def granted_trigger(host, source, context):
    from .miracle_model import MIRACLE_TRIGGER_EVENT
    from ..semantic_runtime.intrinsic_draw_reveals import MiracleCastTriggerHandler
    opportunity = MiracleDrawOpportunity.from_dict(context["miracle_opportunity"])
    key = opportunity.program_key
    reveal = host.semantics.get(key)
    if reveal is None or "miracle_hand_grant" not in reveal.coverage:
        return None
    if (source.zone != "hand" or source.object_id != opportunity.card_object_id
            or current_miracle_declaration(host, source) != (key, opportunity.cost)):
        raise ValueError("The revealed hand card lost its Miracle grant")
    grant = MiracleIntrinsicRevealHandler().validate(reveal.handlers[0])
    matches = [
        program for program in host.semantics.programs_for_oracle(
            reveal.oracle_id, active_zone="hand", event=MIRACLE_TRIGGER_EVENT,
        )
        if "miracle_hand_grant" in program.coverage and len(program.handlers) == 1
        and program_has_complete_card_program_admission(program)
        and host.semantic_program_is_current_trusted(program)
        and MiracleCastTriggerHandler().validate(program.handlers[0]) == grant
    ]
    if len(matches) != 1:
        raise ValueError("Expected exactly one linked Miracle grant trigger")
    return matches[0]


def discover_miracle_draw(
    host: MiracleDiscoveryHost, *, player: str, event_id: str,
) -> MiracleDrawOpportunity | None:
    if player not in host.active_seats or drawn_this_turn(host, player) != 0:
        return None
    library = host.state.players[player].zones["library"]
    if not library:
        return None
    top_id = library[-1]
    if library.count(top_id) != 1:
        return None
    card = host.state.cards.get(top_id)
    if card is None or card.object_id != top_id or card.owner != player or card.zone != "library":
        return None
    declaration = current_miracle_declaration(host, card)
    if declaration is None:
        return None
    program_key, cost = declaration
    return MiracleDrawOpportunity.capture(
        card, event_id=event_id, drawer=player, program_key=program_key, cost=cost,
        turn_sequence=host.state.turn_sequence, turn_anchor=host.state.active_player,
        library_size=len(library), draw_ordinal=1,
    )
