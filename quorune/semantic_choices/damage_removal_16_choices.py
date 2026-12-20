"""Consolidated P2 Stage B choices module: damage_removal_16_choices.

Bundles: p2_b4_46_choices, p2_b7_03_choices, p2_b7_11_choices, p2_b7_41_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_04_runtime import (
    GIGANTOPLASM_CAPABILITY,
    GIGANTOPLASM_CLONE_HANDLER_ID,
    GIGANTOPLASM_CLONE_OP,
    GIGANTOPLASM_NAME,
    GIGANTOPLASM_SET_PT_HANDLER_ID,
    GIGANTOPLASM_SET_PT_OP,
    GRAVE_PERIL_CAPABILITY,
    GRAVE_PERIL_ETB_HANDLER_ID,
    GRAVE_PERIL_ETB_OP,
    GRAVE_PERIL_NAME,
    GigantoplasmCloneIntent,
    GigantoplasmSetPtIntent,
    GravePerilEtbIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_copy_targets_for_gigantoplasm,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import shared_resolve_actor_d65c6cbd as _resolve_actor
from ..semantic_runtime.damage_removal_consuming_burning_runtime import (
    BURNING_HANDS_CAPABILITY,
    BURNING_HANDS_HANDLER_ID,
    BURNING_HANDS_NAME,
    BURNING_HANDS_OP,
    CONSUMING_TIDE_CAPABILITY,
    CONSUMING_TIDE_HANDLER_ID,
    CONSUMING_TIDE_NAME,
    CONSUMING_TIDE_OP,
    BurningHandsIntent,
    ConsumingTideIntent,
    _ordered_active_seats,
    _resolve_state,
    legal_burning_hands_targets,
    legal_consuming_tide_choices,
)
from ..semantic_runtime.damage_removal_farideh_flunk_runtime import (
    FARIDEHS_FIREBALL_CAPABILITY,
    FARIDEHS_FIREBALL_HANDLER_ID,
    FARIDEHS_FIREBALL_OP,
    FLUNK_CAPABILITY,
    FLUNK_HANDLER_ID,
    FLUNK_OP,
    FaridehsFireballIntent,
    FlunkIntent,
    legal_faridehs_fireball_target_refs,
    legal_flunk_target_refs,
)
from .semantic_choice_helpers_01 import shared_extract_ref_a51c3ee8 as _extract_ref
from ..semantic_runtime.damage_removal_brightflame_cerebral_runtime import (
    BRIGHTFLAME_CAPABILITY,
    BRIGHTFLAME_HANDLER_ID,
    BRIGHTFLAME_OP,
    CEREBRAL_VORTEX_CAPABILITY,
    CEREBRAL_VORTEX_HANDLER_ID,
    CEREBRAL_VORTEX_OP,
    BrightflameIntent,
    CerebralVortexIntent,
    _resolve_target_player,
    _resolve_target_ref,
    _resolve_x_value,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
)


# === p2_b4_46_choices ===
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
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref




# ---------------------------------------------------------------------------
# 1. Gigantoplasm — optional clone with copiable {X}: base P/T X/X
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GigantoplasmCloneChoiceHandler:
    operation: str = GIGANTOPLASM_CLONE_OP
    handler_id: str = GIGANTOPLASM_CLONE_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.copy_creature_with_x_base_pt"
    rule_references: tuple[str, ...] = (
        "400.7",
        "602.2",
        "613.4b",
        "614.1c",
        "614.12",
        "707.2",
        "707.5",
        "707.9b",
    )
    capability_dependencies: tuple[str, ...] = (GIGANTOPLASM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_46_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "gigantoplasm_clone"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_166",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_46_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_46_version for Gigantoplasm")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)

        if "chosen_ref" in effect:
            raw_chosen = effect.get("chosen_ref")
            chosen_ref = str(raw_chosen) if raw_chosen else None
            if chosen_ref is not None:
                legal = legal_copy_targets_for_gigantoplasm(context, source_ref)
                if chosen_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal copy target for {GIGANTOPLASM_NAME}: {chosen_ref}"
                    )
            intent = GigantoplasmCloneIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal = legal_copy_targets_for_gigantoplasm(context, source_ref)
        if not legal:
            intent = GigantoplasmCloneIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creatures_on_battlefield",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may have {GIGANTOPLASM_NAME} enter as a copy of a "
                "creature on the battlefield (with '{X}: This creature has "
                "base power and toughness X/X.')."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": GIGANTOPLASM_NAME,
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
                    "op": GIGANTOPLASM_CLONE_OP,
                    "p2_b4_46_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None:
            legal = legal_copy_targets_for_gigantoplasm(context, source_ref)
            if chosen_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal copy target for {GIGANTOPLASM_NAME}: {chosen_ref}"
                )
        intent = GigantoplasmCloneIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Gigantoplasm — activated ability {X}: base P/T X/X
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GigantoplasmSetPtChoiceHandler:
    operation: str = GIGANTOPLASM_SET_PT_OP
    handler_id: str = GIGANTOPLASM_SET_PT_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.set_base_pt_x_x"
    rule_references: tuple[str, ...] = ("400.7", "602.2", "613.4b")
    capability_dependencies: tuple[str, ...] = (GIGANTOPLASM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_46_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "x_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "gigantoplasm_set_pt"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_166",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_46_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_46_version for Gigantoplasm set P/T")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        turn_seq = _current_turn_sequence(context)
        intent = GigantoplasmSetPtIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            x_value=x_value,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="gigantoplasm_set_base_pt",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        turn_seq = _current_turn_sequence(context)
        intent = GigantoplasmSetPtIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            x_value=x_value,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Grave Peril — mandatory ETB trigger (sacrifice, if you do destroy)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GravePerilEtbChoiceHandler:
    operation: str = GRAVE_PERIL_ETB_OP
    handler_id: str = GRAVE_PERIL_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb_sacrifice_destroy_nonblack"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "603.6a",
        "701.7",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (GRAVE_PERIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_46_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "entering_object_id",
        "entering_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "entering_ref",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "grave_peril_etb"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_166",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_46_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_46_version for Grave Peril")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        entering_oid = str(effect.get("entering_object_id") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        if entering_ref and not entering_oid:
            card = _card_by_object_id_or_ref(context, entering_ref)
            if card is not None:
                entering_oid = str(getattr(card, "object_id", "") or "")
        elif entering_oid and not entering_ref:
            card = _card_by_object_id_or_ref(context, entering_oid)
            if card is not None:
                entering_ref = str(getattr(card, "ref", "") or "")
        turn_seq = _current_turn_sequence(context)
        intent = GravePerilEtbIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            entering_ref=entering_ref,
            entering_object_id=entering_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="grave_peril_mandatory_trigger",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        entering_oid = str(effect.get("entering_object_id") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = GravePerilEtbIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            entering_ref=entering_ref,
            entering_object_id=entering_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_46_CHOICE_HANDLERS = (
    GigantoplasmCloneChoiceHandler(),
    GigantoplasmSetPtChoiceHandler(),
    GravePerilEtbChoiceHandler(),
)


# === p2_b7_03_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _context_controller(effect: Mapping[str, Any], context: Any) -> str:
    for val in (
        effect.get("controller"),
        effect.get("_actor"),
        getattr(context, "controller", None),
        getattr(context, "actor", None),
    ):
        if isinstance(val, str) and val:
            return val
    item = getattr(context, "item", None)
    if item is not None:
        val = getattr(item, "controller", None)
        if isinstance(val, str) and val:
            return val
    return ""


def _context_source_ref(effect: Mapping[str, Any], context: Any) -> str:
    for val in (
        effect.get("source_ref"),
        effect.get("_source_ref"),
        getattr(context, "source_ref", None),
    ):
        if isinstance(val, str) and val:
            return val
    item = getattr(context, "item", None)
    if item is not None:
        val = getattr(item, "ref", None)
        if isinstance(val, str) and val:
            return val
    return ""


def _continuation_payload(continuation: Any) -> Mapping[str, Any]:
    for attr in ("effect", "continuation_effect", "payload"):
        val = getattr(continuation, attr, None)
        if isinstance(val, Mapping):
            return val
    if isinstance(continuation, Mapping):
        return continuation
    return {}


@dataclass(frozen=True, slots=True)
class ConsumingTideChoiceHandler:
    operation: str = CONSUMING_TIDE_OP
    handler_id: str = CONSUMING_TIDE_HANDLER_ID
    capability: str = CONSUMING_TIDE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.4",
        "CR 121.1",
        "CR 400.7",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (CONSUMING_TIDE_CAPABILITY,)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        controller = _context_controller(effect, context)
        source_ref = _context_source_ref(effect, context)
        state = _resolve_state(context)
        active_seat = str(
            getattr(state, "active_player", None) or controller
        )

        raw_remaining = effect.get("remaining_seats")
        if raw_remaining is None:
            remaining: list[str] = list(_ordered_active_seats(state, active_seat))
        else:
            remaining = [str(s) for s in raw_remaining]

        raw_chosen = effect.get("chosen_by_seat")
        chosen_by_seat: dict[str, str] = {}
        if isinstance(raw_chosen, Mapping):
            for seat, ref in raw_chosen.items():
                if isinstance(seat, str) and isinstance(ref, str) and ref:
                    chosen_by_seat[seat] = ref

        # Skip any player who controls no nonland permanents on the battlefield.
        while remaining:
            seat = remaining[0]
            legal_refs = legal_consuming_tide_choices(context, seat)
            if legal_refs:
                next_remaining = tuple(remaining[1:])
                request = SemanticChoiceRequest(
                    prompt=(
                        f"{CONSUMING_TIDE_NAME}: {seat} chooses a nonland "
                        "permanent they control to keep."
                    ),
                    choice=ObjectChoice(
                        field_name="chosen_ref",
                        zones=("battlefield",),
                        legal_refs=legal_refs,
                        minimum=1,
                        maximum=min(1, len(legal_refs)),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": CONSUMING_TIDE_NAME,
                            "capability": self.capability,
                            "controller": controller,
                            "choosing_seat": seat,
                            "source_ref": source_ref,
                            "chosen_by_seat": dict(chosen_by_seat),
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(
                        {
                            **dict(effect),
                            "controller": controller,
                            "source_ref": source_ref,
                            "choosing_seat": seat,
                            "remaining_seats": next_remaining,
                            "chosen_by_seat": dict(chosen_by_seat),
                        }
                    ),
                )
            remaining.pop(0)

        # No more players need to choose — execute bounce + conditional draw.
        intent = ConsumingTideIntent(
            controller=controller,
            source_ref=source_ref,
            chosen_refs=tuple(chosen_by_seat.values()),
            chosen_by_seat=tuple(sorted(chosen_by_seat.items())),
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="consuming_tide_all_choices_ready"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        payload = _continuation_payload(continuation)
        controller = _context_controller(payload, query)
        source_ref = _context_source_ref(payload, query)
        choosing_seat = str(payload.get("choosing_seat") or controller)
        legal_refs = legal_consuming_tide_choices(query, choosing_seat)
        chosen_ref = _extract_single_ref(response, "chosen_ref")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal nonland permanent choice for {CONSUMING_TIDE_NAME} "
                f"by {choosing_seat}: {chosen_ref!r}"
            )

        raw_chosen = payload.get("chosen_by_seat")
        chosen_by_seat: dict[str, str] = {}
        if isinstance(raw_chosen, Mapping):
            for seat, ref in raw_chosen.items():
                if isinstance(seat, str) and isinstance(ref, str) and ref:
                    chosen_by_seat[seat] = ref
        chosen_by_seat[choosing_seat] = chosen_ref

        remaining = [str(s) for s in (payload.get("remaining_seats") or ())]
        while remaining and not legal_consuming_tide_choices(query, remaining[0]):
            remaining.pop(0)

        if remaining:
            next_effect = {
                **dict(payload),
                "controller": controller,
                "source_ref": source_ref,
                "choosing_seat": remaining[0],
                "remaining_seats": tuple(remaining),
                "chosen_by_seat": dict(chosen_by_seat),
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                ConsumingTideIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_refs=tuple(chosen_by_seat.values()),
                    chosen_by_seat=tuple(sorted(chosen_by_seat.items())),
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True, slots=True)
class BurningHandsChoiceHandler:
    operation: str = BURNING_HANDS_OP
    handler_id: str = BURNING_HANDS_HANDLER_ID
    capability: str = BURNING_HANDS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 120.4",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (BURNING_HANDS_CAPABILITY,)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        controller = _context_controller(effect, context)
        source_ref = _context_source_ref(effect, context)
        legal_refs = legal_burning_hands_targets(context)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_legal_creature_or_planeswalker_target"
                ),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BURNING_HANDS_NAME}: Choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BURNING_HANDS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        payload = _continuation_payload(continuation)
        controller = _context_controller(payload, query)
        source_ref = _context_source_ref(payload, query)
        target_ref = _extract_single_ref(response, "target_ref")
        legal_refs = legal_burning_hands_targets(query)
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {BURNING_HANDS_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BurningHandsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_03_CHOICE_HANDLERS = (
    ConsumingTideChoiceHandler(),
    BurningHandsChoiceHandler(),
)


# === p2_b7_11_choices ===
# ---------------------------------------------------------------------------
# Farideh's Fireball
# ---------------------------------------------------------------------------

class FaridehsFireballChoiceHandler:
    handler_id: str = FARIDEHS_FIREBALL_HANDLER_ID
    operation: str = FARIDEHS_FIREBALL_OP
    capability: str = FARIDEHS_FIREBALL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115", "CR 120", "CR 608.2", "CR 706")
    capability_dependencies: tuple[str, ...] = (FARIDEHS_FIREBALL_CAPABILITY,)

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
        legal_refs = legal_faridehs_fireball_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_or_planeswalker_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Farideh's Fireball: Choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "operation": FARIDEHS_FIREBALL_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": FARIDEHS_FIREBALL_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_ref = _extract_ref(response, "target_ref")
        legal_refs = legal_faridehs_fireball_target_refs(host_or_query)
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target_ref '{target_ref}' for Farideh's Fireball."
            )
        intent = FaridehsFireballIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# Flunk
# ---------------------------------------------------------------------------

class FlunkChoiceHandler:
    handler_id: str = FLUNK_HANDLER_ID
    operation: str = FLUNK_OP
    capability: str = FLUNK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.1b", "CR 115", "CR 608.2", "CR 611", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (FLUNK_CAPABILITY,)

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
        legal_refs = legal_flunk_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Flunk: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "operation": FLUNK_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": FLUNK_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_ref = _extract_ref(response, "target_ref")
        legal_refs = legal_flunk_target_refs(host_or_query)
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target_ref '{target_ref}' for Flunk."
            )
        intent = FlunkIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B7_11_CHOICE_HANDLERS: tuple[Any, ...] = (
    FaridehsFireballChoiceHandler(),
    FlunkChoiceHandler(),
)


# === p2_b7_41_choices ===
class BrightflameChoiceHandler:
    handler_id: str = BRIGHTFLAME_HANDLER_ID
    operation: str = BRIGHTFLAME_OP
    capability: str = BRIGHTFLAME_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 107.3a",
        "CR 119.3",
        "CR 120.1",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (BRIGHTFLAME_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = _resolve_target_ref(effect, item)
        x_value = _resolve_x_value(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        cont["x_value"] = x_value

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_brightflame_radiance"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        x_value = _resolve_x_value(effect, item)

        intent = BrightflameIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            x_value=x_value,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class CerebralVortexChoiceHandler:
    handler_id: str = CEREBRAL_VORTEX_HANDLER_ID
    operation: str = CEREBRAL_VORTEX_OP
    capability: str = CEREBRAL_VORTEX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.1", "CR 121.1", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (CEREBRAL_VORTEX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_player = _resolve_target_player(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_player"] = target_player

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_cerebral_vortex"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_player = str(
            effect.get("target_player") or _resolve_target_player(effect, item)
        )

        intent = CerebralVortexIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_player=target_player,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_41_CHOICE_HANDLERS: tuple[Any, ...] = (
    BrightflameChoiceHandler(),
    CerebralVortexChoiceHandler(),
)


__all__ = [
    "GigantoplasmCloneChoiceHandler",
    "GigantoplasmSetPtChoiceHandler",
    "GravePerilEtbChoiceHandler",
    "P2_B4_46_CHOICE_HANDLERS",
]
