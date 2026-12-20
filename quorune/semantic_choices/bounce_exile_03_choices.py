"""Consolidated P2 Stage B choices module: bounce_exile_03_choices.

Bundles: p2_b2_09_choices, p2_b3_30_choices, p2_b5_02_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.entry_explore import FIELD as ENTRY_EXPLORE_FIELD
from ..semantic_runtime.intents import ZoneMoveIntent
from ..semantic_runtime.bounce_exile_04_runtime import (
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
from ..semantic_runtime.bounce_exile_kayla_muzzio_runtime import (
    MUZZIO_DEPS,
    MUZZIO_HANDLER_ID,
    MUZZIO_NAME,
    MUZZIO_OP,
    MuzzioLookXIntent,
)
from ..semantic_runtime.bounce_exile_whirlpool_hallow_runtime import (
    ALL_HALLOWS_EVE_EXILE_CAPABILITY,
    ALL_HALLOWS_EVE_EXILE_HANDLER_ID,
    ALL_HALLOWS_EVE_EXILE_OP,
    ALL_HALLOWS_EVE_NAME,
    ALL_HALLOWS_EVE_UPKEEP_CAPABILITY,
    ALL_HALLOWS_EVE_UPKEEP_HANDLER_ID,
    ALL_HALLOWS_EVE_UPKEEP_OP,
    WHIRLPOOL_WHELM_CAPABILITY,
    WHIRLPOOL_WHELM_DEST_HANDLER_ID,
    WHIRLPOOL_WHELM_DEST_OP,
    WHIRLPOOL_WHELM_HANDLER_ID,
    WHIRLPOOL_WHELM_NAME,
    WHIRLPOOL_WHELM_OP,
    AllHallowsEveExileIntent,
    AllHallowsEveUpkeepIntent,
    WhirlpoolWhelmDestinationIntent,
    WhirlpoolWhelmIntent,
    _current_turn_sequence,
    legal_creatures_for_whirlpool_whelm,
    legal_opponents_for_clash,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b2_09_choices ===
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


# === p2_b3_30_choices ===
@dataclass(frozen=True, slots=True)
class MuzzioLookXChoiceHandler:
    requires_round_responder: bool = False
    operation: str = MUZZIO_OP
    handler_id: str = MUZZIO_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("202.3", "602.2", "608.2c", "608.2g")
    capability_dependencies: tuple[str, ...] = MUZZIO_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_30_version",
        "controller",
        "player",
        "stack_ref",
        "x_value",
        "looked_at_refs",
        "artifact_refs",
    )
    private_data: tuple[str, ...] = ("looked_at_refs", "selected_artifact_ref", "bottom_order")
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.candidates")
    mutation_path: tuple[str, ...] = ("MuzzioLookXIntent",)
    replay_fixture: str = "muzzio-look-x-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_90",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(f"Only {MUZZIO_NAME}'s controller may make this choice")

        x_value = int(effect.get("x_value", 0) or 0)
        looked_at_refs = tuple(str(r) for r in (effect.get("looked_at_refs") or ()))
        artifact_refs = tuple(str(r) for r in (effect.get("artifact_refs") or ()))

        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_30_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect["stack_ref"]),
            "x_value": x_value,
            "looked_at_refs": looked_at_refs,
            "artifact_refs": artifact_refs,
        })

        if x_value <= 0 or not looked_at_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"{MUZZIO_NAME}: X={x_value}, no cards to look at."
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{MUZZIO_NAME}: Look at the top {len(looked_at_refs)} card(s) of your library. "
                    "You may put an artifact card from among them onto the battlefield, "
                    "then put the rest on the bottom of your library in any order."
                ),
                choice=ObjectChoice(
                    field_name="selected_artifact",
                    legal_refs=artifact_refs,
                    zones=("library",),
                    minimum=0,
                    maximum=1 if artifact_refs else 0,
                    optional=True,
                    visibility="actor_private",
                ),
            ),
            continuation_effect=cont,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(f"Only {MUZZIO_NAME}'s controller may complete this choice")

        x_value = int(effect.get("x_value", 0) or 0)
        looked_at_refs = tuple(str(r) for r in (effect.get("looked_at_refs") or ()))
        artifact_set = {str(r) for r in (effect.get("artifact_refs") or ())}
        looked_set = set(looked_at_refs)

        raw_sel = response.get("selected_artifact")
        if raw_sel is None:
            raw_sel = response.get("selected_artifact_ref")
        selected: str | None = None
        if raw_sel is None or raw_sel == "" or raw_sel == [] or raw_sel == ():
            selected = None
        elif isinstance(raw_sel, (list, tuple)):
            if len(raw_sel) > 1:
                raise SemanticChoiceError(f"{MUZZIO_NAME}: may choose at most 1 artifact card")
            if len(raw_sel) == 1:
                selected = str(raw_sel[0])
        else:
            selected = str(raw_sel)

        if selected is not None:
            if selected not in looked_set:
                raise SemanticChoiceError(
                    f"{MUZZIO_NAME}: chosen card {selected!r} is not among the looked-at cards"
                )
            if selected not in artifact_set:
                raise SemanticChoiceError(
                    f"{MUZZIO_NAME}: chosen card {selected!r} is not an artifact card"
                )

        expected_remaining = looked_set - ({selected} if selected is not None else set())
        raw_bottom = response.get("bottom_order")
        if raw_bottom is None:
            bottom_order = tuple(r for r in looked_at_refs if r in expected_remaining)
        else:
            if not isinstance(raw_bottom, (list, tuple)):
                raise SemanticChoiceError(f"{MUZZIO_NAME}: bottom_order must be a sequence of card refs")
            bottom_order = tuple(str(r) for r in raw_bottom)
            if len(bottom_order) != len(expected_remaining) or set(bottom_order) != expected_remaining:
                raise SemanticChoiceError(
                    f"{MUZZIO_NAME}: bottom_order must be an exact permutation of remaining looked-at cards"
                )

        return SemanticChoiceCompletion(
            intents=(
                MuzzioLookXIntent(
                    actor=controller,
                    stack_ref=str(effect["stack_ref"]),
                    x_value=x_value,
                    looked_at_refs=looked_at_refs,
                    selected_artifact_ref=selected,
                    bottom_order=bottom_order,
                    reason=MUZZIO_NAME,
                ),
            )
        )


P2_B3_30_CHOICE_HANDLERS: tuple[Any, ...] = (MuzzioLookXChoiceHandler(),)


# === p2_b5_02_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        low = response.strip().lower()
        if low in ("true", "yes", "1", "top", "library_top"):
            return True
        if low in ("false", "no", "0", "hand", "bottom"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "put_on_top", "choice", "value", "destination"):
            if key in response:
                return _extract_bool(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported boolean response: {response!r}")


# ---------------------------------------------------------------------------
# 1. Whirlpool Whelm — clash with opponent, return creature to hand / top
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WhirlpoolWhelmChoiceHandler:
    operation: str = WHIRLPOOL_WHELM_OP
    handler_id: str = WHIRLPOOL_WHELM_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.clash_bounce_or_top"
    rule_references: tuple[str, ...] = (
        "608.2c",
        "701.29",
        "701.29b",
        "701.29c",
        "701.29d",
    )
    capability_dependencies: tuple[str, ...] = (WHIRLPOOL_WHELM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_02_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "opponent_seat",
        "actor_placement",
        "opponent_placement",
        "put_on_top",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
        "opponents",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.battlefield",
        "players.zones.hand",
    )
    replay_fixture: str = "whirlpool_whelm_clash_bounce"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {WHIRLPOOL_WHELM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_for_whirlpool_whelm(context)
        opponents = legal_opponents_for_clash(context, actor)

        opponent_seat = effect.get("opponent_seat")
        if opponent_seat is not None:
            opponent_seat = str(opponent_seat)
            if opponents and opponent_seat not in opponents:
                raise SemanticChoiceError(
                    f"Illegal opponent for {WHIRLPOOL_WHELM_NAME}: {opponent_seat}"
                )
        elif opponents:
            opponent_seat = opponents[0]

        actor_placement = str(effect.get("actor_placement") or "top")
        opponent_placement = str(effect.get("opponent_placement") or "top")
        raw_put_on_top = effect.get("put_on_top")
        put_on_top = bool(raw_put_on_top) if raw_put_on_top is not None else None

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {WHIRLPOOL_WHELM_NAME}: {target_ref}"
                )
            intent = WhirlpoolWhelmIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                opponent_seat=opponent_seat,
                actor_placement=actor_placement,
                opponent_placement=opponent_placement,
                put_on_top=put_on_top,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIRLPOOL_WHELM_OP,
                        "p2_b5_02_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "opponent_seat": opponent_seat,
                        "actor_placement": actor_placement,
                        "opponent_placement": opponent_placement,
                        "put_on_top": put_on_top,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = WhirlpoolWhelmIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                opponent_seat=opponent_seat,
                actor_placement=actor_placement,
                opponent_placement=opponent_placement,
                put_on_top=put_on_top,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIRLPOOL_WHELM_OP,
                        "p2_b5_02_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                        "opponent_seat": opponent_seat,
                        "actor_placement": actor_placement,
                        "opponent_placement": opponent_placement,
                        "put_on_top": put_on_top,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {WHIRLPOOL_WHELM_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WHIRLPOOL_WHELM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "opponents": opponents,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WHIRLPOOL_WHELM_OP,
                    "p2_b5_02_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "opponent_seat": opponent_seat,
                    "actor_placement": actor_placement,
                    "opponent_placement": opponent_placement,
                    "put_on_top": put_on_top,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {WHIRLPOOL_WHELM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_creatures_for_whirlpool_whelm(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {WHIRLPOOL_WHELM_NAME}: {target_ref}"
            )
        opponents = legal_opponents_for_clash(context, actor)
        opponent_seat = effect.get("opponent_seat")
        if isinstance(response, Mapping) and response.get("opponent_seat"):
            opponent_seat = str(response["opponent_seat"])
        if opponent_seat is not None:
            opponent_seat = str(opponent_seat)
        elif opponents:
            opponent_seat = opponents[0]

        actor_placement = str(
            (response.get("actor_placement") if isinstance(response, Mapping) else None)
            or effect.get("actor_placement")
            or "top"
        )
        opponent_placement = str(
            (response.get("opponent_placement") if isinstance(response, Mapping) else None)
            or effect.get("opponent_placement")
            or "top"
        )
        raw_put_on_top = (
            response.get("put_on_top")
            if isinstance(response, Mapping) and "put_on_top" in response
            else effect.get("put_on_top")
        )
        put_on_top = bool(raw_put_on_top) if raw_put_on_top is not None else None
        turn_seq = _current_turn_sequence(context)
        intent = WhirlpoolWhelmIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            opponent_seat=opponent_seat,
            actor_placement=actor_placement,
            opponent_placement=opponent_placement,
            put_on_top=put_on_top,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Whirlpool Whelm destination — hand vs top of library (if clash won)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WhirlpoolWhelmDestinationChoiceHandler:
    operation: str = WHIRLPOOL_WHELM_DEST_OP
    handler_id: str = WHIRLPOOL_WHELM_DEST_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.clash_bounce_destination"
    rule_references: tuple[str, ...] = ("608.2c", "701.29")
    capability_dependencies: tuple[str, ...] = (WHIRLPOOL_WHELM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_02_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "put_on_top",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.library",
    )
    replay_fixture: str = "whirlpool_whelm_destination"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {WHIRLPOOL_WHELM_NAME} (dest)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "") or None
        turn_seq = _current_turn_sequence(context)

        if "put_on_top" in effect and effect["put_on_top"] is not None:
            put_on_top = bool(effect["put_on_top"])
            intent = WhirlpoolWhelmDestinationIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                put_on_top=put_on_top,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIRLPOOL_WHELM_DEST_OP,
                        "p2_b5_02_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "put_on_top": put_on_top,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_destination",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Put {target_ref} on top of its owner's library instead of returning "
                f"it to hand ({WHIRLPOOL_WHELM_NAME})?"
            ),
            choice=ScalarChoice(
                field_name="put_on_top",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WHIRLPOOL_WHELM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WHIRLPOOL_WHELM_DEST_OP,
                    "p2_b5_02_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_ref": target_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {WHIRLPOOL_WHELM_NAME} (dest)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "") or None
        put_on_top = _extract_bool(response, "put_on_top")
        turn_seq = _current_turn_sequence(context)
        intent = WhirlpoolWhelmDestinationIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            put_on_top=put_on_top,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. All Hallow's Eve — exile with 2 scream counters
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AllHallowsEveExileChoiceHandler:
    operation: str = ALL_HALLOWS_EVE_EXILE_OP
    handler_id: str = ALL_HALLOWS_EVE_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_with_scream_counters"
    rule_references: tuple[str, ...] = ("400.7", "406.1")
    capability_dependencies: tuple[str, ...] = (ALL_HALLOWS_EVE_EXILE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_02_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.exile",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "all_hallows_eve_exile_scream"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {ALL_HALLOWS_EVE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = AllHallowsEveExileIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": ALL_HALLOWS_EVE_EXILE_OP,
                    "p2_b5_02_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="exile_with_two_scream_counters",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = AllHallowsEveExileIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. All Hallow's Eve — upkeep trigger, remove counter / mass reanimate
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AllHallowsEveUpkeepChoiceHandler:
    operation: str = ALL_HALLOWS_EVE_UPKEEP_OP
    handler_id: str = ALL_HALLOWS_EVE_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.scream_mass_reanimate"
    rule_references: tuple[str, ...] = ("101.4", "400.7", "603.4")
    capability_dependencies: tuple[str, ...] = (ALL_HALLOWS_EVE_UPKEEP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_02_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.exile",
        "players.zones.graveyard",
        "players.zones.battlefield",
        "players.stats",
    )
    replay_fixture: str = "all_hallows_eve_upkeep_reanimate"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_02_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_02_version for {ALL_HALLOWS_EVE_NAME} (upkeep)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = AllHallowsEveUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": ALL_HALLOWS_EVE_UPKEEP_OP,
                    "p2_b5_02_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="upkeep_scream_counter_check",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = AllHallowsEveUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_02_CHOICE_HANDLERS = (
    WhirlpoolWhelmChoiceHandler(),
    WhirlpoolWhelmDestinationChoiceHandler(),
    AllHallowsEveExileChoiceHandler(),
    AllHallowsEveUpkeepChoiceHandler(),
)


__all__ = [
    "HakbalAttackLandOrDrawChoiceHandler",
    "HakbalCombatExploreChoiceHandler",
    "NarfiChapterOneExileChoiceHandler",
    "NicanzilExploreLandChoiceHandler",
    "P2_B2_09_CHOICE_HANDLERS",
]
