"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-193``
(``p2-b5-13``).

1. ``VowToEreborChoiceHandler`` — Targets a creature you control, untaps it,
   gives it +2/+2 until end of turn, and if it is a Dwarf optionally attaches
   an Equipment you control to it.
2. ``VowToEreborEquipChoiceHandler`` — Optional follow-up choice when the
   target creature is a Dwarf and the actor controls Equipment.
3. ``GoNutsChoiceHandler`` — Modal choice for Go Nuts!: choose one mode
   (``"counter"`` or ``"fight"``), or both automatically when cast using
   teamwork 3 (reusing ``TeamworkDeclaration``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_13_runtime import (
    GO_NUTS_CAPABILITY,
    GO_NUTS_HANDLER_ID,
    GO_NUTS_MODES,
    GO_NUTS_MODE_COUNTER,
    GO_NUTS_MODE_FIGHT,
    GO_NUTS_NAME,
    GO_NUTS_OP,
    GO_NUTS_TEAMWORK_THRESHOLD,
    VOW_TO_EREBOR_CAPABILITY,
    VOW_TO_EREBOR_EQUIP_HANDLER_ID,
    VOW_TO_EREBOR_EQUIP_OP,
    VOW_TO_EREBOR_HANDLER_ID,
    VOW_TO_EREBOR_NAME,
    VOW_TO_EREBOR_OP,
    GoNutsIntent,
    VowToEreborEquipIntent,
    VowToEreborIntent,
    _card_by_ref,
    _current_turn_sequence,
    _is_dwarf,
    legal_all_creatures,
    legal_creatures_controlled_by,
    legal_equipment_controlled_by,
    legal_opponent_creatures,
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
            "equipment_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        val = response.strip().lower()
        if val in GO_NUTS_MODES:
            return val
    if isinstance(response, Mapping):
        for key in ("mode", "choice", "value"):
            if key in response and isinstance(response[key], str):
                val = response[key].strip().lower()
                if val in GO_NUTS_MODES:
                    return val
    raise SemanticChoiceError(f"Unsupported mode response for {GO_NUTS_NAME}: {response!r}")


# ---------------------------------------------------------------------------
# 1. Vow to Erebor — untap target creature you control, +2/+2, dwarf equip
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VowToEreborChoiceHandler:
    operation: str = VOW_TO_EREBOR_OP
    handler_id: str = VOW_TO_EREBOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.untap_pump_dwarf_equip"
    rule_references: tuple[str, ...] = ("301.5", "613.4c", "701.26")
    capability_dependencies: tuple[str, ...] = (VOW_TO_EREBOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_13_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "equipment_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
        "equipment_refs",
    )
    mutation_path: tuple[str, ...] = (
        "state.cards",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "vow_to_erebor_untap_pump_equip"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_13_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_13_version for {VOW_TO_EREBOR_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_controlled_by(context, actor)
        eq_refs = legal_equipment_controlled_by(context, actor)
        equipment_ref = str(effect.get("equipment_ref") or "") or None

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {VOW_TO_EREBOR_NAME}: {target_ref}"
                )
            intent = VowToEreborIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                equipment_ref=equipment_ref,
                turn_sequence=turn_seq,
            )
            prepend: tuple[dict[str, Any], ...] = ()
            if target_ref is not None and equipment_ref is None and eq_refs:
                card = _card_by_ref(context, target_ref)
                if card is not None and _is_dwarf(context, card):
                    prepend = (
                        {
                            "op": VOW_TO_EREBOR_EQUIP_OP,
                            "p2_b5_13_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "target_ref": target_ref,
                        },
                    )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": VOW_TO_EREBOR_OP,
                        "p2_b5_13_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "equipment_ref": equipment_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=prepend,
                ),
            )

        if not legal:
            intent = VowToEreborIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                equipment_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": VOW_TO_EREBOR_OP,
                        "p2_b5_13_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                        "equipment_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature you control for {VOW_TO_EREBOR_NAME}.",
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
                    "card_name": VOW_TO_EREBOR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "equipment_refs": eq_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": VOW_TO_EREBOR_OP,
                    "p2_b5_13_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "equipment_ref": equipment_ref,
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
        if effect.get("p2_b5_13_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_13_version for {VOW_TO_EREBOR_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_creatures_controlled_by(context, actor)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {VOW_TO_EREBOR_NAME}: {target_ref}"
            )
        equipment_ref = effect.get("equipment_ref")
        if isinstance(response, Mapping) and "equipment_ref" in response:
            equipment_ref = _extract_optional_ref(response.get("equipment_ref"), "equipment_ref")
        equipment_ref = str(equipment_ref) if equipment_ref else None
        turn_seq = _current_turn_sequence(context)
        intent = VowToEreborIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            equipment_ref=equipment_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Vow to Erebor — optional Equipment attach if target is a Dwarf
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VowToEreborEquipChoiceHandler:
    operation: str = VOW_TO_EREBOR_EQUIP_OP
    handler_id: str = VOW_TO_EREBOR_EQUIP_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.dwarf_optional_equip"
    rule_references: tuple[str, ...] = ("301.5",)
    capability_dependencies: tuple[str, ...] = (VOW_TO_EREBOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_13_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "equipment_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
        "legal_equipment_refs",
    )
    mutation_path: tuple[str, ...] = ("state.cards",)
    replay_fixture: str = "vow_to_erebor_dwarf_equip"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_13_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_13_version for {VOW_TO_EREBOR_NAME} (equip)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "") or None
        eq_refs = legal_equipment_controlled_by(context, actor)
        turn_seq = _current_turn_sequence(context)

        if "equipment_ref" in effect or not eq_refs or not target_ref:
            eq_ref = str(effect.get("equipment_ref") or "") or None
            intent = VowToEreborEquipIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                equipment_ref=eq_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": VOW_TO_EREBOR_EQUIP_OP,
                        "p2_b5_13_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "equipment_ref": eq_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_or_no_equipment",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may attach an Equipment you control to Dwarf {target_ref} "
                f"({VOW_TO_EREBOR_NAME})."
            ),
            choice=ObjectChoice(
                field_name="equipment_ref",
                legal_refs=eq_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": VOW_TO_EREBOR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                    "legal_equipment_refs": eq_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": VOW_TO_EREBOR_EQUIP_OP,
                    "p2_b5_13_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_ref": target_ref,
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
        if effect.get("p2_b5_13_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_13_version for {VOW_TO_EREBOR_NAME} (equip)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "") or None
        eq_refs = legal_equipment_controlled_by(context, actor)
        eq_ref = _extract_optional_ref(response, "equipment_ref")
        if eq_ref is not None and eq_ref not in eq_refs:
            raise SemanticChoiceError(
                f"Illegal Equipment for {VOW_TO_EREBOR_NAME}: {eq_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = VowToEreborEquipIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            equipment_ref=eq_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Go Nuts! — Teamwork 3 modal (+1/+1 counter / fight / both)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GoNutsChoiceHandler:
    operation: str = GO_NUTS_OP
    handler_id: str = GO_NUTS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_modal_counter_or_fight"
    rule_references: tuple[str, ...] = ("118.8", "608.2c", "700.2", "701.12")
    capability_dependencies: tuple[str, ...] = (GO_NUTS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_13_version",
        "_actor",
        "_source_ref",
        "teamwork_declared",
        "teamwork_tap_refs",
        "mode",
        "counter_target_ref",
        "fight_source_ref",
        "fight_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "teamwork_declared",
        "teamwork_threshold",
        "all_creature_refs",
        "own_creature_refs",
        "opponent_creature_refs",
    )
    mutation_path: tuple[str, ...] = ("state.cards",)
    replay_fixture: str = "go_nuts_teamwork_modal_fight"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_13_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_13_version for {GO_NUTS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        teamwork_declared = bool(effect.get("teamwork_declared", False))
        raw_tap_refs = effect.get("teamwork_tap_refs") or ()
        teamwork_tap_refs = tuple(str(r) for r in raw_tap_refs)

        counter_target_ref = str(effect.get("counter_target_ref") or "") or None
        fight_source_ref = str(effect.get("fight_source_ref") or "") or None
        fight_target_ref = str(effect.get("fight_target_ref") or "") or None

        if teamwork_declared:
            intent = GoNutsIntent(
                actor=actor,
                source_ref=source_ref,
                teamwork_declared=True,
                teamwork_tap_refs=teamwork_tap_refs,
                modes=GO_NUTS_MODES,
                counter_target_ref=counter_target_ref,
                fight_source_ref=fight_source_ref,
                fight_target_ref=fight_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GO_NUTS_OP,
                        "p2_b5_13_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "teamwork_declared": True,
                        "teamwork_tap_refs": teamwork_tap_refs,
                        "counter_target_ref": counter_target_ref,
                        "fight_source_ref": fight_source_ref,
                        "fight_target_ref": fight_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="teamwork_choose_both",
                    prepend_effects=(),
                ),
            )

        raw_mode = effect.get("mode")
        if isinstance(raw_mode, str) and raw_mode.strip().lower() in GO_NUTS_MODES:
            mode = raw_mode.strip().lower()
            intent = GoNutsIntent(
                actor=actor,
                source_ref=source_ref,
                teamwork_declared=False,
                teamwork_tap_refs=(),
                modes=(mode,),
                counter_target_ref=counter_target_ref,
                fight_source_ref=fight_source_ref,
                fight_target_ref=fight_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GO_NUTS_OP,
                        "p2_b5_13_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "teamwork_declared": False,
                        "teamwork_tap_refs": (),
                        "mode": mode,
                        "counter_target_ref": counter_target_ref,
                        "fight_source_ref": fight_source_ref,
                        "fight_target_ref": fight_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mode",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one mode for {GO_NUTS_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=GO_NUTS_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GO_NUTS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "teamwork_declared": False,
                    "teamwork_threshold": GO_NUTS_TEAMWORK_THRESHOLD,
                    "all_creature_refs": legal_all_creatures(context),
                    "own_creature_refs": legal_creatures_controlled_by(context, actor),
                    "opponent_creature_refs": legal_opponent_creatures(context, actor),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": GO_NUTS_OP,
                    "p2_b5_13_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "teamwork_declared": False,
                    "teamwork_tap_refs": (),
                    "counter_target_ref": counter_target_ref,
                    "fight_source_ref": fight_source_ref,
                    "fight_target_ref": fight_target_ref,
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
        if effect.get("p2_b5_13_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_13_version for {GO_NUTS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        teamwork_declared = bool(effect.get("teamwork_declared", False))
        raw_tap_refs = effect.get("teamwork_tap_refs") or ()
        teamwork_tap_refs = tuple(str(r) for r in raw_tap_refs)

        counter_target_ref = effect.get("counter_target_ref")
        fight_source_ref = effect.get("fight_source_ref")
        fight_target_ref = effect.get("fight_target_ref")
        if isinstance(response, Mapping):
            if "counter_target_ref" in response:
                counter_target_ref = _extract_optional_ref(
                    response.get("counter_target_ref"), "counter_target_ref"
                )
            if "fight_source_ref" in response:
                fight_source_ref = _extract_optional_ref(
                    response.get("fight_source_ref"), "fight_source_ref"
                )
            if "fight_target_ref" in response:
                fight_target_ref = _extract_optional_ref(
                    response.get("fight_target_ref"), "fight_target_ref"
                )

        modes = GO_NUTS_MODES if teamwork_declared else (_extract_mode(response),)
        turn_seq = _current_turn_sequence(context)
        intent = GoNutsIntent(
            actor=actor,
            source_ref=source_ref,
            teamwork_declared=teamwork_declared,
            teamwork_tap_refs=teamwork_tap_refs,
            modes=modes,
            counter_target_ref=str(counter_target_ref) if counter_target_ref else None,
            fight_source_ref=str(fight_source_ref) if fight_source_ref else None,
            fight_target_ref=str(fight_target_ref) if fight_target_ref else None,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_13_CHOICE_HANDLERS = (
    VowToEreborChoiceHandler(),
    VowToEreborEquipChoiceHandler(),
    GoNutsChoiceHandler(),
)
