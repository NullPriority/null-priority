"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-165``
(``p2-b4-45``).

1. ``BlatantThieveryChoiceHandler`` — For each active opponent (APNAP order)
   who controls at least one legal targetable permanent, selects one target
   permanent that opponent controls, then indefinitely gains control of each
   chosen permanent.
2. ``FiremindsForesightChoiceHandler`` — Searches controller's library
   sequentially for up to one instant card each with mana value 3, 2, and 1
   (fail-to-find legal, CR 701.19b), reveals and puts each into hand, and
   always shuffles afterward (CR 701.20).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_45_runtime import (
    BLATANT_THIEVERY_CAPABILITY,
    BLATANT_THIEVERY_HANDLER_ID,
    BLATANT_THIEVERY_NAME,
    BLATANT_THIEVERY_OP,
    FIREMIND_CAPABILITY,
    FIREMIND_HANDLER_ID,
    FIREMIND_MANA_VALUES,
    FIREMIND_NAME,
    FIREMIND_OP,
    BlatantThieveryIntent,
    FiremindsForesightIntent,
    _card_by_ref,
    _card_mana_value,
    _current_turn_sequence,
    legal_blatant_thievery_targets_by_opponent,
    legal_fireminds_foresight_targets_by_mv,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_refs_list(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x is not None and str(x))
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_refs",
            "selected_refs",
            "chosen_refs",
            "refs",
        ):
            if key in response:
                return _extract_refs_list(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ()
        return ()
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _validate_blatant_thievery_targets(
    targets_by_opp: Mapping[str, tuple[str, ...]],
    chosen_refs: tuple[str, ...],
) -> tuple[str, ...]:
    ref_to_opp: dict[str, str] = {}
    for opp, refs in targets_by_opp.items():
        for ref in refs:
            ref_to_opp[ref] = opp
    seen_opps: set[str] = set()
    validated: list[str] = []
    for ref in chosen_refs:
        opp = ref_to_opp.get(ref)
        if opp is None:
            raise SemanticChoiceError(
                f"Illegal target for {BLATANT_THIEVERY_NAME}: {ref}"
            )
        if opp in seen_opps:
            raise SemanticChoiceError(
                f"Multiple targets chosen for opponent {opp} on {BLATANT_THIEVERY_NAME}"
            )
        seen_opps.add(opp)
        validated.append(ref)
    return tuple(validated)


def _map_firemind_choices_by_mv(
    context: Any,
    legal_by_mv: Mapping[int, tuple[str, ...]],
    chosen_mv3: str | None,
    chosen_mv2: str | None,
    chosen_mv1: str | None,
    chosen_refs: tuple[str, ...] = (),
) -> tuple[str | None, str | None, str | None]:
    slots: dict[int, str | None] = {
        3: chosen_mv3 or None,
        2: chosen_mv2 or None,
        1: chosen_mv1 or None,
    }
    for mv, ref in list(slots.items()):
        if ref is None:
            continue
        if ref not in legal_by_mv.get(mv, ()):
            raise SemanticChoiceError(
                f"Illegal instant card (MV {mv}) for {FIREMIND_NAME}: {ref}"
            )
    for ref in chosen_refs:
        card = _card_by_ref(context, ref)
        mv = _card_mana_value(context, card) if card is not None else None
        if mv not in FIREMIND_MANA_VALUES or ref not in legal_by_mv.get(mv, ()):
            raise SemanticChoiceError(
                f"Illegal instant card for {FIREMIND_NAME}: {ref}"
            )
        if slots[mv] is not None and slots[mv] != ref:
            raise SemanticChoiceError(
                f"Multiple instant cards with mana value {mv} selected for {FIREMIND_NAME}"
            )
        slots[mv] = ref
    return slots[3], slots[2], slots[1]


# ---------------------------------------------------------------------------
# 1. Blatant Thievery
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BlatantThieveryChoiceHandler:
    operation: str = BLATANT_THIEVERY_OP
    handler_id: str = BLATANT_THIEVERY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.gain_control_target_permanent_per_opponent"
    rule_references: tuple[str, ...] = (
        "115.1",
        "400.7",
        "608.2b",
        "611.2a",
        "613.1b",
    )
    capability_dependencies: tuple[str, ...] = (BLATANT_THIEVERY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_45_version",
        "_actor",
        "_source_ref",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "opponents",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.controller",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "blatant_thievery_steal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_165",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_45_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_45_version for Blatant Thievery"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        targets_by_opp = legal_blatant_thievery_targets_by_opponent(context, actor)
        opponents_with_targets = tuple(
            opp for opp, refs in targets_by_opp.items() if refs
        )
        all_legal = tuple(
            ref
            for opp in opponents_with_targets
            for ref in targets_by_opp[opp]
        )

        # Pre-supplied choice via targets_by_opponent or target_refs.
        if "targets_by_opponent" in effect or "target_refs" in effect:
            raw_refs: list[str] = []
            if isinstance(effect.get("targets_by_opponent"), Mapping):
                for opp in opponents_with_targets:
                    chosen = effect["targets_by_opponent"].get(opp)
                    if chosen:
                        raw_refs.append(str(chosen))
                for opp, chosen in effect["targets_by_opponent"].items():
                    if opp not in opponents_with_targets and chosen:
                        raw_refs.append(str(chosen))
            elif effect.get("target_refs") is not None:
                raw_refs = list(
                    _extract_refs_list(effect.get("target_refs"), "target_refs")
                )
            validated = _validate_blatant_thievery_targets(
                targets_by_opp, tuple(raw_refs)
            )
            intent = BlatantThieveryIntent(
                actor=actor,
                source_ref=source_ref,
                target_refs=validated,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BLATANT_THIEVERY_OP,
                        "p2_b4_45_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": validated,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets",
                    prepend_effects=(),
                ),
            )

        if not all_legal:
            intent = BlatantThieveryIntent(
                actor=actor,
                source_ref=source_ref,
                target_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BLATANT_THIEVERY_OP,
                        "p2_b4_45_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_opponent_permanents",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_refs",
            legal_refs=all_legal,
            zones=("battlefield",),
            minimum=len(opponents_with_targets),
            maximum=len(opponents_with_targets),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"For each opponent, choose target permanent that player "
                f"controls for {BLATANT_THIEVERY_NAME}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": BLATANT_THIEVERY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "opponents": opponents_with_targets,
                    "legal_refs": all_legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BLATANT_THIEVERY_OP,
                    "p2_b4_45_version": 1,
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
        if effect.get("p2_b4_45_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_45_version for Blatant Thievery"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        targets_by_opp = legal_blatant_thievery_targets_by_opponent(context, actor)
        chosen_refs = _extract_refs_list(response, "target_refs")
        validated = _validate_blatant_thievery_targets(targets_by_opp, chosen_refs)
        turn_seq = _current_turn_sequence(context)
        intent = BlatantThieveryIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=validated,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Firemind's Foresight
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FiremindsForesightChoiceHandler:
    operation: str = FIREMIND_OP
    handler_id: str = FIREMIND_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.library_tutor_instants_3_2_1_and_shuffle"
    rule_references: tuple[str, ...] = ("400.7", "701.19", "701.19b", "701.20")
    capability_dependencies: tuple[str, ...] = (FIREMIND_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_45_version",
        "_actor",
        "_source_ref",
        "chosen_mv3",
        "chosen_mv2",
        "chosen_mv1",
    )
    private_data: tuple[str, ...] = ("library_candidates",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mana_values",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.stats",
    )
    replay_fixture: str = "fireminds_foresight_tutor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_165",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_45_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_45_version for Firemind's Foresight"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_by_mv = legal_fireminds_foresight_targets_by_mv(context, actor)
        all_legal = tuple(
            ref for mv in FIREMIND_MANA_VALUES for ref in legal_by_mv[mv]
        )

        # Pre-supplied choice via chosen_mv{3,2,1} or chosen_refs.
        if any(
            k in effect
            for k in ("chosen_mv3", "chosen_mv2", "chosen_mv1", "chosen_refs")
        ):
            mv3, mv2, mv1 = _map_firemind_choices_by_mv(
                context,
                legal_by_mv,
                str(effect["chosen_mv3"]) if effect.get("chosen_mv3") else None,
                str(effect["chosen_mv2"]) if effect.get("chosen_mv2") else None,
                str(effect["chosen_mv1"]) if effect.get("chosen_mv1") else None,
                _extract_refs_list(effect.get("chosen_refs"), "chosen_refs"),
            )
            intent = FiremindsForesightIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_mv3=mv3,
                chosen_mv2=mv2,
                chosen_mv1=mv1,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FIREMIND_OP,
                        "p2_b4_45_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_mv3": mv3,
                        "chosen_mv2": mv2,
                        "chosen_mv1": mv1,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        if not all_legal:
            intent = FiremindsForesightIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_mv3=None,
                chosen_mv2=None,
                chosen_mv1=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FIREMIND_OP,
                        "p2_b4_45_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_mv3": None,
                        "chosen_mv2": None,
                        "chosen_mv1": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_instants_in_library",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_refs",
            legal_refs=all_legal,
            zones=("library",),
            minimum=0,
            maximum=len(FIREMIND_MANA_VALUES),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"Search your library for up to one instant card each with "
                f"mana values 3, 2, and 1 for {FIREMIND_NAME}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": FIREMIND_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mana_values": FIREMIND_MANA_VALUES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FIREMIND_OP,
                    "p2_b4_45_version": 1,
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
        if effect.get("p2_b4_45_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_45_version for Firemind's Foresight"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal_by_mv = legal_fireminds_foresight_targets_by_mv(context, actor)

        if isinstance(response, Mapping) and any(
            k in response for k in ("chosen_mv3", "chosen_mv2", "chosen_mv1")
        ):
            mv3, mv2, mv1 = _map_firemind_choices_by_mv(
                context,
                legal_by_mv,
                str(response["chosen_mv3"]) if response.get("chosen_mv3") else None,
                str(response["chosen_mv2"]) if response.get("chosen_mv2") else None,
                str(response["chosen_mv1"]) if response.get("chosen_mv1") else None,
            )
        else:
            chosen_refs = _extract_refs_list(response, "chosen_refs")
            mv3, mv2, mv1 = _map_firemind_choices_by_mv(
                context,
                legal_by_mv,
                None,
                None,
                None,
                chosen_refs,
            )

        turn_seq = _current_turn_sequence(context)
        intent = FiremindsForesightIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_mv3=mv3,
            chosen_mv2=mv2,
            chosen_mv1=mv1,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_45_CHOICE_HANDLERS = (
    BlatantThieveryChoiceHandler(),
    FiremindsForesightChoiceHandler(),
)
