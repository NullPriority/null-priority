"""Consolidated P2 Stage B choices module: static_control_09_choices.

Bundles: p2_b2_36_choices, p2_b2_51_choices, p2_b3_60_choices, p2_b4_16_choices, p2_b4_59_choices, p2_b6_54_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_07_runtime import (
    GALLIFREY_NAME,
    GALLIFREY_PUT_HANDLER_ID,
    GALLIFREY_PUT_OP,
    GALLIFREY_RUNTIME_DEPS,
    GallifreyUpkeepPutIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.static_control_02_runtime import (
    GhostOfRamirezReturnIntent,
    RAMIREZ_DEPS,
    RAMIREZ_HANDLER_ID,
    RAMIREZ_OP,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.static_control_07_runtime import (
    KAIMA_CAPABILITY,
    KAIMA_HANDLER_ID,
    KAIMA_NAME,
    KAIMA_OP,
    KOSEI_CAPABILITY,
    KOSEI_COMBAT_DAMAGE_OP,
    KOSEI_HANDLER_ID,
    KOSEI_NAME,
    KaimaEndStepGoadIntent,
    KoseiCombatDamageIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from ..semantic_runtime.static_control_14_runtime import (
    RECKLESS_ENDEAVOR_CAPABILITY,
    RECKLESS_ENDEAVOR_HANDLER_ID,
    RECKLESS_ENDEAVOR_NAME,
    RECKLESS_ENDEAVOR_OP,
    REVIVIFY_CAPABILITY,
    REVIVIFY_HANDLER_ID,
    REVIVIFY_NAME,
    REVIVIFY_OP,
    RecklessEndeavorIntent,
    RevivifyIntent,
    revivify_eligible_creatures,
    roll_reckless_endeavor_dice,
    roll_revivify_d20,
)
from ..semantic_runtime.static_control_nemesis_pollen_runtime import (
    NEMESIS_TRAP_ALT_COST_CAPABILITY,
    NEMESIS_TRAP_ALT_COST_HANDLER_ID,
    NEMESIS_TRAP_ALT_COST_OP,
    NEMESIS_TRAP_DELAYED_EXILE_HANDLER_ID,
    NEMESIS_TRAP_DELAYED_EXILE_OP,
    NEMESIS_TRAP_NAME,
    NEMESIS_TRAP_RESOLVE_CAPABILITY,
    NEMESIS_TRAP_RESOLVE_HANDLER_ID,
    NEMESIS_TRAP_RESOLVE_OP,
    POLLEN_LULLABY_CAPABILITY,
    POLLEN_LULLABY_HANDLER_ID,
    POLLEN_LULLABY_NAME,
    POLLEN_LULLABY_OP,
    NemesisTrapAltCostIntent,
    NemesisTrapDelayedExileIntent,
    NemesisTrapResolveIntent,
    PollenLullabyIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    _in_game_opponents,
    _resolve_state,
    legal_targets_for_nemesis_trap,
)
from .semantic_choice_helpers_01 import shared_resolve_actor_d65c6cbd as _resolve_actor
from ..semantic_runtime.static_control_01_runtime import (
    TAWNOSS_CAPABILITY,
    TAWNOSS_HANDLER_ID,
    TAWNOSS_NAME,
    TAWNOSS_OP,
    TRISKAIDEKAPHOBIA_CAPABILITY,
    TRISKAIDEKAPHOBIA_HANDLER_ID,
    TRISKAIDEKAPHOBIA_MODES,
    TRISKAIDEKAPHOBIA_NAME,
    TRISKAIDEKAPHOBIA_OP,
    TawnossTinkeringIntent,
    TriskaidekaphobiaIntent,
    legal_tawnoss_tinkering_targets,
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


# === p2_b2_36_choices ===
def _eligible_hand_doctors(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("hand",), owner=player):
        types = {str(t).casefold() for t in row.types}
        subtypes = {str(s).casefold() for s in row.subtypes}
        if "creature" in types and "doctor" in subtypes:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class GallifreyUpkeepPutChoiceHandler:
    operation: str = GALLIFREY_PUT_OP
    handler_id: str = GALLIFREY_PUT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("104.2b", "503.1", "603.3", "608.2c")
    capability_dependencies: tuple[str, ...] = GALLIFREY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_36_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent(hand -> battlefield)",)
    replay_fixture: str = "gallifrey-stands"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_51",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Gallifrey Stands upkeep effect is malformed")
        candidates = _eligible_hand_doctors(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No Doctor creature card in your hand.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may put a Doctor creature card from your hand onto the battlefield.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="self",
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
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
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Gallifrey Stands upkeep continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one Doctor creature card from your hand")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Gallifrey Stands Doctor choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("hand",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
            or "doctor" not in {str(s).casefold() for s in row.subtypes}
        ):
            return SemanticChoiceCompletion()
        intent = GallifreyUpkeepPutIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else GALLIFREY_NAME
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b2_51_choices ===
DECLINE_CHOICE = "decline"


@dataclass(frozen=True, slots=True)
class GhostOfRamirezChoiceHandler:
    operation: str = RAMIREZ_OP
    handler_id: str = RAMIREZ_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "510.2", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = RAMIREZ_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_51_version",
        "player",
        "_stack_ref",
        "_eligible_cards",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("GhostOfRamirezReturnIntent",)
    replay_fixture: str = "ghost-of-ramirez-depietro"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_59",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Ghost of Ramirez DePietro choice effect is malformed")
        raw_eligible = tuple(effect.get("_eligible_cards") or ())
        if not raw_eligible:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No card in a graveyard was discarded or put there from a library this turn.",
                ),
            )
        legal_refs = tuple(entry["ref"] for entry in raw_eligible) + (DECLINE_CHOICE,)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose up to one target card in a graveyard that was discarded or put "
                    "there from a library this turn to put into its owner's hand, or decline."
                ),
                choice=ScalarChoice(
                    "card",
                    legal_values=legal_refs,
                ),
                public_context=FrozenMap({"eligible_count": len(raw_eligible)}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        raw_eligible = tuple(effect.get("_eligible_cards") or ())
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Ghost of Ramirez DePietro continuation is invalid")
        chosen = response.get("card")
        if chosen == DECLINE_CHOICE:
            return SemanticChoiceCompletion(intents=())
        match = next(
            (entry for entry in raw_eligible if entry.get("ref") == chosen),
            None,
        )
        if match is None:
            raise SemanticChoiceError(
                f"Invalid Ghost of Ramirez DePietro choice: {chosen!r}"
            )
        intent = GhostOfRamirezReturnIntent(
            actor=player,
            stack_ref=stack_ref,
            card_ref=match["ref"],
            expected_logical_object_id=match["logical_object_id"],
            expected_owner=match["owner"],
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_51_CHOICE_HANDLERS: tuple[Any, ...] = (
    GhostOfRamirezChoiceHandler(),
)


# === p2_b3_60_choices ===
# ---------------------------------------------------------------------------
# 1. Kaima, the Fractured Calm — end step goad trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KaimaEndStepGoadChoiceHandler:
    operation: str = KAIMA_OP
    handler_id: str = KAIMA_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.end_step_goad_aura_enchanted"
    rule_references: tuple[str, ...] = ("122.1", "603.2", "701.38")
    capability_dependencies: tuple[str, ...] = (KAIMA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_60_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("goaded_by", "counters")
    replay_fixture: str = "kaima-end-step-goad"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_120",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_60_version") != 1:
            raise SemanticChoiceError("Kaima end step goad effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kaima end step goad requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Kaima end step goad requires a valid source_ref")

        intent = KaimaEndStepGoadIntent(
            actor=actor,
            source_ref=source_ref,
            reason=KAIMA_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{KAIMA_NAME}: goad each creature opponents control enchanted "
                    "by an Aura you control and put a +1/+1 counter on Kaima for each."
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = continuation.get("_actor")
        source_ref = continuation.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kaima end step goad continuation missing actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Kaima end step goad continuation missing source_ref")
        return SemanticChoiceCompletion(
            intents=(
                KaimaEndStepGoadIntent(
                    actor=actor,
                    source_ref=source_ref,
                    reason=KAIMA_NAME,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Kosei, Penitent Warlord — combat damage trigger (granted while active)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KoseiCombatDamageChoiceHandler:
    operation: str = KOSEI_COMBAT_DAMAGE_OP
    handler_id: str = KOSEI_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.kosei_combat_damage"
    rule_references: tuple[str, ...] = ("120.3", "122.1", "301.5", "303.4", "603.2", "613.1f")
    capability_dependencies: tuple[str, ...] = (KOSEI_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_60_version",
        "_actor",
        "_source_ref",
        "_damaged_player",
        "_amount",
        "_lki_active",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "damaged_player",
        "amount",
    )
    mutation_path: tuple[str, ...] = ("hand", "life")
    replay_fixture: str = "kosei-combat-damage"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_120",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_60_version") != 1:
            raise SemanticChoiceError("Kosei combat damage effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        damaged_player = effect.get("_damaged_player")
        amount = effect.get("_amount")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kosei combat damage requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Kosei combat damage requires a valid source_ref")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticChoiceError("Kosei combat damage requires a valid damaged_player")
        if type(amount) is not int or amount < 0:
            raise SemanticChoiceError(
                f"Kosei combat damage requires non-negative int amount, got {amount!r}"
            )
        lki_active = effect.get("_lki_active")
        if lki_active is not None:
            lki_active = bool(lki_active)

        intent = KoseiCombatDamageIntent(
            actor=actor,
            source_ref=source_ref,
            damaged_player=damaged_player,
            amount=amount,
            lki_active=lki_active,
            reason=KOSEI_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{KOSEI_NAME}: draw {amount} card(s) and deal {amount} "
                    f"damage to each opponent other than {damaged_player}."
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = continuation.get("_actor")
        source_ref = continuation.get("_source_ref")
        damaged_player = continuation.get("_damaged_player")
        amount = continuation.get("_amount")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kosei combat damage continuation missing actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Kosei combat damage continuation missing source_ref")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticChoiceError("Kosei combat damage continuation missing damaged_player")
        if type(amount) is not int or amount < 0:
            raise SemanticChoiceError("Kosei combat damage continuation has invalid amount")
        lki_active = continuation.get("_lki_active")
        if lki_active is not None:
            lki_active = bool(lki_active)
        return SemanticChoiceCompletion(
            intents=(
                KoseiCombatDamageIntent(
                    actor=actor,
                    source_ref=source_ref,
                    damaged_player=damaged_player,
                    amount=amount,
                    lki_active=lki_active,
                    reason=KOSEI_NAME,
                ),
            ),
            prepend_effects=(),
        )


P2_B3_60_CHOICE_HANDLERS = (
    KaimaEndStepGoadChoiceHandler(),
    KoseiCombatDamageChoiceHandler(),
)


# === p2_b4_16_choices ===
def _extract_chosen_index(response: Any) -> int:
    if isinstance(response, Mapping):
        raw = response.get("chosen_index")
    elif type(response) is int:
        raw = response
    else:
        raise SemanticChoiceError(
            f"Unsupported choice response for Reckless Endeavor: {type(response).__name__}"
        )
    if type(raw) is not int or raw not in (0, 1):
        raise SemanticChoiceError(
            f"Reckless Endeavor chosen_index must be 0 or 1; got {raw!r}"
        )
    return raw


def _validate_die_pair(raw: Any) -> tuple[int, int] | None:
    if (
        isinstance(raw, (list, tuple))
        and len(raw) == 2
        and all(type(v) is int and 1 <= v <= 12 for v in raw)
    ):
        return (raw[0], raw[1])
    return None


# ---------------------------------------------------------------------------
# 1. Reckless Endeavor
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RecklessEndeavorChoiceHandler:
    operation: str = RECKLESS_ENDEAVOR_OP
    handler_id: str = RECKLESS_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d12_damage_creatures_treasures"
    rule_references: tuple[str, ...] = ("111.10a", "120.3", "706.2")
    capability_dependencies: tuple[str, ...] = (RECKLESS_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_16_version",
        "_actor",
        "_source_ref",
        "_die_results",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "die_results",
        "sides",
    )
    mutation_path: tuple[str, ...] = (
        "zones.battlefield",
        "cards.marked_damage",
        "annotations",
    )
    replay_fixture: str = "reckless-endeavor-two-d12"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_136",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_16_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_16_version for Reckless Endeavor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Reckless Endeavor requires an actor")

        pair = _validate_die_pair(effect.get("_die_results"))
        if pair is None:
            pair = roll_reckless_endeavor_dice(
                context, seat=actor, source_ref=source_ref
            )

        cont = dict(effect)
        cont["_die_results"] = list(pair)

        if pair[0] == pair[1]:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(
                    RecklessEndeavorIntent(
                        actor=actor,
                        source_ref=source_ref,
                        die_results=pair,
                        chosen_index=0,
                    ),
                ),
                auto_continue=AutoContinue(reason="identical_d12_results"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Reckless Endeavor: rolled {pair[0]} and {pair[1]} on two d12. "
                "Choose which result is dealt as damage to each creature "
                "(the other result creates Treasure tokens)."
            ),
            choice=ScalarChoice(
                field_name="chosen_index",
                legal_values=(0, 1),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RECKLESS_ENDEAVOR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "die_results": pair,
                    "sides": 12,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_16_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_16_version for Reckless Endeavor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        pair = _validate_die_pair(effect.get("_die_results"))
        if pair is None:
            raise SemanticChoiceError(
                "Reckless Endeavor continuation requires valid _die_results pair"
            )
        chosen_index = _extract_chosen_index(response)
        return SemanticChoiceCompletion(
            intents=(
                RecklessEndeavorIntent(
                    actor=actor,
                    source_ref=source_ref,
                    die_results=pair,
                    chosen_index=chosen_index,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Revivify
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RevivifyChoiceHandler:
    operation: str = REVIVIFY_OP
    handler_id: str = REVIVIFY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_d20_return_creatures_died_this_turn"
    rule_references: tuple[str, ...] = ("400.7", "608.2", "706.2")
    capability_dependencies: tuple[str, ...] = (REVIVIFY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_16_version",
        "_actor",
        "_source_ref",
        "_natural_roll",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "natural_roll",
        "died_this_turn_count",
        "sides",
    )
    mutation_path: tuple[str, ...] = (
        "zones.graveyard",
        "zones.hand",
        "zones.battlefield",
        "annotations",
    )
    replay_fixture: str = "revivify-d20-died-this-turn"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_136",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_16_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_16_version for Revivify")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Revivify requires an actor")

        raw_roll = effect.get("_natural_roll")
        if type(raw_roll) is int and 1 <= raw_roll <= 20:
            natural_roll = raw_roll
        else:
            natural_roll = roll_revivify_d20(
                context, seat=actor, source_ref=source_ref
            )

        cont = dict(effect)
        cont["_natural_roll"] = natural_roll
        eligible_count = len(revivify_eligible_creatures(context, actor))
        reason = (
            "revivify_return_to_battlefield"
            if (natural_roll + eligible_count) >= 15
            else "revivify_return_to_hand"
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(cont),
            preparation_intents=(
                RevivifyIntent(
                    actor=actor,
                    source_ref=source_ref,
                    natural_roll=natural_roll,
                ),
            ),
            auto_continue=AutoContinue(reason=reason),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Revivify has no interactive choice step")


P2_B4_16_CHOICE_HANDLERS = (
    RecklessEndeavorChoiceHandler(),
    RevivifyChoiceHandler(),
)


# === p2_b4_59_choices ===
def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref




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
            "target_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_attacker_refs(effect: Mapping[str, Any]) -> tuple[str, ...]:
    raw = effect.get("attacker_refs")
    if isinstance(raw, (list, tuple, set, frozenset)):
        return tuple(str(r) for r in raw if r)
    return ()


# ---------------------------------------------------------------------------
# 1. Nemesis Trap — alternative cost {B}{B}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NemesisTrapAltCostChoiceHandler:
    operation: str = NEMESIS_TRAP_ALT_COST_OP
    handler_id: str = NEMESIS_TRAP_ALT_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "cost.alternative_white_attacking"
    rule_references: tuple[str, ...] = ("118.9", "601.2b", "601.2f")
    capability_dependencies: tuple[str, ...] = (NEMESIS_TRAP_ALT_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_59_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "attacker_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "controller")
    mutation_path: tuple[str, ...] = ("events",)
    replay_fixture: str = "nemesis_trap_alt_cost"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_179",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_59_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_59_version for Nemesis Trap alt cost")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        attacker_refs = _extract_attacker_refs(effect)
        turn_seq = _current_turn_sequence(context)
        intent = NemesisTrapAltCostIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            attacker_refs=attacker_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="nemesis_trap_alt_cost_check",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        attacker_refs = _extract_attacker_refs(effect)
        turn_seq = _current_turn_sequence(context)
        intent = NemesisTrapAltCostIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            attacker_refs=attacker_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Nemesis Trap — spell resolution
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NemesisTrapResolveChoiceHandler:
    operation: str = NEMESIS_TRAP_RESOLVE_OP
    handler_id: str = NEMESIS_TRAP_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_attacker_copy_delayed_exile"
    rule_references: tuple[str, ...] = (
        "115.1",
        "400.7",
        "603.7",
        "608.2b",
        "707.2",
        "707.7",
    )
    capability_dependencies: tuple[str, ...] = (NEMESIS_TRAP_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_59_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "target_ref",
        "target_object_id",
        "attacker_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "cards", "players.stats")
    replay_fixture: str = "nemesis_trap_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_179",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_59_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_59_version for Nemesis Trap resolve")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        attacker_refs = _extract_attacker_refs(effect)
        turn_seq = _current_turn_sequence(context)

        if "target_ref" in effect or "target_object_id" in effect:
            target_ref = str(effect.get("target_ref") or "") or None
            target_oid = str(effect.get("target_object_id") or "") or None
            if target_ref and not target_oid:
                card = _card_by_object_id_or_ref(context, target_ref)
                if card is not None:
                    target_oid = str(getattr(card, "object_id", "") or "") or None
            elif target_oid and not target_ref:
                card = _card_by_object_id_or_ref(context, target_oid)
                if card is not None:
                    target_ref = str(getattr(card, "ref", "") or "") or None
            intent = NemesisTrapResolveIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                attacker_refs=attacker_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        legal = legal_targets_for_nemesis_trap(
            context,
            actor,
            attacker_refs=attacker_refs or None,
        )
        if not legal:
            intent = NemesisTrapResolveIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=None,
                target_object_id=None,
                attacker_refs=attacker_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_attacking_creatures",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target attacking creature for {NEMESIS_TRAP_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": NEMESIS_TRAP_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": NEMESIS_TRAP_RESOLVE_OP,
                    "p2_b4_59_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "attacker_refs": attacker_refs,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        attacker_refs = _extract_attacker_refs(effect)
        turn_seq = _current_turn_sequence(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        legal = legal_targets_for_nemesis_trap(
            context,
            actor,
            attacker_refs=attacker_refs or None,
        )
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal attacking creature target for {NEMESIS_TRAP_NAME}: {target_ref}"
            )
        card = _card_by_object_id_or_ref(context, target_ref)
        target_oid = str(getattr(card, "object_id", "") or "") if card is not None else None
        intent = NemesisTrapResolveIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            target_object_id=target_oid,
            attacker_refs=attacker_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Nemesis Trap — delayed end-step exile trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NemesisTrapDelayedExileChoiceHandler:
    operation: str = NEMESIS_TRAP_DELAYED_EXILE_OP
    handler_id: str = NEMESIS_TRAP_DELAYED_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed_exile_token_end_step"
    rule_references: tuple[str, ...] = ("400.7", "603.7")
    capability_dependencies: tuple[str, ...] = (NEMESIS_TRAP_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_59_version",
        "_actor",
        "_source_object_id",
        "token_object_id",
        "token_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("token_ref", "controller")
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "nemesis_trap_delayed_exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_179",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_59_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_59_version for Nemesis Trap delayed exile"
            )
        actor = _resolve_actor(effect, context)
        source_oid, _source_ref = _resolve_source_ids(effect, context)
        token_oid = str(effect.get("token_object_id") or "")
        token_ref = str(effect.get("token_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = NemesisTrapDelayedExileIntent(
            controller=actor,
            token_object_id=token_oid,
            token_ref=token_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="nemesis_trap_delayed_exile_trigger",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, _source_ref = _resolve_source_ids(effect, context)
        token_oid = str(effect.get("token_object_id") or "")
        token_ref = str(effect.get("token_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = NemesisTrapDelayedExileIntent(
            controller=actor,
            token_object_id=token_oid,
            token_ref=token_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Pollen Lullaby — fog + clash + conditional untap lock
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PollenLullabyChoiceHandler:
    operation: str = POLLEN_LULLABY_OP
    handler_id: str = POLLEN_LULLABY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.fog_clash_untap_lock"
    rule_references: tuple[str, ...] = (
        "400.7",
        "502.3",
        "611.2b",
        "615.1",
        "615.7",
        "701.23",
    )
    capability_dependencies: tuple[str, ...] = (POLLEN_LULLABY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_59_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "opponent_seat",
        "controller_placement",
        "opponent_placement",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "opponent_seat",
    )
    mutation_path: tuple[str, ...] = ("players.stats", "players.zones", "annotations")
    replay_fixture: str = "pollen_lullaby_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_179",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_59_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_59_version for {POLLEN_LULLABY_NAME}")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        state = _resolve_state(context)
        opps = _in_game_opponents(state, actor)
        opponent_seat = str(effect.get("opponent_seat") or "")
        if opponent_seat and opps and opponent_seat not in opps:
            raise SemanticChoiceError(
                f"Illegal clash opponent for {POLLEN_LULLABY_NAME}: {opponent_seat}"
            )
        if not opponent_seat and opps:
            opponent_seat = opps[0]
        ctrl_placement = str(effect.get("controller_placement") or "top")
        opp_placement = str(effect.get("opponent_placement") or "top")
        turn_seq = _current_turn_sequence(context)
        intent = PollenLullabyIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            opponent_seat=opponent_seat,
            controller_placement=ctrl_placement,
            opponent_placement=opp_placement,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="pollen_lullaby_resolve",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        state = _resolve_state(context)
        opps = _in_game_opponents(state, actor)
        opponent_seat = str(effect.get("opponent_seat") or (opps[0] if opps else ""))
        ctrl_placement = str(effect.get("controller_placement") or "top")
        opp_placement = str(effect.get("opponent_placement") or "top")
        if isinstance(response, Mapping):
            if response.get("opponent_seat"):
                opponent_seat = str(response["opponent_seat"])
            if response.get("controller_placement"):
                ctrl_placement = str(response["controller_placement"])
            if response.get("opponent_placement"):
                opp_placement = str(response["opponent_placement"])
        turn_seq = _current_turn_sequence(context)
        intent = PollenLullabyIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            opponent_seat=opponent_seat,
            controller_placement=ctrl_placement,
            opponent_placement=opp_placement,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B4_59_CHOICE_HANDLERS = (
    NemesisTrapAltCostChoiceHandler(),
    NemesisTrapResolveChoiceHandler(),
    NemesisTrapDelayedExileChoiceHandler(),
    PollenLullabyChoiceHandler(),
)


# === p2_b6_54_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode"):
            if key in response:
                return _extract_scalar_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected scalar value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class TriskaidekaphobiaChoiceHandler:
    handler_id: str = TRISKAIDEKAPHOBIA_HANDLER_ID
    operation: str = TRISKAIDEKAPHOBIA_OP
    capability: str = TRISKAIDEKAPHOBIA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 104.3b",
        "CR 119.3",
        "CR 119.4",
        "CR 603.3",
        "CR 608.2c",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (TRISKAIDEKAPHOBIA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=(
                f"{TRISKAIDEKAPHOBIA_NAME}: Choose one — "
                "gain_1 (each player with 13 life loses, then each player gains 1 life) or "
                "lose_1 (each player with 13 life loses, then each player loses 1 life)."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=TRISKAIDEKAPHOBIA_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRISKAIDEKAPHOBIA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        mode = _extract_scalar_value(response, "mode")
        if mode not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal mode for {TRISKAIDEKAPHOBIA_NAME}: {mode!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TriskaidekaphobiaIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mode=mode,
                ),
            ),
        )


@dataclass(frozen=True)
class TawnossTinkeringChoiceHandler:
    handler_id: str = TAWNOSS_HANDLER_ID
    operation: str = TAWNOSS_OP
    capability: str = TAWNOSS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 122.1a",
        "CR 205.1b",
        "CR 608.2",
        "CR 613.4",
        "CR 701.21b",
    )
    capability_dependencies: tuple[str, ...] = (TAWNOSS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_tawnoss_tinkering_targets(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_legal_controlled_artifact_creature_or_land"
                ),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TAWNOSS_NAME}: Choose target artifact, creature, or land you control.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TAWNOSS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {TAWNOSS_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TawnossTinkeringIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    counters=2,
                ),
            ),
        )


P2_B6_54_CHOICE_HANDLERS = (
    TriskaidekaphobiaChoiceHandler(),
    TawnossTinkeringChoiceHandler(),
)


__all__ = [
    "GallifreyUpkeepPutChoiceHandler",
    "DECLINE_CHOICE",
    "GhostOfRamirezChoiceHandler",
    "P2_B2_51_CHOICE_HANDLERS",
    "NemesisTrapAltCostChoiceHandler",
    "NemesisTrapDelayedExileChoiceHandler",
    "NemesisTrapResolveChoiceHandler",
    "PollenLullabyChoiceHandler",
    "P2_B4_59_CHOICE_HANDLERS",
]
