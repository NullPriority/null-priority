"""Consolidated P2 Stage B choices module: tokens_counters_11_choices.

Bundles: p2_b2_32_choices, p2_b6_08_choices, p2_b6_29_choices, p2_b7_04_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_02_runtime import (
    CONCOCT_FACE_NAME,
    CONCOCT_REANIMATE_HANDLER_ID,
    CONCOCT_REANIMATE_OP,
    CONCOCT_RUNTIME_DEPS,
    ConcoctReanimateIntent,
    VAULT_87_CH2_HANDLER_ID,
    VAULT_87_CH2_OP,
    VAULT_87_CH2_RUNTIME_DEPS,
    VAULT_87_NAME,
    Vault87Ch2Intent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_adventure_defend_runtime import (
    ADVENTURE_AWAITS_CAPABILITY,
    ADVENTURE_AWAITS_HANDLER_ID,
    ADVENTURE_AWAITS_LOOK_COUNT,
    ADVENTURE_AWAITS_NAME,
    ADVENTURE_AWAITS_OP,
    DEFEND_THE_CELESTUS_CAPABILITY,
    DEFEND_THE_CELESTUS_DISTRIBUTE_HANDLER_ID,
    DEFEND_THE_CELESTUS_DISTRIBUTE_OP,
    DEFEND_THE_CELESTUS_HANDLER_ID,
    DEFEND_THE_CELESTUS_MAX_TARGETS,
    DEFEND_THE_CELESTUS_NAME,
    DEFEND_THE_CELESTUS_OP,
    DEFEND_THE_CELESTUS_TOTAL_COUNTERS,
    AdventureAwaitsIntent,
    DefendTheCelestusIntent,
    legal_adventure_awaits_creatures,
    legal_own_creatures,
    top_library_cards,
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
from ..semantic_runtime.tokens_counters_12_runtime import (
    BILL_FERNY_CAPABILITY,
    BILL_FERNY_HANDLER_ID,
    BILL_FERNY_HORSE_HANDLER_ID,
    BILL_FERNY_HORSE_OP,
    BILL_FERNY_MODE_DONATE_HORSE,
    BILL_FERNY_MODE_TREASURE,
    BILL_FERNY_NAME,
    BILL_FERNY_OP,
    BILL_FERNY_OPPONENT_HANDLER_ID,
    BILL_FERNY_OPPONENT_OP,
    FAIRGROUNDS_TRUMPETER_CAPABILITY,
    FAIRGROUNDS_TRUMPETER_HANDLER_ID,
    FAIRGROUNDS_TRUMPETER_NAME,
    FAIRGROUNDS_TRUMPETER_OP,
    BillFernyIntent,
    FairgroundsTrumpeterIntent,
    _current_turn_sequence,
    legal_bill_ferny_horses,
    legal_bill_ferny_modes,
    legal_bill_ferny_opponents,
    plus_one_counter_placed_this_turn,
)
from ..semantic_runtime.tokens_counters_15_runtime import (
    LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY,
    LIGHT_UP_THE_NIGHT_DAMAGE_HANDLER_ID,
    LIGHT_UP_THE_NIGHT_DAMAGE_OP,
    LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY,
    LIGHT_UP_THE_NIGHT_FLASHBACK_HANDLER_ID,
    LIGHT_UP_THE_NIGHT_FLASHBACK_OP,
    LIGHT_UP_THE_NIGHT_NAME,
    PLAYER_TARGET_PREFIX,
    SEARING_BLOOD_CAPABILITY,
    SEARING_BLOOD_HANDLER_ID,
    SEARING_BLOOD_NAME,
    SEARING_BLOOD_OP,
    LightUpTheNightDamageIntent,
    LightUpTheNightFlashbackIntent,
    SearingBloodIntent,
    legal_controlled_planeswalkers_with_loyalty,
    legal_light_up_the_night_targets,
    legal_searing_blood_targets,
    total_available_loyalty_counters,
)


# === p2_b2_32_choices ===
def _eligible_vault_87_ch2_targets(query: Any, controller: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=controller):
        types = {str(t).casefold() for t in row.types}
        if "creature" not in types:
            continue
        keywords = {str(k).casefold() for k in getattr(row, "keywords", ())}
        if "shroud" in keywords:
            continue
        rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _eligible_concoct_candidates(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class Vault87Ch2ChoiceHandler:
    operation: str = VAULT_87_CH2_OP
    handler_id: str = VAULT_87_CH2_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.1d", "122.1a", "205.1b", "613.1d", "715.3b")
    capability_dependencies: tuple[str, ...] = VAULT_87_CH2_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_32_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "Vault87Ch2Intent (+1/+1 counter via prepare/commit_prepared_counter_placements + Layer 4 Mutant subtype)",
    )
    replay_fixture: str = "vault-87-ch2"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_47",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Vault 87 chapter II effect is malformed")
        candidates = _eligible_vault_87_ch2_targets(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No legal creature you control to target for Vault 87 chapter II.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Target a creature you control to get a +1/+1 counter "
                    "and become a Mutant in addition to its other types."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Vault 87 chapter II continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature you control")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Vault 87 chapter II target")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if row is None or row.controller != player or row.logical_object_id != expected_logical:
            return SemanticChoiceCompletion()
        types = {str(t).casefold() for t in row.types}
        keywords = {str(k).casefold() for k in getattr(row, "keywords", ())}
        if "creature" not in types or "shroud" in keywords:
            return SemanticChoiceCompletion()
        intent = Vault87Ch2Intent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else VAULT_87_NAME
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ConcoctReanimateChoiceHandler:
    operation: str = CONCOCT_REANIMATE_OP
    handler_id: str = CONCOCT_REANIMATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2c", "608.2g", "701.25a", "709.3a")
    capability_dependencies: tuple[str, ...] = CONCOCT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_32_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent (graveyard -> battlefield, untapped)",)
    replay_fixture: str = "connive-concoct-concoct"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_47",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Concoct reanimate effect is malformed")
        candidates = _eligible_concoct_candidates(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No creature card in your graveyard to return.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Return a creature card from your graveyard to the battlefield.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Concoct reanimate continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature card from your graveyard")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Concoct reanimation choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()
        intent = ConcoctReanimateIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else CONCOCT_FACE_NAME
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_32_CHOICE_HANDLERS = (
    Vault87Ch2ChoiceHandler(),
    ConcoctReanimateChoiceHandler(),
)


# === p2_b6_08_choices ===
def _extract_optional_single_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return "" if response.lower() in ("", "decline", "none") else response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return "" if response[0].lower() in ("", "decline", "none") else response[0]
        raise SemanticChoiceError(
            f"Expected at most 1 ref for {field_name}, got {len(response)}"
        )
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_card_ref",
            "selected_ref",
            "selected_refs",
            "card_ref",
            "target_ref",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_optional_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported optional single-ref response: {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_refs",
            "selected_refs",
            "refs",
            "values",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


def _extract_distribution(response: Any) -> tuple[int, int]:
    if isinstance(response, str):
        raw = response.strip()
    elif isinstance(response, Mapping):
        raw_val = response.get("distribution", response.get("value", response.get("choice")))
        if isinstance(raw_val, str):
            raw = raw_val.strip()
        elif isinstance(raw_val, (list, tuple)) and len(raw_val) == 2:
            a, b = raw_val
            if type(a) is int and type(b) is int and a >= 1 and b >= 1 and a + b == 3:
                return (a, b)
            raise SemanticChoiceError(f"Illegal counter distribution for two targets: {raw_val}")
        else:
            raise SemanticChoiceError(f"Unsupported distribution response: {type(raw_val).__name__}")
    elif isinstance(response, (list, tuple)) and len(response) == 2:
        a, b = response
        if type(a) is int and type(b) is int and a >= 1 and b >= 1 and a + b == 3:
            return (a, b)
        raise SemanticChoiceError(f"Illegal counter distribution for two targets: {response}")
    else:
        raise SemanticChoiceError(f"Unsupported distribution response: {type(response).__name__}")

    if raw == "2,1":
        return (2, 1)
    if raw == "1,2":
        return (1, 2)
    raise SemanticChoiceError(f"Illegal distribution choice for Defend the Celestus: {raw!r}")


@dataclass(frozen=True)
class AdventureAwaitsChoiceHandler:
    handler_id: str = ADVENTURE_AWAITS_HANDLER_ID
    operation: str = ADVENTURE_AWAITS_OP
    capability: str = ADVENTURE_AWAITS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 401.4", "CR 701.16")
    capability_dependencies: tuple[str, ...] = (ADVENTURE_AWAITS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        looked_refs = top_library_cards(host_or_query, controller, ADVENTURE_AWAITS_LOOK_COUNT)
        creature_refs = legal_adventure_awaits_creatures(host_or_query, controller, looked_refs)
        if not creature_refs:
            intent = AdventureAwaitsIntent(
                controller=controller,
                source_ref=source_ref,
                selected_card_ref="",
                looked_card_refs=looked_refs,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_among_top_five"),
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
            )
        continuation = dict(effect)
        continuation["looked_card_refs"] = list(looked_refs)
        request = SemanticChoiceRequest(
            prompt=(
                f"{ADVENTURE_AWAITS_NAME}: You may reveal a creature card from among the "
                "top five cards of your library and put it into your hand."
            ),
            choice=ObjectChoice(
                field_name="selected_card_ref",
                legal_refs=creature_refs,
                zones=("library",),
                minimum=0,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": ADVENTURE_AWAITS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "looked_count": len(looked_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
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
        raw_looked = effect.get("looked_card_refs")
        if isinstance(raw_looked, (list, tuple)) and all(isinstance(r, str) for r in raw_looked):
            looked_refs = tuple(raw_looked)
        else:
            looked_refs = top_library_cards(host_or_query, controller, ADVENTURE_AWAITS_LOOK_COUNT)
        selected_ref = _extract_optional_single_ref(response, "selected_card_ref")
        if selected_ref:
            legal = set(legal_adventure_awaits_creatures(host_or_query, controller, looked_refs))
            if selected_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature card choice for Adventure Awaits: {selected_ref}"
                )
        intent = AdventureAwaitsIntent(
            controller=controller,
            source_ref=source_ref,
            selected_card_ref=selected_ref,
            looked_card_refs=looked_refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class DefendTheCelestusChoiceHandler:
    handler_id: str = DEFEND_THE_CELESTUS_HANDLER_ID
    operation: str = DEFEND_THE_CELESTUS_OP
    capability: str = DEFEND_THE_CELESTUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 122.1", "CR 601.2d", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (DEFEND_THE_CELESTUS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_creatures = legal_own_creatures(host_or_query, controller)
        if not own_creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DEFEND_THE_CELESTUS_NAME}: Choose one, two, or three target "
                "creatures you control."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=own_creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(DEFEND_THE_CELESTUS_MAX_TARGETS, len(own_creatures)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEFEND_THE_CELESTUS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "total_counters": DEFEND_THE_CELESTUS_TOTAL_COUNTERS,
                }
            ),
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
        selected = _extract_multi_refs(response, "target_refs")
        if len(selected) < 1 or len(selected) > DEFEND_THE_CELESTUS_MAX_TARGETS:
            raise SemanticChoiceError(
                f"Defend the Celestus requires 1 to 3 targets, got {len(selected)}"
            )
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError("Defend the Celestus targets must be distinct")
        legal = set(legal_own_creatures(host_or_query, controller))
        for ref in selected:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target creature for Defend the Celestus: {ref}"
                )

        if len(selected) == 1:
            intent = DefendTheCelestusIntent(
                controller=controller,
                source_ref=source_ref,
                allocations=((selected[0], DEFEND_THE_CELESTUS_TOTAL_COUNTERS),),
            )
            return SemanticChoiceCompletion(intents=(intent,))

        if len(selected) == 3:
            intent = DefendTheCelestusIntent(
                controller=controller,
                source_ref=source_ref,
                allocations=tuple((ref, 1) for ref in selected),
            )
            return SemanticChoiceCompletion(intents=(intent,))

        # len(selected) == 2: prompt for (2,1) or (1,2) split.
        next_effect = FrozenMap(
            {
                "op": DEFEND_THE_CELESTUS_DISTRIBUTE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_refs": list(selected),
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class DefendTheCelestusDistributeChoiceHandler:
    handler_id: str = DEFEND_THE_CELESTUS_DISTRIBUTE_HANDLER_ID
    operation: str = DEFEND_THE_CELESTUS_DISTRIBUTE_OP
    capability: str = DEFEND_THE_CELESTUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 601.2d", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (DEFEND_THE_CELESTUS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_refs = tuple(effect.get("target_refs") or ())
        if len(target_refs) != 2:
            raise SemanticChoiceError(
                f"Expected exactly 2 target_refs for distribution, got {len(target_refs)}"
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DEFEND_THE_CELESTUS_NAME}: Choose how to distribute three +1/+1 "
                "counters between the two targets."
            ),
            choice=ScalarChoice(
                field_name="distribution",
                legal_values=("2,1", "1,2"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEFEND_THE_CELESTUS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_refs": list(target_refs),
                }
            ),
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
        target_refs = tuple(effect.get("target_refs") or ())
        if len(target_refs) != 2:
            raise SemanticChoiceError(
                f"Expected exactly 2 target_refs for distribution, got {len(target_refs)}"
            )
        first_amt, second_amt = _extract_distribution(response)
        intent = DefendTheCelestusIntent(
            controller=controller,
            source_ref=source_ref,
            allocations=((target_refs[0], first_amt), (target_refs[1], second_amt)),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_08_CHOICE_HANDLERS = (
    AdventureAwaitsChoiceHandler(),
    DefendTheCelestusChoiceHandler(),
    DefendTheCelestusDistributeChoiceHandler(),
)


# === p2_b6_29_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "mode",
            "opponent_seat",
            "horse_ref",
            "target_ref",
            "selected_ref",
            "selected_refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class BillFernyChoiceHandler:
    handler_id: str = BILL_FERNY_HANDLER_ID
    operation: str = BILL_FERNY_OP
    capability: str = BILL_FERNY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.10a",
        "CR 506.4",
        "CR 509.1h",
        "CR 603.2",
        "CR 613.1b",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (BILL_FERNY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        modes = legal_bill_ferny_modes(host_or_query, controller)
        if modes == (BILL_FERNY_MODE_TREASURE,):
            request = SemanticChoiceRequest(
                prompt=f"{BILL_FERNY_NAME}: Choose mode (only Create a Treasure token is legal).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=modes,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BILL_FERNY_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BILL_FERNY_NAME}: Choose one — create a Treasure token, or donate a Horse you control.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BILL_FERNY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        mode = _extract_single_value(response, "mode")
        legal = set(legal_bill_ferny_modes(host_or_query, controller))
        if mode not in legal:
            raise SemanticChoiceError(f"Illegal Bill Ferny mode: {mode}")
        if mode == BILL_FERNY_MODE_TREASURE:
            return SemanticChoiceCompletion(
                intents=(
                    BillFernyIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=BILL_FERNY_MODE_TREASURE,
                    ),
                )
            )
        next_effect = FrozenMap(
            {
                "op": BILL_FERNY_OPPONENT_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class BillFernyOpponentChoiceHandler:
    handler_id: str = BILL_FERNY_OPPONENT_HANDLER_ID
    operation: str = BILL_FERNY_OPPONENT_OP
    capability: str = BILL_FERNY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 613.1b", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (BILL_FERNY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        opponents = legal_bill_ferny_opponents(host_or_query, controller)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BILL_FERNY_NAME}: Choose target opponent to gain control of a Horse you control.",
            choice=ScalarChoice(
                field_name="opponent_seat",
                legal_values=opponents,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BILL_FERNY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        opponent_seat = _extract_single_value(response, "opponent_seat")
        legal = set(legal_bill_ferny_opponents(host_or_query, controller))
        if opponent_seat not in legal:
            raise SemanticChoiceError(f"Illegal Bill Ferny opponent target: {opponent_seat}")
        next_effect = FrozenMap(
            {
                "op": BILL_FERNY_HORSE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "opponent_seat": opponent_seat,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class BillFernyHorseChoiceHandler:
    handler_id: str = BILL_FERNY_HORSE_HANDLER_ID
    operation: str = BILL_FERNY_HORSE_OP
    capability: str = BILL_FERNY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 506.4", "CR 613.1b", "CR 111.10a")
    capability_dependencies: tuple[str, ...] = (BILL_FERNY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        opponent_seat = str(effect.get("opponent_seat") or "")
        horses = legal_bill_ferny_horses(host_or_query, controller)
        if not horses:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_horse"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BILL_FERNY_NAME}: Choose target Horse you control.",
            choice=ObjectChoice(
                field_name="horse_ref",
                legal_refs=horses,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(horses)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BILL_FERNY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent_seat": opponent_seat,
                }
            ),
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        opponent_seat = str(effect.get("opponent_seat") or "")
        horse_ref = _extract_single_value(response, "horse_ref")
        legal = set(legal_bill_ferny_horses(host_or_query, controller))
        if horse_ref not in legal:
            raise SemanticChoiceError(f"Illegal Bill Ferny Horse target: {horse_ref}")
        return SemanticChoiceCompletion(
            intents=(
                BillFernyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mode=BILL_FERNY_MODE_DONATE_HORSE,
                    opponent_seat=opponent_seat,
                    horse_ref=horse_ref,
                ),
            )
        )


@dataclass(frozen=True)
class FairgroundsTrumpeterChoiceHandler:
    handler_id: str = FAIRGROUNDS_TRUMPETER_HANDLER_ID
    operation: str = FAIRGROUNDS_TRUMPETER_OP
    capability: str = FAIRGROUNDS_TRUMPETER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 400.7", "CR 603.2", "CR 603.4")
    capability_dependencies: tuple[str, ...] = (FAIRGROUNDS_TRUMPETER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)
        if not plus_one_counter_placed_this_turn(host_or_query, controller, turn_sequence=turn_seq):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_plus_one_counter_placed_this_turn"),
                continuation_effect=FrozenMap({}),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="fairgrounds_trumpeter_triggered",
            ),
            continuation_effect=FrozenMap(
                {
                    "op": FAIRGROUNDS_TRUMPETER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                FairgroundsTrumpeterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            )
        )


P2_B6_29_CHOICE_HANDLERS: tuple[Any, ...] = (
    BillFernyChoiceHandler(),
    BillFernyOpponentChoiceHandler(),
    BillFernyHorseChoiceHandler(),
    FairgroundsTrumpeterChoiceHandler(),
)


# === p2_b7_04_choices ===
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


def _extract_scalar_str(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "target"):
            if key in response:
                return _extract_scalar_str(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected scalar value for '{field_name}', got {response!r}"
    )


def _extract_x_value(item: Any, effect: Mapping[str, Any], default: int = 0) -> int:
    for source in (effect, getattr(item, "context", None) or {}):
        if isinstance(source, Mapping):
            for key in ("x_value", "x", "X"):
                if key in source and source[key] is not None:
                    val = source[key]
                    if isinstance(val, int) and not isinstance(val, bool):
                        return val
    return default


def _parse_loyalty_removals(
    response: Any,
    legal_pws: dict[str, int],
) -> tuple[int, tuple[tuple[str, int], ...]]:
    """Accept either:
    - ``{"x_value": int, "removals": {ref: count} | [(ref, count), ...]}``
    - ``{"removals": {ref: count}}``
    - ``{ref: count}``
    - ``str`` ref (removes 1 loyalty counter from that planeswalker)
    """
    raw_x: int | None = None
    raw_removals: Any = None
    if isinstance(response, str):
        raw_removals = ((response, 1),)
    elif isinstance(response, Mapping):
        if "removals" in response:
            raw_removals = response["removals"]
            if "x_value" in response and response["x_value"] is not None:
                raw_x = int(response["x_value"])
        elif "value" in response:
            return _parse_loyalty_removals(response["value"], legal_pws)
        elif "choice" in response:
            return _parse_loyalty_removals(response["choice"], legal_pws)
        else:
            raw_removals = response
    else:
        raise SemanticChoiceError(
            f"Expected loyalty removal mapping or ref for {LIGHT_UP_THE_NIGHT_NAME}, got {response!r}"
        )

    pairs: list[tuple[str, int]] = []
    if isinstance(raw_removals, Mapping):
        for ref, count in raw_removals.items():
            pairs.append((str(ref), int(count)))
    elif isinstance(raw_removals, (list, tuple)):
        for entry in raw_removals:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                pairs.append((str(entry[0]), int(entry[1])))
            elif isinstance(entry, Mapping) and "ref" in entry:
                pairs.append((str(entry["ref"]), int(entry.get("count", 1))))
            else:
                raise SemanticChoiceError(f"Invalid loyalty removal entry: {entry!r}")
    else:
        raise SemanticChoiceError(f"Invalid loyalty removals: {raw_removals!r}")

    totals: dict[str, int] = {}
    for ref, count in pairs:
        if count <= 0:
            raise SemanticChoiceError(
                f"Loyalty removal count must be positive for {ref!r}, got {count}"
            )
        if ref not in legal_pws:
            raise SemanticChoiceError(
                f"Illegal planeswalker ref for {LIGHT_UP_THE_NIGHT_NAME} flashback: {ref!r}"
            )
        totals[ref] = totals.get(ref, 0) + count
        if totals[ref] > legal_pws[ref]:
            raise SemanticChoiceError(
                f"Cannot remove {totals[ref]} loyalty counters from {ref!r} (has {legal_pws[ref]})"
            )

    computed_x = sum(totals.values())
    if computed_x <= 0:
        raise SemanticChoiceError(
            f"{LIGHT_UP_THE_NIGHT_NAME} flashback requires X >= 1"
        )
    if raw_x is not None and raw_x != computed_x:
        raise SemanticChoiceError(
            f"Declared X={raw_x} does not match removed loyalty total {computed_x}"
        )
    return computed_x, tuple(sorted(totals.items()))


@dataclass(frozen=True)
class LightUpTheNightDamageChoiceHandler:
    handler_id: str = LIGHT_UP_THE_NIGHT_DAMAGE_HANDLER_ID
    operation: str = LIGHT_UP_THE_NIGHT_DAMAGE_OP
    capability: str = LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 115.4",
        "CR 120.1",
        "CR 120.3",
        "CR 608.2",
        "CR 614.1a",
    )
    capability_dependencies: tuple[str, ...] = (LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _extract_x_value(item, effect, default=0)
        legal_targets = legal_light_up_the_night_targets(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{LIGHT_UP_THE_NIGHT_NAME} (X={x_value}): Choose any target "
                "(deals X damage to a player, or X+1 to a creature or planeswalker)."
            ),
            choice=ScalarChoice(
                field_name="target_ref",
                legal_values=legal_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LIGHT_UP_THE_NIGHT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
        )
        continuation = dict(effect)
        continuation["x_value"] = x_value
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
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
        x_value = _extract_x_value(item, effect, default=0)
        target_ref = _extract_scalar_str(response, "target_ref")
        legal = tuple(request.choice.legal_values)
        if target_ref not in legal and f"{PLAYER_TARGET_PREFIX}{target_ref}" in legal:
            target_ref = f"{PLAYER_TARGET_PREFIX}{target_ref}"
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {LIGHT_UP_THE_NIGHT_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                LightUpTheNightDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    x_value=x_value,
                ),
            ),
        )


@dataclass(frozen=True)
class LightUpTheNightFlashbackChoiceHandler:
    handler_id: str = LIGHT_UP_THE_NIGHT_FLASHBACK_HANDLER_ID
    operation: str = LIGHT_UP_THE_NIGHT_FLASHBACK_OP
    capability: str = LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 118.8",
        "CR 122.1h",
        "CR 702.34a",
    )
    capability_dependencies: tuple[str, ...] = (LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        pw_pairs = legal_controlled_planeswalkers_with_loyalty(host_or_query, controller)
        total_loyalty = sum(count for _, count in pw_pairs)
        if total_loyalty <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_planeswalker_loyalty_counters_for_flashback"
                ),
                continuation_effect=FrozenMap({}),
            )
        legal_x = tuple(range(1, total_loyalty + 1))
        request = SemanticChoiceRequest(
            prompt=(
                f"{LIGHT_UP_THE_NIGHT_NAME} Flashback: Pay {{3}}{{R}} and remove "
                "X >= 1 loyalty counters from among planeswalkers you control."
            ),
            choice=ScalarChoice(
                field_name="x_value",
                legal_values=legal_x,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LIGHT_UP_THE_NIGHT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "planeswalkers": tuple(
                        FrozenMap({"ref": ref, "loyalty": count})
                        for ref, count in pw_pairs
                    ),
                    "max_x": total_loyalty,
                }
            ),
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
        pw_pairs = legal_controlled_planeswalkers_with_loyalty(host_or_query, controller)
        legal_pws = dict(pw_pairs)
        x_value, removals = _parse_loyalty_removals(response, legal_pws)
        enforce_mana = bool(effect.get("enforce_mana", False))
        move_to_stack = bool(effect.get("move_to_stack", False))
        return SemanticChoiceCompletion(
            intents=(
                LightUpTheNightFlashbackIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_value,
                    removals=removals,
                    enforce_mana=enforce_mana,
                    move_to_stack=move_to_stack,
                ),
            ),
        )


@dataclass(frozen=True)
class SearingBloodChoiceHandler:
    handler_id: str = SEARING_BLOOD_HANDLER_ID
    operation: str = SEARING_BLOOD_OP
    capability: str = SEARING_BLOOD_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 603.7",
        "CR 608.2",
        "CR 700.4",
    )
    capability_dependencies: tuple[str, ...] = (SEARING_BLOOD_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_searing_blood_targets(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SEARING_BLOOD_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SEARING_BLOOD_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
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
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {SEARING_BLOOD_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SearingBloodIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
        )


P2_B7_04_CHOICE_HANDLERS = (
    LightUpTheNightDamageChoiceHandler(),
    LightUpTheNightFlashbackChoiceHandler(),
    SearingBloodChoiceHandler(),
)


__all__ = [
    "ConcoctReanimateChoiceHandler",
    "P2_B2_32_CHOICE_HANDLERS",
    "Vault87Ch2ChoiceHandler",
]
