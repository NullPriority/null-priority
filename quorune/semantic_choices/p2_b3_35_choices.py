"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-35`` (``p2-sb-95``).

1. ``NeyamShaiMuradChoiceHandler`` — Two-phase choice handler for Neyam Shai
   Murad's combat-damage trigger:
   - ``phase="may_return"``: controller chooses ``"yes"`` or ``"no"`` to have the
     damaged player return the target permanent card from their graveyard to
     their hand. If the target is illegal on resolution, the ability does
     nothing and the opponent does NOT get to choose a card.
   - ``phase="opponent_choose"``: the damaged player chooses a permanent card in
     the controller's graveyard (via ``ObjectChoice``) when 2+ candidates exist;
     if 1 candidate exists, auto-continues with that card; if 0 exist, returns
     only the opponent's targeted card.
2. ``OutOfTheTombsDrawChoiceHandler`` — Resolves Out of the Tombs's draw
   replacement effect when the controller's library is empty:
   - If library is non-empty, auto-continues with no replacement.
   - If library is empty and 0 creature cards exist in graveyard, auto-continues
     with ``OutOfTheTombsDrawReplacementIntent`` (controller loses the game).
   - If 1 creature card exists in graveyard, auto-continues returning it.
   - If 2+ creature cards exist, prompts controller via ``ObjectChoice`` to
     choose which creature card to return to the battlefield.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_35_runtime import (
    NEYAM_SHAI_MURAD_CAPABILITY,
    NEYAM_SHAI_MURAD_HANDLER_ID,
    NEYAM_SHAI_MURAD_MAY_CHOICES,
    NEYAM_SHAI_MURAD_NAME,
    NEYAM_SHAI_MURAD_OP,
    NeyamShaiMuradTradeIntent,
    OUT_OF_THE_TOMBS_DRAW_CAPABILITY,
    OUT_OF_THE_TOMBS_DRAW_HANDLER_ID,
    OUT_OF_THE_TOMBS_DRAW_OP,
    OUT_OF_THE_TOMBS_NAME,
    OutOfTheTombsDrawReplacementIntent,
    is_creature_row,
    is_permanent_row,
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


def _graveyard_permanent_candidates(query: Any, owner: str) -> tuple[str, ...]:
    rows = query.objects(zones=("graveyard",), owner=owner)
    refs = [
        str(row.ref)
        for row in rows
        if getattr(row, "owner", None) == owner and is_permanent_row(row)
    ]
    return tuple(sorted(refs))


def _graveyard_creature_candidates(query: Any, owner: str) -> tuple[str, ...]:
    rows = query.objects(zones=("graveyard",), owner=owner)
    refs = [
        str(row.ref)
        for row in rows
        if getattr(row, "owner", None) == owner and is_creature_row(row)
    ]
    return tuple(sorted(refs))


def _library_size(query: Any, player_id: str) -> int:
    rows = query.objects(zones=("library",), owner=player_id)
    return sum(1 for row in rows if getattr(row, "owner", None) == player_id)


# ---------------------------------------------------------------------------
# 1. Neyam Shai Murad
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NeyamShaiMuradChoiceHandler:
    operation: str = NEYAM_SHAI_MURAD_OP
    handler_id: str = NEYAM_SHAI_MURAD_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    family: str = "trigger.combat_damage_graveyard_trade"
    rule_references: tuple[str, ...] = ("603.2", "608.2b", "608.2c", "608.2d")
    capability_dependencies: tuple[str, ...] = (NEYAM_SHAI_MURAD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_35_version",
        "player",
        "_actor",
        "_damaged_player",
        "_target_card_ref",
        "_target_logical_id",
        "_phase",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "damaged_player",
        "target_card_ref",
        "responder",
    )
    mutation_path: tuple[str, ...] = ("move_card",)
    replay_fixture: str = "neyam-shai-murad"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_95",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_35_version") != 1:
            raise SemanticChoiceError("Neyam Shai Murad effect version is invalid")
        actor = effect.get("_actor") or effect.get("actor") or getattr(context, "actor", None)
        damaged_player = effect.get("_damaged_player") or effect.get("damaged_player")
        phase = str(effect.get("_phase") or "may_return")
        target_card_ref = effect.get("_target_card_ref") or effect.get("target_card_ref")
        target_logical_id = effect.get("_target_logical_id") or effect.get("expected_target_logical_id")

        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Neyam Shai Murad requires a valid actor")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticChoiceError("Neyam Shai Murad requires a valid damaged_player")

        if phase == "may_return":
            opp_candidates = _graveyard_permanent_candidates(context.query, damaged_player)
            if not target_card_ref or target_card_ref not in opp_candidates:
                # Ruling 1: illegal target removes the ability without letting opponent choose.
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason=f"{NEYAM_SHAI_MURAD_NAME}: target permanent card is no longer legal.",
                    ),
                )
            continuation = FrozenMap(
                {
                    "op": NEYAM_SHAI_MURAD_OP,
                    "p2_b3_35_version": 1,
                    "player": actor,
                    "_actor": actor,
                    "_damaged_player": damaged_player,
                    "_target_card_ref": target_card_ref,
                    "_target_logical_id": target_logical_id,
                    "_phase": "may_return",
                    "_candidates": (),
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{NEYAM_SHAI_MURAD_NAME}: You may have {damaged_player} return "
                        f"{target_card_ref} from their graveyard to their hand."
                    ),
                    choice=ScalarChoice(
                        field_name="choice",
                        legal_values=NEYAM_SHAI_MURAD_MAY_CHOICES,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": NEYAM_SHAI_MURAD_NAME,
                            "damaged_player": damaged_player,
                            "target_card_ref": target_card_ref,
                            "responder": actor,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "opponent_choose":
            candidates = _graveyard_permanent_candidates(context.query, actor)
            if not candidates:
                intent = NeyamShaiMuradTradeIntent(
                    actor=actor,
                    damaged_player=damaged_player,
                    target_card_ref=target_card_ref,
                    expected_target_logical_id=target_logical_id,
                    may_return=True,
                    chosen_card_ref=None,
                    reason=NEYAM_SHAI_MURAD_NAME,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason=f"{NEYAM_SHAI_MURAD_NAME}: no permanent cards in {actor}'s graveyard.",
                    ),
                )
            if len(candidates) == 1:
                intent = NeyamShaiMuradTradeIntent(
                    actor=actor,
                    damaged_player=damaged_player,
                    target_card_ref=target_card_ref,
                    expected_target_logical_id=target_logical_id,
                    may_return=True,
                    chosen_card_ref=candidates[0],
                    reason=NEYAM_SHAI_MURAD_NAME,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason=f"{NEYAM_SHAI_MURAD_NAME}: single permanent card in {actor}'s graveyard.",
                    ),
                )
            continuation = FrozenMap(
                {
                    "op": NEYAM_SHAI_MURAD_OP,
                    "p2_b3_35_version": 1,
                    "player": damaged_player,
                    "_actor": actor,
                    "_damaged_player": damaged_player,
                    "_target_card_ref": target_card_ref,
                    "_target_logical_id": target_logical_id,
                    "_phase": "opponent_choose",
                    "_candidates": candidates,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{NEYAM_SHAI_MURAD_NAME}: Choose a permanent card in {actor}'s graveyard "
                        f"to put onto the battlefield under {actor}'s control."
                    ),
                    choice=ObjectChoice(
                        "card",
                        candidates,
                        ("graveyard",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": NEYAM_SHAI_MURAD_NAME,
                            "damaged_player": damaged_player,
                            "target_card_ref": target_card_ref,
                            "responder": damaged_player,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        raise SemanticChoiceError(f"Unknown Neyam Shai Murad phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        if effect.get("p2_b3_35_version") != 1:
            raise SemanticChoiceError("Neyam Shai Murad continuation is invalid")
        actor = effect.get("_actor")
        damaged_player = effect.get("_damaged_player")
        target_card_ref = effect.get("_target_card_ref")
        target_logical_id = effect.get("_target_logical_id")
        phase = str(effect.get("_phase") or "may_return")

        if phase == "may_return":
            choice = response.get("choice")
            if type(choice) is not str or choice not in NEYAM_SHAI_MURAD_MAY_CHOICES:
                raise SemanticChoiceError(
                    f"Neyam Shai Murad choice must be one of {NEYAM_SHAI_MURAD_MAY_CHOICES}, got {choice!r}"
                )
            if choice == "no":
                return SemanticChoiceCompletion(
                    intents=(
                        NeyamShaiMuradTradeIntent(
                            actor=actor,
                            damaged_player=damaged_player,
                            target_card_ref=target_card_ref,
                            expected_target_logical_id=target_logical_id,
                            may_return=False,
                            reason=NEYAM_SHAI_MURAD_NAME,
                        ),
                    )
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": NEYAM_SHAI_MURAD_OP,
                            "p2_b3_35_version": 1,
                            "player": damaged_player,
                            "_actor": actor,
                            "_damaged_player": damaged_player,
                            "_target_card_ref": target_card_ref,
                            "_target_logical_id": target_logical_id,
                            "_phase": "opponent_choose",
                            "_candidates": (),
                        }
                    ),
                ),
            )

        if phase == "opponent_choose":
            candidates = effect.get("_candidates")
            if not isinstance(candidates, (list, tuple)) or not candidates:
                raise SemanticChoiceError("Neyam Shai Murad opponent_choose candidates are missing")
            raw_selected = response.get("card", ())
            if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) != 1:
                raise SemanticChoiceError("Choose exactly one permanent card from the graveyard")
            selected = raw_selected[0]
            if type(selected) is not str or selected not in candidates:
                raise SemanticChoiceError(f"Card {selected!r} is not an eligible permanent card in {actor}'s graveyard")
            del query
            return SemanticChoiceCompletion(
                intents=(
                    NeyamShaiMuradTradeIntent(
                        actor=actor,
                        damaged_player=damaged_player,
                        target_card_ref=target_card_ref,
                        expected_target_logical_id=target_logical_id,
                        may_return=True,
                        chosen_card_ref=selected,
                        reason=NEYAM_SHAI_MURAD_NAME,
                    ),
                )
            )

        raise SemanticChoiceError(f"Unknown Neyam Shai Murad continuation phase: {phase!r}")


