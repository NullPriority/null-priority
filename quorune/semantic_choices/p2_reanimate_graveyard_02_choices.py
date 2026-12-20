"""Consolidated P2 Stage B choices module: p2_reanimate_graveyard_02_choices.

Bundles: p2_b3_35_choices, p2_b4_21_choices, p2_b5_28_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_reanimate_graveyard_02_runtime import (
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
from ..semantic_runtime.p2_reanimate_graveyard_02_runtime import (
    PYROMANCERS_GOGGLES_CAPABILITY,
    PYROMANCERS_GOGGLES_COPY_HANDLER_ID,
    PYROMANCERS_GOGGLES_COPY_OP,
    PYROMANCERS_GOGGLES_MANA_HANDLER_ID,
    PYROMANCERS_GOGGLES_MANA_OP,
    PYROMANCERS_GOGGLES_NAME,
    RECONSTRUCT_HISTORY_CAPABILITY,
    RECONSTRUCT_HISTORY_HANDLER_ID,
    RECONSTRUCT_HISTORY_NAME,
    RECONSTRUCT_HISTORY_OP,
    RECONSTRUCT_HISTORY_SLOTS,
    PyromancersGogglesCopyIntent,
    PyromancersGogglesManaIntent,
    ReconstructHistoryIntent,
    legal_reconstruct_history_candidates,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.p2_reanimate_graveyard_01_runtime import (
    BEHOLD_COST_CAPABILITY,
    GRIM_REAPER_CAPABILITY,
    GRIM_REAPER_HANDLER_ID,
    GRIM_REAPER_MANA_COST,
    GRIM_REAPER_OP,
    HULKS_THUNDERCLAP_BEHOLD_HANDLER_ID,
    HULKS_THUNDERCLAP_BEHOLD_OP,
    HULKS_THUNDERCLAP_BEHOLD_SUBTYPE,
    HULKS_THUNDERCLAP_CAPABILITY,
    HULKS_THUNDERCLAP_HANDLER_ID,
    HULKS_THUNDERCLAP_OP,
    GrimReaperReanimateIntent,
    HulksThunderclapBeholdIntent,
    HulksThunderclapResolveIntent,
    _get_behold_rider,
    build_hulks_thunderclap_behold_cost,
    legal_battlefield_creatures,
    legal_controlled_creatures,
    legal_gamma_behold_candidates,
    legal_graveyard_creatures,
    legal_noncreature_art_or_ench,
)


# === p2_b3_35_choices ===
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


# === p2_b4_21_choices ===
def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "refs" in response:
            raw = response["refs"]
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


# ---------------------------------------------------------------------------
# 1. Pyromancer's Goggles — mana ability
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PyromancersGogglesManaChoiceHandler:
    operation: str = PYROMANCERS_GOGGLES_MANA_OP
    handler_id: str = PYROMANCERS_GOGGLES_MANA_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.add_r_delayed_copy_red_instant_or_sorcery"
    rule_references: tuple[str, ...] = ("400.7", "603.7", "605.1a", "707.10")
    capability_dependencies: tuple[str, ...] = (PYROMANCERS_GOGGLES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_21_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool", "players.stats", "annotations")
    replay_fixture: str = "pyromancers-goggles-mana"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_141",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Pyromancer's Goggles"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Pyromancer's Goggles requires an actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                PyromancersGogglesManaIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(reason="pyromancers_goggles_mana_auto_add"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Pyromancer's Goggles mana ability has no interactive choice step"
        )


# ---------------------------------------------------------------------------
# 2. Pyromancer's Goggles — delayed copy trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PyromancersGogglesCopyChoiceHandler:
    operation: str = PYROMANCERS_GOGGLES_COPY_OP
    handler_id: str = PYROMANCERS_GOGGLES_COPY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed_copy_red_instant_or_sorcery"
    rule_references: tuple[str, ...] = ("400.7", "603.7", "707.10")
    capability_dependencies: tuple[str, ...] = (PYROMANCERS_GOGGLES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_21_version",
        "_actor",
        "_source_ref",
        "spell_ref",
        "original_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "spell_ref",
        "original_targets",
    )
    mutation_path: tuple[str, ...] = ("stack", "annotations")
    replay_fixture: str = "pyromancers-goggles-copy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_141",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Pyromancer's Goggles copy trigger"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        original_targets = tuple(str(t) for t in (effect.get("original_targets") or ()) if t)
        if not actor or not spell_ref:
            raise SemanticChoiceError(
                "Pyromancer's Goggles copy trigger requires actor and spell_ref"
            )

        cont = dict(effect)
        cont["original_targets"] = list(original_targets)

        request = SemanticChoiceRequest(
            prompt="You may choose new targets for the Pyromancer's Goggles copy (leave empty to keep original targets).",
            choice=ObjectChoice(
                field_name="new_targets",
                legal_refs=original_targets,
                zones=("battlefield", "stack", "players"),
                minimum=0,
                maximum=len(original_targets),
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PYROMANCERS_GOGGLES_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "spell_ref": spell_ref,
                    "original_targets": original_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Pyromancer's Goggles copy trigger"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        new_targets = _extract_selected_refs(response, "new_targets")
        return SemanticChoiceCompletion(
            intents=(
                PyromancersGogglesCopyIntent(
                    actor=actor,
                    source_ref=source_ref,
                    spell_ref=spell_ref,
                    new_targets=new_targets,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Reconstruct History
# ---------------------------------------------------------------------------

def _assign_selected_to_slots(
    selected_refs: tuple[str, ...],
    slot_candidates: Mapping[str, tuple[str, ...]],
) -> dict[str, str]:
    """Validate and assign flat selected refs to at most one slot each using
    exact backtracking so multi-type cards fill an available matching slot."""
    if len(selected_refs) != len(set(selected_refs)):
        raise SemanticChoiceError(
            f"Reconstruct History cannot target the same card multiple times: {selected_refs!r}"
        )
    all_candidates = {ref for refs in slot_candidates.values() for ref in refs}
    for ref in selected_refs:
        if ref not in all_candidates:
            raise SemanticChoiceError(
                f"Reconstruct History target is not a legal card in your graveyard: {ref!r}"
            )

    eligible: list[tuple[str, tuple[str, ...]]] = []
    for ref in selected_refs:
        slots = tuple(
            slot for slot in RECONSTRUCT_HISTORY_SLOTS if ref in slot_candidates.get(slot, ())
        )
        eligible.append((ref, slots))
    # Assign most-constrained cards first for fast backtracking.
    eligible.sort(key=lambda item: len(item[1]))

    assignment: dict[str, str] = {}

    def _backtrack(idx: int) -> bool:
        if idx == len(eligible):
            return True
        ref, slots = eligible[idx]
        for slot in slots:
            if slot in assignment:
                continue
            assignment[slot] = ref
            if _backtrack(idx + 1):
                return True
            del assignment[slot]
        return False

    if not _backtrack(0):
        raise SemanticChoiceError(
            f"Reconstruct History selection exceeds one target per card type: {selected_refs!r}"
        )
    return assignment


@dataclass(frozen=True, slots=True)
class ReconstructHistoryChoiceHandler:
    operation: str = RECONSTRUCT_HISTORY_OP
    handler_id: str = RECONSTRUCT_HISTORY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.return_typed_graveyard_cards_exile_self"
    rule_references: tuple[str, ...] = ("115.3", "608.2b", "701.10")
    capability_dependencies: tuple[str, ...] = (RECONSTRUCT_HISTORY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_21_version",
        "_actor",
        "_source_ref",
        "_slot_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "slot_candidates",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("zones.graveyard", "zones.hand", "zones.exile")
    replay_fixture: str = "reconstruct-history-return-and-exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_141",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Reconstruct History"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Reconstruct History requires an actor")

        slot_candidates = legal_reconstruct_history_candidates(context, actor)
        all_candidates = tuple(
            sorted({ref for refs in slot_candidates.values() for ref in refs})
        )
        if not all_candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    ReconstructHistoryIntent(
                        actor=actor,
                        source_ref=source_ref,
                    ),
                ),
                auto_continue=AutoContinue(reason="no_legal_graveyard_targets_exile_self"),
            )

        cont = dict(effect)
        cont["_slot_candidates"] = {
            slot: list(refs) for slot, refs in slot_candidates.items()
        }
        request = SemanticChoiceRequest(
            prompt=(
                "Choose up to one artifact, enchantment, instant, sorcery, and "
                "planeswalker card from your graveyard to return to your hand."
            ),
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=all_candidates,
                zones=("graveyard",),
                minimum=0,
                maximum=min(len(RECONSTRUCT_HISTORY_SLOTS), len(all_candidates)),
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": RECONSTRUCT_HISTORY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "slot_candidates": {
                        slot: tuple(refs) for slot, refs in slot_candidates.items()
                    },
                    "candidate_refs": all_candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Reconstruct History"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        raw_slots = effect.get("_slot_candidates")
        if isinstance(raw_slots, Mapping):
            slot_candidates: dict[str, tuple[str, ...]] = {
                slot: tuple(str(r) for r in raw_slots.get(slot, ()))
                for slot in RECONSTRUCT_HISTORY_SLOTS
            }
        else:
            slot_candidates = legal_reconstruct_history_candidates(context, actor)

        # Accept either explicit per-slot mapping OR flat selected_refs list.
        assignment: dict[str, str] = {}
        if isinstance(response, Mapping) and any(
            f"{slot}_ref" in response or slot in response
            for slot in RECONSTRUCT_HISTORY_SLOTS
        ):
            seen: set[str] = set()
            for slot in RECONSTRUCT_HISTORY_SLOTS:
                val = response.get(f"{slot}_ref")
                if val is None and slot in response:
                    val = response.get(slot)
                if val is None or val == "":
                    continue
                ref = str(val)
                if ref not in slot_candidates.get(slot, ()):
                    raise SemanticChoiceError(
                        f"Reconstruct History {slot} target {ref!r} is not legal"
                    )
                if ref in seen:
                    raise SemanticChoiceError(
                        f"Reconstruct History cannot target {ref!r} multiple times"
                    )
                seen.add(ref)
                assignment[slot] = ref
        else:
            selected = _extract_selected_refs(response, "selected_refs")
            assignment = _assign_selected_to_slots(selected, slot_candidates)

        return SemanticChoiceCompletion(
            intents=(
                ReconstructHistoryIntent(
                    actor=actor,
                    source_ref=source_ref,
                    artifact_ref=assignment.get("artifact"),
                    enchantment_ref=assignment.get("enchantment"),
                    instant_ref=assignment.get("instant"),
                    sorcery_ref=assignment.get("sorcery"),
                    planeswalker_ref=assignment.get("planeswalker"),
                ),
            ),
        )


P2_B4_21_CHOICE_HANDLERS = (
    PyromancersGogglesManaChoiceHandler(),
    PyromancersGogglesCopyChoiceHandler(),
    ReconstructHistoryChoiceHandler(),
)


# === p2_b5_28_choices ===
def _extract_first_ref(response: Any, *keys: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response and response[0] else None
    if isinstance(response, Mapping):
        for key in (*keys, "selected_ref", "object_ref", "target_ref", "selected_refs"):
            if key in response:
                return _extract_first_ref(response[key])
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, key: str, default: bool = False) -> bool:
    if isinstance(response, Mapping) and key in response:
        return bool(response[key])
    return default


# ---------------------------------------------------------------------------
# 1. Grim Reaper, Lethal Legionnaire
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrimReaperAttacksChoiceHandler:
    handler_id: str = GRIM_REAPER_HANDLER_ID
    operation: str = GRIM_REAPER_OP
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1h", "CR 508.4", "CR 603.12")
    capability_dependencies: tuple[str, ...] = (
        GRIM_REAPER_CAPABILITY,
        "counter.rule.finality",
    )
    mutation_path: tuple[str, ...] = (
        "ZoneMoveIntent with tapped_policy='tapped' and EffectEntryCounter(finality)",
    )

    def prepare(
        self, context: Any, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        actor = effect.get("player") or context.actor
        candidates = legal_graveyard_creatures(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_legal_graveyard_creature_targets",
                ),
                continuation_effect=None,
            )
        mana_cost = str(effect.get("mana_cost") or GRIM_REAPER_MANA_COST)
        request = SemanticChoiceRequest(
            prompt=(
                f"You may pay {mana_cost}. When you do, return target creature card "
                "from your graveyard to the battlefield tapped and attacking with a "
                "finality counter on it."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=tuple(candidates),
                zones=("graveyard",),
                minimum=0,
                maximum=1,
                optional=True,
                owner_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "request_id": f"{self.handler_id}:{context.stack_ref}",
                    "handler_id": self.handler_id,
                    "actor": actor,
                    "choice_kind": "optional_pay_and_target",
                    "mana_cost": mana_cost,
                    "counter": "finality",
                    "tapped": True,
                    "attacking": True,
                    "source_ref": str(effect.get("source_ref") or context.stack_ref),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=None,
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        actor = effect.get("player") or context.actor
        mana_cost = str(effect.get("mana_cost") or GRIM_REAPER_MANA_COST)
        source_ref = str(effect.get("source_ref") or context.stack_ref)
        pay_mana = _extract_bool(response, "pay_mana", default=False)
        card_ref = _extract_first_ref(response, "card_ref", "target_ref")
        if card_ref is not None and not isinstance(response, Mapping):
            pay_mana = True
        if card_ref is not None and isinstance(response, Mapping) and "pay_mana" not in response:
            pay_mana = True

        if not pay_mana or not card_ref:
            intent = GrimReaperReanimateIntent(
                actor=actor,
                stack_ref=context.stack_ref,
                source_ref=source_ref,
                card_ref=None,
                expected_logical_object_id=None,
                pay_mana=False,
                mana_cost=mana_cost,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        legal = legal_graveyard_creatures(context.query, actor)
        if card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal Grim Reaper graveyard target: {card_ref}"
            )
        state = getattr(context.query, "state", context.query)
        expected_loid: str | None = None
        for card in state.cards.values():
            if card.ref == card_ref:
                expected_loid = getattr(card, "logical_object_id", None)
                break
        already_paid = _extract_bool(response, "already_paid", default=False)
        defender_seat = (
            response.get("defender_seat") if isinstance(response, Mapping) else None
        )
        intent = GrimReaperReanimateIntent(
            actor=actor,
            stack_ref=context.stack_ref,
            source_ref=source_ref,
            card_ref=card_ref,
            expected_logical_object_id=expected_loid,
            pay_mana=True,
            mana_cost=mana_cost,
            already_paid=already_paid,
            defender_seat=str(defender_seat) if defender_seat else None,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Hulk's Thunderclap — Behold additional cost
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HulksThunderclapBeholdChoiceHandler:
    handler_id: str = HULKS_THUNDERCLAP_BEHOLD_HANDLER_ID
    operation: str = HULKS_THUNDERCLAP_BEHOLD_OP
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.4", "CR 118.8")
    capability_dependencies: tuple[str, ...] = (BEHOLD_COST_CAPABILITY,)
    mutation_path: tuple[str, ...] = ("PlayerState.stats behold rider",)

    def prepare(
        self, context: Any, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        actor = effect.get("player") or context.actor
        behold_cost = build_hulks_thunderclap_behold_cost()
        bf_refs, hand_refs = legal_gamma_behold_candidates(context.query, actor)
        all_refs = tuple(dict.fromkeys((*bf_refs, *hand_refs)))
        if not all_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_gamma_creature_to_behold"),
                continuation_effect=None,
            )
        zones = tuple(
            z
            for z, refs in (("battlefield", bf_refs), ("hand", hand_refs))
            if refs
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"As an additional cost to cast Hulk's Thunderclap, you may behold "
                f"a {behold_cost.subtype} creature (choose one you control or reveal "
                "one from your hand)."
            ),
            choice=ObjectChoice(
                field_name="beheld_ref",
                legal_refs=all_refs,
                zones=zones,
                minimum=0,
                maximum=1,
                optional=True,
                owner_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "request_id": f"{self.handler_id}:{context.stack_ref}",
                    "handler_id": self.handler_id,
                    "actor": actor,
                    "choice_kind": "optional_behold",
                    "subtype": behold_cost.subtype,
                    "battlefield_refs": bf_refs,
                    "hand_refs": hand_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=None,
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        actor = effect.get("player") or context.actor
        bf_refs, hand_refs = legal_gamma_behold_candidates(context.query, actor)
        beheld_ref = _extract_first_ref(response, "beheld_ref")
        if not beheld_ref:
            return SemanticChoiceCompletion(
                intents=(
                    HulksThunderclapBeholdIntent(
                        actor=actor,
                        stack_ref=context.stack_ref,
                        beheld_ref=None,
                        beheld_zone=None,
                    ),
                )
            )
        if beheld_ref in bf_refs:
            beheld_zone = "battlefield"
        elif beheld_ref in hand_refs:
            beheld_zone = "hand"
        else:
            raise SemanticChoiceError(
                f"Illegal {HULKS_THUNDERCLAP_BEHOLD_SUBTYPE} behold choice: {beheld_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                HulksThunderclapBeholdIntent(
                    actor=actor,
                    stack_ref=context.stack_ref,
                    beheld_ref=beheld_ref,
                    beheld_zone=beheld_zone,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 3. Hulk's Thunderclap — Resolve bite + conditional destroy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HulksThunderclapChoiceHandler:
    handler_id: str = HULKS_THUNDERCLAP_HANDLER_ID
    operation: str = HULKS_THUNDERCLAP_OP
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2b", "CR 701.4", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (HULKS_THUNDERCLAP_CAPABILITY,)
    mutation_path: tuple[str, ...] = ("marked_damage", "ZoneMoveIntent(destroy)")

    def prepare(
        self, context: Any, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        actor = effect.get("player") or context.actor
        controlled = legal_controlled_creatures(context.query, actor)
        all_creatures = legal_battlefield_creatures(context.query)
        rider = _get_behold_rider(context.query, actor, context.stack_ref)
        behold_paid = bool(effect.get("behold_paid") or (rider and rider.get("paid")))
        destroy_targets = (
            legal_noncreature_art_or_ench(context.query) if behold_paid else ()
        )
        if not controlled or len(all_creatures) < 2:
            if not (behold_paid and destroy_targets):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_thunderclap_targets"),
                    continuation_effect=None,
                )
        legal_refs = tuple(dict.fromkeys((*all_creatures, *destroy_targets)))
        max_sel = min(3 if behold_paid else 2, len(legal_refs))
        request = SemanticChoiceRequest(
            prompt=(
                "Choose a creature you control to deal damage equal to its power "
                "to another target creature."
                + (
                    " Also choose a target noncreature artifact or enchantment to destroy."
                    if behold_paid
                    else ""
                )
            ),
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=max_sel,
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "request_id": f"{self.handler_id}:{context.stack_ref}",
                    "handler_id": self.handler_id,
                    "actor": actor,
                    "choice_kind": "bite_and_optional_destroy",
                    "controlled_creatures": controlled,
                    "battlefield_creatures": all_creatures,
                    "behold_paid": behold_paid,
                    "destroy_targets": destroy_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=None,
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        actor = effect.get("player") or context.actor
        rider = _get_behold_rider(context.query, actor, context.stack_ref)
        behold_paid = bool(effect.get("behold_paid") or (rider and rider.get("paid")))

        src_ref: str | None = None
        dst_ref: str | None = None
        destroy_ref: str | None = None
        if isinstance(response, Mapping):
            src_ref = _extract_first_ref(response.get("source_creature_ref"))
            dst_ref = _extract_first_ref(response.get("target_creature_ref"))
            destroy_ref = _extract_first_ref(response.get("destroy_target_ref"))
            if "behold_paid" in response:
                behold_paid = bool(response["behold_paid"])

        controlled = legal_controlled_creatures(context.query, actor)
        all_creatures = legal_battlefield_creatures(context.query)
        if src_ref is not None and src_ref not in controlled:
            raise SemanticChoiceError(
                f"Illegal Hulk's Thunderclap source creature: {src_ref}"
            )
        if dst_ref is not None and (dst_ref not in all_creatures or dst_ref == src_ref):
            raise SemanticChoiceError(
                f"Illegal Hulk's Thunderclap target creature: {dst_ref}"
            )
        if behold_paid and destroy_ref is not None:
            legal_destroy = legal_noncreature_art_or_ench(context.query)
            if destroy_ref not in legal_destroy:
                raise SemanticChoiceError(
                    f"Illegal Hulk's Thunderclap destroy target: {destroy_ref}"
                )
        elif not behold_paid:
            destroy_ref = None

        return SemanticChoiceCompletion(
            intents=(
                HulksThunderclapResolveIntent(
                    actor=actor,
                    stack_ref=context.stack_ref,
                    source_creature_ref=src_ref,
                    target_creature_ref=dst_ref,
                    behold_paid=behold_paid,
                    destroy_target_ref=destroy_ref,
                ),
            )
        )


P2_B5_28_CHOICE_HANDLERS = (
    GrimReaperAttacksChoiceHandler(),
    HulksThunderclapBeholdChoiceHandler(),
    HulksThunderclapChoiceHandler(),
)


__all__ = [
    "NeyamShaiMuradChoiceHandler",
    "OutOfTheTombsDrawChoiceHandler",
    "P2_B3_35_CHOICE_HANDLERS",
    "GrimReaperAttacksChoiceHandler",
    "HulksThunderclapBeholdChoiceHandler",
    "HulksThunderclapChoiceHandler",
    "P2_B5_28_CHOICE_HANDLERS",
]
