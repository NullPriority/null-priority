"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-24`` (``p2-b2-09``).

1. ``HakbalCombatExploreChoiceHandler`` — sequential CR 701.44 Explore for each
   Merfolk creature controlled by Hakbal's controller, in player-chosen order,
   reusing ``ExploreChoiceHandler`` so no priority passes between explores and
   ``CREATURE_EXPLORE_EVENT`` triggers (e.g. Nicanzil) queue cleanly until after
   Hakbal's trigger finishes resolving.
2. ``HakbalAttackLandOrDrawChoiceHandler`` — optional hand-land-to-battlefield
   (untapped); if declined or no land in hand, draw a card.
3. ``NicanzilExploreLandChoiceHandler`` — optional hand-land-to-battlefield
   (tapped) when a controlled creature explores a land card.
4. ``NarfiChapterOneExileChoiceHandler`` — non-targeting choice per active
   player graveyard (in APNAP order) to optionally exile one creature or
   planeswalker card linked to this exact King Narfi's Betrayal incarnation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.entry_explore import FIELD as ENTRY_EXPLORE_FIELD
from ..semantic_runtime.intents import ZoneMoveIntent
from ..semantic_runtime.p2_b2_09_runtime import (
    HAKBAL_ATTACK_DEPS,
    HAKBAL_ATTACK_HANDLER_ID,
    HAKBAL_ATTACK_OP,
    HAKBAL_COMBAT_EXPLORE_DEPS,
    HAKBAL_COMBAT_EXPLORE_HANDLER_ID,
    HAKBAL_COMBAT_EXPLORE_OP,
    HakbalDrawFallbackIntent,
    NARFI_CH1_DEPS,
    NARFI_CH1_EXILE_HANDLER_ID,
    NARFI_CH1_EXILE_OP,
    NICANZIL_LAND_DEPS,
    NICANZIL_LAND_HANDLER_ID,
    NICANZIL_LAND_OP,
    NarfiExileLinkedIntent,
)
from .library_and_hand import ExploreChoiceHandler
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _hand_land_candidates(query: Any, player: str) -> dict[str, str]:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("hand",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "land" in types:
            rows[row.ref] = row.logical_object_id
    return rows


def _graveyard_creature_or_planeswalker_candidates(query: Any, owner: str) -> dict[str, str]:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=owner):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types or "planeswalker" in types:
            rows[row.ref] = row.logical_object_id
    return rows


def _refresh_subject_types(query: Any, subject: Mapping[str, Any]) -> tuple[str, ...]:
    ref = str(subject["ref"])
    logical = str(subject["logical_object_id"])
    current = query.object(ref, zones=("battlefield",))
    if (
        current is not None
        and current.zone == "battlefield"
        and not getattr(current, "phased_out", False)
        and current.logical_object_id == logical
    ):
        return tuple(sorted({str(t).casefold() for t in current.types if t}))
    return tuple(sorted({str(t).casefold() for t in subject.get("types", ()) if t}))


def _explore_effect_for_subject(
    actor: str,
    subject: Mapping[str, Any],
    types: tuple[str, ...],
    *,
    include_entry_subject: bool = False,
) -> dict[str, Any]:
    ref = str(subject["ref"])
    effect: dict[str, Any] = {
        "op": "explore",
        "player": actor,
        "card": ref,
    }
    if include_entry_subject:
        logical = str(subject["logical_object_id"])
        effect[ENTRY_EXPLORE_FIELD] = {
            "reference": ref,
            "logical_object_id": logical,
            "types": list(types),
        }
    return effect


