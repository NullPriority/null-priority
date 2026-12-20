"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-158``
(``p2-b4-38``).

1. ``FortunateFewChoiceHandler`` — Sequential APNAP nonland-permanent choice:
   - Controller chooses a nonland permanent they don't control (if any exist).
   - Then each other in-game player in APNAP turn order chooses a nonland
     permanent they don't control that hasn't been chosen this way (skipping
     automatically if no legal unchosen nonland permanent remains for them).
   - Emits ``FortunateFewIntent`` to destroy all other nonland permanents
     simultaneously (respecting indestructible).

2. ``KindredChargeChoiceHandler`` — Creature type choice + token copies:
   - Controller chooses a creature type (``ScalarChoice``).
   - Emits ``KindredChargeIntent`` to copy each controlled creature of the
     chosen type with haste and register a CR 400.7-safe delayed-exile rider
     for the beginning of the next end step.

3. ``KindredChargeDelayedExileChoiceHandler`` — One-shot delayed trigger
   handler that emits ``KindredChargeDelayedExileIntent`` to exile the tracked
   tokens still on the battlefield.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_38_runtime import (
    FORTUNATE_FEW_CAPABILITY,
    FORTUNATE_FEW_HANDLER_ID,
    FORTUNATE_FEW_NAME,
    FORTUNATE_FEW_OP,
    KINDRED_CHARGE_CAPABILITY,
    KINDRED_CHARGE_EXILE_HANDLER_ID,
    KINDRED_CHARGE_EXILE_OP,
    KINDRED_CHARGE_HANDLER_ID,
    KINDRED_CHARGE_NAME,
    KINDRED_CHARGE_OP,
    FortunateFewIntent,
    KindredChargeDelayedExileIntent,
    KindredChargeIntent,
    available_creature_types_for_controller,
    fortunate_few_legal_refs,
    fortunate_few_player_order,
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


def _host_from_context(context: Any) -> Any:
    query = getattr(context, "query", None)
    if query is not None:
        host = getattr(query, "host", None)
        if host is not None:
            return host
    return getattr(context, "host", None)


def _extract_selected_ref(response: Any, legal_refs: tuple[str, ...]) -> str:
    if isinstance(response, Mapping):
        selection = response.get("chosen_ref", response.get("ref"))
    else:
        selection = response
    if isinstance(selection, str):
        chosen = selection
    elif isinstance(selection, (list, tuple)) and len(selection) == 1:
        chosen = selection[0]
    else:
        raise SemanticChoiceError("Must select exactly one legal nonland permanent ref")
    if type(chosen) is not str or chosen not in set(legal_refs):
        raise SemanticChoiceError(f"Illegal Fortunate Few choice {chosen!r}")
    return chosen


def _extract_creature_type(response: Any) -> str:
    if isinstance(response, Mapping):
        raw = (
            response.get("creature_type")
            or response.get("value")
            or ""
        )
        value = str(raw).strip()
    elif isinstance(response, str):
        value = response.strip()
    else:
        raise SemanticChoiceError("Creature type choice must be a non-empty string")
    if not value:
        raise SemanticChoiceError("Creature type choice must be a non-empty string")
    return value


# ---------------------------------------------------------------------------
# 1. Fortunate Few
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FortunateFewChoiceHandler:
    operation: str = FORTUNATE_FEW_OP
    handler_id: str = FORTUNATE_FEW_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.fortunate_few.choose_and_destroy_other_nonlands"
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "701.7")
    capability_dependencies: tuple[str, ...] = (FORTUNATE_FEW_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_38_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "player_order",
        "step_index",
        "chosen_refs",
        "player_choices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("chosen_refs", "player_choices")
    mutation_path: tuple[str, ...] = ("cards",)
    replay_fixture: str = "fortunate_few_apnap_destroy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_158",)

    def _base_effect(self, effect: Mapping[str, Any], context: Any) -> dict[str, Any]:
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Missing controller for Fortunate Few")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        source_object_id = effect.get("_source_object_id")
        return {
            "op": FORTUNATE_FEW_OP,
            "p2_b4_38_version": 1,
            "_actor": controller,
            "player": controller,
            "_source_ref": source_ref,
            "_source_object_id": source_object_id,
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_38_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_38_version for Fortunate Few")
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Missing host context for Fortunate Few")

        base = self._base_effect(effect, context)
        controller = base["_actor"]

        raw_order = effect.get("player_order")
        if isinstance(raw_order, (list, tuple)) and raw_order:
            order = tuple(str(seat) for seat in raw_order)
        else:
            order = fortunate_few_player_order(host.state, controller)

        step_index = int(effect.get("step_index", 0) or 0)
        chosen_refs = list(effect.get("chosen_refs") or ())
        player_choices = [list(pair) for pair in (effect.get("player_choices") or ())]

        while step_index < len(order):
            chooser = order[step_index]
            legal = fortunate_few_legal_refs(host, chooser, chosen_refs)
            if not legal:
                player_choices.append([chooser, None])
                step_index += 1
                continue
            request = SemanticChoiceRequest(
                prompt=(
                    f"{FORTUNATE_FEW_NAME}: {chooser} chooses a nonland permanent "
                    "they don't control that hasn't been chosen this way."
                ),
                choice=ObjectChoice(
                    field_name="chosen_ref",
                    legal_refs=legal,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    distinct=True,
                ),
                public_context=FrozenMap(
                    {
                        "source_ref": base["_source_ref"],
                        "controller": controller,
                        "chooser": chooser,
                        "already_chosen": tuple(chosen_refs),
                        "step_index": step_index,
                    }
                ),
            )
            cont = dict(base)
            cont["player_order"] = list(order)
            cont["step_index"] = step_index
            cont["chosen_refs"] = list(chosen_refs)
            cont["player_choices"] = player_choices
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        intent = FortunateFewIntent(
            actor=controller,
            source_ref=base["_source_ref"],
            source_object_id=base["_source_object_id"],
            chosen_refs=tuple(chosen_refs),
            player_choices=tuple((str(s), None if r is None else str(r)) for s, r in player_choices),
            reason=FORTUNATE_FEW_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="no_remaining_choices"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Missing host context for Fortunate Few completion")
        cont_in = continuation or {}
        controller = str(cont_in.get("_actor") or cont_in.get("player") or getattr(context, "actor", ""))
        source_ref = str(cont_in.get("_source_ref") or "")
        source_object_id = cont_in.get("_source_object_id")
        order = tuple(
            str(s)
            for s in cont_in.get("player_order", fortunate_few_player_order(host.state, controller))
        )
        step_index = int(cont_in.get("step_index", 0) or 0)
        chooser = order[step_index] if step_index < len(order) else str(getattr(context, "actor", controller))
        chosen_refs = list(cont_in.get("chosen_refs") or ())
        player_choices = [list(pair) for pair in (cont_in.get("player_choices") or ())]

        legal = fortunate_few_legal_refs(host, chooser, chosen_refs)
        chosen = _extract_selected_ref(response, legal)

        chosen_refs.append(chosen)
        player_choices.append([chooser, chosen])
        next_index = step_index + 1

        while next_index < len(order):
            next_chooser = order[next_index]
            if not fortunate_few_legal_refs(host, next_chooser, chosen_refs):
                player_choices.append([next_chooser, None])
                next_index += 1
                continue
            next_cont = {
                "op": FORTUNATE_FEW_OP,
                "p2_b4_38_version": 1,
                "_actor": controller,
                "player": controller,
                "_source_ref": source_ref,
                "_source_object_id": source_object_id,
                "player_order": list(order),
                "step_index": next_index,
                "chosen_refs": chosen_refs,
                "player_choices": player_choices,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_cont),),
            )

        intent = FortunateFewIntent(
            actor=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            chosen_refs=tuple(chosen_refs),
            player_choices=tuple((str(s), None if r is None else str(r)) for s, r in player_choices),
            reason=FORTUNATE_FEW_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Kindred Charge
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KindredChargeChoiceHandler:
    operation: str = KINDRED_CHARGE_OP
    handler_id: str = KINDRED_CHARGE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.kindred_charge.copy_chosen_type_with_haste_exile_end_step"
    rule_references: tuple[str, ...] = ("205.3m", "603.7", "702.10", "707.2")
    capability_dependencies: tuple[str, ...] = (KINDRED_CHARGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_38_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "chosen_creature_type",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("chosen_creature_type",)
    mutation_path: tuple[str, ...] = ("cards", "players")
    replay_fixture: str = "kindred_charge_token_copies"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_158",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_38_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_38_version for Kindred Charge")
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Missing host context for Kindred Charge")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Missing controller for Kindred Charge")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        source_object_id = effect.get("_source_object_id")

        preset = effect.get("chosen_creature_type")
        if isinstance(preset, str) and preset.strip():
            intent = KindredChargeIntent(
                actor=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                chosen_creature_type=preset.strip(),
                reason=KINDRED_CHARGE_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="preset_creature_type"),
            )

        options = available_creature_types_for_controller(host, controller)
        if not options:
            options = ("Human",)

        request = SemanticChoiceRequest(
            prompt=(
                f"{KINDRED_CHARGE_NAME}: choose a creature type. Create a token "
                "copy with haste of each creature you control of that type."
            ),
            choice=ScalarChoice(
                field_name="creature_type",
                legal_values=options,
                value_type="str",
            ),
            public_context=FrozenMap(
                {
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "controller": controller,
                    "suggested_types": options,
                }
            ),
        )
        cont = {
            "op": KINDRED_CHARGE_OP,
            "p2_b4_38_version": 1,
            "_actor": controller,
            "player": controller,
            "_source_ref": source_ref,
            "_source_object_id": source_object_id,
        }
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        cont_in = continuation or {}
        controller = str(cont_in.get("_actor") or cont_in.get("player") or getattr(context, "actor", ""))
        source_ref = str(cont_in.get("_source_ref") or "")
        source_object_id = cont_in.get("_source_object_id")
        chosen_type = _extract_creature_type(response)
        intent = KindredChargeIntent(
            actor=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            chosen_creature_type=chosen_type,
            reason=KINDRED_CHARGE_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. Kindred Charge delayed end-step exile trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KindredChargeDelayedExileChoiceHandler:
    operation: str = KINDRED_CHARGE_EXILE_OP
    handler_id: str = KINDRED_CHARGE_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.kindred_charge.delayed_exile"
    rule_references: tuple[str, ...] = ("400.7", "603.7b")
    capability_dependencies: tuple[str, ...] = (KINDRED_CHARGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_38_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "token_object_ids",
        "rider_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("token_object_ids",)
    mutation_path: tuple[str, ...] = ("cards",)
    replay_fixture: str = "kindred_charge_delayed_exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_158",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_38_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_38_version for Kindred Charge exile trigger")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Missing controller for Kindred Charge exile trigger")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        source_object_id = effect.get("_source_object_id")
        token_ids = tuple(str(oid) for oid in (effect.get("token_object_ids") or ()) if oid)
        rider_id = str(effect.get("rider_id") or "")
        intent = KindredChargeDelayedExileIntent(
            actor=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            token_object_ids=token_ids,
            rider_id=rider_id,
            reason=f"{KINDRED_CHARGE_NAME} delayed exile",
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="delayed_exile_auto_resolve"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Kindred Charge delayed exile trigger takes no choice")


P2_B4_38_CHOICE_HANDLERS: tuple[Any, ...] = (
    FortunateFewChoiceHandler(),
    KindredChargeChoiceHandler(),
    KindredChargeDelayedExileChoiceHandler(),
)
