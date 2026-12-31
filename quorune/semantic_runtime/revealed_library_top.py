"""Typed boundary for the resolving public top-card reveal."""

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from ..native_rules import native

from ..rules.library_selection import LibrarySelectionArrangement, LibrarySelectionObjectIdentity
from ..rules.one_revealed_card_placement import ENTER_REVEALED_TOP_OPERATION
from ..rules.revealed_library_top import REVEAL_TOP_CAPABILITY, REVEAL_TOP_OPERATION, RevealedLibraryTopSpec
from ..target_permanent_shuffle_reveal_model import WARP_OWNER_BINDING, bound_shuffle_reveal_owner
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, LibrarySelectionIntent, RevealEachLibraryTopIntent


@dataclass(frozen=True, slots=True)
class RevealEachLibraryTopHandler:
    handler_id: str = "generic.library.reveal-each-top.v1"
    schema_version: int = 1
    family: str = "library.reveal"
    operation: str = REVEAL_TOP_OPERATION
    rule_references: tuple[str, ...] = ("121.2c", "608.2c", "701.20a", "712.8a")
    capability_dependencies: tuple[str, ...] = (REVEAL_TOP_CAPABILITY, "zone.draw.library_to_hand")

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None:
            raise SemanticNodeError("Public library reveal requires a resolving stack object")
        context.query.require_active_seat(context.actor)
        try:
            spec = RevealedLibraryTopSpec.from_effect(effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        intent = RevealEachLibraryTopIntent(context.actor, context.default_reason, spec)
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


@dataclass(frozen=True, slots=True)
class EnterRevealedLibraryTopHandler:
    operation: str = ENTER_REVEALED_TOP_OPERATION
    handler_id: str = "generic.library.enter-revealed-top.v1"
    schema_version: int = 1
    family: str = "library.reveal"
    rule_references: tuple[str, ...] = ("303.4f", "400.7", "608.2c", "614.12")
    capability_dependencies: tuple[str, ...] = ("library.select.battlefield_controller",)

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        try:
            tapped = native.revealed_entry_tapped(effect, context.source is not None, self.operation, WARP_OWNER_BINDING)
            player = context.actor
            if WARP_OWNER_BINDING in effect:
                player = bound_shuffle_reveal_owner(
                    effect, stack_ref=context.source.stack_ref, controller=context.actor,
                )
            if effect["player"] != player:
                raise ValueError("Revealed-card entry requires the bound library owner")
            context.query.require_active_seat(player)
            card = LibrarySelectionObjectIdentity.from_dict(effect["revealed_card"])
            arrangement = LibrarySelectionArrangement(
                looked=(card,),
                selected_refs=(card.ref,),
                remainder_refs=(),
                remainder_destination="library_bottom",
                remainder_order="chosen",
                selected_destination="battlefield",
                entry_tapped=tapped,
            )
            intent = LibrarySelectionIntent(
                actor=player,
                player=player,
                arrangement=arrangement,
                reason=context.default_reason,
                source_stack_ref=context.source.stack_ref,
                looked_are_public=False,
                selected_are_public=False,
                replacement_selections=tuple(effect.get("_replacement_selections", ())),
                entry_aura_target_ref=effect.get("_aura_target_ref"),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def shared_top_library_cards(
    state: Any,
    seat: str,
    count: int,
    *,
    card_lookup: Callable[[Any, str], Any] | None = None,
    require_library_zone: bool = False,
) -> tuple[Any, ...]:
    """Return up to ``count`` cards from the top of ``seat``'s library (top-first)."""
    if count <= 0:
        return ()
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or ()
    if not library:
        return ()
    cards = getattr(state, "cards", None) or {}
    out: list[Any] = []
    for oid in reversed(library[-count:]):
        card = card_lookup(state, str(oid)) if card_lookup is not None else cards.get(oid)
        if card is None and card_lookup is None:
            card = cards.get(str(oid))
        if card is None:
            continue
        if require_library_zone and getattr(card, "zone", None) != "library":
            continue
        out.append(card)
    return tuple(out)


def shared_top_library_refs(
    state: Any,
    seat: str,
    count: int,
    *,
    card_lookup: Callable[[Any, str], Any] | None = None,
    ref_getter: Callable[[Any], str] | None = None,
    require_library_zone: bool = False,
) -> tuple[str, ...]:
    """Return refs for up to ``count`` cards from the top of ``seat``'s library."""
    top_cards = shared_top_library_cards(
        state,
        seat,
        count,
        card_lookup=card_lookup,
        require_library_zone=require_library_zone,
    )
    refs: list[str] = []
    for card in top_cards:
        ref = ref_getter(card) if ref_getter is not None else str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)