@dataclass(frozen=True, slots=True)
class HakbalCombatExploreChoiceHandler:
    operation: str = HAKBAL_COMBAT_EXPLORE_OP
    handler_id: str = HAKBAL_COMBAT_EXPLORE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("507.1", "603.2", "701.44a", "701.44c", "701.44d")
    capability_dependencies: tuple[str, ...] = HAKBAL_COMBAT_EXPLORE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_09_version",
        "player",
        "_remaining_subjects",
        "_delegated_to_explore",
        "card",
        "entry_explore_subject",
        "_choice_actor",
        "_top_ref",
        "_explorer_ref",
        "_explorer_logical_object_id",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("ExploreChoiceHandler", "ExploreCompletedIntent")
    replay_fixture: str = "hakbal-of-the-surging-soul"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_24",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        remaining_raw = effect.get("_remaining_subjects", ())
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(remaining_raw, (list, tuple))
        ):
            raise SemanticChoiceError("Hakbal combat explore effect is malformed")
        remaining = [dict(row) for row in remaining_raw if isinstance(row, Mapping)]
        if not remaining:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No Merfolk creatures to explore."),
            )
        if len(remaining) == 1:
            subject = remaining[0]
            types = _refresh_subject_types(context.query, subject)
            explore_effect = _explore_effect_for_subject(
                player, subject, types, include_entry_subject=True,
            )
            delegated = ExploreChoiceHandler().prepare(explore_effect, context)
            merged_cont = FrozenMap({
                **dict(delegated.continuation_effect),
                "op": HAKBAL_COMBAT_EXPLORE_OP,
                "p2_b2_09_version": 1,
                "player": player,
                "_remaining_subjects": (),
                "_delegated_to_explore": True,
            })
            return SemanticChoicePreparation(
                request=delegated.request,
                continuation_effect=merged_cont,
                preparation_intents=delegated.preparation_intents,
                auto_continue=delegated.auto_continue,
            )
        refreshed = [
            {**row, "types": list(_refresh_subject_types(context.query, row))}
            for row in remaining
        ]
        legal_refs = tuple(sorted(str(row["ref"]) for row in refreshed))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose which Merfolk creature you control explores next.",
                choice=ObjectChoice(
                    "card",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"remaining_count": len(refreshed)}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_remaining_subjects": tuple(refreshed),
                "_delegated_to_explore": False,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        if effect.get("_delegated_to_explore") is True:
            return ExploreChoiceHandler().complete(continuation, response, query)
        player = effect.get("player")
        remaining_raw = effect.get("_remaining_subjects", ())
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(remaining_raw, (list, tuple))
            or not remaining_raw
        ):
            raise SemanticChoiceError("Hakbal combat explore continuation is invalid")
        selected = response.get("card")
        by_ref = {str(row["ref"]): dict(row) for row in remaining_raw if isinstance(row, Mapping)}
        if type(selected) is not str or selected not in by_ref:
            raise SemanticChoiceError(f"Choose a remaining Merfolk creature to explore, not {selected!r}")
        chosen = by_ref[selected]
        chosen_types = _refresh_subject_types(query, chosen)
        explore_effect = FrozenMap(_explore_effect_for_subject(player, chosen, chosen_types))
        rest = tuple(
            FrozenMap({**dict(row), "types": list(_refresh_subject_types(query, row))})
            for row in remaining_raw
            if isinstance(row, Mapping) and str(row["ref"]) != selected
        )
        if not rest:
            return SemanticChoiceCompletion(prepend_effects=(explore_effect,))
        next_step = FrozenMap({
            "op": HAKBAL_COMBAT_EXPLORE_OP,
            "p2_b2_09_version": 1,
            "player": player,
            "_remaining_subjects": rest,
        })
        return SemanticChoiceCompletion(prepend_effects=(explore_effect, next_step))


@dataclass(frozen=True, slots=True)
class HakbalAttackLandOrDrawChoiceHandler:
    operation: str = HAKBAL_ATTACK_OP
    handler_id: str = HAKBAL_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("121.1", "305.4", "508.1", "603.2")
    capability_dependencies: tuple[str, ...] = HAKBAL_ATTACK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_09_version",
        "player",
        "_candidates",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ("hand land candidates",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent(hand->battlefield, untapped)", "HakbalDrawFallbackIntent")
    replay_fixture: str = "hakbal-of-the-surging-soul"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_24",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Hakbal attack trigger effect is malformed")
        candidates = _hand_land_candidates(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    HakbalDrawFallbackIntent(
                        actor=player,
                        count=1,
                        reason=str(context.stack_label or "Hakbal of the Surging Soul"),
                    ),
                ),
                auto_continue=AutoContinue(reason="No land card in hand; drawing a card."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may put a land card from your hand onto the battlefield. If you don't, draw a card.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="actor",
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_candidates": FrozenMap(candidates),
                "_stack_label": str(context.stack_label or "Hakbal of the Surging Soul"),
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        reason = str(effect.get("_stack_label") or "Hakbal of the Surging Soul")
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Hakbal attack continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one land card from your hand")
        if not selected:
            return SemanticChoiceCompletion(
                intents=(HakbalDrawFallbackIntent(actor=player, count=1, reason=reason),),
            )
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal land card in your hand")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("hand",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "land" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion(
                intents=(HakbalDrawFallbackIntent(actor=player, count=1, reason=reason),),
            )
        move_intent = ZoneMoveIntent(
            actor=player,
            object_ref=ref,
            expected_zones=("hand",),
            destination="battlefield",
            reason=reason,
            required_types=("land",),
            owned_only=True,
            new_controller=player,
            tapped_policy="untapped",
            optional_if_missing=False,
        )
        return SemanticChoiceCompletion(intents=(move_intent,))


