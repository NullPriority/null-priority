"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-101``
(``p2-b3-41``).

1. ``JourneyToTheLostCityChoiceHandler`` — Exiles the top four cards of the
   controller's library linked to the enchantment, rolls a deterministic d20,
   and resolves:
   - 1–9: Optional ``ObjectChoice`` (min 0, max 1) to put a land card from
     among the newly exiled cards onto the battlefield (if any are lands).
   - 10–19: Auto-continues to create a 2/2 green Wolf creature token with a
     +1/+1 counter for each creature card among the newly exiled cards.
   - 20: Auto-continues to put all permanent cards exiled with this
     enchantment onto the battlefield, then sacrifice it.

2. ``PsionicRitualReplicateTriggerHandler`` — Auto-continues (or prompts for
   new targets if retargeted) to create spell copies of Psionic Ritual for
   each time the replicate cost (tap an untapped Horror you control) was paid.

3. ``PsionicRitualResolveChoiceHandler`` — Revalidates the targeted instant
   or sorcery card in a graveyard; if legal, offers ``ScalarChoice``
   (``"cast"`` or ``"decline"``) to cast a copy without paying its mana cost.

4. ``PsionicRitualExileSelfChoiceHandler`` — Auto-continues to exile Psionic
   Ritual on resolution (unless fizzled or a spell copy).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_41_runtime import (
    JOURNEY_CAPABILITY,
    JOURNEY_HANDLER_ID,
    JOURNEY_NAME,
    JOURNEY_UPKEEP_OP,
    JourneyToTheLostCityIntent,
    PSIONIC_RITUAL_EXILE_SELF_CAPABILITY,
    PSIONIC_RITUAL_EXILE_SELF_HANDLER_ID,
    PSIONIC_RITUAL_EXILE_SELF_OP,
    PSIONIC_RITUAL_NAME,
    PSIONIC_RITUAL_REPLICATE_CAPABILITY,
    PSIONIC_RITUAL_REPLICATE_HANDLER_ID,
    PSIONIC_RITUAL_REPLICATE_OP,
    PSIONIC_RITUAL_RESOLVE_CAPABILITY,
    PSIONIC_RITUAL_RESOLVE_HANDLER_ID,
    PSIONIC_RITUAL_RESOLVE_OP,
    PsionicRitualExileSelfIntent,
    PsionicRitualReplicateCopiesIntent,
    PsionicRitualResolveIntent,
    is_instant_or_sorcery_row,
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


def _extract_selected_refs(response: Mapping[str, Any], key: str) -> tuple[str, ...]:
    if key in response:
        raw = response[key]
    elif "selected" in response:
        raw = response["selected"]
    elif "value" in response:
        raw = response["value"]
    else:
        raw = ()
    if raw is None or raw == "":
        return ()
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if v)
    return ()


def _extract_scalar(response: Mapping[str, Any], key: str) -> str:
    if key in response:
        return str(response[key])
    if "value" in response:
        return str(response["value"])
    raise SemanticChoiceError(f"Missing scalar choice response for {key!r}")


