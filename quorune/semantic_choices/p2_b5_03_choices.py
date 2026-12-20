"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-183``
(``p2-b5-03``).

1. ``ChainLightningChoiceHandler`` — Deals 3 damage to any target (player,
   creature, planeswalker, or battle) and prepends the optional ``{R}{R}``
   copy decision for that player or permanent's controller.
2. ``ChainLightningCopyChoiceHandler`` — Prompts that player whether to pay
   ``{R}{R}``, whether to copy Chain Lightning, and optionally choose a new
   target for the copy.
3. ``EdgeOfAutumnChoiceHandler`` — If controller controls four or fewer lands,
   prompts to search their library for a basic land card (may fail to find),
   puts it onto the battlefield tapped, and shuffles.
4. ``EdgeOfAutumnCyclingChoiceHandler`` — Prompts to sacrifice a land you
   control, discards Edge of Autumn from hand, and draws a card.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_03_runtime import (
    CHAIN_LIGHTNING_CAPABILITY,
    CHAIN_LIGHTNING_COPY_HANDLER_ID,
    CHAIN_LIGHTNING_COPY_OP,
    CHAIN_LIGHTNING_HANDLER_ID,
    CHAIN_LIGHTNING_NAME,
    CHAIN_LIGHTNING_OP,
    EDGE_OF_AUTUMN_CAPABILITY,
    EDGE_OF_AUTUMN_CYCLING_CAPABILITY,
    EDGE_OF_AUTUMN_CYCLING_HANDLER_ID,
    EDGE_OF_AUTUMN_CYCLING_OP,
    EDGE_OF_AUTUMN_HANDLER_ID,
    EDGE_OF_AUTUMN_MAX_LANDS,
    EDGE_OF_AUTUMN_NAME,
    EDGE_OF_AUTUMN_OP,
    ChainLightningCopyIntent,
    ChainLightningIntent,
    EdgeOfAutumnCyclingIntent,
    EdgeOfAutumnIntent,
    _current_turn_sequence,
    controlled_land_count,
    deciding_player_for_target,
    legal_any_targets_for_chain_lightning,
    legal_basic_lands_in_library,
    legal_lands_controlled_by,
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
            "sacrifice_land_ref",
            "new_target_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _chain_lightning_copy_followup(
    *,
    deciding_player: str,
    source_ref: str,
    original_target_ref: str,
) -> dict[str, Any]:
    return {
        "op": CHAIN_LIGHTNING_COPY_OP,
        "p2_b5_03_version": 1,
        "_actor": deciding_player,
        "_source_ref": source_ref,
        "original_target_ref": original_target_ref,
    }


