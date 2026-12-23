from __future__ import annotations

"""Commit exile and copy creation before choosing the resolving casts."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..discover_model import discover_options_fingerprint
from ..rules.named_card_copy import (
    CopyCastOrigin, begin_copy_series, exile_copy_options, require_graveyard_copy_program, select_copy_cast,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..rules.graveyard_copy_cast_model import (
    ExileGraveyardCopiesIntent, GRAVEYARD_COPY_CAPABILITY, GRAVEYARD_COPY_OFFER, GRAVEYARD_COPY_OPERATION,
    GRAVEYARD_COPY_RULES, RANDOM_NONLAND_SCOPE, UNTARGETED_COPY_SCOPES, validate_graveyard_copy_effect,
)
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..selection.target_query import target_identity_matches_snapshot
from .model import (
    AutoContinue, CastOrDeclineChoice, IntentResultObjects, SemanticChoiceCompletion,
    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _offer(actor, scope, cards):
    return FrozenMap({"op": GRAVEYARD_COPY_OFFER, "player": actor, "scope": scope, "cards": cards})


def _current_own_spells(host, actor):
    return {
        card.ref for card in host.state.cards.values()
        if card.zone == "graveyard" and card.owner == actor and card.is_card_object
        and {"instant", "sorcery"}.intersection(host._type_parts(host._effective_card_data(card)["type_line"])[0])
    }


def _random_own_nonland(host, *, actor, instruction_key):
    from ..continuous_effect_model import Layer
    from ..rules.random_selection import sample_identity_rows

    choices = tuple(
        {"object_id": card.object_id, "logical_object_id": card.logical_object_id, "ref": card.ref}
        for card in host.state.cards.values()
        if card.zone == "graveyard" and card.owner == actor and card.is_card_object
        and "land" not in host._type_parts(host._effective_card_data(card, maximum_layer=Layer.TYPE)["type_line"])[0]
    )
    selected = sample_identity_rows(
        choices, 1, seed=host.state.config.seed, instruction_key=instruction_key,
        namespace="random-graveyard-copy-cast", seat=actor,
    )
    return tuple(LibrarySelectionObjectIdentity.from_dict(row) for row in selected)


def execute_exile_graveyard_copies(host, intent):
    item = next((row for row in host.state.stack if row.ref == intent.stack_ref), None)
    instruction = require_graveyard_copy_program(host, item=item, actor=intent.actor, scope=intent.scope)
    if instruction["copies"] != intent.copies:
        raise GameRuleError("The resolving copy count changed")
    originals = (_random_own_nonland(host, actor=intent.actor, instruction_key=item.ref)
                 if intent.scope == RANDOM_NONLAND_SCOPE else intent.originals)
    if not originals:
        return ()
    refs = tuple(identity.ref for identity in originals)
    if intent.scope == "own_all":
        if set(refs) != _current_own_spells(host, intent.actor):
            raise GameRuleError("The all-graveyard copy set changed")
    elif intent.scope not in UNTARGETED_COPY_SCOPES and refs != tuple(ref for ref in item.targets if ref is not None):
        raise GameRuleError("The surviving graveyard copy targets changed")
    for identity in originals:
        card = host.state.cards.get(identity.object_id)
        if (card is None or card.ref != identity.ref or card.logical_object_id != identity.logical_object_id
                or card.zone != "graveyard" or not card.is_card_object):
            raise GameRuleError("An original graveyard copy target changed incarnation")
        if intent.scope not in UNTARGETED_COPY_SCOPES:
            snapshot = item.context.get("target_snapshots", {}).get(identity.ref, {})
            if (not isinstance(snapshot, Mapping) or type(snapshot.get("zone_change_counter")) is not int
                    or not target_identity_matches_snapshot(host, identity.ref, snapshot)):
                raise GameRuleError("The original card is no longer the announced graveyard target")
    # A replacement may suspend the move or one copy may fail validation.
    # Never retain the exile or a prefix of the set on either failure.
    with host.transaction():
        moved = host._move_cards_simultaneously(
            [(identity.object_id, "exile") for identity in originals],
            reason=item.label, replacement_selections=intent.replacement_selections,
        )
        original_ids = {identity.object_id for identity in originals}
        # Capture each post-move identity once. Only the original program
        # determines multiplicity. A replaced move may supply no original.
        exiled = tuple(
            LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)
            for card in moved if card.object_id in original_ids and card.zone == "exile"
        )
        if not exiled:
            return ()
        parent = next((row for row in host.state.stack if row.ref == intent.stack_ref), None)
        return begin_copy_series(host, item=parent, actor=intent.actor,
                                 origin=CopyCastOrigin.EXILED_GRAVEYARD, originals=exiled)


def _prepare_exile(effect, context):
    validate_graveyard_copy_effect(effect, resolved=True)
    if effect["player"] != context.actor or context.actor != context.stack_controller:
        raise SemanticChoiceError("Graveyard copy preparation belongs to another controller")
    scope = effect["scope"]
    if scope == "own_all":
        rows = tuple(sorted(
            (row for row in context.query.objects(zones=("graveyard",))
             if row.owner == context.actor and not row.token and {"instant", "sorcery"}.intersection(row.types)),
            key=lambda row: row.ref,
        ))
    else:
        rows = tuple(context.query.object(ref, zones=("graveyard",)) for ref in effect["cards"])
    if any(row is None or row.token or not row.logical_object_id for row in rows):
        raise SemanticChoiceError("Graveyard copy preparation requires current original cards")
    if not rows and scope != RANDOM_NONLAND_SCOPE:
        return automatic_preparation(continuation_effect=FrozenMap(effect), reason="There are no cards to copy")
    originals = tuple(LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref) for row in rows)
    intent = ExileGraveyardCopiesIntent(context.actor, context.stack_ref, scope, effect["copies"], originals)
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        intent=intent,
        reason="Exile the original cards and create their copies together",
        prepend_effects=(_offer(context.actor, scope, ()),),
        objects_from_result=IntentResultObjects(0, 0),
    )


def _offer_refs(effect):
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "player", "scope", "cards"}
            or effect["op"] != GRAVEYARD_COPY_OFFER or type(effect["player"]) is not str or not effect["player"]
            or not isinstance(effect["cards"], (list, tuple))
            or any(type(ref) is not str or not ref for ref in effect["cards"])
            or len(set(effect["cards"])) != len(effect["cards"])):
        raise SemanticChoiceError("The resolving copy offer fields changed")
    return tuple(effect["cards"])


def graveyard_copy_cast_options(host, *, item, actor, effect):
    offer = {key: value for key, value in effect.items() if key not in {"_stack_ref", "_options_fingerprint"}}
    refs = _offer_refs(offer)
    if offer["player"] != actor or item is None or effect.get("_stack_ref", item.ref) != item.ref:
        raise GameRuleError("The resolving copy offer lost its parent or controller")
    require_graveyard_copy_program(host, item=item, actor=actor, scope=offer["scope"])
    return exile_copy_options(host, item=item, actor=actor, refs=refs,
                              origin=CopyCastOrigin.EXILED_GRAVEYARD)


def _prepare_offer(effect, context):
    _offer_refs(effect)
    if effect["player"] != context.actor or context.actor != context.stack_controller:
        raise SemanticChoiceError("Only the resolving controller can cast the copies")
    options = tuple(context.query.authorized_cast_options())
    if not options:
        return automatic_preparation(continuation_effect=FrozenMap(effect), reason="No remaining copy can be cast")
    return requested_preparation(
        prompt="Choose the next copy to cast without paying its mana cost.",
        choice=CastOrDeclineChoice(options, allow_decline=_can_finish(effect, options)),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": GRAVEYARD_COPY_OFFER, "cast_options": options}),
        continuation_effect=FrozenMap({**effect, "_stack_ref": context.stack_ref,
                                       "_options_fingerprint": discover_options_fingerprint(options)}),
    )


def _can_finish(effect, options):
    return effect["scope"] != "paired" or not any(option["required_cast"] for option in options)


def _complete_offer(continuation, response, query):
    saved = continuation.effect
    if saved.get("_stack_ref") != continuation.stack_ref or "_options_fingerprint" not in saved:
        raise SemanticChoiceError("The copy choice lost its original resolution")
    effect = {key: value for key, value in saved.items() if key not in {"_stack_ref", "_options_fingerprint"}}
    refs = _offer_refs(effect)
    options = tuple(query.authorized_cast_options())
    if discover_options_fingerprint(options) != saved["_options_fingerprint"]:
        raise SemanticChoiceError("The copy cast options changed")
    choice, cast = response.get("choice"), response.get("cast", {})
    if choice == "decline" and _can_finish(effect, options):
        return SemanticChoiceCompletion()
    if choice != "cast":
        raise SemanticChoiceError("Choose a current cast for the resolving copies")
    actor = effect["player"]
    try:
        intent, remaining = select_copy_cast(actor=actor, stack_ref=continuation.stack_ref,
                                             refs=refs, options=options, cast=cast, query=query)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return intent_completion(
        intent=intent,
        prepend_effects=(_offer(actor, effect["scope"], remaining),) if remaining else (),
    )


@dataclass(frozen=True, slots=True)
class GraveyardCopyCastHandler:
    operation: str
    handler_id: str
    schema_version: int = 1
    rule_references: tuple[str, ...] = GRAVEYARD_COPY_RULES
    capability_dependencies: tuple[str, ...] = (GRAVEYARD_COPY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("player", "scope", "cards", "copies", "_stack_ref", "_options_fingerprint")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "cast_options")
    mutation_path: tuple[str, ...] = ("ExileGraveyardCopiesIntent", "DiscoverCastIntent")
    replay_fixture: str = "graveyard-copy-resolving-cast"
    test_modules: tuple[str, ...] = ("tests.test_graveyard_copy_cast",)

    def prepare(self, effect, context):
        if effect.get("op") != self.operation:
            raise SemanticChoiceError("The graveyard copy choice operation changed")
        try:
            return _prepare_exile(effect, context) if self.operation == GRAVEYARD_COPY_OPERATION else _prepare_offer(effect, context)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def complete(self, continuation, response, query):
        if self.operation != GRAVEYARD_COPY_OFFER:
            raise SemanticChoiceError("The exile and copy preparation accepts no response")
        return _complete_offer(continuation, response, query)


GRAVEYARD_COPY_HANDLERS = (
    GraveyardCopyCastHandler(GRAVEYARD_COPY_OPERATION, "choice.graveyard.exile-copy.v1"),
    GraveyardCopyCastHandler(GRAVEYARD_COPY_OFFER, "choice.graveyard.cast-copy.v1"),
)