# ---------------------------------------------------------------------------
# 1. Journey to the Lost City
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JourneyToTheLostCityChoiceHandler:
    operation: str = JOURNEY_UPKEEP_OP
    handler_id: str = JOURNEY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.d20_exile"
    rule_references: tuple[str, ...] = ("603.2", "607.1", "706.2")
    capability_dependencies: tuple[str, ...] = (JOURNEY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_41_version",
        "_actor",
        "_stack_ref",
        "_source_object_id",
        "_d20_roll",
        "_preview_land_refs",
    )
    private_data: tuple[str, ...] = ("_preview_land_refs",)
    projected_fields: tuple[str, ...] = ("card_name", "d20_roll", "outcome_band")
    mutation_path: tuple[str, ...] = ("move_card", "create_tokens", "counters", "sacrifice")
    replay_fixture: str = "journey-to-the-lost-city"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_101",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_41_version") != 1:
            raise SemanticChoiceError("Journey to the Lost City effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or (
            getattr(context.source, "stack_ref", None) if getattr(context, "source", None) is not None else None
        )
        source_oid = effect.get("_source_object_id")
        roll = effect.get("_d20_roll")
        if any(type(v) is not str or not v for v in (actor, stack_ref, source_oid)):
            raise SemanticChoiceError("Journey to the Lost City requires valid actor, stack_ref, and source_object_id")
        if type(roll) is not int or not (1 <= roll <= 20):
            raise SemanticChoiceError("Journey to the Lost City requires a valid d20 roll (1-20)")

        land_refs = tuple(str(r) for r in (effect.get("_preview_land_refs") or ()))
        if 1 <= roll <= 9 and land_refs:
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_stack_ref": stack_ref,
                    "_source_object_id": source_oid,
                    "_d20_roll": roll,
                    "_preview_land_refs": land_refs,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{JOURNEY_NAME} (rolled {roll}): You may put a land card "
                        "from among the exiled cards onto the battlefield."
                    ),
                    choice=ObjectChoice(
                        "land",
                        land_refs,
                        ("library",),
                        minimum=0,
                        maximum=1,
                        optional=True,
                        visibility="actor_private",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": JOURNEY_NAME,
                            "d20_roll": roll,
                            "outcome_band": "1-9",
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        outcome_band = "1-9" if roll <= 9 else ("10-19" if roll <= 19 else "20")
        intent = JourneyToTheLostCityIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=source_oid,
            d20_roll=roll,
            chosen_land_ref=None,
            reason=JOURNEY_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{JOURNEY_NAME}: rolled {roll} ({outcome_band}).",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        actor = str(continuation["_actor"])
        stack_ref = str(continuation["_stack_ref"])
        source_oid = str(continuation["_source_object_id"])
        roll = int(continuation["_d20_roll"])
        allowed = set(str(r) for r in (continuation.get("_preview_land_refs") or ()))

        selected = _extract_selected_refs(response, "land")
        if len(selected) > 1:
            raise SemanticChoiceError("Journey to the Lost City allows choosing at most one land card")
        chosen_land_ref: str | None = None
        if selected:
            if selected[0] not in allowed:
                raise SemanticChoiceError(f"Land choice {selected[0]!r} is not among the exiled land candidates")
            chosen_land_ref = selected[0]

        intent = JourneyToTheLostCityIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=source_oid,
            d20_roll=roll,
            chosen_land_ref=chosen_land_ref,
            reason=JOURNEY_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Psionic Ritual — Replicate trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PsionicRitualReplicateTriggerHandler:
    operation: str = PSIONIC_RITUAL_REPLICATE_OP
    handler_id: str = PSIONIC_RITUAL_REPLICATE_HANDLER_ID
    schema_version: int = 1
    family: str = "stack.copy"
    rule_references: tuple[str, ...] = ("115.7d", "702.56a", "702.56b", "707.10")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_REPLICATE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_41_version",
        "_actor",
        "_stack_ref",
        "copy_count",
        "original_targets",
        "subtype",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "copy_count")
    mutation_path: tuple[str, ...] = ("stack_copy",)
    replay_fixture: str = "psionic-ritual-replicate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_101",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_41_version") != 1:
            raise SemanticChoiceError("Psionic Ritual replicate effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or (
            getattr(context.source, "stack_ref", None) if getattr(context, "source", None) is not None else None
        )
        copy_count = effect.get("copy_count")
        original_targets = tuple(str(t) for t in (effect.get("original_targets") or ()))
        if any(type(v) is not str or not v for v in (actor, stack_ref)):
            raise SemanticChoiceError("Psionic Ritual replicate requires valid actor and stack_ref")
        if type(copy_count) is not int or copy_count < 1:
            raise SemanticChoiceError("Psionic Ritual replicate requires positive copy_count")

        chosen_raw = effect.get("chosen_targets")
        if isinstance(chosen_raw, (list, tuple)) and len(chosen_raw) == copy_count:
            chosen_targets = tuple(str(t) for t in chosen_raw)
        elif original_targets:
            chosen_targets = tuple(original_targets[0] for _ in range(copy_count))
        else:
            candidates = sorted(
                str(row.ref)
                for row in context.query.objects(zones=("graveyard",))
                if is_instant_or_sorcery_row(row)
            )
            if not candidates:
                raise SemanticChoiceError("Psionic Ritual replicate has no legal graveyard targets")
            chosen_targets = tuple(candidates[0] for _ in range(copy_count))

        intent = PsionicRitualReplicateCopiesIntent(
            actor=actor,
            stack_ref=stack_ref,
            copy_count=copy_count,
            chosen_targets=chosen_targets,
            reason=PSIONIC_RITUAL_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{PSIONIC_RITUAL_NAME}: create {copy_count} replicate copy(ies).",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        return SemanticChoiceCompletion(intents=())


# ---------------------------------------------------------------------------
# 3. Psionic Ritual — Resolve (exile target instant/sorcery & optionally cast copy)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PsionicRitualResolveChoiceHandler:
    operation: str = PSIONIC_RITUAL_RESOLVE_OP
    handler_id: str = PSIONIC_RITUAL_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_gy_copy_cast_free"
    rule_references: tuple[str, ...] = ("406.3", "608.2b", "707.12")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_41_version",
        "_actor",
        "_stack_ref",
        "_target_ref",
        "_expected_target_logical_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "target_ref")
    mutation_path: tuple[str, ...] = ("move_card", "stack_copy")
    replay_fixture: str = "psionic-ritual-resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_101",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_41_version") != 1:
            raise SemanticChoiceError("Psionic Ritual resolve effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or (
            getattr(context.source, "stack_ref", None) if getattr(context, "source", None) is not None else None
        )
        target_ref = effect.get("_target_ref")
        expected_logical_id = effect.get("_expected_target_logical_id")
        if any(type(v) is not str or not v for v in (actor, stack_ref)):
            raise SemanticChoiceError("Psionic Ritual resolve requires valid actor and stack_ref")

        target_row = None
        if target_ref:
            for row in context.query.objects(zones=("graveyard",)):
                if str(row.ref) == str(target_ref) and is_instant_or_sorcery_row(row):
                    target_row = row
                    break

        if target_row is None:
            intent = PsionicRitualResolveIntent(
                actor=actor,
                stack_ref=stack_ref,
                target_ref=str(target_ref) if target_ref else None,
                expected_target_logical_id=str(expected_logical_id) if expected_logical_id else None,
                cast_copy=False,
                reason=PSIONIC_RITUAL_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{PSIONIC_RITUAL_NAME}: target is no longer legal; spell fizzles.",
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_stack_ref": stack_ref,
                "_target_ref": str(target_ref),
                "_expected_target_logical_id": str(expected_logical_id) if expected_logical_id else None,
            }
        )
        target_name = getattr(target_row, "printed_name", None) or getattr(target_row, "name", None) or str(target_ref)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{PSIONIC_RITUAL_NAME}: You may cast the copy of {target_name} "
                    "without paying its mana cost."
                ),
                choice=ScalarChoice("cast_copy", ("cast", "decline")),
                public_context=FrozenMap(
                    {
                        "card_name": PSIONIC_RITUAL_NAME,
                        "target_ref": str(target_ref),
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
        choice = _extract_scalar(response, "cast_copy")
        if choice not in ("cast", "decline"):
            raise SemanticChoiceError(f"Invalid cast_copy choice {choice!r} for {PSIONIC_RITUAL_NAME}")
        intent = PsionicRitualResolveIntent(
            actor=str(continuation["_actor"]),
            stack_ref=str(continuation["_stack_ref"]),
            target_ref=str(continuation["_target_ref"]) if continuation.get("_target_ref") else None,
            expected_target_logical_id=(
                str(continuation["_expected_target_logical_id"])
                if continuation.get("_expected_target_logical_id")
                else None
            ),
            cast_copy=(choice == "cast"),
            reason=PSIONIC_RITUAL_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 4. Psionic Ritual — Exile self
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PsionicRitualExileSelfChoiceHandler:
    operation: str = PSIONIC_RITUAL_EXILE_SELF_OP
    handler_id: str = PSIONIC_RITUAL_EXILE_SELF_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_self"
    rule_references: tuple[str, ...] = ("406.3", "608.2n")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_EXILE_SELF_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_41_version",
        "_actor",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card",)
    replay_fixture: str = "psionic-ritual-exile-self"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_101",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_41_version") != 1:
            raise SemanticChoiceError("Psionic Ritual exile-self effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or (
            getattr(context.source, "stack_ref", None) if getattr(context, "source", None) is not None else None
        )
        if any(type(v) is not str or not v for v in (actor, stack_ref)):
            raise SemanticChoiceError("Psionic Ritual exile-self requires valid actor and stack_ref")
        intent = PsionicRitualExileSelfIntent(
            actor=actor,
            stack_ref=stack_ref,
            reason=PSIONIC_RITUAL_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"Exile {PSIONIC_RITUAL_NAME}.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        return SemanticChoiceCompletion(intents=())


P2_B3_41_CHOICE_HANDLERS: tuple[Any, ...] = (
    JourneyToTheLostCityChoiceHandler(),
    PsionicRitualReplicateTriggerHandler(),
    PsionicRitualResolveChoiceHandler(),
    PsionicRitualExileSelfChoiceHandler(),
)

__all__ = [
    "JourneyToTheLostCityChoiceHandler",
    "P2_B3_41_CHOICE_HANDLERS",
    "PsionicRitualExileSelfChoiceHandler",
    "PsionicRitualReplicateTriggerHandler",
    "PsionicRitualResolveChoiceHandler",
]
