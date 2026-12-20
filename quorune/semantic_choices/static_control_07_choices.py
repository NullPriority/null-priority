"""Consolidated P2 Stage B choices module: static_control_07_choices.

Bundles: p2_b3_31_choices, p2_b3_32_choices, p2_b4_02_choices, p2_b5_16_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_11_runtime import (
    SANWELL_EXILE_COUNT,
    SANWELL_NAME,
    SANWELL_TAP_EXILE_CAPABILITY,
    SANWELL_TAP_EXILE_HANDLER_ID,
    SANWELL_TAP_EXILE_OP,
    SanwellTapExileIntent,
    is_vehicle_or_artifact_creature_row,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.static_control_09_runtime import (
    ANRAKYR_CAPABILITY,
    ANRAKYR_HANDLER_ID,
    ANRAKYR_NAME,
    ANRAKYR_OP,
    AnrakyrCastArtifactIntent,
    CHAOS_MUTATION_CAPABILITY,
    CHAOS_MUTATION_HANDLER_ID,
    CHAOS_MUTATION_NAME,
    CHAOS_MUTATION_OP,
    ChaosMutationIntent,
    is_artifact_row,
)
from ..semantic_runtime.static_control_falkenrath_flood_runtime import (
    FALKENRATH_GORGER_CAPABILITY,
    FALKENRATH_GORGER_DISCARD_HANDLER_ID,
    FALKENRATH_GORGER_DISCARD_OP,
    FALKENRATH_GORGER_MADNESS_HANDLER_ID,
    FALKENRATH_GORGER_MADNESS_OP,
    FALKENRATH_GORGER_NAME,
    FLOOD_OF_TEARS_CAPABILITY,
    FLOOD_OF_TEARS_HANDLER_ID,
    FLOOD_OF_TEARS_NAME,
    FLOOD_OF_TEARS_OP,
    FLOOD_OF_TEARS_PUT_HANDLER_ID,
    FLOOD_OF_TEARS_PUT_OP,
    FalkenrathGorgerMadnessDiscardIntent,
    FalkenrathGorgerMadnessResolveIntent,
    FloodOfTearsBounceIntent,
    FloodOfTearsPutIntent,
    _card_by_ref,
    _get_rider_stat,
    eligible_madness_discard_refs,
    flood_of_tears_rider_key,
    granted_madness_cost,
    permanent_card_refs_in_hand,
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
from ..semantic_runtime.static_control_helicarrier_mister_runtime import (
    HELICARRIER_STRIKE_CAPABILITY,
    HELICARRIER_STRIKE_HANDLER_ID,
    HELICARRIER_STRIKE_NAME,
    HELICARRIER_STRIKE_OP,
    HELICARRIER_STRIKE_TEAMWORK_CAPABILITY,
    HELICARRIER_STRIKE_THRESHOLD,
    MISTER_HYDE_CAPABILITY,
    MISTER_HYDE_MODE_ADD,
    MISTER_HYDE_MODE_REMOVE_DRAW,
    MISTER_HYDE_MODES,
    MISTER_HYDE_NAME,
    MISTER_HYDE_REMOVE_HANDLER_ID,
    MISTER_HYDE_REMOVE_OP,
    MISTER_HYDE_UPKEEP_HANDLER_ID,
    MISTER_HYDE_UPKEEP_OP,
    HelicarrierStrikeIntent,
    MisterHydeUpkeepIntent,
    _current_turn_sequence,
    _positive_counter_types,
    legal_attacking_or_blocking_creatures,
    legal_creatures_with_counters,
)


# === p2_b3_31_choices ===
def _sanwell_candidates(query: Any, actor: str, exile_count: int) -> tuple[str, ...]:
    """Return eligible Vehicle or artifact creature refs from the top ``exile_count`` cards."""
    rows = list(query.objects(zones=("library",), owner=actor))
    if not rows:
        return ()
    top_rows = rows[-max(0, exile_count):] if exile_count > 0 else []
    candidates = [
        str(row.ref)
        for row in top_rows
        if is_vehicle_or_artifact_creature_row(row)
    ]
    return tuple(sorted(candidates))


@dataclass(frozen=True, slots=True)
class SanwellTapExileChoiceHandler:
    operation: str = SANWELL_TAP_EXILE_OP
    handler_id: str = SANWELL_TAP_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.exile_top_cast_optional"
    rule_references: tuple[str, ...] = ("406", "601.2", "603.2", "701.20")
    capability_dependencies: tuple[str, ...] = (SANWELL_TAP_EXILE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_31_version",
        "player",
        "_actor",
        "_exile_count",
        "_candidates",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = ("card_name", "exile_count")
    mutation_path: tuple[str, ...] = ("move_card", "stack_spell")
    replay_fixture: str = "sanwell-avenger-ace"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_91",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_31_version") != 1:
            raise SemanticChoiceError("Sanwell tap exile effect version is invalid")
        actor = effect.get("_actor") or effect.get("player")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Sanwell tap exile requires an actor")
        exile_count = int(effect.get("exile_count", SANWELL_EXILE_COUNT))
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or "")

        query = context.query if hasattr(context, "query") else context
        candidates = _sanwell_candidates(query, actor, exile_count)
        continuation = FrozenMap({
            "op": SANWELL_TAP_EXILE_OP,
            "p2_b3_31_version": 1,
            "player": actor,
            "_actor": actor,
            "_exile_count": exile_count,
            "_candidates": candidates,
            "_stack_ref": stack_ref,
        })

        if candidates:
            request = SemanticChoiceRequest(
                prompt=f"{SANWELL_NAME}: You may cast a Vehicle or artifact creature spell from among the exiled cards.",
                choice=ObjectChoice(
                    field_name="spell",
                    legal_refs=candidates,
                    zones=("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=continuation,
            )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=continuation,
            preparation_intents=(
                SanwellTapExileIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    chosen_ref=None,
                    exile_count=exile_count,
                    reason=SANWELL_NAME,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{SANWELL_NAME}: no eligible Vehicle or artifact creature among top {exile_count} cards.",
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
        exile_count = int(effect.get("_exile_count", SANWELL_EXILE_COUNT))
        stack_ref = str(effect.get("_stack_ref") or "")
        if (
            effect.get("p2_b3_31_version") != 1
            or type(actor) is not str
            or not actor
            or not isinstance(candidates, (list, tuple))
        ):
            raise SemanticChoiceError("Sanwell tap exile continuation is invalid")

        raw_selected = response.get("spell", ())
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) > 1:
            raise SemanticChoiceError("Choose at most one Vehicle or artifact creature spell to cast")

        chosen_ref: str | None = None
        if len(raw_selected) == 1:
            sel = raw_selected[0]
            if type(sel) is not str or sel not in candidates:
                raise SemanticChoiceError(f"Object {sel!r} is not an eligible Vehicle or artifact creature")
            chosen_ref = sel

        return SemanticChoiceCompletion(
            intents=(
                SanwellTapExileIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    chosen_ref=chosen_ref,
                    exile_count=exile_count,
                    reason=SANWELL_NAME,
                ),
            )
        )


P2_B3_31_CHOICE_HANDLERS: tuple[Any, ...] = (SanwellTapExileChoiceHandler(),)


# === p2_b3_32_choices ===
def _actor_life(query: Any, actor: str) -> int:
    life_fn = getattr(query, "life_total", None)
    if callable(life_fn):
        return int(life_fn(actor))
    player_life = getattr(query, "player_life", None)
    if isinstance(player_life, Mapping) and actor in player_life:
        return int(player_life[actor])
    life_map = getattr(query, "life", None)
    if isinstance(life_map, Mapping) and actor in life_map:
        return int(life_map[actor])
    state = getattr(query, "state", None)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and actor in players:
        return int(getattr(players[actor], "life", 0))
    return 0


def _row_mv(row: Any) -> int:
    mv = getattr(row, "mana_value", None)
    if isinstance(mv, int) and mv >= 0:
        return mv
    cmc = getattr(row, "cmc", None)
    if isinstance(cmc, (int, float)) and cmc >= 0:
        return int(cmc)
    return 0


def _eligible_artifact_candidates(
    query: Any,
    actor: str,
) -> tuple[tuple[str, ...], dict[str, tuple[str, str | None]]]:
    life = _actor_life(query, actor)
    rows = query.objects(zones=("hand", "graveyard"), owner=actor)
    candidates: list[str] = []
    meta: dict[str, tuple[str, str | None]] = {}
    for row in rows:
        zone = str(getattr(row, "zone", "") or "")
        owner = getattr(row, "owner", None)
        if zone not in ("hand", "graveyard") or owner != actor:
            continue
        if not is_artifact_row(row):
            continue
        mv = _row_mv(row)
        if mv > life:
            continue
        ref = str(row.ref)
        logical_id = getattr(row, "logical_object_id", None)
        candidates.append(ref)
        meta[ref] = (zone, str(logical_id) if logical_id is not None else None)
    candidates.sort()
    return tuple(candidates), meta


# ---------------------------------------------------------------------------
# 1. Anrakyr the Traveller
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnrakyrAttackChoiceHandler:
    operation: str = ANRAKYR_OP
    handler_id: str = ANRAKYR_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_cast_artifact_pay_life"
    rule_references: tuple[str, ...] = ("118.9", "119.4", "508.1", "601.2", "603.2")
    capability_dependencies: tuple[str, ...] = (ANRAKYR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_32_version",
        "_actor",
        "_stack_ref",
        "_source_ref",
        "_candidates",
        "_candidate_meta",
    )
    private_data: tuple[str, ...] = ("_candidates", "_candidate_meta")
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("commit_resolving_cast", "pay_life_cost")
    replay_fixture: str = "anrakyr-the-traveller"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_92",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_32_version") != 1:
            raise SemanticChoiceError("Anrakyr the Traveller effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or getattr(context, "stack_ref", None) or "anrakyr"
        source_ref = effect.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Anrakyr the Traveller requires a valid actor")

        candidates, meta = _eligible_artifact_candidates(context.query, actor)
        if not candidates:
            intent = AnrakyrCastArtifactIntent(
                actor=actor,
                stack_ref=str(stack_ref),
                card_ref=None,
                expected_logical_object_id=None,
                origin=None,
                source_ref=source_ref,
                reason=ANRAKYR_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=(
                        f"{ANRAKYR_NAME}: no eligible artifact card in hand or "
                        "graveyard with mana value at most current life total."
                    )
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_stack_ref": str(stack_ref),
                "_source_ref": source_ref,
                "_candidates": candidates,
                "_candidate_meta": FrozenMap(meta),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ANRAKYR_NAME}: You may cast an artifact spell from your "
                    "hand or graveyard by paying life equal to its mana value "
                    "rather than paying its mana cost."
                ),
                choice=ObjectChoice(
                    "artifact",
                    candidates,
                    ("hand", "graveyard"),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": ANRAKYR_NAME,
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
        stack_ref = effect.get("_stack_ref")
        source_ref = effect.get("_source_ref")
        candidates = effect.get("_candidates")
        meta = effect.get("_candidate_meta")
        if (
            effect.get("p2_b3_32_version") != 1
            or type(actor) is not str
            or not actor
            or type(stack_ref) is not str
            or not stack_ref
            or not isinstance(candidates, (list, tuple))
            or not isinstance(meta, Mapping)
        ):
            raise SemanticChoiceError("Anrakyr the Traveller continuation is invalid")

        raw_selected = response.get("artifact", ())
        if raw_selected is None:
            raw_selected = ()
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) > 1:
            raise SemanticChoiceError("Choose at most one artifact card to cast")

        if not raw_selected:
            return SemanticChoiceCompletion(
                intents=(
                    AnrakyrCastArtifactIntent(
                        actor=actor,
                        stack_ref=stack_ref,
                        card_ref=None,
                        expected_logical_object_id=None,
                        origin=None,
                        source_ref=source_ref,
                        reason=ANRAKYR_NAME,
                    ),
                )
            )

        selected = raw_selected[0]
        if type(selected) is not str or selected not in candidates:
            raise SemanticChoiceError(
                f"Object {selected!r} is not an eligible artifact card to cast"
            )
        entry = meta.get(selected)
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise SemanticChoiceError(f"Missing metadata for candidate {selected!r}")
        origin, logical_id = entry
        return SemanticChoiceCompletion(
            intents=(
                AnrakyrCastArtifactIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    card_ref=selected,
                    expected_logical_object_id=str(logical_id) if logical_id is not None else None,
                    origin=str(origin),
                    source_ref=source_ref,
                    reason=ANRAKYR_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Chaos Mutation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChaosMutationChoiceHandler:
    operation: str = CHAOS_MUTATION_OP
    handler_id: str = CHAOS_MUTATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_creatures_different_controllers_polymorph"
    rule_references: tuple[str, ...] = ("401.4", "608.2b", "701.10", "701.16")
    capability_dependencies: tuple[str, ...] = (CHAOS_MUTATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_32_version",
        "_actor",
        "_targets",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card", "library_reorder")
    replay_fixture: str = "chaos-mutation"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_92",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_32_version") != 1:
            raise SemanticChoiceError("Chaos Mutation effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Chaos Mutation requires a valid actor")

        raw_targets = effect.get("_targets") or ()
        parsed_targets: list[tuple[str, str | None]] = []
        for row in raw_targets:
            if isinstance(row, (list, tuple)) and len(row) == 2:
                parsed_targets.append(
                    (str(row[0]), str(row[1]) if row[1] is not None else None)
                )
            else:
                parsed_targets.append((str(row), None))

        intent = ChaosMutationIntent(
            actor=actor,
            targets=tuple(parsed_targets),
            source_object_id=effect.get("_source_object_id"),
            source_logical_object_id=effect.get("_source_logical_object_id"),
            reason=CHAOS_MUTATION_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{CHAOS_MUTATION_NAME}: exile target creatures controlled "
                    "by different players and polymorph each controller's library."
                )
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Chaos Mutation does not expect a completion response")


P2_B3_32_CHOICE_HANDLERS: tuple[Any, ...] = (
    AnrakyrAttackChoiceHandler(),
    ChaosMutationChoiceHandler(),
)


# === p2_b4_02_choices ===
def _extract_selected_ref(value: Mapping[str, Any]) -> str | None:
    refs = value.get("refs")
    if isinstance(refs, (list, tuple)):
        if len(refs) == 0:
            return None
        if len(refs) == 1 and isinstance(refs[0], str) and refs[0]:
            return refs[0]
        raise SemanticChoiceError("Choice must select at most one card ref")
    ref = value.get("ref")
    if ref is None:
        return None
    if isinstance(ref, str) and ref:
        return ref
    raise SemanticChoiceError("Choice ref must be a non-empty string or None")


def _extract_effect(continuation: Any) -> Mapping[str, Any]:
    if isinstance(continuation, Mapping):
        return continuation
    effect = getattr(continuation, "effect", None)
    if isinstance(effect, Mapping):
        return effect
    raise SemanticChoiceError("Choice continuation must be a mapping")


def _extract_actor(continuation: Any, effect: Mapping[str, Any], query: Any) -> str:
    actor = (
        getattr(continuation, "actor", None)
        or effect.get("_actor")
        or getattr(query, "actor", None)
    )
    if type(actor) is not str or not actor:
        raise SemanticChoiceError("Choice requires a valid actor")
    return actor


# ---------------------------------------------------------------------------
# 1. Falkenrath Gorger — discard Vampire creature card into exile
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FalkenrathGorgerDiscardChoiceHandler:
    operation: str = FALKENRATH_GORGER_DISCARD_OP
    handler_id: str = FALKENRATH_GORGER_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "static.grant_madness_discard"
    rule_references: tuple[str, ...] = ("702.35a", "604.1", "613.1f")
    capability_dependencies: tuple[str, ...] = (FALKENRATH_GORGER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_02_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "candidates")
    mutation_path: tuple[str, ...] = ("zone.exile",)
    replay_fixture: str = "falkenrath-gorger-discard"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_122",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_02_version") != 1:
            raise SemanticChoiceError("Falkenrath Gorger discard effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Falkenrath Gorger discard requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Falkenrath Gorger discard requires a valid source_ref")

        candidates = eligible_madness_discard_refs(context, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_eligible_vampire_in_hand"),
            )

        request = SemanticChoiceRequest(
            prompt=f"{FALKENRATH_GORGER_NAME}: Choose a Vampire creature card in your hand to discard into exile with madness.",
            choice=ObjectChoice(
                field_name="refs",
                legal_refs=candidates,
                zones=("hand",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FALKENRATH_GORGER_NAME,
                    "source_ref": source_ref,
                    "candidates": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _extract_effect(continuation)
        actor = _extract_actor(continuation, effect, query)
        source_ref = effect["_source_ref"]
        chosen_ref = _extract_selected_ref(response)
        if chosen_ref is None:
            raise SemanticChoiceError("Must choose a Vampire creature card to discard")
        card = _card_by_ref(query, chosen_ref)
        madness_cost = granted_madness_cost(query, card, actor)
        if card is None or madness_cost is None:
            raise SemanticChoiceError(
                f"Card {chosen_ref!r} does not have madness granted by {FALKENRATH_GORGER_NAME}"
            )
        intent = FalkenrathGorgerMadnessDiscardIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=chosen_ref,
        )
        follow_up = FrozenMap(
            {
                "op": FALKENRATH_GORGER_MADNESS_OP,
                "p2_b4_02_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_card_ref": chosen_ref,
                "_madness_cost": madness_cost,
            }
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(follow_up,),
        )


# ---------------------------------------------------------------------------
# 2. Falkenrath Gorger — cast exiled Vampire for madness cost or put in graveyard
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FalkenrathGorgerMadnessChoiceHandler:
    operation: str = FALKENRATH_GORGER_MADNESS_OP
    handler_id: str = FALKENRATH_GORGER_MADNESS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.madness_cast_or_graveyard"
    rule_references: tuple[str, ...] = ("702.35a",)
    capability_dependencies: tuple[str, ...] = (FALKENRATH_GORGER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_02_version",
        "_actor",
        "_source_ref",
        "_card_ref",
        "_madness_cost",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "card_ref",
        "madness_cost",
    )
    mutation_path: tuple[str, ...] = ("zone.stack", "zone.graveyard")
    replay_fixture: str = "falkenrath-gorger-madness-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_122",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_02_version") != 1:
            raise SemanticChoiceError("Falkenrath Gorger madness effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        card_ref = effect.get("_card_ref")
        madness_cost = effect.get("_madness_cost")
        if not all(isinstance(v, str) and v for v in (actor, source_ref, card_ref, madness_cost)):
            raise SemanticChoiceError("Falkenrath Gorger madness choice is missing required fields")

        request = SemanticChoiceRequest(
            prompt=f"{FALKENRATH_GORGER_NAME}: Cast {card_ref} for its madness cost ({madness_cost}) or put it into your graveyard?",
            choice=ScalarChoice(
                field_name="value",
                legal_values=("cast", "graveyard"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FALKENRATH_GORGER_NAME,
                    "source_ref": source_ref,
                    "card_ref": card_ref,
                    "madness_cost": madness_cost,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _extract_effect(continuation)
        actor = _extract_actor(continuation, effect, query)
        decision = response.get("value")
        if decision not in {"cast", "graveyard"}:
            raise SemanticChoiceError("Madness choice must be 'cast' or 'graveyard'")
        intent = FalkenrathGorgerMadnessResolveIntent(
            actor=actor,
            source_ref=effect["_source_ref"],
            card_ref=effect["_card_ref"],
            decision=str(decision),
            madness_cost=effect["_madness_cost"],
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. Flood of Tears — bounce all nonland permanents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FloodOfTearsChoiceHandler:
    operation: str = FLOOD_OF_TEARS_OP
    handler_id: str = FLOOD_OF_TEARS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.bounce_all_nonland"
    rule_references: tuple[str, ...] = ("608.2", "400.7", "111.7")
    capability_dependencies: tuple[str, ...] = (FLOOD_OF_TEARS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_02_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zone.hand",)
    replay_fixture: str = "flood-of-tears-bounce"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_122",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_02_version") != 1:
            raise SemanticChoiceError("Flood of Tears effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Flood of Tears requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Flood of Tears requires a valid source_ref")

        follow_up = FrozenMap(
            {
                "op": FLOOD_OF_TEARS_PUT_OP,
                "p2_b4_02_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(FloodOfTearsBounceIntent(actor=actor, source_ref=source_ref),),
            auto_continue=AutoContinue(
                reason="flood_of_tears_bounce_nonland_permanents",
                prepend_effects=(follow_up,),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("FloodOfTearsChoiceHandler auto-continues and has no completion")


# ---------------------------------------------------------------------------
# 4. Flood of Tears — optional put permanent card from hand onto battlefield
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FloodOfTearsPutChoiceHandler:
    operation: str = FLOOD_OF_TEARS_PUT_OP
    handler_id: str = FLOOD_OF_TEARS_PUT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.put_permanent_from_hand"
    rule_references: tuple[str, ...] = ("608.2", "400.7")
    capability_dependencies: tuple[str, ...] = (FLOOD_OF_TEARS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_02_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "candidates")
    mutation_path: tuple[str, ...] = ("zone.battlefield",)
    replay_fixture: str = "flood-of-tears-put"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_122",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_02_version") != 1:
            raise SemanticChoiceError("Flood of Tears put effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Flood of Tears put requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Flood of Tears put requires a valid source_ref")

        rider = _get_rider_stat(context, actor, flood_of_tears_rider_key(source_ref))
        if not isinstance(rider, Mapping) or not rider.get("qualifies_for_put"):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="fewer_than_four_nontoken_permanents_returned"),
            )

        candidates = permanent_card_refs_in_hand(context, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    FloodOfTearsPutIntent(
                        actor=actor,
                        source_ref=source_ref,
                        chosen_ref=None,
                    ),
                ),
                auto_continue=AutoContinue(reason="no_permanent_card_in_hand"),
            )

        request = SemanticChoiceRequest(
            prompt=f"{FLOOD_OF_TEARS_NAME}: You may put a permanent card from your hand onto the battlefield.",
            choice=ObjectChoice(
                field_name="refs",
                legal_refs=candidates,
                zones=("hand",),
                minimum=0,
                maximum=1,
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FLOOD_OF_TEARS_NAME,
                    "source_ref": source_ref,
                    "candidates": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _extract_effect(continuation)
        actor = _extract_actor(continuation, effect, query)
        chosen_ref = _extract_selected_ref(response)
        intent = FloodOfTearsPutIntent(
            actor=actor,
            source_ref=effect["_source_ref"],
            chosen_ref=chosen_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_02_CHOICE_HANDLERS: tuple[Any, ...] = (
    FalkenrathGorgerDiscardChoiceHandler(),
    FalkenrathGorgerMadnessChoiceHandler(),
    FloodOfTearsChoiceHandler(),
    FloodOfTearsPutChoiceHandler(),
)


# === p2_b5_16_choices ===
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
            "creature_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        val = response.strip()
        if val in MISTER_HYDE_MODES:
            return val
    if isinstance(response, Mapping):
        for key in ("mode", "choice", "value", "selected"):
            if key in response:
                val = str(response[key]).strip()
                if val in MISTER_HYDE_MODES:
                    return val
    raise SemanticChoiceError(f"Unsupported Mister Hyde mode response: {response!r}")


# ---------------------------------------------------------------------------
# 1. Helicarrier Strike — Teamwork 2 + combat damage to attacking/blocking creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HelicarrierStrikeChoiceHandler:
    operation: str = HELICARRIER_STRIKE_OP
    handler_id: str = HELICARRIER_STRIKE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_combat_damage"
    rule_references: tuple[str, ...] = ("115.1", "118.8", "120.3", "601.2b", "608.2b")
    capability_dependencies: tuple[str, ...] = (
        HELICARRIER_STRIKE_TEAMWORK_CAPABILITY,
        HELICARRIER_STRIKE_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_16_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "_used_teamwork",
        "_teamwork_threshold",
        "_tapped_refs",
    )
    replay_fixture: str = "helicarrier_strike_teamwork_damage"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {HELICARRIER_STRIKE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        used_teamwork = bool(effect.get("_used_teamwork", False))
        threshold = int(effect.get("_teamwork_threshold", HELICARRIER_STRIKE_THRESHOLD))
        tapped_refs = tuple(str(r) for r in (effect.get("_tapped_refs") or ()))
        turn_seq = _current_turn_sequence(context)

        candidates = legal_attacking_or_blocking_creatures(context)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_attacking_or_blocking_creature",
                    prepend_effects=(),
                ),
            )

        legal_refs = tuple(str(getattr(c, "ref", "")) for c in candidates)
        prebound_target = effect.get("target_ref")
        if isinstance(prebound_target, str) and prebound_target in legal_refs:
            intent = HelicarrierStrikeIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=prebound_target,
                used_teamwork=used_teamwork,
                teamwork_threshold=threshold,
                tapped_refs=tapped_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="prebound_combat_target",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{HELICARRIER_STRIKE_NAME}: choose target attacking or blocking creature"
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "actor": actor,
                    "source_ref": source_ref,
                    "used_teamwork": used_teamwork,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": HELICARRIER_STRIKE_OP,
                    "p2_b5_16_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "_used_teamwork": used_teamwork,
                    "_teamwork_threshold": threshold,
                    "_tapped_refs": tapped_refs,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {HELICARRIER_STRIKE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        used_teamwork = bool(effect.get("_used_teamwork", False))
        threshold = int(effect.get("_teamwork_threshold", HELICARRIER_STRIKE_THRESHOLD))
        tapped_refs = tuple(str(r) for r in (effect.get("_tapped_refs") or ()))
        turn_seq = _current_turn_sequence(context)

        target_ref = _extract_optional_ref(response, "target_ref")
        if not target_ref:
            raise SemanticChoiceError(
                f"{HELICARRIER_STRIKE_NAME}: target attacking or blocking creature is required"
            )
        legal_refs = {
            str(getattr(c, "ref", "")) for c in legal_attacking_or_blocking_creatures(context)
        }
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{HELICARRIER_STRIKE_NAME}: {target_ref!r} is not a legal attacking or blocking creature"
            )

        intent = HelicarrierStrikeIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            used_teamwork=used_teamwork,
            teamwork_threshold=threshold,
            tapped_refs=tapped_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Mister Hyde, Monster Within — Upkeep modal trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MisterHydeUpkeepChoiceHandler:
    operation: str = MISTER_HYDE_UPKEEP_OP
    handler_id: str = MISTER_HYDE_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_counter_or_draw"
    rule_references: tuple[str, ...] = ("122.1", "603.3", "700.2")
    capability_dependencies: tuple[str, ...] = (MISTER_HYDE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_16_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    replay_fixture: str = "mister_hyde_upkeep_modal"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {MISTER_HYDE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)

        prebound_mode = effect.get("mode")
        if prebound_mode == MISTER_HYDE_MODE_ADD:
            intent = MisterHydeUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                mode=MISTER_HYDE_MODE_ADD,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="prebound_mister_hyde_add_counter",
                    prepend_effects=(),
                ),
            )
        if prebound_mode == MISTER_HYDE_MODE_REMOVE_DRAW:
            creature_ref = effect.get("creature_ref")
            if isinstance(creature_ref, str) and creature_ref:
                intent = MisterHydeUpkeepIntent(
                    actor=actor,
                    source_ref=source_ref,
                    source_object_id=source_oid,
                    mode=MISTER_HYDE_MODE_REMOVE_DRAW,
                    creature_ref=creature_ref,
                    counter_type=(
                        str(effect["counter_type"])
                        if effect.get("counter_type")
                        else None
                    ),
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="prebound_mister_hyde_remove_counter",
                        prepend_effects=(),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="select_creature_for_counter_removal",
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": MISTER_HYDE_REMOVE_OP,
                                "p2_b5_16_version": 1,
                                "_actor": actor,
                                "_source_ref": source_ref,
                                "_source_object_id": source_oid,
                            }
                        ),
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{MISTER_HYDE_NAME}: choose one upkeep mode",
            choice=ScalarChoice(
                field_name="mode",
                value_type="str",
                legal_values=MISTER_HYDE_MODES,
            ),
            public_context=FrozenMap(
                {
                    "actor": actor,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MISTER_HYDE_UPKEEP_OP,
                    "p2_b5_16_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {MISTER_HYDE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)

        mode = _extract_mode(response)
        if mode == MISTER_HYDE_MODE_ADD:
            intent = MisterHydeUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                mode=MISTER_HYDE_MODE_ADD,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        # Mode == remove_counter_draw
        creature_ref = _extract_optional_ref(response, "creature_ref")
        if creature_ref:
            counter_type = None
            if isinstance(response, Mapping) and response.get("counter_type"):
                counter_type = str(response["counter_type"])
            intent = MisterHydeUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                mode=MISTER_HYDE_MODE_REMOVE_DRAW,
                creature_ref=creature_ref,
                counter_type=counter_type,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": MISTER_HYDE_REMOVE_OP,
                        "p2_b5_16_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                    }
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Mister Hyde follow-up: select creature to remove a counter from
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MisterHydeRemoveCounterChoiceHandler:
    operation: str = MISTER_HYDE_REMOVE_OP
    handler_id: str = MISTER_HYDE_REMOVE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.remove_counter_draw"
    rule_references: tuple[str, ...] = ("122.1", "608.2")
    capability_dependencies: tuple[str, ...] = (MISTER_HYDE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_16_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    replay_fixture: str = "mister_hyde_remove_counter_draw"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {MISTER_HYDE_NAME} (remove counter)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)

        candidates = legal_creatures_with_counters(context, actor)
        if not candidates:
            intent = MisterHydeUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                mode=MISTER_HYDE_MODE_REMOVE_DRAW,
                creature_ref=None,
                counter_type=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creature_with_counters",
                    prepend_effects=(),
                ),
            )

        legal_refs = tuple(str(getattr(c, "ref", "")) for c in candidates)
        request = SemanticChoiceRequest(
            prompt=f"{MISTER_HYDE_NAME}: choose a creature you control to remove a counter from",
            choice=ObjectChoice(
                field_name="creature_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "actor": actor,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MISTER_HYDE_REMOVE_OP,
                    "p2_b5_16_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {MISTER_HYDE_NAME} (remove counter)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)

        creature_ref = _extract_optional_ref(response, "creature_ref")
        if not creature_ref:
            raise SemanticChoiceError(
                f"{MISTER_HYDE_NAME}: creature with a counter is required"
            )
        candidates = {
            str(getattr(c, "ref", "")): c
            for c in legal_creatures_with_counters(context, actor)
        }
        creature = candidates.get(creature_ref)
        if creature is None:
            raise SemanticChoiceError(
                f"{MISTER_HYDE_NAME}: {creature_ref!r} is not a creature you control with a counter"
            )
        pos_types = _positive_counter_types(creature)
        counter_type = None
        if isinstance(response, Mapping) and response.get("counter_type"):
            requested = str(response["counter_type"])
            if requested not in pos_types:
                raise SemanticChoiceError(
                    f"{MISTER_HYDE_NAME}: {creature_ref!r} has no {requested!r} counter"
                )
            counter_type = requested
        else:
            counter_type = pos_types[0]

        intent = MisterHydeUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            mode=MISTER_HYDE_MODE_REMOVE_DRAW,
            creature_ref=creature_ref,
            counter_type=counter_type,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_16_CHOICE_HANDLERS = (
    HelicarrierStrikeChoiceHandler(),
    MisterHydeUpkeepChoiceHandler(),
    MisterHydeRemoveCounterChoiceHandler(),
)


__all__ = [
    "AnrakyrAttackChoiceHandler",
    "ChaosMutationChoiceHandler",
    "P2_B3_32_CHOICE_HANDLERS",
]