# ---------------------------------------------------------------------------
# 2. Out of the Tombs — draw replacement choice
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OutOfTheTombsDrawChoiceHandler:
    operation: str = OUT_OF_THE_TOMBS_DRAW_OP
    handler_id: str = OUT_OF_THE_TOMBS_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.draw_reanimate_or_lose"
    rule_references: tuple[str, ...] = ("104.3c", "121.1", "614.1a", "614.6")
    capability_dependencies: tuple[str, ...] = (OUT_OF_THE_TOMBS_DRAW_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_35_version",
        "_actor",
        "_source_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card", "player_loss")
    replay_fixture: str = "out-of-the-tombs"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_95",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_35_version") != 1:
            raise SemanticChoiceError("Out of the Tombs effect version is invalid")
        actor = effect.get("_actor") or effect.get("actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Out of the Tombs requires a valid actor")

        if _library_size(context.query, actor) > 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"{OUT_OF_THE_TOMBS_NAME}: library is non-empty; draw replacement does not apply.",
                ),
            )

        candidates = _graveyard_creature_candidates(context.query, actor)
        if len(candidates) >= 2:
            continuation = FrozenMap(
                {
                    "op": OUT_OF_THE_TOMBS_DRAW_OP,
                    "p2_b3_35_version": 1,
                    "_actor": actor,
                    "_source_object_id": effect.get("_source_object_id") or effect.get("source_object_id"),
                    "_candidates": candidates,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{OUT_OF_THE_TOMBS_NAME}: Choose a creature card in your graveyard "
                        "to return to the battlefield instead of drawing."
                    ),
                    choice=ObjectChoice(
                        "creature",
                        candidates,
                        ("graveyard",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": OUT_OF_THE_TOMBS_NAME,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        chosen_ref = candidates[0] if len(candidates) == 1 else None
        intent = OutOfTheTombsDrawReplacementIntent(
            actor=actor,
            chosen_creature_ref=chosen_ref,
            source_object_id=effect.get("_source_object_id") or effect.get("source_object_id"),
            reason=OUT_OF_THE_TOMBS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{OUT_OF_THE_TOMBS_NAME}: return {chosen_ref} to the battlefield."
                    if chosen_ref
                    else f"{OUT_OF_THE_TOMBS_NAME}: no creature cards in graveyard; {actor} loses the game."
                ),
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
            effect.get("p2_b3_35_version") != 1
            or type(actor) is not str
            or not actor
            or not isinstance(candidates, (list, tuple))
            or not candidates
        ):
            raise SemanticChoiceError("Out of the Tombs continuation is invalid")

        raw_selected = response.get("creature", ())
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature card to return to the battlefield")
        selected = raw_selected[0]
        if type(selected) is not str or selected not in candidates:
            raise SemanticChoiceError(f"Card {selected!r} is not an eligible creature card in your graveyard")

        return SemanticChoiceCompletion(
            intents=(
                OutOfTheTombsDrawReplacementIntent(
                    actor=actor,
                    chosen_creature_ref=selected,
                    source_object_id=effect.get("_source_object_id"),
                    reason=OUT_OF_THE_TOMBS_NAME,
                ),
            )
        )


P2_B3_35_CHOICE_HANDLERS: tuple[Any, ...] = (
    NeyamShaiMuradChoiceHandler(),
    OutOfTheTombsDrawChoiceHandler(),
)

__all__ = [
    "NeyamShaiMuradChoiceHandler",
    "OutOfTheTombsDrawChoiceHandler",
    "P2_B3_35_CHOICE_HANDLERS",
]
