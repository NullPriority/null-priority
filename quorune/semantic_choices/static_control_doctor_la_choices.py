"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-188``
(``p2-b5-08``).

1. ``ImADoctorNotAChoiceHandler`` — Selects one target creature you control
   (respecting shroud and protection from green/instants/everything), then emits
   ``ImADoctorNotAIntent`` to put a +1/+1 counter on it, untap it, give it
   +1/+1 until end of turn, and make it a Doctor until end of turn (losing all
   other creature types).
2. ``LaAnNoonienSinghChoiceHandler`` — Checks whether creatures you control
   have total effective power 8 or greater (non-intervening 'while' trigger
   condition). If met, selects one target creature (respecting shroud, hexproof
   on opponents' creatures, and protection from red/creatures/everything) and
   emits ``LaAnNoonienSinghIntent`` so it can't block this turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_doctor_la_runtime import (
    IM_A_DOCTOR_CAPABILITY,
    IM_A_DOCTOR_HANDLER_ID,
    IM_A_DOCTOR_NAME,
    IM_A_DOCTOR_OP,
    LAAN_CAPABILITY,
    LAAN_HANDLER_ID,
    LAAN_NAME,
    LAAN_OP,
    ImADoctorNotAIntent,
    LaAnNoonienSinghIntent,
    _current_turn_sequence,
    laan_trigger_condition_met,
    legal_im_a_doctor_targets,
    legal_laan_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str = "target_ref") -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_single_ref(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "selected_ref", "chosen_ref", "ref"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. I'm a Doctor, Not a . . .
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImADoctorNotAChoiceHandler:
    operation: str = IM_A_DOCTOR_OP
    handler_id: str = IM_A_DOCTOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_untap_pump_set_creature_type"
    face_names: frozenset[str] = frozenset({IM_A_DOCTOR_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "122.1a",
        "205.1b",
        "400.7",
        "514.2",
        "608.2b",
        "611.2a",
        "613.1d",
        "613.4c",
        "701.20b",
    )
    capability_dependencies: tuple[str, ...] = (IM_A_DOCTOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_08_version",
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
        "cards.counters",
        "cards.tapped",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "im_a_doctor_not_a_counter_untap_doctor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_188",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_08_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_08_version for I'm a Doctor, Not a . . ."
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_im_a_doctor_targets(context, actor)

        if "target_ref" in effect and effect.get("target_ref"):
            preset = str(effect["target_ref"])
            if preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {IM_A_DOCTOR_NAME}: {preset}"
                )
            intent = ImADoctorNotAIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": IM_A_DOCTOR_OP,
                        "p2_b5_08_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = ImADoctorNotAIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": IM_A_DOCTOR_OP,
                        "p2_b5_08_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=legal_refs,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target creature you control for {IM_A_DOCTOR_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": IM_A_DOCTOR_NAME,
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
                    "op": IM_A_DOCTOR_OP,
                    "p2_b5_08_version": 1,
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
        if effect.get("p2_b5_08_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_08_version for I'm a Doctor, Not a . . ."
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_im_a_doctor_targets(context, actor)

        target_ref = ""
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
        elif response is not None:
            target_ref = _extract_single_ref(response, "target_ref")

        if target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {IM_A_DOCTOR_NAME}: {target_ref}"
            )

        intent = ImADoctorNotAIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. La'An Noonien-Singh, Security
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LaAnNoonienSinghChoiceHandler:
    operation: str = LAAN_OP
    handler_id: str = LAAN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_total_power_cant_block"
    face_names: frozenset[str] = frozenset({LAAN_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "400.7",
        "508.1m",
        "509.1b",
        "514.2",
        "603.2",
        "608.2b",
        "611.2a",
    )
    capability_dependencies: tuple[str, ...] = (LAAN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_08_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "trigger_condition_met",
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
        "players.stats",
    )
    replay_fixture: str = "laan_noonien_singh_attack_cant_block"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_188",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_08_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_08_version for La'An Noonien-Singh, Security"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "trigger_condition_met" in effect and effect.get("trigger_condition_met") is not None:
            cond_met = bool(effect["trigger_condition_met"])
        else:
            cond_met = laan_trigger_condition_met(context, actor)

        if not cond_met:
            intent = LaAnNoonienSinghIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                trigger_condition_met=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LAAN_OP,
                        "p2_b5_08_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                        "trigger_condition_met": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="total_power_below_8",
                    prepend_effects=(),
                ),
            )

        legal_refs = legal_laan_targets(context, actor)

        if "target_ref" in effect and effect.get("target_ref"):
            preset = str(effect["target_ref"])
            if preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {LAAN_NAME}: {preset}"
                )
            intent = LaAnNoonienSinghIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=preset,
                trigger_condition_met=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LAAN_OP,
                        "p2_b5_08_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": preset,
                        "trigger_condition_met": True,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = LaAnNoonienSinghIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                trigger_condition_met=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LAAN_OP,
                        "p2_b5_08_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                        "trigger_condition_met": True,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=legal_refs,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target creature that can't block this turn for {LAAN_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": LAAN_NAME,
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
                    "op": LAAN_OP,
                    "p2_b5_08_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "trigger_condition_met": True,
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
        if effect.get("p2_b5_08_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_08_version for La'An Noonien-Singh, Security"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        cond_met = bool(effect.get("trigger_condition_met", True))

        if not cond_met:
            intent = LaAnNoonienSinghIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                trigger_condition_met=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(
                intents=(intent,),
                prepend_effects=(),
            )

        legal_refs = legal_laan_targets(context, actor)
        target_ref = ""
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
        elif response is not None:
            target_ref = _extract_single_ref(response, "target_ref")

        if target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {LAAN_NAME}: {target_ref}"
            )

        intent = LaAnNoonienSinghIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            trigger_condition_met=True,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_08_CHOICE_HANDLERS = (
    ImADoctorNotAChoiceHandler(),
    LaAnNoonienSinghChoiceHandler(),
)
