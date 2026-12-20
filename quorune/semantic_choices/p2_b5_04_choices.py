"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-184``
(``p2-b5-04``).

1. ``GenesisChoiceHandler`` — Prompts controller via ``ScalarChoice`` (True/False)
   whether to pay ``{2}{G}`` while Genesis is in their graveyard (CR 603.4).
   If paid, prepends ``p2_b5_04_genesis_return``.
2. ``GenesisReturnChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   choose a creature card from their graveyard to return to their hand.
3. ``LightYearsChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   choose target creature or Spacecraft to exile, then prepends
   ``p2_b5_04_light_years_search`` for that permanent's last-known controller.
4. ``LightYearsSearchChoiceHandler`` — Prompts the exiled permanent's
   controller via ``ObjectChoice`` (min=0, max=1) to optionally search their
   library for a basic land card, reveal it, put it into their hand, then
   shuffle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_04_runtime import (
    GENESIS_CAPABILITY,
    GENESIS_HANDLER_ID,
    GENESIS_NAME,
    GENESIS_OP,
    GENESIS_RETURN_HANDLER_ID,
    GENESIS_RETURN_OP,
    LIGHT_YEARS_CAPABILITY,
    LIGHT_YEARS_HANDLER_ID,
    LIGHT_YEARS_NAME,
    LIGHT_YEARS_OP,
    LIGHT_YEARS_SEARCH_HANDLER_ID,
    LIGHT_YEARS_SEARCH_OP,
    GenesisIntent,
    GenesisReturnIntent,
    LightYearsIntent,
    LightYearsSearchIntent,
    _card_by_ref,
    _card_controller,
    _current_turn_sequence,
    can_pay_genesis_cost,
    genesis_in_owner_graveyard,
    legal_basic_lands_in_library,
    legal_graveyard_creatures_for_player,
    legal_targets_for_light_years,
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
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, Mapping) and field_name in response:
        val = response[field_name]
        if isinstance(val, bool):
            return val
        raise SemanticChoiceError(f"{field_name} must be a bool")
    raise SemanticChoiceError(f"Unsupported boolean response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Genesis — upkeep intervening-if + optional {2}{G} payment
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GenesisChoiceHandler:
    operation: str = GENESIS_OP
    handler_id: str = GENESIS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.graveyard_pay_return_creature"
    rule_references: tuple[str, ...] = (
        "118.12",
        "400.7",
        "603.4",
        "603.5",
    )
    capability_dependencies: tuple[str, ...] = (GENESIS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_04_version",
        "_actor",
        "_source_ref",
        "pay",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mana_cost",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool",)
    replay_fixture: str = "genesis_upkeep_pay_decision"

    def _return_effect(
        self,
        actor: str,
        source_ref: str,
        effect: Mapping[str, Any],
    ) -> FrozenMap:
        payload: dict[str, Any] = {
            "op": GENESIS_RETURN_OP,
            "p2_b5_04_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if "card_ref" in effect:
            payload["card_ref"] = effect.get("card_ref")
        return FrozenMap(payload)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {GENESIS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        # CR 603.4 intervening-if check.
        if not genesis_in_owner_graveyard(context, source_ref, actor):
            intent = GenesisIntent(
                actor=actor,
                source_ref=source_ref,
                pay=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "pay": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="genesis_not_in_graveyard",
                    prepend_effects=(),
                ),
            )

        if "pay" in effect:
            want_pay = bool(effect.get("pay"))
            can_pay = can_pay_genesis_cost(context, actor) if want_pay else False
            effective_pay = want_pay and can_pay
            intent = GenesisIntent(
                actor=actor,
                source_ref=source_ref,
                pay=want_pay,
                turn_sequence=turn_seq,
            )
            prepend = (
                (self._return_effect(actor, source_ref, effect),)
                if effective_pay
                else ()
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "pay": want_pay,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_pay" if not want_pay or can_pay else "insufficient_mana",
                    prepend_effects=prepend,
                ),
            )

        if not can_pay_genesis_cost(context, actor):
            intent = GenesisIntent(
                actor=actor,
                source_ref=source_ref,
                pay=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "pay": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="insufficient_mana",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Pay {{2}}{{G}} for {GENESIS_NAME} to return a creature card from your graveyard to your hand?",
            choice=ScalarChoice(
                field_name="pay",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GENESIS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mana_cost": "{2}{G}",
                }
            ),
        )
        cont: dict[str, Any] = {
            "op": GENESIS_OP,
            "p2_b5_04_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if "card_ref" in effect:
            cont["card_ref"] = effect.get("card_ref")
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {GENESIS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        want_pay = _extract_bool(response, "pay")
        turn_seq = _current_turn_sequence(context)
        intent = GenesisIntent(
            actor=actor,
            source_ref=source_ref,
            pay=want_pay,
            turn_sequence=turn_seq,
        )
        prepend = (
            (self._return_effect(actor, source_ref, effect),)
            if want_pay and genesis_in_owner_graveyard(context, source_ref, actor) and can_pay_genesis_cost(context, actor)
            else ()
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 2. Genesis return — choose creature card from graveyard to return to hand
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GenesisReturnChoiceHandler:
    operation: str = GENESIS_RETURN_OP
    handler_id: str = GENESIS_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.genesis_return_to_hand"
    rule_references: tuple[str, ...] = ("400.7", "603.5")
    capability_dependencies: tuple[str, ...] = (GENESIS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_04_version",
        "_actor",
        "_source_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.hand",
    )
    replay_fixture: str = "genesis_return_creature_to_hand"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {GENESIS_NAME} (return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_graveyard_creatures_for_player(context, actor)

        if "card_ref" in effect:
            raw_card = effect.get("card_ref")
            card_ref = str(raw_card) if raw_card else None
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard creature card for {GENESIS_NAME}: {card_ref}"
                )
            intent = GenesisReturnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=card_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_RETURN_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_graveyard_creature",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = GenesisReturnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_RETURN_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creature_cards_in_graveyard",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a creature card from your graveyard to return to your hand ({GENESIS_NAME}).",
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GENESIS_NAME,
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
                    "op": GENESIS_RETURN_OP,
                    "p2_b5_04_version": 1,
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
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {GENESIS_NAME} (return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_graveyard_creatures_for_player(context, actor)
        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is None or card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard creature card for {GENESIS_NAME}: {card_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = GenesisReturnIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. 70,000 Light-Years from Home — exile target creature or Spacecraft
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LightYearsChoiceHandler:
    operation: str = LIGHT_YEARS_OP
    handler_id: str = LIGHT_YEARS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_creature_or_spacecraft_controller_search"
    rule_references: tuple[str, ...] = (
        "400.7",
        "608.2b",
        "608.2c",
        "608.2h",
        "701.13",
    )
    capability_dependencies: tuple[str, ...] = (LIGHT_YEARS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_04_version",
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
        "players.zones.battlefield",
        "players.zones.exile",
    )
    replay_fixture: str = "light_years_exile_target"

    def _search_effect(
        self,
        target_controller: str,
        source_ref: str,
    ) -> FrozenMap:
        return FrozenMap(
            {
                "op": LIGHT_YEARS_SEARCH_OP,
                "p2_b5_04_version": 1,
                "_actor": target_controller,
                "_source_ref": source_ref,
            }
        )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {LIGHT_YEARS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_targets_for_light_years(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {LIGHT_YEARS_NAME}: {target_ref}"
                )
            prepend: tuple[FrozenMap, ...] = ()
            if target_ref is not None:
                target_card = _card_by_ref(context, target_ref)
                if target_card is not None:
                    target_ctrl = _card_controller(target_card)
                    if target_ctrl:
                        prepend = (self._search_effect(target_ctrl, source_ref),)
            intent = LightYearsIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LIGHT_YEARS_OP,
                        "p2_b5_04_version": 1,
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
            intent = LightYearsIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LIGHT_YEARS_OP,
                        "p2_b5_04_version": 1,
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
            prompt=f"Choose target creature or Spacecraft to exile ({LIGHT_YEARS_NAME}).",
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
                    "card_name": LIGHT_YEARS_NAME,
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
                    "op": LIGHT_YEARS_OP,
                    "p2_b5_04_version": 1,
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
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {LIGHT_YEARS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_targets_for_light_years(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {LIGHT_YEARS_NAME}: {target_ref}"
            )
        prepend: tuple[FrozenMap, ...] = ()
        target_card = _card_by_ref(context, target_ref)
        if target_card is not None:
            target_ctrl = _card_controller(target_card)
            if target_ctrl:
                prepend = (self._search_effect(target_ctrl, source_ref),)
        turn_seq = _current_turn_sequence(context)
        intent = LightYearsIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 4. 70,000 Light-Years from Home — controller may search library for basic
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LightYearsSearchChoiceHandler:
    operation: str = LIGHT_YEARS_SEARCH_OP
    handler_id: str = LIGHT_YEARS_SEARCH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.search_basic_land_reveal_hand_shuffle"
    rule_references: tuple[str, ...] = (
        "608.2c",
        "701.20",
        "701.23",
    )
    capability_dependencies: tuple[str, ...] = (LIGHT_YEARS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_04_version",
        "_actor",
        "_source_ref",
        "card_ref",
        "decline",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "light_years_search_basic_land"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {LIGHT_YEARS_NAME} (search)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_basic_lands_in_library(context, actor)

        if effect.get("decline") is True:
            intent = LightYearsSearchIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                decline=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LIGHT_YEARS_SEARCH_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                        "decline": True,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="search_declined",
                    prepend_effects=(),
                ),
            )

        if "card_ref" in effect:
            raw_card = effect.get("card_ref")
            card_ref = str(raw_card) if raw_card else None
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal basic land card for {LIGHT_YEARS_NAME}: {card_ref}"
                )
            intent = LightYearsSearchIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=card_ref,
                decline=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LIGHT_YEARS_SEARCH_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                        "decline": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_search_result",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may search your library for a basic land card, reveal it, "
                f"put it into your hand, then shuffle ({LIGHT_YEARS_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("library",),
                minimum=0,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LIGHT_YEARS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                }
            ),
            visibility="actor_private",
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": LIGHT_YEARS_SEARCH_OP,
                    "p2_b5_04_version": 1,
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
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {LIGHT_YEARS_NAME} (search)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_basic_lands_in_library(context, actor)
        if isinstance(response, Mapping) and response.get("decline") is True:
            intent = LightYearsSearchIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                decline=True,
                turn_sequence=_current_turn_sequence(context),
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is not None and card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal basic land card for {LIGHT_YEARS_NAME}: {card_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = LightYearsSearchIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=card_ref,
            decline=False,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_04_CHOICE_HANDLERS = (
    GenesisChoiceHandler(),
    GenesisReturnChoiceHandler(),
    LightYearsChoiceHandler(),
    LightYearsSearchChoiceHandler(),
)
