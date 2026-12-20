"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-148``
(``p2-b4-28``).

1. ``EverAfterChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   select up to two creature cards in their graveyard (or auto-continues if
   targets are pre-selected or no legal creature cards exist in graveyard).
   Ever After is always put on the bottom of its owner's library on resolution.
2. ``NascentMetamorphChoiceHandler`` — Prompts controller via ``ScalarChoice``
   to select a target opponent (or auto-continues if ``target_opponent`` is
   pre-selected or no legal opponent exists).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_28_runtime import (
    EVER_AFTER_CAPABILITY,
    EVER_AFTER_HANDLER_ID,
    EVER_AFTER_NAME,
    EVER_AFTER_OP,
    NASCENT_METAMORPH_CAPABILITY,
    NASCENT_METAMORPH_HANDLER_ID,
    NASCENT_METAMORPH_NAME,
    NASCENT_METAMORPH_OP,
    EverAfterIntent,
    NascentMetamorphIntent,
    _current_turn_sequence,
    legal_ever_after_targets,
    legal_opponents,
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


def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "target_refs" in response:
            raw = response["target_refs"]
        elif "refs" in response:
            raw = response["refs"]
        elif "target_ref" in response:
            raw = (response["target_ref"],)
        elif "object_ref" in response:
            raw = (response["object_ref"],)
        elif "selected_ref" in response:
            raw = (response["selected_ref"],)
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,)
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


def _extract_player(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        for key in (field_name, "target_opponent", "opponent", "player", "value"):
            val = response.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return ""
    if isinstance(response, str):
        return response.strip()
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported player choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Ever After
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EverAfterChoiceHandler:
    operation: str = EVER_AFTER_OP
    handler_id: str = EVER_AFTER_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.return_up_to_two_black_zombies_self_bottom"
    rule_references: tuple[str, ...] = (
        "105.1",
        "205.1b",
        "400.7",
        "608.2b",
        "608.2m",
        "613.1d",
        "613.1e",
    )
    capability_dependencies: tuple[str, ...] = (EVER_AFTER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_28_version",
        "_actor",
        "_source_ref",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones",
        "players.stats",
        "annotations",
    )
    replay_fixture: str = "ever_after_return_black_zombies"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_148",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_28_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_28_version for Ever After"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        preset_targets = tuple(
            str(r) for r in (effect.get("target_refs") or ()) if r
        )
        if preset_targets:
            capped = preset_targets[:2]
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EVER_AFTER_OP,
                        "p2_b4_28_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": capped,
                    }
                ),
                preparation_intents=(
                    EverAfterIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=capped,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{EVER_AFTER_NAME}: targets pre-selected on cast",
                    prepend_effects=(),
                ),
            )

        candidates = legal_ever_after_targets(context, actor)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EVER_AFTER_OP,
                        "p2_b4_28_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(
                    EverAfterIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=(),
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{EVER_AFTER_NAME}: no creature cards in graveyard",
                    prepend_effects=(),
                ),
            )

        max_select = min(2, len(candidate_refs))
        choice = ObjectChoice(
            field_name="target_refs",
            legal_refs=candidate_refs,
            zones=("graveyard",),
            minimum=0,
            maximum=max_select,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose up to {max_select} target creature card(s) in your graveyard for {EVER_AFTER_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": EVER_AFTER_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": EVER_AFTER_OP,
                    "p2_b4_28_version": 1,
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
        if effect.get("p2_b4_28_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_28_version for Ever After"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        selected = _extract_selected_refs(response, "target_refs")
        legal_refs = {str(c.ref) for c in legal_ever_after_targets(context, actor)}
        valid_unique: list[str] = []
        seen: set[str] = set()
        for ref in selected:
            if ref in legal_refs and ref not in seen:
                seen.add(ref)
                valid_unique.append(ref)
        valid_unique = valid_unique[:2]

        return SemanticChoiceCompletion(
            intents=(
                EverAfterIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_refs=tuple(valid_unique),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Nascent Metamorph
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NascentMetamorphChoiceHandler:
    operation: str = NASCENT_METAMORPH_OP
    handler_id: str = NASCENT_METAMORPH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_or_block_reveal_copy_eot"
    rule_references: tuple[str, ...] = (
        "400.7",
        "508.1m",
        "509.1h",
        "603.2",
        "613.1a",
        "707.2",
    )
    capability_dependencies: tuple[str, ...] = (NASCENT_METAMORPH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_28_version",
        "_actor",
        "_source_ref",
        "target_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones",
        "players.stats",
        "annotations",
    )
    replay_fixture: str = "nascent_metamorph_reveal_copy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_148",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_28_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_28_version for Nascent Metamorph"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        opponents = legal_opponents(context, actor)
        preset_opponent = str(effect.get("target_opponent") or "").strip()
        if preset_opponent:
            chosen = preset_opponent if preset_opponent in opponents else ""
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": NASCENT_METAMORPH_OP,
                        "p2_b4_28_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": chosen,
                    }
                ),
                preparation_intents=(
                    NascentMetamorphIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_opponent=chosen,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{NASCENT_METAMORPH_NAME}: target opponent pre-selected",
                    prepend_effects=(),
                ),
            )

        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": NASCENT_METAMORPH_OP,
                        "p2_b4_28_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": "",
                    }
                ),
                preparation_intents=(
                    NascentMetamorphIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_opponent="",
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{NASCENT_METAMORPH_NAME}: no legal opponents",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="target_opponent",
            legal_values=opponents,
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target opponent for {NASCENT_METAMORPH_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": NASCENT_METAMORPH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_opponents": opponents,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": NASCENT_METAMORPH_OP,
                    "p2_b4_28_version": 1,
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
        if effect.get("p2_b4_28_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_28_version for Nascent Metamorph"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        opponents = set(legal_opponents(context, actor))
        selected = _extract_player(response, "target_opponent")
        if selected and selected not in opponents:
            raise SemanticChoiceError(
                f"Illegal target opponent {selected!r} for {NASCENT_METAMORPH_NAME}"
            )

        return SemanticChoiceCompletion(
            intents=(
                NascentMetamorphIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_opponent=selected,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_28_CHOICE_HANDLERS = (
    EverAfterChoiceHandler(),
    NascentMetamorphChoiceHandler(),
)
