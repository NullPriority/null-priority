"""Consolidated P2 Stage B choices module: static_control_05_choices.

Bundles: p2_b3_58_choices, p2_b5_13_choices, p2_b7_07_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_risky_squee_runtime import (
    RISKY_MOVE_CHOOSE_OPPONENT_HANDLER_ID,
    RISKY_MOVE_CHOOSE_OPPONENT_OP,
    RISKY_MOVE_GAIN_CONTROL_CAPABILITY,
    RISKY_MOVE_GAIN_CONTROL_HANDLER_ID,
    RISKY_MOVE_GAIN_CONTROL_OP,
    RISKY_MOVE_NAME,
    RISKY_MOVE_UPKEEP_CAPABILITY,
    RISKY_MOVE_UPKEEP_HANDLER_ID,
    RISKY_MOVE_UPKEEP_OP,
    SQUEES_REVENGE_CAPABILITY,
    SQUEES_REVENGE_HANDLER_ID,
    SQUEES_REVENGE_NAME,
    SQUEES_REVENGE_OP,
    VALID_COIN_CALLS,
    RiskyMoveFlipIntent,
    RiskyMoveUpkeepIntent,
    SqueesRevengeIntent,
    controlled_creature_refs,
    live_opponents,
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
from ..semantic_runtime.static_control_vow_go_runtime import (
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
from ..semantic_runtime.static_control_bruenor_choose_runtime import (
    BRUENOR_BONUS_CAPABILITY,
    BRUENOR_BONUS_HANDLER_ID,
    BRUENOR_BONUS_OP,
    BRUENOR_EQUIP_CAPABILITY,
    BRUENOR_EQUIP_HANDLER_ID,
    BRUENOR_EQUIP_OP,
    BRUENOR_NAME,
    CHOOSE_YOUR_WEAPON_CAPABILITY,
    CHOOSE_YOUR_WEAPON_HANDLER_ID,
    CHOOSE_YOUR_WEAPON_MODE_ARCHERY,
    CHOOSE_YOUR_WEAPON_MODE_DOUBLE,
    CHOOSE_YOUR_WEAPON_NAME,
    CHOOSE_YOUR_WEAPON_OP,
    BruenorEquipmentBonusIntent,
    BruenorFreeEquipIntent,
    ChooseYourWeaponResolveIntent,
    _legal_choose_your_weapon_modes,
    _legal_creature_target_refs,
    _legal_flying_creature_target_refs,
    bruenor_first_equip_used_this_turn,
)
from .semantic_choice_helpers_01 import shared_extract_single_ref_da9b516e as _extract_single_ref


# === p2_b3_58_choices ===
def _extract_call(value: Mapping[str, Any]) -> str:
    raw = value.get("call", value.get("_call", "heads"))
    if raw is None:
        return "heads"
    if raw not in VALID_COIN_CALLS:
        raise SemanticChoiceError(f"Coin call must be one of {VALID_COIN_CALLS!r}")
    return str(raw)


# ---------------------------------------------------------------------------
# 1. Risky Move — upkeep control transfer trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RiskyMoveUpkeepChoiceHandler:
    operation: str = RISKY_MOVE_UPKEEP_OP
    handler_id: str = RISKY_MOVE_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_control_transfer"
    rule_references: tuple[str, ...] = ("603.2", "613.1b")
    capability_dependencies: tuple[str, ...] = (RISKY_MOVE_UPKEEP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_58_version",
        "_actor",
        "_source_ref",
        "_upkeep_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "upkeep_player")
    mutation_path: tuple[str, ...] = ("control",)
    replay_fixture: str = "risky-move-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_118",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_58_version") != 1:
            raise SemanticChoiceError("Risky Move upkeep effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Risky Move upkeep requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Risky Move upkeep requires a valid source_ref")
        upkeep_player = effect.get("_upkeep_player")
        if type(upkeep_player) is not str or not upkeep_player:
            state = getattr(context, "state", None)
            upkeep_player = getattr(state, "active_player", None) or actor

        intent = RiskyMoveUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            upkeep_player=str(upkeep_player),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="risky_move_upkeep_transfer"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Risky Move upkeep handler auto-continues and does not accept responses")


# ---------------------------------------------------------------------------
# 2. Risky Move — gain-control trigger (step 1: choose creature)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RiskyMoveGainControlChoiceHandler:
    operation: str = RISKY_MOVE_GAIN_CONTROL_OP
    handler_id: str = RISKY_MOVE_GAIN_CONTROL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.gain_control_coin_flip"
    rule_references: tuple[str, ...] = ("603.2", "613.1b", "705.2")
    capability_dependencies: tuple[str, ...] = (RISKY_MOVE_GAIN_CONTROL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_58_version",
        "_actor",
        "_source_ref",
        "_call",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_creatures")
    mutation_path: tuple[str, ...] = ("control",)
    replay_fixture: str = "risky-move-gain-control"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_118",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_58_version") != 1:
            raise SemanticChoiceError("Risky Move gain-control effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Risky Move gain-control requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Risky Move gain-control requires a valid source_ref")
        call = _extract_call(effect)

        opponents = live_opponents(context, actor)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="risky_move_no_opponents"),
            )

        creatures = controlled_creature_refs(context, actor)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(
                    RiskyMoveFlipIntent(
                        actor=actor,
                        source_ref=source_ref,
                        creature_ref=None,
                        opponent=opponents[0],
                        call=call,
                    ),
                ),
                auto_continue=AutoContinue(reason="risky_move_no_creatures"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_call": call,
                "_legal_creatures": creatures,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{RISKY_MOVE_NAME}: Choose a creature you control.",
                choice=ObjectChoice(
                    field_name="creature_ref",
                    legal_refs=creatures,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RISKY_MOVE_NAME,
                        "source_ref": source_ref,
                        "legal_creatures": creatures,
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
        if "creature_ref" not in response:
            raise SemanticChoiceError("Risky Move requires a 'creature_ref' choice")
        raw_ref = response["creature_ref"]
        if isinstance(raw_ref, (list, tuple)):
            if len(raw_ref) != 1:
                raise SemanticChoiceError("Risky Move requires choosing exactly one creature")
            chosen_ref = raw_ref[0]
        else:
            chosen_ref = raw_ref
        if type(chosen_ref) is not str or not chosen_ref:
            raise SemanticChoiceError("Risky Move creature_ref must be a nonempty string")

        legal = tuple(continuation.get("_legal_creatures", ()))
        if chosen_ref not in legal:
            raise SemanticChoiceError(f"Chosen creature {chosen_ref!r} is not legal for {RISKY_MOVE_NAME}")

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        call = _extract_call(response) if "call" in response else _extract_call(continuation)

        next_effect = FrozenMap(
            {
                "op": RISKY_MOVE_CHOOSE_OPPONENT_OP,
                "p2_b3_58_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_chosen_creature_ref": chosen_ref,
                "_call": call,
            }
        )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(next_effect,),
        )


# ---------------------------------------------------------------------------
# 3. Risky Move — gain-control trigger (step 2: choose opponent)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RiskyMoveChooseOpponentChoiceHandler:
    operation: str = RISKY_MOVE_CHOOSE_OPPONENT_OP
    handler_id: str = RISKY_MOVE_CHOOSE_OPPONENT_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.gain_control_coin_flip_opponent"
    rule_references: tuple[str, ...] = ("603.2", "613.1b", "705.2")
    capability_dependencies: tuple[str, ...] = (RISKY_MOVE_GAIN_CONTROL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_58_version",
        "_actor",
        "_source_ref",
        "_chosen_creature_ref",
        "_call",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "chosen_creature_ref",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = ("control",)
    replay_fixture: str = "risky-move-choose-opponent"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_118",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_58_version") != 1:
            raise SemanticChoiceError("Risky Move choose-opponent effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Risky Move choose-opponent requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Risky Move choose-opponent requires a valid source_ref")
        chosen_creature_ref = effect.get("_chosen_creature_ref")
        if chosen_creature_ref is not None and (
            type(chosen_creature_ref) is not str or not chosen_creature_ref
        ):
            raise SemanticChoiceError("Risky Move _chosen_creature_ref must be a nonempty string or None")
        call = _extract_call(effect)

        opponents = live_opponents(context, actor)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="risky_move_no_opponents"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_chosen_creature_ref": chosen_creature_ref,
                "_call": call,
                "_legal_opponents": opponents,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{RISKY_MOVE_NAME}: Choose an opponent.",
                choice=ScalarChoice(
                    field_name="opponent",
                    legal_values=opponents,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RISKY_MOVE_NAME,
                        "source_ref": source_ref,
                        "chosen_creature_ref": chosen_creature_ref,
                        "legal_opponents": opponents,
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
        if "opponent" not in response:
            raise SemanticChoiceError("Risky Move requires an 'opponent' choice")
        opponent = response["opponent"]
        if type(opponent) is not str or not opponent:
            raise SemanticChoiceError("Risky Move opponent must be a nonempty string")
        legal = tuple(continuation.get("_legal_opponents", ()))
        if opponent not in legal:
            raise SemanticChoiceError(f"Chosen opponent {opponent!r} is not legal for {RISKY_MOVE_NAME}")

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        chosen_creature_ref = continuation.get("_chosen_creature_ref")
        call = _extract_call(response) if "call" in response else _extract_call(continuation)

        intent = RiskyMoveFlipIntent(
            actor=actor,
            source_ref=source_ref,
            creature_ref=str(chosen_creature_ref) if chosen_creature_ref is not None else None,
            opponent=opponent,
            call=call,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 4. Squee's Revenge — choose a number, flip coins, draw 2x if all won
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SqueesRevengeChoiceHandler:
    operation: str = SQUEES_REVENGE_OP
    handler_id: str = SQUEES_REVENGE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.coin_flip_draw"
    rule_references: tuple[str, ...] = ("107.1", "705.2")
    capability_dependencies: tuple[str, ...] = (SQUEES_REVENGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_58_version",
        "_actor",
        "_source_ref",
        "_call",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("hand",)
    replay_fixture: str = "squees-revenge"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_118",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_58_version") != 1:
            raise SemanticChoiceError("Squee's Revenge effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Squee's Revenge requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Squee's Revenge requires a valid source_ref")
        call = _extract_call(effect)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_call": call,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{SQUEES_REVENGE_NAME}: Choose a number of coin flips.",
                choice=ScalarChoice(
                    field_name="chosen_number",
                    value_type="integer",
                    minimum=0,
                    maximum=100,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SQUEES_REVENGE_NAME,
                        "source_ref": source_ref,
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
        if "chosen_number" not in response:
            raise SemanticChoiceError("Squee's Revenge requires a 'chosen_number' choice")
        chosen_number = response["chosen_number"]
        if type(chosen_number) is not int or chosen_number < 0:
            raise SemanticChoiceError("Squee's Revenge chosen_number must be a non-negative integer")

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        call = _extract_call(response) if "call" in response else _extract_call(continuation)

        intent = SqueesRevengeIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_number=chosen_number,
            call=call,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_58_CHOICE_HANDLERS: tuple[Any, ...] = (
    RiskyMoveUpkeepChoiceHandler(),
    RiskyMoveGainControlChoiceHandler(),
    RiskyMoveChooseOpponentChoiceHandler(),
    SqueesRevengeChoiceHandler(),
)


# === p2_b5_13_choices ===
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


# === p2_b7_07_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected string response for '{field_name}', got {type(response).__name__}"
    )




class BruenorEquipmentBonusChoiceHandler:
    handler_id: str = BRUENOR_BONUS_HANDLER_ID
    operation: str = BRUENOR_BONUS_OP
    capability: str = BRUENOR_BONUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 301.5", "CR 604.1", "CR 613.4")
    capability_dependencies: tuple[str, ...] = (BRUENOR_BONUS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="static_equipment_bonus_evaluated"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                BruenorEquipmentBonusIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                BruenorEquipmentBonusIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
        )


class BruenorFreeEquipChoiceHandler:
    handler_id: str = BRUENOR_EQUIP_HANDLER_ID
    operation: str = BRUENOR_EQUIP_OP
    capability: str = BRUENOR_EQUIP_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.9", "CR 602.2", "CR 702.6")
    capability_dependencies: tuple[str, ...] = (BRUENOR_EQUIP_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        if bruenor_first_equip_used_this_turn(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="first_equip_already_used_this_turn"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BruenorFreeEquipIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        use_free_equip=False,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BRUENOR_NAME}: pay {{0}} instead of the equip cost for this first equip ability?",
            choice=ScalarChoice(
                field_name="choice",
                legal_values=("use_free_equip", "pay_normal_cost"),
            ),
            public_context=FrozenMap({
                "card_name": BRUENOR_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
            }),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        choice = _extract_scalar(response, "choice")
        if choice not in ("use_free_equip", "pay_normal_cost"):
            raise SemanticChoiceError(f"Illegal choice for {BRUENOR_NAME}: {choice!r}")
        return SemanticChoiceCompletion(
            intents=(
                BruenorFreeEquipIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    use_free_equip=(choice == "use_free_equip"),
                ),
            ),
        )


class ChooseYourWeaponChoiceHandler:
    handler_id: str = CHOOSE_YOUR_WEAPON_HANDLER_ID
    operation: str = CHOOSE_YOUR_WEAPON_OP
    capability: str = CHOOSE_YOUR_WEAPON_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 608.2",
        "CR 700.2",
        "CR 701.9",
    )
    capability_dependencies: tuple[str, ...] = (CHOOSE_YOUR_WEAPON_CAPABILITY,)

    def _targets_for_mode(self, host_or_query: Any, mode: str) -> tuple[str, ...]:
        if mode == CHOOSE_YOUR_WEAPON_MODE_DOUBLE:
            return _legal_creature_target_refs(host_or_query)
        if mode == CHOOSE_YOUR_WEAPON_MODE_ARCHERY:
            return _legal_flying_creature_target_refs(host_or_query)
        return ()

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        selected_mode = effect.get("selected_mode")
        if isinstance(selected_mode, str) and selected_mode:
            legal_refs = self._targets_for_mode(host_or_query, selected_mode)
            if not legal_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_target_for_mode"),
                    continuation_effect=FrozenMap({}),
                )
            prompt = (
                f"{CHOOSE_YOUR_WEAPON_NAME} (Two-Weapon Fighting): choose target creature."
                if selected_mode == CHOOSE_YOUR_WEAPON_MODE_DOUBLE
                else f"{CHOOSE_YOUR_WEAPON_NAME} (Archery): choose target creature with flying."
            )
            request = SemanticChoiceRequest(
                prompt=prompt,
                choice=ObjectChoice(
                    field_name="target_ref",
                    zones=("battlefield",),
                    legal_refs=legal_refs,
                    minimum=1,
                    maximum=min(1, len(legal_refs)),
                ),
                public_context=FrozenMap({
                    "card_name": CHOOSE_YOUR_WEAPON_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "selected_mode": selected_mode,
                }),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )

        legal_modes = _legal_choose_your_weapon_modes(host_or_query)
        if not legal_modes:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_mode_or_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CHOOSE_YOUR_WEAPON_NAME}: choose one mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap({
                "card_name": CHOOSE_YOUR_WEAPON_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
                "legal_modes": list(legal_modes),
            }),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        selected_mode = effect.get("selected_mode")
        if isinstance(selected_mode, str) and selected_mode:
            target_ref = _extract_single_ref(response, "target_ref")
            legal_refs = request.choice.legal_refs
            if target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {CHOOSE_YOUR_WEAPON_NAME} ({selected_mode}): {target_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    ChooseYourWeaponResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=selected_mode,
                        target_ref=target_ref,
                    ),
                ),
            )

        mode = _extract_scalar(response, "mode")
        legal_modes = request.choice.legal_values
        if mode not in legal_modes:
            raise SemanticChoiceError(
                f"Illegal mode for {CHOOSE_YOUR_WEAPON_NAME}: {mode!r}"
            )
        if isinstance(response, Mapping) and "target_ref" in response:
            target_ref = _extract_single_ref(response, "target_ref")
            legal_refs = self._targets_for_mode(host_or_query, mode)
            if target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {CHOOSE_YOUR_WEAPON_NAME} ({mode}): {target_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    ChooseYourWeaponResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=mode,
                        target_ref=target_ref,
                    ),
                ),
            )
        next_effect = dict(effect)
        next_effect["selected_mode"] = mode
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(next_effect),),
        )


P2_B7_07_CHOICE_HANDLERS = (
    BruenorEquipmentBonusChoiceHandler(),
    BruenorFreeEquipChoiceHandler(),
    ChooseYourWeaponChoiceHandler(),
)
