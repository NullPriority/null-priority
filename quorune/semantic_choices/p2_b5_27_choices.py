"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-207``
(``p2-b5-27``).

1. ``DoomsdayChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   choose five cards (or all if fewer than five) from their library and
   graveyard in the desired top-to-bottom library order; emits
   ``DoomsdayIntent``.
2. ``DoormanChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   select one target creature on the battlefield; emits ``DoormanIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_27_runtime import (
    DOOMSDAY_CAPABILITY,
    DOOMSDAY_CHOOSE_COUNT,
    DOOMSDAY_HANDLER_ID,
    DOOMSDAY_NAME,
    DOOMSDAY_OP,
    DOORMAN_CAPABILITY,
    DOORMAN_FORBIDDEN_SUBTYPES,
    DOORMAN_HANDLER_ID,
    DOORMAN_MAX_BLOCKER_POWER,
    DOORMAN_NAME,
    DOORMAN_OP,
    DoomsdayIntent,
    DoormanIntent,
    _current_turn_sequence,
    legal_creatures_on_battlefield,
    legal_doomsday_pool,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(item) for item in response if item is not None and str(item))
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "chosen_refs",
            "target_refs",
            "refs",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Doomsday — search library & graveyard for 5 cards, exile rest, lose half life
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DoomsdayChoiceHandler:
    operation: str = DOOMSDAY_OP
    handler_id: str = DOOMSDAY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.search_library_graveyard_stack_exile"
    rule_references: tuple[str, ...] = ("107.1a", "119.4", "401.2", "406", "608.2c", "701.19")
    capability_dependencies: tuple[str, ...] = (DOOMSDAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_27_version",
        "_actor",
        "_source_ref",
        "choose_count",
        "legal_pool_refs",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.graveyard",
        "players.zones.exile",
        "players.life",
    )
    replay_fixture: str = "doomsday_search_exile_half_life"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_27_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_27_version for {DOOMSDAY_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        choose_count = int(effect.get("choose_count", DOOMSDAY_CHOOSE_COUNT))
        pool = tuple(effect.get("legal_pool_refs") or legal_doomsday_pool(context, actor))

        continuation = FrozenMap(
            {
                "op": DOOMSDAY_OP,
                "p2_b5_27_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "choose_count": choose_count,
                "legal_pool_refs": pool,
            }
        )

        if not pool:
            intent = DoomsdayIntent(
                source_ref=source_ref,
                controller=actor,
                chosen_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="empty_library_and_graveyard",
                    prepend_effects=(),
                ),
            )

        required = min(choose_count, len(pool))
        request = SemanticChoiceRequest(
            prompt=(
                f"Search your library and graveyard for {required} card(s) in top-to-bottom "
                f"library order for {DOOMSDAY_NAME} (the rest will be exiled)."
            ),
            choice=ObjectChoice(
                field_name="chosen_refs",
                legal_refs=pool,
                zones=("library", "graveyard"),
                minimum=required,
                maximum=required,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DOOMSDAY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "choose_count": required,
                    "pool_size": len(pool),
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
        if effect.get("p2_b5_27_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_27_version for {DOOMSDAY_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        choose_count = int(effect.get("choose_count", DOOMSDAY_CHOOSE_COUNT))
        pool = tuple(effect.get("legal_pool_refs") or legal_doomsday_pool(context, actor))
        pool_set = set(pool)
        required = min(choose_count, len(pool))

        chosen = _extract_refs(response, "chosen_refs")
        if len(chosen) != required:
            raise SemanticChoiceError(
                f"{DOOMSDAY_NAME}: must choose exactly {required} cards, got {len(chosen)}"
            )
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(f"{DOOMSDAY_NAME}: chosen cards must be distinct")
        for ref in chosen:
            if ref not in pool_set:
                raise SemanticChoiceError(
                    f"{DOOMSDAY_NAME}: illegal card {ref!r} (not in library or graveyard)"
                )

        intent = DoomsdayIntent(
            source_ref=source_ref,
            controller=actor,
            chosen_refs=chosen,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Doorman — target creature can't be blocked by power <= 2 and/or Walls
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DoormanChoiceHandler:
    operation: str = DOORMAN_OP
    handler_id: str = DOORMAN_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.blocking_restriction"
    rule_references: tuple[str, ...] = ("509.1b", "602.2", "608.2b", "611.2a")
    capability_dependencies: tuple[str, ...] = (DOORMAN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_27_version",
        "_actor",
        "_source_ref",
        "max_blocker_power",
        "forbidden_blocker_subtypes",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "doorman_blocking_restriction"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_27_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_27_version for {DOORMAN_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        max_power = int(effect.get("max_blocker_power", DOORMAN_MAX_BLOCKER_POWER))
        forbidden_subtypes = tuple(
            str(s).lower()
            for s in (effect.get("forbidden_blocker_subtypes") or DOORMAN_FORBIDDEN_SUBTYPES)
        )
        legal = tuple(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        continuation = FrozenMap(
            {
                "op": DOORMAN_OP,
                "p2_b5_27_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "max_blocker_power": max_power,
                "forbidden_blocker_subtypes": forbidden_subtypes,
            }
        )

        if not legal:
            intent = DoormanIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                max_blocker_power=max_power,
                forbidden_blocker_subtypes=forbidden_subtypes,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {DOORMAN_NAME}.",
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
                    "card_name": DOORMAN_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "max_blocker_power": max_power,
                    "forbidden_blocker_subtypes": forbidden_subtypes,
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
        if effect.get("p2_b5_27_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_27_version for {DOORMAN_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        max_power = int(effect.get("max_blocker_power", DOORMAN_MAX_BLOCKER_POWER))
        forbidden_subtypes = tuple(
            str(s).lower()
            for s in (effect.get("forbidden_blocker_subtypes") or DOORMAN_FORBIDDEN_SUBTYPES)
        )
        legal = set(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        chosen = _extract_refs(response, "target_ref")
        if len(chosen) != 1:
            raise SemanticChoiceError(
                f"{DOORMAN_NAME}: must choose exactly 1 target creature, got {len(chosen)}"
            )
        target_ref = chosen[0]
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{DOORMAN_NAME}: illegal target creature {target_ref!r}"
            )

        intent = DoormanIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            max_blocker_power=max_power,
            forbidden_blocker_subtypes=forbidden_subtypes,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_27_CHOICE_HANDLERS = (
    DoomsdayChoiceHandler(),
    DoormanChoiceHandler(),
)
