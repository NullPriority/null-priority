"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-235``
(``p2-b5-55``).

1. ``LoAndLiSearchChoiceHandler`` — ETB trigger searching the controller's
   library for a Lesson or Noble card (may fail to find under CR 701.19b),
   revealing it, putting it into hand, then shuffling.
2. ``LoAndLiLifelinkStaticChoiceHandler`` — Auto-continue static handler for
   Lo and Li's lifelink grant to Noble creatures and Lesson spells.
3. ``PipsqueakAttackRestrictionChoiceHandler`` — Auto-continue static handler
   for Pipsqueak's 'can't attack alone without a +1/+1 counter' restriction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_55_runtime import (
    LO_AND_LI_LIFELINK_HANDLER_ID,
    LO_AND_LI_LIFELINK_STATIC_OP,
    LO_AND_LI_NAME,
    LO_AND_LI_SEARCH_CAPABILITY,
    LO_AND_LI_SEARCH_HANDLER_ID,
    LO_AND_LI_SEARCH_OP,
    LO_AND_LI_STATIC_CAPABILITY,
    PIPSQUEAK_CAPABILITY,
    PIPSQUEAK_HANDLER_ID,
    PIPSQUEAK_NAME,
    PIPSQUEAK_OP,
    LoAndLiLifelinkStaticIntent,
    LoAndLiSearchIntent,
    PipsqueakAttackRestrictionIntent,
    _current_turn_sequence,
    legal_lesson_or_noble_in_library,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_str(response: Any, *field_names: str) -> str | None:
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
        for key in field_names:
            if key in response:
                return _extract_optional_str(response[key], *field_names)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_str_tuple(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x is not None and str(x))
    return ()


# ---------------------------------------------------------------------------
# 1. Lo and Li, Twin Tutors — ETB search for Lesson or Noble card
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LoAndLiSearchChoiceHandler:
    operation: str = LO_AND_LI_SEARCH_OP
    handler_id: str = LO_AND_LI_SEARCH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb_search_library_to_hand"
    rule_references: tuple[str, ...] = ("603.2", "701.19", "701.20", "701.16")
    capability_dependencies: tuple[str, ...] = (LO_AND_LI_SEARCH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_55_version",
        "_actor",
        "_source_ref",
        "player",
        "card_ref",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "player",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "lo_and_li_etb_search_lesson_or_noble"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_55_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_55_version for {LO_AND_LI_NAME} (search)"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_lesson_or_noble_in_library(context, actor)

        if "card_ref" in effect:
            card_ref = _extract_optional_str(effect.get("card_ref"), "card_ref")
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal Lesson/Noble choice for {LO_AND_LI_NAME}: {card_ref}"
                )
            intent = LoAndLiSearchIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=card_ref,
                turn_sequence=turn_seq,
                shuffle=True,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LO_AND_LI_SEARCH_OP,
                        "p2_b5_55_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "player": actor,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="presupplied_card", prepend_effects=()),
            )

        if not legal:
            intent = LoAndLiSearchIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                turn_sequence=turn_seq,
                shuffle=True,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LO_AND_LI_SEARCH_OP,
                        "p2_b5_55_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "player": actor,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="no_lesson_or_noble_cards", prepend_effects=()),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{actor}: search your library for a Lesson or Noble card, "
                f"reveal it, put it into your hand, then shuffle ({LO_AND_LI_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("library",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LO_AND_LI_NAME,
                    "source_ref": source_ref,
                    "player": actor,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": LO_AND_LI_SEARCH_OP,
                    "p2_b5_55_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "player": actor,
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
        if effect.get("p2_b5_55_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_55_version for {LO_AND_LI_NAME} (search)"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_lesson_or_noble_in_library(context, actor)

        card_ref = _extract_optional_str(response, "card_ref", "selected_ref", "ref")
        if card_ref is not None and card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal Lesson/Noble choice for {LO_AND_LI_NAME}: {card_ref}"
            )

        intent = LoAndLiSearchIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=card_ref,
            turn_sequence=turn_seq,
            shuffle=True,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Lo and Li, Twin Tutors — static lifelink grant
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LoAndLiLifelinkStaticChoiceHandler:
    operation: str = LO_AND_LI_LIFELINK_STATIC_OP
    handler_id: str = LO_AND_LI_LIFELINK_HANDLER_ID
    schema_version: int = 1
    family: str = "static.grant_keyword"
    rule_references: tuple[str, ...] = ("613.1f", "702.15")
    capability_dependencies: tuple[str, ...] = (LO_AND_LI_STATIC_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_55_version",
        "_actor",
        "_source_ref",
        "player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "player",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "lo_and_li_lifelink_static"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_55_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_55_version for {LO_AND_LI_NAME} (lifelink static)"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = LoAndLiLifelinkStaticIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": LO_AND_LI_LIFELINK_STATIC_OP,
                    "p2_b5_55_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "player": actor,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="static_lifelink_grant", prepend_effects=()),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(
            effect.get("_actor")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = LoAndLiLifelinkStaticIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Pipsqueak, Rebel Strongarm — static attack restriction
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PipsqueakAttackRestrictionChoiceHandler:
    operation: str = PIPSQUEAK_OP
    handler_id: str = PIPSQUEAK_HANDLER_ID
    schema_version: int = 1
    family: str = "static.attack_restriction"
    rule_references: tuple[str, ...] = ("506.5", "508.1c")
    capability_dependencies: tuple[str, ...] = (PIPSQUEAK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_55_version",
        "_actor",
        "_source_ref",
        "player",
        "attacker_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "player",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "pipsqueak_cant_attack_alone"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_55_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_55_version for {PIPSQUEAK_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        attacker_ids = _extract_str_tuple(effect.get("attacker_ids"))
        turn_seq = _current_turn_sequence(context)
        intent = PipsqueakAttackRestrictionIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
            attacker_ids=attacker_ids,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": PIPSQUEAK_OP,
                    "p2_b5_55_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "player": actor,
                    "attacker_ids": attacker_ids,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="static_attack_restriction", prepend_effects=()),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(
            effect.get("_actor")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        attacker_ids = _extract_str_tuple(effect.get("attacker_ids"))
        turn_seq = _current_turn_sequence(context)
        intent = PipsqueakAttackRestrictionIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
            attacker_ids=attacker_ids,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_55_CHOICE_HANDLERS = (
    LoAndLiSearchChoiceHandler(),
    LoAndLiLifelinkStaticChoiceHandler(),
    PipsqueakAttackRestrictionChoiceHandler(),
)
