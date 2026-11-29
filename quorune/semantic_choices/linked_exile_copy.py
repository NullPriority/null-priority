"""The two choices and committed copy set of one linked exile resolution."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..discover_casting import discover_cast_options
from ..discover_model import DiscoverCastIntent, ExileCastProgress, discover_options_fingerprint
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..rules.linked_exile_copy_cast import (
    CommitLinkedCopySet, LinkedCopyResolution, capture_linked_copy_choice, require_linked_copy_program,
)
from ..linked_ability_exile_model import LinkedAbilityExile
from ..rules.linked_hand_copy_cast import (
    CAST_OFFER, COPY_CAPABILITY, COPY_CHOICE, COPY_COMMIT, COPY_RULES, effect_pair,
)
from .model import (
    AutoContinue, CastOrDeclineChoice, IntentResultObjects, ScalarChoice, SemanticChoiceCompletion,
    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
)


def bind_linked_copy_choice(host, item, effect):
    if effect.get("op") != COPY_CHOICE:
        return effect
    pair = effect_pair(effect, COPY_CHOICE, actor=item.controller)
    require_linked_copy_program(host, item, pair)
    resolution, links = capture_linked_copy_choice(host, item, pair=pair)
    return {**effect, "_resolution": resolution.to_dict(), "_originals": tuple(link.to_dict() for link in links)}


def _copy_choice_fields(effect, actor):
    if not {"_resolution", "_originals"} <= effect.keys() or not isinstance(effect["_originals"], (list, tuple)):
        raise SemanticChoiceError("The linked copy choice lost its captured originals")
    resolution = LinkedCopyResolution.from_dict(effect["_resolution"])
    printed = {key: value for key, value in effect.items() if key not in {"_resolution", "_originals"}}
    operation = printed["op"]
    if operation == COPY_COMMIT:
        printed["op"] = COPY_CHOICE
    pair = effect_pair(printed, COPY_CHOICE, actor=actor)
    links = tuple(LinkedAbilityExile.from_dict(row) for row in effect["_originals"])
    if (resolution.actor != actor or resolution.pair != pair
            or any((link.source, link.ability_pair) != (resolution.source, pair) for link in links)):
        raise SemanticChoiceError("The linked copy choice changed its controller or ability")
    return resolution, links


def _cast_offer(actor, refs):
    return FrozenMap({"op": CAST_OFFER, "player": actor, "cards": refs})


def _offer_refs(effect, actor):
    if (set(effect) != {"op", "player", "cards"} or effect["op"] != CAST_OFFER or effect["player"] != actor
            or not isinstance(effect["cards"], (list, tuple))
            or any(type(ref) is not str or not ref for ref in effect["cards"])
            or len(effect["cards"]) != len(set(effect["cards"]))):
        raise SemanticChoiceError("The linked copy cast offer changed its authorized card set")
    return tuple(effect["cards"])


def _copy_progress(card, actor, parent):
    identity = LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)
    return ExileCastProgress(None, (identity,), identity.ref, actor, "free", parent)


def linked_copy_cast_options(host, *, item, actor, effect):
    offer = {key: value for key, value in effect.items() if key != "_options_fingerprint"}
    refs = _offer_refs(offer, actor)
    if item is None or item.controller != actor:
        raise GameRuleError("The linked copy offer lost its original resolving controller")
    from ..rules.linked_exile_copy_cast import require_linked_copy_cast

    by_ref = {card.ref: card for card in host.state.cards.values()
              if card.zone == "exile" and card.owner == actor and card.is_card_copy}
    options = []
    for ref in refs:
        card = by_ref.get(ref)
        if card is None:
            raise GameRuleError("A resolving linked copy changed its exile incarnation")
        require_linked_copy_cast(host, item, card, actor=actor)
        progress = _copy_progress(card, actor, item.ref)
        options.extend(discover_cast_options(host, item=item, actor=actor, effect={"progress": progress.to_dict()}))
    return tuple(options)


def _prepare_copy(effect, context):
    resolution, links = _copy_choice_fields(effect, context.actor)
    if context.actor != context.stack_controller or resolution.parent_ref != context.stack_ref:
        raise SemanticChoiceError("Only the original resolving controller can choose the linked copies")
    if not links:
        return SemanticChoicePreparation(None, FrozenMap(effect), auto_continue=AutoContinue("No linked card can be copied"))
    if effect["op"] == COPY_COMMIT:
        return SemanticChoicePreparation(
            None, FrozenMap(effect), preparation_intents=(CommitLinkedCopySet(resolution, links),),
            auto_continue=AutoContinue(
                "Create the copies before choosing which to cast", prepend_effects=(_cast_offer(context.actor, ()),),
                objects_from_result=IntentResultObjects(0, 0),
            ),
        )
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Copy the linked exiled cards?",
            choice=ScalarChoice("choice", legal_values=("copy", "decline")),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": COPY_CHOICE}),
        ),
        continuation_effect=FrozenMap(effect),
    )


def _prepare_cast(effect, context):
    _offer_refs(effect, context.actor)
    if context.actor != context.stack_controller:
        raise SemanticChoiceError("Only the resolving controller can cast a linked copy")
    options = tuple(context.query.authorized_cast_options())
    if not options:
        return SemanticChoicePreparation(None, FrozenMap(effect), auto_continue=AutoContinue("No remaining copy can be cast"))
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose the next linked copy to cast without paying its mana cost.",
            choice=CastOrDeclineChoice(options, allow_decline=True),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": CAST_OFFER, "cast_options": options}),
        ),
        continuation_effect=FrozenMap({**effect, "_options_fingerprint": discover_options_fingerprint(options)}),
    )


def _complete_cast(continuation, response, query):
    saved = continuation.effect
    actor = continuation.semantic_frame.controller
    refs = _offer_refs({key: value for key, value in saved.items() if key != "_options_fingerprint"}, actor)
    options = tuple(query.authorized_cast_options())
    if saved.get("_options_fingerprint") != discover_options_fingerprint(options):
        raise SemanticChoiceError("The linked copy cast options changed")
    choice, cast = response.get("choice"), response.get("cast", {})
    if choice == "decline":
        return SemanticChoiceCompletion()
    if choice != "cast" or not isinstance(cast, Mapping):
        raise SemanticChoiceError("Choose a current linked copy to cast or finish")
    selected = cast.get("cost_option")
    matches = tuple(row for row in options if selected is None or row["id"] == selected)
    if len(matches) != 1:
        raise SemanticChoiceError("Select one current linked copy and its price")
    option, = matches
    ref = option["card"]
    card = query.object(ref, zones=("exile",))
    if (ref not in refs or card is None or cast.get("card", ref) != ref
            or type(cast.get("x", 0)) is not int or cast.get("x", 0) != 0):
        raise SemanticChoiceError("The submitted cast must use the offered copy and zero X")
    group = tuple(row for row in options if row["card"] == ref)
    intent = DiscoverCastIntent(
        actor, continuation.stack_ref, _copy_progress(card, actor, continuation.stack_ref),
        discover_options_fingerprint(group), FrozenMap({**cast, "cost_option": option["id"]}),
    )
    remaining = tuple(row for row in refs if row != ref)
    return SemanticChoiceCompletion(
        intents=(intent,), prepend_effects=(_cast_offer(actor, remaining),) if remaining else (),
    )


@dataclass(frozen=True, slots=True)
class LinkedCopyChoiceHandler:
    operation: str
    handler_id: str
    schema_version: int = 1
    rule_references: tuple[str, ...] = COPY_RULES
    capability_dependencies: tuple[str, ...] = (COPY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op", "schema_version", "player", "linked_hand_instant_pair", "_resolution", "_originals",
        "cards", "_options_fingerprint",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "cast_options")
    mutation_path: tuple[str, ...] = ("CommitLinkedCopySet", "DiscoverCastIntent")
    replay_fixture: str = "linked-exile-copies-resolving-cast"
    test_modules: tuple[str, ...] = ("tests.test_isochron_scepter",)

    def prepare(self, effect, context):
        if effect.get("op") != self.operation:
            raise SemanticChoiceError("The linked copy choice operation changed")
        try:
            return _prepare_cast(effect, context) if self.operation == CAST_OFFER else _prepare_copy(effect, context)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def complete(self, continuation, response, query):
        if self.operation == CAST_OFFER:
            return _complete_cast(continuation, response, query)
        effect = continuation.effect
        resolution, links = _copy_choice_fields(effect, continuation.semantic_frame.controller)
        if self.operation != COPY_CHOICE or resolution.parent_ref != continuation.stack_ref or not links:
            raise SemanticChoiceError("The copy consent lost its original resolving ability")
        choice = response.get("choice")
        if choice not in {"copy", "decline"}:
            raise SemanticChoiceError("Choose whether to create the linked copies")
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap({**effect, "op": COPY_COMMIT}),) if choice == "copy" else (),
        )


LINKED_COPY_HANDLERS = (
    LinkedCopyChoiceHandler(COPY_CHOICE, "choice.exile.linked-copy-consent.v1"),
    LinkedCopyChoiceHandler(COPY_COMMIT, "choice.exile.linked-copy-commit.v1"),
    LinkedCopyChoiceHandler(CAST_OFFER, "choice.exile.linked-copy-cast.v1"),
)
