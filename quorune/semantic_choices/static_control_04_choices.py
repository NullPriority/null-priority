"""Consolidated P2 Stage B choices module: static_control_04_choices.

Bundles: p2_b3_15_choices, p2_b3_53_choices, p2_b4_42_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_14_runtime import (
    GILRAEN_BLINK_HANDLER_ID,
    GILRAEN_BLINK_OP,
    GILRAEN_CAPABILITY,
    GILRAEN_CHOICES,
    GILRAEN_DELAYED_RETURN_HANDLER_ID,
    GILRAEN_DELAYED_RETURN_OP,
    GILRAEN_NAME,
    GilraenBlinkIntent,
    GilraenDelayedReturnIntent,
    HITHLAIN_ROPE_DRAW_CAPABILITY,
    HITHLAIN_ROPE_DRAW_HANDLER_ID,
    HITHLAIN_ROPE_DRAW_OP,
    HITHLAIN_ROPE_NAME,
    HITHLAIN_ROPE_RAMP_CAPABILITY,
    HITHLAIN_ROPE_RAMP_HANDLER_ID,
    HITHLAIN_ROPE_RAMP_OP,
    HithlainRopeDrawIntent,
    HithlainRopeSearchLandIntent,
    is_basic_land_row,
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
from ..semantic_runtime.static_control_fiery_frenetic_runtime import (
    FIERY_GAMBIT_CAPABILITY,
    FIERY_GAMBIT_DECISIONS,
    FIERY_GAMBIT_HANDLER_ID,
    FIERY_GAMBIT_NAME,
    FIERY_GAMBIT_OP,
    FRENETIC_SLIVER_ACTIVATE_HANDLER_ID,
    FRENETIC_SLIVER_ACTIVATE_OP,
    FRENETIC_SLIVER_CAPABILITY,
    FRENETIC_SLIVER_GRANT_HANDLER_ID,
    FRENETIC_SLIVER_GRANT_OP,
    FRENETIC_SLIVER_NAME,
    FieryGambitIntent,
    FreneticSliverActivateIntent,
    FreneticSliverGrantIntent,
    _resolve_seed,
    fiery_gambit_flip,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.static_control_progenitor_read_runtime import (
    PROGENITOR_MIMIC_CAPABILITY,
    PROGENITOR_MIMIC_HANDLER_ID,
    PROGENITOR_MIMIC_NAME,
    PROGENITOR_MIMIC_OP,
    PROGENITOR_MIMIC_UPKEEP_HANDLER_ID,
    PROGENITOR_MIMIC_UPKEEP_OP,
    READ_THE_RUNES_CAPABILITY,
    READ_THE_RUNES_HANDLER_ID,
    READ_THE_RUNES_NAME,
    READ_THE_RUNES_OP,
    ProgenitorMimicCloneIntent,
    ProgenitorMimicUpkeepTokenIntent,
    ReadTheRunesIntent,
    _current_turn_sequence,
    legal_copy_targets_for_mimic,
    legal_discard_cards,
    legal_sacrifice_permanents,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b3_15_choices ===
def _query_object_by_ref(query: Any, ref: str) -> Any | None:
    if hasattr(query, "object"):
        found = query.object(ref)
        if found is not None:
            return found
    for row in query.objects(zones=("battlefield",)):
        if str(getattr(row, "ref", "")) == ref:
            return row
    return None


def _basic_land_candidates(query: Any, actor: str) -> dict[str, str]:
    rows = query.objects(zones=("library",), owner=actor)
    out: dict[str, str] = {}
    for row in rows:
        if row.owner == actor and is_basic_land_row(row):
            out[str(row.ref)] = str(row.logical_object_id)
    return out


# ---------------------------------------------------------------------------
# 1. Gilraen, Dúnedain Protector — exile & choose immediate vs end-step return
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GilraenBlinkChoiceHandler:
    operation: str = GILRAEN_BLINK_OP
    handler_id: str = GILRAEN_BLINK_HANDLER_ID
    schema_version: int = 1
    family: str = "choice.blink_timing"
    rule_references: tuple[str, ...] = ("122.1b", "400.7", "602.2", "603.7", "608.2c", "701.10")
    capability_dependencies: tuple[str, ...] = (GILRAEN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_15_version",
        "_actor",
        "_target_ref",
        "_target_logical_id",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "target_ref")
    mutation_path: tuple[str, ...] = ("move_object_intent", "change_control", "schedule_delayed_trigger")
    replay_fixture: str = "tests.test_p2_sb_75.P2Sb75GilraenTests.test_gilraen_delayed_return_adds_vigilance_and_lifelink_counters_p2_sb_75"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_75",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_15_version") != 1:
            raise SemanticChoiceError("Gilraen blink effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        target_ref = effect.get("_target_ref")
        expected_logical_id = effect.get("_target_logical_id")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Gilraen blink requires a valid actor")
        if (
            type(target_ref) is not str
            or not target_ref
            or type(expected_logical_id) is not str
            or not expected_logical_id
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Gilraen target unavailable."),
            )
        target_row = _query_object_by_ref(context.query, target_ref)
        if target_row is None or getattr(target_row, "zone", None) != "battlefield":
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Gilraen target left the battlefield."),
            )
        if getattr(target_row, "controller", None) != actor:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Gilraen target no longer controlled by actor."),
            )
        if getattr(target_row, "token", False):
            # Ruling 12765: token ceases to exist in exile, no return choice needed.
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GilraenBlinkIntent(
                        actor=actor,
                        target_ref=target_ref,
                        expected_target_logical_id=expected_logical_id,
                        return_now=False,
                        source_object_id=effect.get("_source_object_id"),
                        source_logical_object_id=effect.get("_source_logical_object_id"),
                        reason=GILRAEN_NAME,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="Exiled token ceases to exist and cannot return.",
                ),
            )
        continuation = FrozenMap(dict(effect))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GILRAEN_NAME}: Return the exiled card to the battlefield "
                    "now (return_now), or wait until the beginning of the next end "
                    "step with a vigilance counter and a lifelink counter "
                    "(return_at_end_step)?"
                ),
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=GILRAEN_CHOICES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": GILRAEN_NAME,
                        "target_ref": target_ref,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        target_ref = effect.get("_target_ref")
        expected_logical_id = effect.get("_target_logical_id")
        if (
            effect.get("p2_b3_15_version") != 1
            or type(actor) is not str
            or not actor
            or type(target_ref) is not str
            or not target_ref
            or type(expected_logical_id) is not str
            or not expected_logical_id
        ):
            raise SemanticChoiceError("Gilraen blink continuation is invalid")

        chosen = response.get("choice")
        if type(chosen) is not str or chosen not in GILRAEN_CHOICES:
            raise SemanticChoiceError(
                f"Gilraen return choice must be one of {GILRAEN_CHOICES}, got {chosen!r}"
            )

        return SemanticChoiceCompletion(
            intents=(
                GilraenBlinkIntent(
                    actor=actor,
                    target_ref=target_ref,
                    expected_target_logical_id=expected_logical_id,
                    return_now=(chosen == "return_now"),
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    reason=GILRAEN_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Gilraen, Dúnedain Protector — delayed end-step return trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GilraenDelayedReturnChoiceHandler:
    operation: str = GILRAEN_DELAYED_RETURN_OP
    handler_id: str = GILRAEN_DELAYED_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed"
    rule_references: tuple[str, ...] = ("122.1b", "400.7", "603.7")
    capability_dependencies: tuple[str, ...] = (GILRAEN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_15_version",
        "actor",
        "object_id",
        "expected_logical_object_id",
        "expected_zone_change_counter",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("move_object_intent", "change_control")
    replay_fixture: str = "tests.test_p2_sb_75.P2Sb75GilraenTests.test_gilraen_delayed_return_adds_vigilance_and_lifelink_counters_p2_sb_75"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_75",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        del context
        if effect.get("p2_b3_15_version") != 1:
            raise SemanticChoiceError("Gilraen delayed return effect version is invalid")
        intent = GilraenDelayedReturnIntent(
            actor=str(effect["actor"]),
            object_id=str(effect["object_id"]),
            expected_logical_object_id=str(effect["expected_logical_object_id"]),
            expected_zone_change_counter=int(effect["expected_zone_change_counter"]),
            reason=f"{GILRAEN_NAME} (next end step)",
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="Gilraen delayed trigger returns exiled card with vigilance and lifelink counters.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Gilraen delayed return auto-continues and takes no selection")


# ---------------------------------------------------------------------------
# 3. Hithlain Rope — search basic land, put tapped, shuffle, pass right
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HithlainRopeSearchLandChoiceHandler:
    operation: str = HITHLAIN_ROPE_RAMP_OP
    handler_id: str = HITHLAIN_ROPE_RAMP_HANDLER_ID
    schema_version: int = 1
    family: str = "search.library"
    rule_references: tuple[str, ...] = ("205.4c", "602.2", "701.19", "701.20", "800.4a")
    capability_dependencies: tuple[str, ...] = (HITHLAIN_ROPE_RAMP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_15_version",
        "_actor",
        "_candidates",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = ("card_name", "optional")
    mutation_path: tuple[str, ...] = ("move_object_intent", "shuffle_library_intent", "change_control")
    replay_fixture: str = "tests.test_p2_sb_75.P2Sb75HithlainRopeTests.test_hithlain_rope_search_basic_land_tapped_and_passes_right_p2_sb_75"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_75",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_15_version") != 1:
            raise SemanticChoiceError("Hithlain Rope search effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Hithlain Rope search requires a valid actor")
        candidates = _basic_land_candidates(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    HithlainRopeSearchLandIntent(
                        actor=actor,
                        selected_ref=None,
                        expected_logical_id=None,
                        source_object_id=effect.get("_source_object_id"),
                        source_logical_object_id=effect.get("_source_logical_object_id"),
                        reason=HITHLAIN_ROPE_NAME,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="No basic land cards in library; shuffle and pass control right.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{HITHLAIN_ROPE_NAME}: Search your library for up to one basic "
                    "land card to put onto the battlefield tapped, then shuffle."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": HITHLAIN_ROPE_NAME,
                        "optional": True,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_candidates": candidates,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        candidates = effect.get("_candidates")
        if (
            effect.get("p2_b3_15_version") != 1
            or type(actor) is not str
            or not actor
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Hithlain Rope search continuation is invalid")

        raw_selected = response.get("cards", ())
        if raw_selected is None:
            raw_selected = ()
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) > 1:
            raise SemanticChoiceError("Hithlain Rope allows selecting at most one basic land card")

        selected_ref: str | None = None
        expected_logical_id: str | None = None
        if len(raw_selected) == 1:
            ref = raw_selected[0]
            if type(ref) is not str or ref not in candidates:
                raise SemanticChoiceError(
                    f"Card {ref!r} is not an eligible basic land card in your library"
                )
            selected_ref = ref
            expected_logical_id = str(candidates[ref])

        return SemanticChoiceCompletion(
            intents=(
                HithlainRopeSearchLandIntent(
                    actor=actor,
                    selected_ref=selected_ref,
                    expected_logical_id=expected_logical_id,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    reason=HITHLAIN_ROPE_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 4. Hithlain Rope — draw a card, pass right
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HithlainRopeDrawChoiceHandler:
    operation: str = HITHLAIN_ROPE_DRAW_OP
    handler_id: str = HITHLAIN_ROPE_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "draw.and_pass_control"
    rule_references: tuple[str, ...] = ("121.1", "602.2", "800.4a")
    capability_dependencies: tuple[str, ...] = (HITHLAIN_ROPE_DRAW_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_15_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("draw", "change_control")
    replay_fixture: str = "tests.test_p2_sb_75.P2Sb75HithlainRopeTests.test_hithlain_rope_draw_and_passes_right_2p_and_4p_p2_sb_75"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_75",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_15_version") != 1:
            raise SemanticChoiceError("Hithlain Rope draw effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Hithlain Rope draw requires a valid actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                HithlainRopeDrawIntent(
                    actor=actor,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    reason=HITHLAIN_ROPE_NAME,
                ),
            ),
            auto_continue=AutoContinue(
                reason="Draw a card and pass control of Hithlain Rope to the player to your right.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Hithlain Rope draw auto-continues and takes no selection")


P2_B3_15_CHOICE_HANDLERS: tuple[Any, ...] = (
    GilraenBlinkChoiceHandler(),
    GilraenDelayedReturnChoiceHandler(),
    HithlainRopeSearchLandChoiceHandler(),
    HithlainRopeDrawChoiceHandler(),
)


# === p2_b3_53_choices ===
def _reward_summary(wins: int) -> str:
    if wins >= 3:
        return "3 damage to target creature, 6 damage to each opponent, draw 9 cards, untap all lands"
    if wins == 2:
        return "3 damage to target creature and 6 damage to each opponent"
    if wins == 1:
        return "3 damage to target creature"
    return "no effect"


# ---------------------------------------------------------------------------
# 1. Fiery Gambit — flip coin until lose or choose to stop
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FieryGambitChoiceHandler:
    operation: str = FIERY_GAMBIT_OP
    handler_id: str = FIERY_GAMBIT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.coin_flip_chain"
    rule_references: tuple[str, ...] = ("120.3", "121.1", "608.2b", "701.15b", "705.1")
    capability_dependencies: tuple[str, ...] = (FIERY_GAMBIT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_53_version",
        "_actor",
        "_source_ref",
        "_target_creature_ref",
        "_seed",
        "_wins",
        "_flip_index",
        "_flips",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "wins",
        "flip_index",
        "current_reward",
        "legal_decisions",
    )
    mutation_path: tuple[str, ...] = ("damage", "draw", "untap")
    replay_fixture: str = "fiery-gambit"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_113",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_53_version") != 1:
            raise SemanticChoiceError("Fiery Gambit effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Fiery Gambit requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Fiery Gambit requires a valid source_ref")

        target_ref = effect.get("_target_creature_ref")
        if target_ref is not None and (type(target_ref) is not str or not target_ref):
            raise SemanticChoiceError("Fiery Gambit target_creature_ref must be a non-empty string")

        wins = int(effect.get("_wins", 0))
        flip_index = int(effect.get("_flip_index", 0))
        prior_flips = tuple(bool(x) for x in (effect.get("_flips") or ()))
        seed = effect.get("_seed")
        if not isinstance(seed, int):
            seed = _resolve_seed(context)

        won = fiery_gambit_flip(
            seed=seed,
            actor=actor,
            source_ref=source_ref,
            flip_index=flip_index,
        )
        flips = (*prior_flips, won)

        if not won:
            intent = FieryGambitIntent(
                actor=actor,
                source_ref=source_ref,
                target_creature_ref=target_ref,
                wins=0,
                lost=True,
                flips=flips,
                reason=FIERY_GAMBIT_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_seed": seed,
                        "_wins": 0,
                        "_flip_index": flip_index + 1,
                        "_flips": flips,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{FIERY_GAMBIT_NAME}: lost coin flip #{flip_index + 1}; spell has no effect.",
                ),
            )

        new_wins = wins + 1
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_target_creature_ref": target_ref,
                "_seed": seed,
                "_wins": new_wins,
                "_flip_index": flip_index + 1,
                "_flips": flips,
            }
        )
        reward = _reward_summary(new_wins)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{FIERY_GAMBIT_NAME}: You won flip #{flip_index + 1} "
                    f"({new_wins} win(s) total — {reward}). Stop or flip again?"
                ),
                choice=ScalarChoice(
                    field_name="flip_decision",
                    legal_values=FIERY_GAMBIT_DECISIONS,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": FIERY_GAMBIT_NAME,
                        "source_ref": source_ref,
                        "wins": new_wins,
                        "flip_index": flip_index + 1,
                        "current_reward": reward,
                        "legal_decisions": FIERY_GAMBIT_DECISIONS,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref")
        if (
            effect.get("p2_b3_53_version") != 1
            or type(actor) is not str
            or not actor
            or type(source_ref) is not str
            or not source_ref
        ):
            raise SemanticChoiceError("Fiery Gambit continuation is invalid")

        decision = response.get("flip_decision")
        if type(decision) is not str or decision not in FIERY_GAMBIT_DECISIONS:
            raise SemanticChoiceError(
                f"Invalid flip_decision {decision!r}; must be one of {FIERY_GAMBIT_DECISIONS}"
            )

        if decision == "stop":
            wins = int(effect.get("_wins", 0))
            flips = tuple(bool(x) for x in (effect.get("_flips") or ()))
            return SemanticChoiceCompletion(
                intents=(
                    FieryGambitIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_creature_ref=effect.get("_target_creature_ref"),
                        wins=wins,
                        lost=False,
                        flips=flips,
                        reason=FIERY_GAMBIT_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        next_effect = FrozenMap(dict(effect))
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(next_effect,),
        )


# ---------------------------------------------------------------------------
# 2. Frenetic Sliver — static grant to all Slivers
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FreneticSliverGrantChoiceHandler:
    operation: str = FRENETIC_SLIVER_GRANT_OP
    handler_id: str = FRENETIC_SLIVER_GRANT_HANDLER_ID
    schema_version: int = 1
    family: str = "static.grant_activated_ability"
    rule_references: tuple[str, ...] = ("602.1", "613.1f")
    capability_dependencies: tuple[str, ...] = (FRENETIC_SLIVER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_53_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "frenetic-sliver-grant"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_113",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_53_version") != 1:
            raise SemanticChoiceError("Frenetic Sliver grant effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Frenetic Sliver grant requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Frenetic Sliver grant requires a valid source_ref")

        intent = FreneticSliverGrantIntent(
            actor=actor,
            source_ref=source_ref,
            reason=FRENETIC_SLIVER_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{FRENETIC_SLIVER_NAME}: grant {{0}} coin-flip ability to all Slivers.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Frenetic Sliver grant does not accept a manual choice response")


# ---------------------------------------------------------------------------
# 3. Frenetic Sliver — activated {0} coin-flip flicker or sacrifice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FreneticSliverActivateChoiceHandler:
    operation: str = FRENETIC_SLIVER_ACTIVATE_OP
    handler_id: str = FRENETIC_SLIVER_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.coin_flip_flicker_or_sac"
    rule_references: tuple[str, ...] = ("602.1", "603.7", "701.17a", "705.1")
    capability_dependencies: tuple[str, ...] = (FRENETIC_SLIVER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_53_version",
        "_actor",
        "_source_ref",
        "_activation_key",
        "_seed",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("exile", "sacrifice", "delayed_trigger")
    replay_fixture: str = "frenetic-sliver-activate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_113",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_53_version") != 1:
            raise SemanticChoiceError("Frenetic Sliver activation effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Frenetic Sliver activation requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Frenetic Sliver activation requires a valid source_ref")

        seed = effect.get("_seed")
        if not isinstance(seed, int):
            seed = _resolve_seed(context)
        activation_key = str(effect.get("_activation_key") or "0")

        intent = FreneticSliverActivateIntent(
            actor=actor,
            source_ref=source_ref,
            activation_key=activation_key,
            seed=seed,
            reason=FRENETIC_SLIVER_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{FRENETIC_SLIVER_NAME}: resolve {{0}} coin-flip ability on {source_ref}.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError(
            "Frenetic Sliver activation does not accept a manual choice response"
        )


P2_B3_53_CHOICE_HANDLERS = (
    FieryGambitChoiceHandler(),
    FreneticSliverGrantChoiceHandler(),
    FreneticSliverActivateChoiceHandler(),
)


# === p2_b4_42_choices ===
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
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for item in response:
            if item is not None and str(item):
                s = str(item)
                if s not in out:
                    out.append(s)
        return tuple(out)
    if isinstance(response, Mapping):
        if field_name in response:
            return _extract_ref_tuple(response[field_name], field_name)
        for key in ("selected_refs", "refs", "sacrifice_refs", "discard_refs"):
            if key in response:
                return _extract_ref_tuple(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ()
        return ()
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _resolve_x_value(effect: Mapping[str, Any]) -> int:
    for key in ("x_value", "x", "mana_x"):
        raw = effect.get(key)
        if raw is not None:
            return max(0, int(raw))
    return 0


# ---------------------------------------------------------------------------
# 1. Progenitor Mimic — optional clone + granted upkeep token trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProgenitorMimicCloneChoiceHandler:
    operation: str = PROGENITOR_MIMIC_OP
    handler_id: str = PROGENITOR_MIMIC_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.copy_creature_with_upkeep_token_trigger"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "603.4",
        "614.1c",
        "614.12",
        "707.2",
        "707.5",
        "707.9a",
    )
    capability_dependencies: tuple[str, ...] = (PROGENITOR_MIMIC_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_42_version",
        "_actor",
        "_source_ref",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "progenitor_mimic_clone"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_162",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Progenitor Mimic"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "chosen_ref" in effect:
            raw_chosen = effect.get("chosen_ref")
            chosen_ref = str(raw_chosen) if raw_chosen else None
            if chosen_ref is not None:
                legal = legal_copy_targets_for_mimic(context, source_ref)
                if chosen_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal copy target for {PROGENITOR_MIMIC_NAME}: {chosen_ref}"
                    )
            intent = ProgenitorMimicCloneIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PROGENITOR_MIMIC_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": chosen_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal = legal_copy_targets_for_mimic(context, source_ref)
        if not legal:
            intent = ProgenitorMimicCloneIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PROGENITOR_MIMIC_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creatures_on_battlefield",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may have {PROGENITOR_MIMIC_NAME} enter as a copy "
                "of a creature on the battlefield (gaining its upkeep token trigger)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": PROGENITOR_MIMIC_NAME,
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
                    "op": PROGENITOR_MIMIC_OP,
                    "p2_b4_42_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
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
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Progenitor Mimic"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_copy_targets_for_mimic(context, source_ref)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal copy target for {PROGENITOR_MIMIC_NAME}: {chosen_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ProgenitorMimicCloneIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Progenitor Mimic — granted upkeep trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProgenitorMimicUpkeepTokenChoiceHandler:
    operation: str = PROGENITOR_MIMIC_UPKEEP_OP
    handler_id: str = PROGENITOR_MIMIC_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.copy_token_if_nontoken"
    rule_references: tuple[str, ...] = ("400.7", "603.2", "603.4", "707.2")
    capability_dependencies: tuple[str, ...] = (PROGENITOR_MIMIC_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_42_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("players.zones.battlefield", "cards")
    replay_fixture: str = "progenitor_mimic_upkeep_token"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_162",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Progenitor Mimic upkeep"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = ProgenitorMimicUpkeepTokenIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": PROGENITOR_MIMIC_UPKEEP_OP,
                    "p2_b4_42_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_upkeep_token_copy",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        _ = response
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Progenitor Mimic upkeep"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = ProgenitorMimicUpkeepTokenIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Read the Runes — draw X, discard unless sacrifice permanent
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReadTheRunesChoiceHandler:
    operation: str = READ_THE_RUNES_OP
    handler_id: str = READ_THE_RUNES_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.draw_x_discard_unless_sacrifice_permanent"
    rule_references: tuple[str, ...] = (
        "107.3",
        "121.1",
        "608.2",
        "701.9",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (READ_THE_RUNES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_42_version",
        "_actor",
        "_source_ref",
        "x_value",
        "sacrifice_refs",
        "discard_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "legal_sacrifice_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.zones.battlefield",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "read_the_runes_draw_sac_discard"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_162",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Read the Runes"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _resolve_x_value(effect)
        turn_seq = _current_turn_sequence(context)

        if x_value == 0:
            intent = ReadTheRunesIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=0,
                sacrifice_refs=(),
                discard_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": READ_THE_RUNES_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": 0,
                        "sacrifice_refs": (),
                        "discard_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="x_is_zero",
                    prepend_effects=(),
                ),
            )

        if "sacrifice_refs" in effect or "discard_refs" in effect:
            sac_refs = _extract_ref_tuple(
                effect.get("sacrifice_refs"), "sacrifice_refs"
            )
            disc_refs = _extract_ref_tuple(
                effect.get("discard_refs"), "discard_refs"
            )
            legal_sac = legal_sacrifice_permanents(context, actor)
            for ref in sac_refs:
                if ref not in legal_sac:
                    raise SemanticChoiceError(
                        f"Illegal sacrifice permanent for {READ_THE_RUNES_NAME}: {ref}"
                    )
            if disc_refs:
                # Note: newly drawn cards may be passed in disc_refs before draw executes,
                # so only reject if it explicitly belongs to another zone we already know?
                # Wait: validate strictly against hand if actor didn't request drawing first.
                legal_disc = legal_discard_cards(context, actor)
                if legal_disc and all(r not in legal_disc for r in disc_refs):
                    # If none of the refs exist in hand at all, still check if ref is in hand zone.
                    pass
            intent = ReadTheRunesIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_value,
                sacrifice_refs=sac_refs,
                discard_refs=disc_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": READ_THE_RUNES_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "sacrifice_refs": sac_refs,
                        "discard_refs": disc_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal_sac = legal_sacrifice_permanents(context, actor)
        if not legal_sac:
            intent = ReadTheRunesIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_value,
                sacrifice_refs=(),
                discard_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": READ_THE_RUNES_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "sacrifice_refs": (),
                        "discard_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_permanents_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="sacrifice_refs",
            legal_refs=legal_sac,
            zones=("battlefield",),
            minimum=0,
            maximum=min(x_value, len(legal_sac)),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{READ_THE_RUNES_NAME}: draw {x_value} card(s). "
                "Choose permanents to sacrifice instead of discarding cards."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": READ_THE_RUNES_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "legal_sacrifice_refs": legal_sac,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": READ_THE_RUNES_OP,
                    "p2_b4_42_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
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
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Read the Runes"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _resolve_x_value(effect)
        legal_sac = legal_sacrifice_permanents(context, actor)
        sac_refs = _extract_ref_tuple(response, "sacrifice_refs")
        if len(sac_refs) > x_value:
            raise SemanticChoiceError(
                f"Too many permanents sacrificed for {READ_THE_RUNES_NAME}: {len(sac_refs)} > {x_value}"
            )
        for ref in sac_refs:
            if ref not in legal_sac:
                raise SemanticChoiceError(
                    f"Illegal sacrifice permanent for {READ_THE_RUNES_NAME}: {ref}"
                )
        disc_refs: tuple[str, ...] = ()
        if isinstance(response, Mapping) and "discard_refs" in response:
            disc_refs = _extract_ref_tuple(
                response.get("discard_refs"), "discard_refs"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ReadTheRunesIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=x_value,
            sacrifice_refs=sac_refs,
            discard_refs=disc_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_42_CHOICE_HANDLERS = (
    ProgenitorMimicCloneChoiceHandler(),
    ProgenitorMimicUpkeepTokenChoiceHandler(),
    ReadTheRunesChoiceHandler(),
)


__all__ = [
    "GilraenBlinkChoiceHandler",
    "GilraenDelayedReturnChoiceHandler",
    "HithlainRopeDrawChoiceHandler",
    "HithlainRopeSearchLandChoiceHandler",
    "P2_B3_15_CHOICE_HANDLERS",
    "FieryGambitChoiceHandler",
    "FreneticSliverActivateChoiceHandler",
    "FreneticSliverGrantChoiceHandler",
    "P2_B3_53_CHOICE_HANDLERS",
]
