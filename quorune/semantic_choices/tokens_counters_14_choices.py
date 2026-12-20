"""Consolidated P2 Stage B choices module: tokens_counters_14_choices.

Bundles: p2_b1_18_choices, p2_b2_28_choices, p2_b2_49_choices, p2_b2_53_choices, p2_b4_04_choices, p2_b5_43_choices, p2_b6_51_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_03_runtime import (
    BOLTBENDER_HANDLER_ID,
    BOLTBENDER_OP,
    BOLTBENDER_RUNTIME_DEPS,
)
from ..stack_target_change_model import (
    OPTIONAL_STACK_TARGET_CHANGE_FIELD,
    REPRESENTED_STACK_TARGET_CHANGE_KINDS,
)
from .model import (
    AutoContinue,
    ReferenceSetChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.tokens_counters_06_runtime import (
    CAVES_CH23_HANDLER_ID,
    CAVES_CH23_OP,
    CAVES_CH23_RUNTIME_DEPS,
    CAVES_NAME,
    CavesOfAndrozaniCh23Intent,
    ELEVENTH_HOUR_CH3_HANDLER_ID,
    ELEVENTH_HOUR_CH3_OP,
    ELEVENTH_HOUR_CH3_RUNTIME_DEPS,
    ELEVENTH_HOUR_NAME,
    EleventhHourCh3Intent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
    ScalarChoice,
)
from ..semantic_runtime.tokens_counters_veronica_rose_runtime import (
    VERONICA_ATTACK_DEPS,
    VERONICA_ATTACK_HANDLER_ID,
    VERONICA_ATTACK_OP,
    VERONICA_NAME,
    VeronicaAttackLootIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_12_runtime import (
    SENTRY_BOT_COMBAT_DEPS,
    SENTRY_BOT_COMBAT_HANDLER_ID,
    SENTRY_BOT_COMBAT_OP,
    SENTRY_BOT_ENERGY_COST,
    SENTRY_BOT_NAME,
    SIERRA_FOOD_SAC_DEPS,
    SIERRA_FOOD_SAC_HANDLER_ID,
    SIERRA_FOOD_SAC_OP,
    SIERRA_NAME,
    SentryBotCombatEnergyIntent,
    SierraFoodSacrificePumpIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_01_runtime import (
    PRIEST_OF_THE_BLESSED_GRAF_CAPABILITY,
    PRIEST_OF_THE_BLESSED_GRAF_HANDLER_ID,
    PRIEST_OF_THE_BLESSED_GRAF_NAME,
    PRIEST_OF_THE_BLESSED_GRAF_OP,
    PROMISE_OF_BUNREI_CAPABILITY,
    PROMISE_OF_BUNREI_HANDLER_ID,
    PROMISE_OF_BUNREI_NAME,
    PROMISE_OF_BUNREI_OP,
    PriestOfTheBlessedGrafIntent,
    PromiseOfBunreiIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from ..semantic_runtime.tokens_counters_waterbending_sold_runtime import (
    SOLD_OUT_CAPABILITY,
    SOLD_OUT_HANDLER_ID,
    SOLD_OUT_NAME,
    SOLD_OUT_OP,
    WATERBENDING_LESSON_CAPABILITY,
    WATERBENDING_LESSON_DRAW_COUNT,
    WATERBENDING_LESSON_HANDLER_ID,
    WATERBENDING_LESSON_NAME,
    WATERBENDING_LESSON_OP,
    WATERBENDING_LESSON_WATERBEND_COST,
    SoldOutIntent,
    WaterbendingLessonIntent,
    _current_turn_sequence,
    legal_hand_card_refs,
    legal_sold_out_targets,
    legal_waterbend_candidates,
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
from ..semantic_runtime.tokens_counters_04_runtime import (
    MASTODON_CAPABILITY,
    MASTODON_ENTER_WITH_COUNTER,
    MASTODON_ENTER_WITHOUT_COUNTER,
    MASTODON_HANDLER_ID,
    MASTODON_NAME,
    MASTODON_OP,
    SLAGWURM_CAPABILITY,
    SLAGWURM_HANDLER_ID,
    SLAGWURM_NAME,
    SLAGWURM_OP,
    EngulfingSlagwurmIntent,
    FrontierMastodonIntent,
    controller_has_ferocious,
    legal_slagwurm_combat_creatures,
)


# === p2_b1_18_choices ===
def _eligible_other_targeted_stack_refs(query: Any, exclude_ref: str) -> tuple[str, ...]:
    refs = [
        row.ref
        for row in query.stack_rows
        if row.ref != exclude_ref
        and row.kind in REPRESENTED_STACK_TARGET_CHANGE_KINDS
        and bool(row.targets)
    ]
    return tuple(sorted(set(refs)))


@dataclass(frozen=True, slots=True)
class BoltbenderRetargetChoiceHandler:
    operation: str = BOLTBENDER_OP
    handler_id: str = BOLTBENDER_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.5", "115.7", "603.2", "702.168", "708.8")
    capability_dependencies: tuple[str, ...] = BOLTBENDER_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_18_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("retarget_stack_item (optional_stack_target_change=1)",)
    replay_fixture: str = "boltbender"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_09",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Boltbender retarget effect is malformed")
        candidates = _eligible_other_targeted_stack_refs(context.query, context.stack_ref)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other targeted spells or abilities on the stack.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may choose new targets for any number of other spells and/or abilities.",
                choice=ReferenceSetChoice(
                    "stack_refs",
                    candidates,
                    minimum=0,
                    maximum=len(candidates),
                    distinct=True,
                ),
                public_context=FrozenMap({"source_stack": context.stack_ref}),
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
            or not isinstance(candidates, (tuple, list))
        ):
            raise SemanticChoiceError("Boltbender continuation is invalid")
        candidate_set = {str(ref) for ref in candidates}
        selected = response.get("stack_refs", ())
        if not isinstance(selected, (list, tuple)):
            raise SemanticChoiceError("Selected stack items must be a sequence of stack refs")
        seen: set[str] = set()
        retarget_effects: list[FrozenMap] = []
        for ref in selected:
            if type(ref) is not str or not ref:
                raise SemanticChoiceError("Every selected stack item must be a nonempty ref string")
            if ref == continuation.stack_ref:
                raise SemanticChoiceError("Boltbender cannot choose its own resolving ability")
            if ref in seen:
                raise SemanticChoiceError(f"Duplicate stack item {ref!r}")
            seen.add(ref)
            if ref not in candidate_set:
                raise SemanticChoiceError(f"Stack item {ref!r} is not an eligible targeted spell or ability")
            row = query.stack_object(ref, exclude_ref=continuation.stack_ref)
            if row is None or not row.targets:
                continue
            retarget_effects.append(
                FrozenMap({
                    "op": "retarget_stack_item",
                    "stack": ref,
                    OPTIONAL_STACK_TARGET_CHANGE_FIELD: 1,
                })
            )
        if not retarget_effects:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(prepend_effects=tuple(retarget_effects))


# === p2_b2_28_choices ===
def _reason_from_continuation(continuation: Any, default: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None) if frame is not None else None
    return str(label or default)


@dataclass(frozen=True, slots=True)
class CavesOfAndrozaniCh23ChoiceHandler:
    operation: str = CAVES_CH23_OP
    handler_id: str = CAVES_CH23_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1", "608.2c", "714.2")
    capability_dependencies: tuple[str, ...] = CAVES_CH23_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_28_version",
        "player",
        "_source_ref",
        "_queue",
        "_index",
        "_additions",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("CavesOfAndrozaniCh23Intent -> prepare/commit_counter_placements",)
    replay_fixture: str = "the-caves-of-androzani-ch23"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_41",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("The Caves of Androzani ch23 effect is malformed")
        queue = list(thaw_value(effect.get("_queue") or ()))
        index = effect.get("_index", 0)
        if type(index) is not int or index < 0:
            raise SemanticChoiceError("The Caves of Androzani ch23 index is invalid")
        if not queue or index >= len(queue):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No non-Saga permanents with counters to choose from.",
                ),
            )
        entry = queue[index]
        kinds = [str(k) for k in entry.get("kinds", ())]
        if not kinds:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No counters remain on this permanent.",
                ),
            )
        legal_values = tuple([f"add:{k}" for k in kinds] + ["decline"])
        name = str(entry.get("name") or entry.get("ref") or "permanent")
        ref = str(entry.get("ref") or "")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CAVES_NAME}: Choose a counter on {name} ({ref}) to add "
                    "an additional counter of that kind, or decline."
                ),
                choice=ScalarChoice(
                    field_name="value",
                    legal_values=legal_values,
                ),
                public_context=FrozenMap({
                    "permanent_ref": ref,
                    "permanent_name": name,
                    "index": index,
                    "total": len(queue),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_queue": queue,
                "_index": index,
                "_additions": list(thaw_value(effect.get("_additions") or ())),
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = effect.get("player")
        queue = list(thaw_value(effect.get("_queue") or ()))
        index = int(effect.get("_index", 0))
        additions = list(thaw_value(effect.get("_additions") or ()))
        if type(player) is not str or not (0 <= index < len(queue)):
            raise SemanticChoiceError("The Caves of Androzani ch23 continuation is invalid")
        entry = queue[index]
        kinds = {str(k) for k in entry.get("kinds", ())}
        legal_values = {f"add:{k}" for k in kinds} | {"decline"}
        value = response.get("value")
        if type(value) is not str or value not in legal_values:
            raise SemanticChoiceError(f"Choice {value!r} is not legal for {CAVES_NAME}")
        if value.startswith("add:"):
            counter_name = value[4:]
            additions.append([str(entry["ref"]), str(entry["lid"]), counter_name])
        next_index = index + 1
        if next_index < len(queue):
            next_effect = FrozenMap({
                "op": CAVES_CH23_OP,
                "p2_b2_28_version": effect.get("p2_b2_28_version", 1),
                "player": player,
                "_source_ref": str(effect.get("_source_ref") or continuation.stack_ref),
                "_queue": queue,
                "_index": next_index,
                "_additions": additions,
            })
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))
        intent = CavesOfAndrozaniCh23Intent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_ref=str(effect.get("_source_ref") or continuation.stack_ref),
            additions=tuple((str(r), str(lid), str(c)) for r, lid, c in additions),
            reason=_reason_from_continuation(continuation, CAVES_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class EleventhHourCh3ChoiceHandler:
    operation: str = ELEVENTH_HOUR_CH3_OP
    handler_id: str = ELEVENTH_HOUR_CH3_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.1", "608.2c", "707.2", "707.9b", "714.2")
    capability_dependencies: tuple[str, ...] = ELEVENTH_HOUR_CH3_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_28_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("EleventhHourCh3Intent -> create_tokens(copy_of, Prisoner Zero)",)
    replay_fixture: str = "the-eleventh-hour-ch3"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_41",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("The Eleventh Hour ch3 effect is malformed")
        legal_refs = tuple(sorted(candidates.keys()))
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No legal target creature on the battlefield to copy.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ELEVENTH_HOUR_NAME}: Target a creature to copy as a "
                    "legendary Alien named Prisoner Zero."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_candidates": FrozenMap(dict(candidates)),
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
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("The Eleventh Hour ch3 continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target creature")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal target for {ELEVENTH_HOUR_NAME}")
        expected_lid = str(candidates[ref])
        intent = EleventhHourCh3Intent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_lid,
            reason=_reason_from_continuation(continuation, ELEVENTH_HOUR_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_28_CHOICE_HANDLERS: tuple[Any, ...] = (
    CavesOfAndrozaniCh23ChoiceHandler(),
    EleventhHourCh3ChoiceHandler(),
)


# === p2_b2_49_choices ===
def _legal_hand_rows(query: Any, controller: str) -> list[Any]:
    rows = query.objects(zones=("hand",), controller=controller)
    return sorted(rows, key=lambda r: r.ref)


def _build_intent(effect: Mapping[str, Any], card_ref: str | None) -> VeronicaAttackLootIntent:
    return VeronicaAttackLootIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        card_ref=card_ref,
        reason=VERONICA_NAME,
    )


@dataclass(frozen=True, slots=True)
class VeronicaAttackLootChoiceHandler:
    requires_round_responder: bool = False
    operation: str = VERONICA_ATTACK_OP
    handler_id: str = VERONICA_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1a", "508.2a", "603.2", "608.2c", "701.8a", "701.9a")
    capability_dependencies: tuple[str, ...] = VERONICA_ATTACK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_49_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("VeronicaAttackLootIntent",)
    replay_fixture: str = "veronica-dissident-scribe-attack-loot"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_58",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only Veronica's controller chooses whether to discard a card")

        continuation = FrozenMap({
            "p2_b2_49_version": 1,
            "controller": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
        })

        hand_rows = _legal_hand_rows(context.query, controller)
        if not hand_rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(_build_intent(effect, None),),
                auto_continue=AutoContinue(reason="No cards in hand to discard"),
            )

        legal_refs = tuple(row.ref for row in hand_rows)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may discard a card. If you do, draw a card.",
                choice=ObjectChoice(
                    field_name="card",
                    legal_refs=legal_refs,
                    zones=("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(self, response: Any, continuation: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        controller = str(continuation["controller"])
        if context.actor != controller:
            raise SemanticChoiceError("Only Veronica's controller may respond to this discard choice")
        selected = tuple(str(r) for r in (getattr(response, "selected_refs", ()) or ()))
        if not selected:
            return SemanticChoiceCompletion(intents=(_build_intent(continuation, None),))
        if len(selected) != 1:
            raise SemanticChoiceError("Veronica allows discarding at most one card")
        legal_refs = {row.ref for row in _legal_hand_rows(context.query, controller)}
        chosen = selected[0]
        if chosen not in legal_refs:
            raise SemanticChoiceError(f"Card {chosen!r} is not in {controller}'s hand")
        return SemanticChoiceCompletion(intents=(_build_intent(continuation, chosen),))


P2_B2_49_CHOICE_HANDLERS = (
    VeronicaAttackLootChoiceHandler(),
)


# === p2_b2_53_choices ===
@dataclass(frozen=True, slots=True)
class SierraFoodSacrificeTargetChoiceHandler:
    operation: str = SIERRA_FOOD_SAC_OP
    handler_id: str = SIERRA_FOOD_SAC_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.10b", "608.2b", "608.2h", "611.2", "613.4c")
    capability_dependencies: tuple[str, ...] = SIERRA_FOOD_SAC_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_53_version",
        "player",
        "_stack_ref",
        "_source_object_id",
        "_source_ref",
        "_expected_logical_object_id",
        "_lki_quest_counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("SierraFoodSacrificePumpIntent",)
    replay_fixture: str = "sierra-nukas-biggest-fan"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_60",)

    def _legal_creature_refs(self, query: Any, controller: str) -> tuple[str, ...]:
        refs: list[str] = []
        for row in query.battlefield_objects(controller=controller):
            types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
            if "creature" in types and not getattr(row, "phased_out", False):
                refs.append(row.ref)
        refs.sort()
        return tuple(refs)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Sierra Food sacrifice choice effect is malformed")
        legal_refs = self._legal_creature_refs(context.query, player)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No legal creature you control on the battlefield for Sierra.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Choose a creature you control to get +X/+X until end of turn "
                    f"({SIERRA_NAME})."
                ),
                choice=ScalarChoice("target_ref", legal_values=legal_refs),
                public_context=FrozenMap({
                    "source_ref": str(effect.get("_source_ref") or ""),
                    "lki_quest_counters": int(effect.get("_lki_quest_counters") or 0),
                }),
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
        source_object_id = str(effect.get("_source_object_id") or "")
        expected_logical = str(effect.get("_expected_logical_object_id") or "")
        lki_quest = int(effect.get("_lki_quest_counters") or 0)
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Sierra Food sacrifice continuation is invalid")
        chosen_ref = response.get("target_ref")
        if type(chosen_ref) is not str or not chosen_ref:
            raise SemanticChoiceError("Sierra Food sacrifice target_ref must be a nonempty string")
        row = query.object(chosen_ref, zones=("battlefield",))
        if row is None or getattr(row, "controller", None) != player:
            raise SemanticChoiceError(f"Target {chosen_ref!r} is not a creature you control")
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            raise SemanticChoiceError(f"Target {chosen_ref!r} is not a creature")
        intent = SierraFoodSacrificePumpIntent(
            actor=player,
            stack_ref=stack_ref,
            source_object_id=source_object_id,
            expected_logical_object_id=expected_logical,
            target_object_id=row.object_id,
            target_card_ref=row.ref,
            target_logical_object_id=row.logical_object_id,
            lki_quest_counters=max(0, lki_quest),
            reason=f"{SIERRA_NAME} — Food sacrifice pump",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class SentryBotCombatEnergyChoiceHandler:
    operation: str = SENTRY_BOT_COMBAT_OP
    handler_id: str = SENTRY_BOT_COMBAT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.14", "118.12", "122.1a", "507.1", "603.5")
    capability_dependencies: tuple[str, ...] = SENTRY_BOT_COMBAT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_53_version",
        "player",
        "_stack_ref",
        "_source_object_id",
        "_source_ref",
        "_current_energy",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("SentryBotCombatEnergyIntent",)
    replay_fixture: str = "sentry-bot"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_60",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Sentry Bot combat energy choice effect is malformed")
        energy = int(effect.get("_current_energy") or 0)
        # Ruling 66169: you can't pay more energy counters than you have.
        if energy < SENTRY_BOT_ENERGY_COST:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=(
                        f"Insufficient energy ({energy} < {SENTRY_BOT_ENERGY_COST}) "
                        f"for {SENTRY_BOT_NAME}."
                    ),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Pay {{E}}{{E}}{{E}} to put a +1/+1 counter on each creature "
                    f"you control? ({SENTRY_BOT_NAME})"
                ),
                choice=ScalarChoice("decision", legal_values=("pay", "decline")),
                public_context=FrozenMap({
                    "source_ref": str(effect.get("_source_ref") or ""),
                    "energy_cost": SENTRY_BOT_ENERGY_COST,
                }),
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
        source_ref = str(effect.get("_source_ref") or "")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Sentry Bot combat energy continuation is invalid")
        decision = response.get("decision")
        if decision not in ("pay", "decline"):
            raise SemanticChoiceError(
                f"Decision {decision!r} must be 'pay' or 'decline'"
            )
        intent = SentryBotCombatEnergyIntent(
            actor=player,
            stack_ref=stack_ref,
            source_ref=source_ref,
            pay=(decision == "pay"),
            reason=f"{SENTRY_BOT_NAME} — beginning of combat energy payment",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_53_CHOICE_HANDLERS: tuple[Any, ...] = (
    SierraFoodSacrificeTargetChoiceHandler(),
    SentryBotCombatEnergyChoiceHandler(),
)


# === p2_b4_04_choices ===
@dataclass(frozen=True, slots=True)
class PriestOfTheBlessedGrafChoiceHandler:
    operation: str = PRIEST_OF_THE_BLESSED_GRAF_OP
    handler_id: str = PRIEST_OF_THE_BLESSED_GRAF_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.end_step_opponent_land_count_tokens"
    rule_references: tuple[str, ...] = ("513.1", "603.1", "111.1")
    capability_dependencies: tuple[str, ...] = (
        PRIEST_OF_THE_BLESSED_GRAF_CAPABILITY,
        "token.creation.fixed_definition",
        "trigger.placement.apnap",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_04_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "tokens")
    replay_fixture: str = "priest-of-the-blessed-graf"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_124",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_04_version") != 1:
            raise SemanticChoiceError(
                "Priest of the Blessed Graf effect version is invalid"
            )
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(
                "Priest of the Blessed Graf requires a valid actor"
            )
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = PriestOfTheBlessedGrafIntent(
            actor=actor,
            source_ref=source_ref,
            reason=PRIEST_OF_THE_BLESSED_GRAF_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{PRIEST_OF_THE_BLESSED_GRAF_NAME}: create Spirit tokens per opponent with more lands",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError(
            "Priest of the Blessed Graf does not pause for a player choice"
        )


@dataclass(frozen=True, slots=True)
class PromiseOfBunreiChoiceHandler:
    operation: str = PROMISE_OF_BUNREI_OP
    handler_id: str = PROMISE_OF_BUNREI_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.dies_sacrifice_create_tokens"
    rule_references: tuple[str, ...] = ("603.1", "701.17", "111.1")
    capability_dependencies: tuple[str, ...] = (
        PROMISE_OF_BUNREI_CAPABILITY,
        "token.creation.fixed_definition",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_04_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "tokens")
    replay_fixture: str = "promise-of-bunrei"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_124",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_04_version") != 1:
            raise SemanticChoiceError("Promise of Bunrei effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Promise of Bunrei requires a valid actor")
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = PromiseOfBunreiIntent(
            actor=actor,
            source_ref=source_ref,
            reason=PROMISE_OF_BUNREI_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{PROMISE_OF_BUNREI_NAME}: sacrifice source and create four Spirit tokens",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError(
            "Promise of Bunrei does not pause for a player choice"
        )


P2_B4_04_CHOICE_HANDLERS = (
    PriestOfTheBlessedGrafChoiceHandler(),
    PromiseOfBunreiChoiceHandler(),
)


# === p2_b5_43_choices ===
# ---------------------------------------------------------------------------
# 1. Waterbending Lesson (draw 3, then discard unless waterbend {2})
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WaterbendingLessonChoiceHandler:
    operation: str = WATERBENDING_LESSON_OP
    handler_id: str = WATERBENDING_LESSON_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.draw_discard_unless_waterbend"
    rule_references: tuple[str, ...] = ("121.1", "701.8", "701.67")
    capability_dependencies: tuple[str, ...] = (WATERBENDING_LESSON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_43_version",
        "_actor",
        "_source_ref",
        "draw_count",
        "waterbend_cost",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.zones.battlefield",
    )
    replay_fixture: str = "waterbending_lesson_draw_waterbend"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_43_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_43_version for {WATERBENDING_LESSON_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        draw_count = int(effect.get("draw_count", WATERBENDING_LESSON_DRAW_COUNT))
        waterbend_cost = int(effect.get("waterbend_cost", WATERBENDING_LESSON_WATERBEND_COST))
        raw_wb = effect.get("legal_waterbend_refs")
        if raw_wb is not None:
            legal_wb = tuple(str(r) for r in raw_wb if r)
        else:
            legal_wb = legal_waterbend_candidates(context, actor)
        raw_discard = effect.get("legal_discard_refs")
        if raw_discard is not None:
            legal_discard = tuple(str(r) for r in raw_discard if r)
        else:
            legal_discard = legal_hand_card_refs(context, actor)

        continuation = FrozenMap(
            {
                "op": WATERBENDING_LESSON_OP,
                "p2_b5_43_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "draw_count": draw_count,
                "waterbend_cost": waterbend_cost,
            }
        )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose whether to waterbend {{{waterbend_cost}}} or discard a card "
                f"for {WATERBENDING_LESSON_NAME} (after drawing {draw_count})."
            ),
            choice=ScalarChoice(
                field_name="action",
                legal_values=("discard", "waterbend"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WATERBENDING_LESSON_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "draw_count": draw_count,
                    "waterbend_cost": waterbend_cost,
                    "legal_waterbend_refs": legal_wb,
                    "legal_discard_refs": legal_discard,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_43_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_43_version for {WATERBENDING_LESSON_NAME}"
            )
        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{WATERBENDING_LESSON_NAME}: expected mapping response, got {type(response).__name__}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        draw_count = int(effect.get("draw_count", WATERBENDING_LESSON_DRAW_COUNT))
        waterbend_cost = int(effect.get("waterbend_cost", WATERBENDING_LESSON_WATERBEND_COST))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        action = str(response.get("action") or "").strip().lower()
        if action not in ("discard", "waterbend"):
            raise SemanticChoiceError(
                f"{WATERBENDING_LESSON_NAME}: action must be 'discard' or 'waterbend', got {action!r}"
            )

        if action == "waterbend":
            raw_refs = response.get("waterbend_refs") or ()
            if not isinstance(raw_refs, (list, tuple)):
                raise SemanticChoiceError(
                    f"{WATERBENDING_LESSON_NAME}: waterbend_refs must be a list or tuple"
                )
            waterbend_refs = tuple(str(r) for r in raw_refs if r)
            if len(waterbend_refs) != len(set(waterbend_refs)):
                raise SemanticChoiceError(
                    f"{WATERBENDING_LESSON_NAME}: waterbend_refs must be distinct"
                )
            if len(waterbend_refs) > waterbend_cost:
                raise SemanticChoiceError(
                    f"{WATERBENDING_LESSON_NAME}: cannot tap more than {waterbend_cost} objects to waterbend"
                )
            legal_wb = set(
                effect.get("legal_waterbend_refs")
                if effect.get("legal_waterbend_refs") is not None
                else legal_waterbend_candidates(context, actor)
            )
            for ref in waterbend_refs:
                if ref not in legal_wb:
                    raise SemanticChoiceError(
                        f"{WATERBENDING_LESSON_NAME}: illegal waterbend object {ref!r}"
                    )
            remaining = max(0, waterbend_cost - len(waterbend_refs))
            raw_mana = response.get("mana_paid")
            if raw_mana is None:
                mana_paid = remaining
            else:
                if isinstance(raw_mana, bool) or not isinstance(raw_mana, int) or raw_mana < 0:
                    raise SemanticChoiceError(
                        f"{WATERBENDING_LESSON_NAME}: mana_paid must be a non-negative integer"
                    )
                if raw_mana < remaining:
                    raise SemanticChoiceError(
                        f"{WATERBENDING_LESSON_NAME}: insufficient mana_paid ({raw_mana} < {remaining})"
                    )
                mana_paid = raw_mana

            intent = WaterbendingLessonIntent(
                actor=actor,
                source_ref=source_ref,
                draw_count=draw_count,
                waterbend_cost=waterbend_cost,
                waterbend=True,
                waterbend_refs=waterbend_refs,
                mana_paid=mana_paid,
                discard_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        discard_ref = str(response.get("discard_ref") or "")
        intent = WaterbendingLessonIntent(
            actor=actor,
            source_ref=source_ref,
            draw_count=draw_count,
            waterbend_cost=waterbend_cost,
            waterbend=False,
            waterbend_refs=(),
            mana_paid=0,
            discard_ref=discard_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Sold Out (exile target creature; if dealt damage this turn, Clue token)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SoldOutChoiceHandler:
    operation: str = SOLD_OUT_OP
    handler_id: str = SOLD_OUT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_creature_conditional_clue"
    rule_references: tuple[str, ...] = ("111.10f", "400.7", "406.2", "608.2b", "701.10")
    capability_dependencies: tuple[str, ...] = (SOLD_OUT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_43_version",
        "_actor",
        "_source_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "sold_out_exile_conditional_clue"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_43_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_43_version for {SOLD_OUT_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_targets = effect.get("legal_target_refs")
        if raw_targets is not None:
            legal_targets = tuple(str(r) for r in raw_targets if r)
        else:
            legal_targets = legal_sold_out_targets(context)

        continuation = FrozenMap(
            {
                "op": SOLD_OUT_OP,
                "p2_b5_43_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )

        if not legal_targets:
            intent = SoldOutIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature to exile ({SOLD_OUT_NAME}).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SOLD_OUT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_target_refs": legal_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_43_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_43_version for {SOLD_OUT_NAME}"
            )
        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{SOLD_OUT_NAME}: expected mapping response, got {type(response).__name__}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_targets = set(
            effect.get("legal_target_refs")
            if effect.get("legal_target_refs") is not None
            else legal_sold_out_targets(context)
        )

        target_ref = str(response.get("target_ref") or "")
        if not target_ref or target_ref not in legal_targets:
            raise SemanticChoiceError(
                f"{SOLD_OUT_NAME}: illegal creature target {target_ref!r}"
            )

        intent = SoldOutIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_43_CHOICE_HANDLERS: tuple[Any, ...] = (
    WaterbendingLessonChoiceHandler(),
    SoldOutChoiceHandler(),
)


# === p2_b6_51_choices ===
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
        f"Expected single value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class EngulfingSlagwurmChoiceHandler:
    handler_id: str = SLAGWURM_HANDLER_ID
    operation: str = SLAGWURM_OP
    capability: str = SLAGWURM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.3",
        "CR 509.1h",
        "CR 603.2",
        "CR 608.2h",
        "CR 701.7",
        "CR 702.12",
    )
    capability_dependencies: tuple[str, ...] = (SLAGWURM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        bound_ref = str(effect.get("combat_creature_ref") or "")
        if bound_ref:
            legal_refs: tuple[str, ...] = (bound_ref,)
        else:
            legal_refs = legal_slagwurm_combat_creatures(host_or_query, source_ref)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_combat_creature"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SLAGWURM_NAME}: Destroy that creature and gain life equal to its toughness.",
            choice=ObjectChoice(
                field_name="combat_creature_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SLAGWURM_NAME,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        combat_ref = _extract_single_ref(response, "combat_creature_ref")
        if combat_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal combat creature for {SLAGWURM_NAME}: {combat_ref!r}"
            )
        raw_lki = effect.get("lki_toughness")
        lki_toughness = (
            raw_lki
            if isinstance(raw_lki, int) and not isinstance(raw_lki, bool)
            else None
        )
        return SemanticChoiceCompletion(
            intents=(
                EngulfingSlagwurmIntent(
                    controller=controller,
                    source_ref=source_ref,
                    combat_creature_ref=combat_ref,
                    lki_toughness=lki_toughness,
                ),
            ),
        )


@dataclass(frozen=True)
class FrontierMastodonChoiceHandler:
    handler_id: str = MASTODON_HANDLER_ID
    operation: str = MASTODON_OP
    capability: str = MASTODON_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 613.4c",
        "CR 614.1c",
        "CR 614.12",
    )
    capability_dependencies: tuple[str, ...] = (MASTODON_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        ferocious_met = controller_has_ferocious(
            host_or_query, controller, exclude_ref=source_ref
        )
        legal_value = (
            MASTODON_ENTER_WITH_COUNTER
            if ferocious_met
            else MASTODON_ENTER_WITHOUT_COUNTER
        )
        request = SemanticChoiceRequest(
            prompt=f"{MASTODON_NAME}: Ferocious entry check.",
            choice=ScalarChoice(
                field_name="entry_mode",
                legal_values=(legal_value,),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASTODON_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "ferocious_met": ferocious_met,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        chosen = _extract_single_ref(response, "entry_mode")
        if chosen not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal entry mode for {MASTODON_NAME}: {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                FrontierMastodonIntent(
                    controller=controller,
                    source_ref=source_ref,
                    ferocious_met=(chosen == MASTODON_ENTER_WITH_COUNTER),
                ),
            ),
        )


P2_B6_51_CHOICE_HANDLERS = (
    EngulfingSlagwurmChoiceHandler(),
    FrontierMastodonChoiceHandler(),
)


__all__ = [
    "BoltbenderRetargetChoiceHandler",
    "CavesOfAndrozaniCh23ChoiceHandler",
    "EleventhHourCh3ChoiceHandler",
    "P2_B2_28_CHOICE_HANDLERS",
]