@dataclass(frozen=True, slots=True)
class NicanzilExploreLandChoiceHandler:
    operation: str = NICANZIL_LAND_OP
    handler_id: str = NICANZIL_LAND_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("305.4", "603.2", "701.44")
    capability_dependencies: tuple[str, ...] = NICANZIL_LAND_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_09_version",
        "player",
        "_candidates",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ("hand land candidates",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent(hand->battlefield, tapped)",)
    replay_fixture: str = "nicanzil-current-conductor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_24",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Nicanzil land trigger effect is malformed")
        candidates = _hand_land_candidates(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No land card in hand."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may put a land card from your hand onto the battlefield tapped.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="actor",
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_candidates": FrozenMap(candidates),
                "_stack_label": str(context.stack_label or "Nicanzil, Current Conductor"),
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        reason = str(effect.get("_stack_label") or "Nicanzil, Current Conductor")
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Nicanzil land trigger continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one land card from your hand")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal land card in your hand")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("hand",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "land" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()
        move_intent = ZoneMoveIntent(
            actor=player,
            object_ref=ref,
            expected_zones=("hand",),
            destination="battlefield",
            reason=reason,
            required_types=("land",),
            owned_only=True,
            new_controller=player,
            tapped_policy="tapped",
            optional_if_missing=False,
        )
        return SemanticChoiceCompletion(intents=(move_intent,))


def _narfi_exile_next_step(
    *,
    effect: Mapping[str, Any],
    player: str,
    source_oid: str,
    source_logical: str,
    stack_ref: str,
    reason: str,
    remaining_owners: list[str],
    chosen_so_far: list[list[str]],
    query: Any,
) -> SemanticChoicePreparation:
    while remaining_owners:
        owner = remaining_owners[0]
        if owner not in query.active_seats:
            remaining_owners = remaining_owners[1:]
            continue
        candidates = _graveyard_creature_or_planeswalker_candidates(query, owner)
        if not candidates:
            remaining_owners = remaining_owners[1:]
            continue
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"You may exile a creature or planeswalker card from {owner}'s graveyard.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("graveyard",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
                public_context=FrozenMap({"graveyard_owner": owner}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "player": player,
                "_source_object_id": source_oid,
                "_source_logical_object_id": source_logical,
                "_stack_label": reason,
                "_current_owner": owner,
                "_current_candidates": FrozenMap(candidates),
                "_remaining_owners": tuple(remaining_owners[1:]),
                "_chosen_so_far": tuple(tuple(entry) for entry in chosen_so_far),
            }),
        )

    entries = tuple((str(ref), str(logical)) for ref, logical in chosen_so_far)
    if not entries:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(reason="No creature or planeswalker cards chosen to exile."),
        )
    intent = NarfiExileLinkedIntent(
        actor=player,
        stack_ref=stack_ref,
        source_object_id=source_oid,
        source_logical_object_id=source_logical,
        chosen_entries=entries,
        reason=reason,
    )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap(dict(effect)),
        preparation_intents=(intent,),
        auto_continue=AutoContinue(reason=f"Exiling {len(entries)} card(s) with King Narfi's Betrayal."),
    )