# ---------------------------------------------------------------------------
# 1. Chain Lightning — choose any target, deal 3 damage, prepend copy offer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChainLightningChoiceHandler:
    operation: str = CHAIN_LIGHTNING_OP
    handler_id: str = CHAIN_LIGHTNING_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_any_target_pay_rr_copy"
    rule_references: tuple[str, ...] = (
        "115.1",
        "120.3",
        "608.2",
        "608.2b",
        "707.10",
        "707.10c",
        "707.10e",
    )
    capability_dependencies: tuple[str, ...] = (CHAIN_LIGHTNING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_03_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.life",
        "cards.marked_damage",
        "cards.counters",
    )
    replay_fixture: str = "chain_lightning_damage_any_target"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {CHAIN_LIGHTNING_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_any_targets_for_chain_lightning(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {CHAIN_LIGHTNING_NAME}: {target_ref}"
                )
            intent = ChainLightningIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            prepend: tuple[dict[str, Any], ...] = ()
            if target_ref is not None:
                deciding = deciding_player_for_target(context, target_ref)
                if deciding:
                    prepend = (
                        _chain_lightning_copy_followup(
                            deciding_player=deciding,
                            source_ref=source_ref,
                            original_target_ref=target_ref,
                        ),
                    )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHAIN_LIGHTNING_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=prepend,
                ),
            )

        if not legal:
            intent = ChainLightningIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHAIN_LIGHTNING_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose any target for {CHAIN_LIGHTNING_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield", "player"),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CHAIN_LIGHTNING_NAME,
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
                    "op": CHAIN_LIGHTNING_OP,
                    "p2_b5_03_version": 1,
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
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {CHAIN_LIGHTNING_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_any_targets_for_chain_lightning(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {CHAIN_LIGHTNING_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ChainLightningIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        deciding = deciding_player_for_target(context, target_ref)
        prepend: tuple[dict[str, Any], ...] = (
            (
                _chain_lightning_copy_followup(
                    deciding_player=deciding,
                    source_ref=source_ref,
                    original_target_ref=target_ref,
                ),
            )
            if deciding
            else ()
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 2. Chain Lightning copy offer — may pay {R}{R} to copy and choose new target
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChainLightningCopyChoiceHandler:
    operation: str = CHAIN_LIGHTNING_COPY_OP
    handler_id: str = CHAIN_LIGHTNING_COPY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.chain_lightning_optional_copy"
    rule_references: tuple[str, ...] = (
        "608.2",
        "707.10",
        "707.10c",
        "707.10e",
    )
    capability_dependencies: tuple[str, ...] = (CHAIN_LIGHTNING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_03_version",
        "_actor",
        "_source_ref",
        "original_target_ref",
        "pay_rr",
        "copy_spell",
        "new_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "deciding_player",
        "original_target_ref",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool", "state.stack")
    replay_fixture: str = "chain_lightning_pay_rr_copy"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {CHAIN_LIGHTNING_NAME} (copy)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        original_target_ref = str(effect.get("original_target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_any_targets_for_chain_lightning(context)

        if "pay_rr" in effect:
            pay_rr = bool(effect.get("pay_rr"))
            copy_spell = bool(effect.get("copy_spell", pay_rr))
            raw_new = effect.get("new_target_ref")
            new_target_ref = str(raw_new) if raw_new else None
            if pay_rr and copy_spell and new_target_ref is not None and new_target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal new target for {CHAIN_LIGHTNING_NAME} copy: {new_target_ref}"
                )
            intent = ChainLightningCopyIntent(
                actor=actor,
                source_ref=source_ref,
                original_target_ref=original_target_ref,
                pay_rr=pay_rr,
                copy_spell=copy_spell,
                new_target_ref=new_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHAIN_LIGHTNING_COPY_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "original_target_ref": original_target_ref,
                        "pay_rr": pay_rr,
                        "copy_spell": copy_spell,
                        "new_target_ref": new_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_copy_decision",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"May pay {{R}}{{R}} to copy {CHAIN_LIGHTNING_NAME} and optionally "
                f"choose a new target."
            ),
            choice=ScalarChoice(
                field_name="pay_rr",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CHAIN_LIGHTNING_NAME,
                    "source_ref": source_ref,
                    "deciding_player": actor,
                    "original_target_ref": original_target_ref,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CHAIN_LIGHTNING_COPY_OP,
                    "p2_b5_03_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "original_target_ref": original_target_ref,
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
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {CHAIN_LIGHTNING_NAME} (copy)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        original_target_ref = str(effect.get("original_target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_any_targets_for_chain_lightning(context)

        if isinstance(response, bool):
            pay_rr = response
            copy_spell = pay_rr
            new_target_ref: str | None = None
        elif isinstance(response, Mapping):
            pay_rr = bool(response.get("pay_rr", False))
            copy_spell = bool(response.get("copy_spell", pay_rr))
            raw_new = response.get("new_target_ref")
            new_target_ref = str(raw_new) if raw_new else None
        else:
            raise SemanticChoiceError(
                f"Unsupported copy choice response: {type(response).__name__}"
            )

        if pay_rr and copy_spell and new_target_ref is not None and new_target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal new target for {CHAIN_LIGHTNING_NAME} copy: {new_target_ref}"
            )

        intent = ChainLightningCopyIntent(
            actor=actor,
            source_ref=source_ref,
            original_target_ref=original_target_ref,
            pay_rr=pay_rr,
            copy_spell=copy_spell,
            new_target_ref=new_target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Edge of Autumn — conditional basic land search + shuffle
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EdgeOfAutumnChoiceHandler:
    operation: str = EDGE_OF_AUTUMN_OP
    handler_id: str = EDGE_OF_AUTUMN_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.conditional_ramp_basic_land"
    rule_references: tuple[str, ...] = (
        "608.2",
        "701.19",
        "701.19b",
        "701.20",
    )
    capability_dependencies: tuple[str, ...] = (EDGE_OF_AUTUMN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_03_version",
        "_actor",
        "_source_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "land_count",
        "max_lands",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.battlefield",
    )
    replay_fixture: str = "edge_of_autumn_basic_land_ramp"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {EDGE_OF_AUTUMN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        land_count = controlled_land_count(context, actor)

        if land_count > EDGE_OF_AUTUMN_MAX_LANDS:
            intent = EdgeOfAutumnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                should_search=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="controls_more_than_four_lands",
                    prepend_effects=(),
                ),
            )

        legal = legal_basic_lands_in_library(context, actor)
        if "card_ref" in effect:
            raw_card = effect.get("card_ref")
            card_ref = str(raw_card) if raw_card else None
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal basic land card for {EDGE_OF_AUTUMN_NAME}: {card_ref}"
                )
            intent = EdgeOfAutumnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=card_ref,
                should_search=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_library_choice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = EdgeOfAutumnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                should_search=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_basic_lands_in_library",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Search your library for a basic land card to put onto the "
                f"battlefield tapped ({EDGE_OF_AUTUMN_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("library",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap(
                {
                    "card_name": EDGE_OF_AUTUMN_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "land_count": land_count,
                    "max_lands": EDGE_OF_AUTUMN_MAX_LANDS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": EDGE_OF_AUTUMN_OP,
                    "p2_b5_03_version": 1,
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
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {EDGE_OF_AUTUMN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        land_count = controlled_land_count(context, actor)
        if land_count > EDGE_OF_AUTUMN_MAX_LANDS:
            return SemanticChoiceCompletion(
                intents=(
                    EdgeOfAutumnIntent(
                        actor=actor,
                        source_ref=source_ref,
                        card_ref=None,
                        should_search=False,
                        turn_sequence=turn_seq,
                    ),
                ),
                prepend_effects=(),
            )
        legal = legal_basic_lands_in_library(context, actor)
        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is not None and card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal basic land card for {EDGE_OF_AUTUMN_NAME}: {card_ref}"
            )
        intent = EdgeOfAutumnIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=card_ref,
            should_search=True,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 4. Edge of Autumn Cycling — sacrifice a land, discard, draw a card
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EdgeOfAutumnCyclingChoiceHandler:
    operation: str = EDGE_OF_AUTUMN_CYCLING_OP
    handler_id: str = EDGE_OF_AUTUMN_CYCLING_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.cycling.sacrifice_land_draw"
    rule_references: tuple[str, ...] = (
        "701.17",
        "702.29",
        "702.29a",
        "702.29b",
    )
    capability_dependencies: tuple[str, ...] = (EDGE_OF_AUTUMN_CYCLING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_03_version",
        "_actor",
        "_source_ref",
        "sacrifice_land_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.graveyard",
        "players.zones.library",
    )
    replay_fixture: str = "edge_of_autumn_cycling_sacrifice_land"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {EDGE_OF_AUTUMN_NAME} (cycling)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_lands_controlled_by(context, actor)

        if "sacrifice_land_ref" in effect:
            raw_land = effect.get("sacrifice_land_ref")
            land_ref = str(raw_land) if raw_land else None
            if land_ref is not None and land_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal land to sacrifice for {EDGE_OF_AUTUMN_NAME} cycling: {land_ref}"
                )
            intent = EdgeOfAutumnCyclingIntent(
                actor=actor,
                source_ref=source_ref,
                sacrifice_land_ref=land_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_CYCLING_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "sacrifice_land_ref": land_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_land_sacrifice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = EdgeOfAutumnCyclingIntent(
                actor=actor,
                source_ref=source_ref,
                sacrifice_land_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_CYCLING_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "sacrifice_land_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_land_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a land to sacrifice to cycle {EDGE_OF_AUTUMN_NAME}.",
            choice=ObjectChoice(
                field_name="sacrifice_land_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": EDGE_OF_AUTUMN_NAME,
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
                    "op": EDGE_OF_AUTUMN_CYCLING_OP,
                    "p2_b5_03_version": 1,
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
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {EDGE_OF_AUTUMN_NAME} (cycling)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_lands_controlled_by(context, actor)
        land_ref = _extract_optional_ref(response, "sacrifice_land_ref")
        if land_ref is None or land_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal land to sacrifice for {EDGE_OF_AUTUMN_NAME} cycling: {land_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = EdgeOfAutumnCyclingIntent(
            actor=actor,
            source_ref=source_ref,
            sacrifice_land_ref=land_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_03_CHOICE_HANDLERS = (
    ChainLightningChoiceHandler(),
    ChainLightningCopyChoiceHandler(),
    EdgeOfAutumnChoiceHandler(),
    EdgeOfAutumnCyclingChoiceHandler(),
)
