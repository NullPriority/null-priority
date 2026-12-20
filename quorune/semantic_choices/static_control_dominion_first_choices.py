"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-187``
(``p2-b5-07``).

1. ``DominionSaboteurChoiceHandler`` — Optional ETB copy replacement choosing
   any artifact or creature on the battlefield (does not target), copying its
   copiable characteristics except it isn't legendary, and entering with
   additional counters equal to those on the copied permanent.
2. ``FirstContactChoiceHandler`` — Mills four cards from controller's library,
   optionally returns one permanent card from among them to hand, and gains 2
   life if this spell is the first spell controller cast this game.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_dominion_first_runtime import (
    DOMINION_SABOTEUR_CAPABILITY,
    DOMINION_SABOTEUR_HANDLER_ID,
    DOMINION_SABOTEUR_NAME,
    DOMINION_SABOTEUR_OP,
    FIRST_CONTACT_CAPABILITY,
    FIRST_CONTACT_HANDLER_ID,
    FIRST_CONTACT_MILL_COUNT,
    FIRST_CONTACT_NAME,
    FIRST_CONTACT_OP,
    DominionSaboteurIntent,
    FirstContactIntent,
    _current_turn_sequence,
    legal_dominion_saboteur_copy_targets,
    legal_first_contact_return_refs,
    top_library_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str = "target_ref") -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_optional_ref(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        for key in (field_name, "copy_ref", "return_ref", "target_ref", "selected_ref", "chosen_ref", "ref"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. Dominion Saboteur
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DominionSaboteurChoiceHandler:
    operation: str = DOMINION_SABOTEUR_OP
    handler_id: str = DOMINION_SABOTEUR_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.etb_copy_nonlegendary_with_counters"
    face_names: frozenset[str] = frozenset({DOMINION_SABOTEUR_NAME})
    rule_references: tuple[str, ...] = (
        "122.1",
        "614.1c",
        "614.12",
        "707.2",
        "707.5",
        "707.9b",
    )
    capability_dependencies: tuple[str, ...] = (DOMINION_SABOTEUR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_07_version",
        "_actor",
        "_source_ref",
        "copy_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "cards.counters",
        "players.stats",
    )
    replay_fixture: str = "dominion_saboteur_copy_with_counters"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_187",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_07_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_07_version for Dominion Saboteur"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_dominion_saboteur_copy_targets(context, source_ref)

        if "copy_ref" in effect:
            preset = str(effect.get("copy_ref") or "")
            if preset and preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal copy permanent for {DOMINION_SABOTEUR_NAME}: {preset}"
                )
            intent = DominionSaboteurIntent(
                actor=actor,
                source_ref=source_ref,
                copy_ref=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DOMINION_SABOTEUR_OP,
                        "p2_b5_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "copy_ref": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_copy_choice_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = DominionSaboteurIntent(
                actor=actor,
                source_ref=source_ref,
                copy_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DOMINION_SABOTEUR_OP,
                        "p2_b5_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "copy_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_artifact_or_creature_to_copy",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="copy_ref",
            legal_refs=legal_refs,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may have {DOMINION_SABOTEUR_NAME} enter as a copy of any "
                "artifact or creature on the battlefield (except it isn't legendary)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": DOMINION_SABOTEUR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DOMINION_SABOTEUR_OP,
                    "p2_b5_07_version": 1,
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
        if effect.get("p2_b5_07_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_07_version for Dominion Saboteur"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_dominion_saboteur_copy_targets(context, source_ref)

        copy_ref = ""
        if "copy_ref" in effect and effect.get("copy_ref") is not None:
            copy_ref = str(effect.get("copy_ref") or "")
        elif response is not None:
            copy_ref = _extract_optional_ref(response, "copy_ref")

        if copy_ref and copy_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal copy permanent for {DOMINION_SABOTEUR_NAME}: {copy_ref}"
            )

        intent = DominionSaboteurIntent(
            actor=actor,
            source_ref=source_ref,
            copy_ref=copy_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. First Contact
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FirstContactChoiceHandler:
    operation: str = FIRST_CONTACT_OP
    handler_id: str = FIRST_CONTACT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.mill_optional_return_permanent_first_spell_life"
    face_names: frozenset[str] = frozenset({FIRST_CONTACT_NAME})
    rule_references: tuple[str, ...] = (
        "110.4a",
        "119.3",
        "400.7",
        "608.2",
        "701.13a",
    )
    capability_dependencies: tuple[str, ...] = (FIRST_CONTACT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_07_version",
        "_actor",
        "_source_ref",
        "milled_refs",
        "return_ref",
        "is_first_spell_this_game",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "milled_refs",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones",
        "players.life",
        "players.stats",
    )
    replay_fixture: str = "first_contact_mill_return_life"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_187",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_07_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_07_version for First Contact"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        first_spell_override = (
            bool(effect["is_first_spell_this_game"])
            if effect.get("is_first_spell_this_game") is not None
            else None
        )

        if "milled_refs" in effect and effect.get("milled_refs") is not None:
            milled_refs = tuple(str(r) for r in effect["milled_refs"] if r)
        else:
            milled_refs = top_library_refs(context, actor, FIRST_CONTACT_MILL_COUNT)
        legal_refs = legal_first_contact_return_refs(context, actor, milled_refs)

        if "return_ref" in effect:
            preset = str(effect.get("return_ref") or "")
            if preset and preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal permanent card to return for {FIRST_CONTACT_NAME}: {preset}"
                )
            intent = FirstContactIntent(
                actor=actor,
                source_ref=source_ref,
                return_ref=preset,
                milled_refs=milled_refs,
                is_first_spell_this_game=first_spell_override,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FIRST_CONTACT_OP,
                        "p2_b5_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "milled_refs": milled_refs,
                        "return_ref": preset,
                        "is_first_spell_this_game": first_spell_override,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_return_choice_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = FirstContactIntent(
                actor=actor,
                source_ref=source_ref,
                return_ref="",
                milled_refs=milled_refs,
                is_first_spell_this_game=first_spell_override,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FIRST_CONTACT_OP,
                        "p2_b5_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "milled_refs": milled_refs,
                        "return_ref": "",
                        "is_first_spell_this_game": first_spell_override,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_permanent_card_milled",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="return_ref",
            legal_refs=legal_refs,
            zones=("graveyard",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may put a permanent card milled by {FIRST_CONTACT_NAME} "
                "into your hand."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": FIRST_CONTACT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "milled_refs": milled_refs,
                    "legal_refs": legal_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FIRST_CONTACT_OP,
                    "p2_b5_07_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "milled_refs": milled_refs,
                    "is_first_spell_this_game": first_spell_override,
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
        if effect.get("p2_b5_07_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_07_version for First Contact"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        first_spell_override = (
            bool(effect["is_first_spell_this_game"])
            if effect.get("is_first_spell_this_game") is not None
            else None
        )
        milled_refs = tuple(str(r) for r in (effect.get("milled_refs") or ()) if r)
        legal_refs = legal_first_contact_return_refs(context, actor, milled_refs)

        return_ref = ""
        if "return_ref" in effect and effect.get("return_ref") is not None:
            return_ref = str(effect.get("return_ref") or "")
        elif response is not None:
            return_ref = _extract_optional_ref(response, "return_ref")

        if return_ref and return_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal permanent card to return for {FIRST_CONTACT_NAME}: {return_ref}"
            )

        intent = FirstContactIntent(
            actor=actor,
            source_ref=source_ref,
            return_ref=return_ref,
            milled_refs=milled_refs,
            is_first_spell_this_game=first_spell_override,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_07_CHOICE_HANDLERS = (
    DominionSaboteurChoiceHandler(),
    FirstContactChoiceHandler(),
)