@dataclass(frozen=True, slots=True)
class NarfiChapterOneExileChoiceHandler:
    operation: str = NARFI_CH1_EXILE_OP
    handler_id: str = NARFI_CH1_EXILE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "603.2", "714.2", "714.3")
    capability_dependencies: tuple[str, ...] = NARFI_CH1_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_09_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_stack_label",
        "_current_owner",
        "_current_candidates",
        "_remaining_owners",
        "_chosen_so_far",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "graveyard_owner",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("NarfiExileLinkedIntent",)
    replay_fixture: str = "king-narfis-betrayal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_24",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_oid = str(effect.get("_source_object_id") or "")
        source_logical = str(effect.get("_source_logical_object_id") or "")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not source_logical
        ):
            raise SemanticChoiceError("King Narfi chapter I exile effect is malformed")
        reason = str(effect.get("_stack_label") or context.stack_label or "King Narfi's Betrayal")
        if "_remaining_owners" in effect:
            remaining_owners = [str(s) for s in effect.get("_remaining_owners", ())]
        else:
            remaining_owners = [str(s) for s in context.query.apnap_order if s in context.query.active_seats]
        chosen_so_far = [
            [str(entry[0]), str(entry[1])]
            for entry in effect.get("_chosen_so_far", ())
            if isinstance(entry, (list, tuple)) and len(entry) == 2
        ]
        return _narfi_exile_next_step(
            effect=effect,
            player=player,
            source_oid=source_oid,
            source_logical=source_logical,
            stack_ref=str(context.stack_ref or ""),
            reason=reason,
            remaining_owners=remaining_owners,
            chosen_so_far=chosen_so_far,
            query=context.query,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        source_oid = str(effect.get("_source_object_id") or "")
        source_logical = str(effect.get("_source_logical_object_id") or "")
        reason = str(effect.get("_stack_label") or "King Narfi's Betrayal")
        owner = effect.get("_current_owner")
        candidates = effect.get("_current_candidates")
        remaining_owners = [str(s) for s in effect.get("_remaining_owners", ())]
        chosen_so_far = [
            [str(entry[0]), str(entry[1])]
            for entry in effect.get("_chosen_so_far", ())
            if isinstance(entry, (list, tuple)) and len(entry) == 2
        ]
        if (
            type(player) is not str
            or player not in query.active_seats
            or not source_logical
            or type(owner) is not str
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("King Narfi chapter I exile continuation is invalid")

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one creature or planeswalker card from that graveyard")
        if selected:
            ref = selected[0]
            if type(ref) is not str or ref not in candidates:
                raise SemanticChoiceError(f"Card {ref!r} is not a legal creature or planeswalker card in {owner}'s graveyard")
            expected_logical = str(candidates[ref])
            row = query.object(ref, zones=("graveyard",))
            if (
                row is not None
                and row.owner == owner
                and row.logical_object_id == expected_logical
                and ({"creature", "planeswalker"} & {str(t).casefold() for t in row.types})
            ):
                chosen_so_far.append([ref, expected_logical])

        has_more = any(
            seat in query.active_seats and _graveyard_creature_or_planeswalker_candidates(query, seat)
            for seat in remaining_owners
        )
        if has_more:
            next_effect = FrozenMap({
                "op": NARFI_CH1_EXILE_OP,
                "p2_b2_09_version": 1,
                "player": player,
                "_source_object_id": source_oid,
                "_source_logical_object_id": source_logical,
                "_stack_label": reason,
                "_remaining_owners": tuple(remaining_owners),
                "_chosen_so_far": tuple(tuple(entry) for entry in chosen_so_far),
            })
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        entries = tuple((str(ref), str(logical)) for ref, logical in chosen_so_far)
        if not entries:
            return SemanticChoiceCompletion()
        intent = NarfiExileLinkedIntent(
            actor=player,
            stack_ref=str(continuation.stack_ref or ""),
            source_object_id=source_oid,
            source_logical_object_id=source_logical,
            chosen_entries=entries,
            reason=reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_09_CHOICE_HANDLERS = (
    HakbalCombatExploreChoiceHandler(),
    HakbalAttackLandOrDrawChoiceHandler(),
    NicanzilExploreLandChoiceHandler(),
    NarfiChapterOneExileChoiceHandler(),
)

__all__ = [
    "HakbalAttackLandOrDrawChoiceHandler",
    "HakbalCombatExploreChoiceHandler",
    "NarfiChapterOneExileChoiceHandler",
    "NicanzilExploreLandChoiceHandler",
    "P2_B2_09_CHOICE_HANDLERS",
]
