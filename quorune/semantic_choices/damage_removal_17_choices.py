"""Consolidated P2 Stage B choices module: damage_removal_17_choices.

Bundles: p2_b4_44_choices, p2_b6_34_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_03_runtime import (
    AWAKEN_SKY_TYRANT_CAPABILITY,
    AWAKEN_SKY_TYRANT_HANDLER_ID,
    AWAKEN_SKY_TYRANT_OP,
    BIOMANTIC_MASTERY_CAPABILITY,
    BIOMANTIC_MASTERY_HANDLER_ID,
    BIOMANTIC_MASTERY_NAME,
    BIOMANTIC_MASTERY_OP,
    AwakenSkyTyrantIntent,
    BiomanticMasteryIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_biomantic_mastery_players,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.damage_removal_lay_volcanic_runtime import (
    LAY_DOWN_ARMS_CAPABILITY,
    LAY_DOWN_ARMS_HANDLER_ID,
    LAY_DOWN_ARMS_NAME,
    LAY_DOWN_ARMS_OP,
    VOLCANIC_SPITE_CAPABILITY,
    VOLCANIC_SPITE_DAMAGE_AMOUNT,
    VOLCANIC_SPITE_HANDLER_ID,
    VOLCANIC_SPITE_NAME,
    VOLCANIC_SPITE_OP,
    VOLCANIC_SPITE_OPTION_DECLINE,
    VOLCANIC_SPITE_TUCK_HANDLER_ID,
    VOLCANIC_SPITE_TUCK_OP,
    LayDownArmsIntent,
    VolcanicSpiteDamageIntent,
    VolcanicSpiteTuckIntent,
    count_plains_controlled,
    legal_hand_card_refs,
    legal_lay_down_arms_targets,
    legal_volcanic_spite_targets,
    volcanic_spite_did_fizzle,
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


# === p2_b4_44_choices ===
def _extract_two_players(response: Any) -> tuple[str, str]:
    if isinstance(response, Mapping):
        if "first_target_player" in response or "second_target_player" in response:
            first = str(response.get("first_target_player") or "")
            second = str(response.get("second_target_player") or "")
            if not first or not second:
                raise SemanticChoiceError(
                    f"{BIOMANTIC_MASTERY_NAME} requires two target players"
                )
            return first, second
        for key in ("target_players", "players", "selected_refs", "refs"):
            if key in response:
                return _extract_two_players(response[key])
        raise SemanticChoiceError(
            f"Unsupported choice response mapping for {BIOMANTIC_MASTERY_NAME}"
        )
    if isinstance(response, (list, tuple)):
        items = [str(x) for x in response if x is not None and str(x)]
        if len(items) != 2:
            raise SemanticChoiceError(
                f"{BIOMANTIC_MASTERY_NAME} requires exactly 2 distinct target players, got {len(items)}"
            )
        return items[0], items[1]
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. Awaken the Sky Tyrant — sacrifice for 5/5 flying red Dragon token
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AwakenSkyTyrantChoiceHandler:
    operation: str = AWAKEN_SKY_TYRANT_OP
    handler_id: str = AWAKEN_SKY_TYRANT_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.damage_to_you.sacrifice_for_dragon_token"
    rule_references: tuple[str, ...] = (
        "111.3",
        "120.3",
        "400.7",
        "603.2",
        "603.12",
        "701.17a",
    )
    capability_dependencies: tuple[str, ...] = (AWAKEN_SKY_TYRANT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_44_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "damage_source_ref",
        "damage_source_controller",
        "damage_amount",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "awaken_the_sky_tyrant_trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_164",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_44_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_44_version for Awaken the Sky Tyrant"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")
        if not source_oid and source_ref:
            card = _card_by_object_id_or_ref(context, source_ref)
            if card is not None:
                source_oid = str(getattr(card, "object_id", "") or "")
        damage_source_ref = (
            str(effect["damage_source_ref"])
            if effect.get("damage_source_ref")
            else None
        )
        damage_source_controller = (
            str(effect["damage_source_controller"])
            if effect.get("damage_source_controller")
            else None
        )
        damage_amount = int(effect.get("damage_amount", 1) or 0)
        turn_seq = _current_turn_sequence(context)

        intent = AwakenSkyTyrantIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            damage_source_ref=damage_source_ref,
            damage_source_controller=damage_source_controller,
            damage_amount=damage_amount,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": AWAKEN_SKY_TYRANT_OP,
                    "p2_b4_44_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "damage_source_ref": damage_source_ref,
                    "damage_source_controller": damage_source_controller,
                    "damage_amount": damage_amount,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_sacrifice_for_dragon",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        _ = response
        if effect.get("p2_b4_44_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_44_version for Awaken the Sky Tyrant"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")
        if not source_oid and source_ref:
            card = _card_by_object_id_or_ref(context, source_ref)
            if card is not None:
                source_oid = str(getattr(card, "object_id", "") or "")
        damage_source_ref = (
            str(effect["damage_source_ref"])
            if effect.get("damage_source_ref")
            else None
        )
        damage_source_controller = (
            str(effect["damage_source_controller"])
            if effect.get("damage_source_controller")
            else None
        )
        damage_amount = int(effect.get("damage_amount", 1) or 0)
        turn_seq = _current_turn_sequence(context)

        intent = AwakenSkyTyrantIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            damage_source_ref=damage_source_ref,
            damage_source_controller=damage_source_controller,
            damage_amount=damage_amount,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Biomantic Mastery — draw for two distinct target players' creatures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BiomanticMasteryChoiceHandler:
    operation: str = BIOMANTIC_MASTERY_OP
    handler_id: str = BIOMANTIC_MASTERY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.draw_for_two_distinct_target_players_creatures"
    rule_references: tuple[str, ...] = (
        "115.3",
        "121.1",
        "121.2",
        "608.2b",
    )
    capability_dependencies: tuple[str, ...] = (BIOMANTIC_MASTERY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_44_version",
        "_actor",
        "_source_ref",
        "first_target_player",
        "second_target_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.stats",
    )
    replay_fixture: str = "biomantic_mastery_two_targets"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_164",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_44_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_44_version for Biomantic Mastery"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_biomantic_mastery_players(context, active_seat=actor)

        if "first_target_player" in effect and "second_target_player" in effect:
            first = (
                str(effect["first_target_player"])
                if effect.get("first_target_player")
                else None
            )
            second = (
                str(effect["second_target_player"])
                if effect.get("second_target_player")
                else None
            )
            if first is not None and first not in legal:
                raise SemanticChoiceError(
                    f"Illegal first target player for {BIOMANTIC_MASTERY_NAME}: {first}"
                )
            if second is not None and second not in legal:
                raise SemanticChoiceError(
                    f"Illegal second target player for {BIOMANTIC_MASTERY_NAME}: {second}"
                )
            if first is not None and second is not None and first == second:
                raise SemanticChoiceError(
                    f"{BIOMANTIC_MASTERY_NAME} requires two distinct target players"
                )
            intent = BiomanticMasteryIntent(
                actor=actor,
                source_ref=source_ref,
                first_target_player=first,
                second_target_player=second,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BIOMANTIC_MASTERY_OP,
                        "p2_b4_44_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "first_target_player": first,
                        "second_target_player": second,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_players",
                    prepend_effects=(),
                ),
            )

        if len(legal) < 2:
            intent = BiomanticMasteryIntent(
                actor=actor,
                source_ref=source_ref,
                first_target_player=None,
                second_target_player=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BIOMANTIC_MASTERY_OP,
                        "p2_b4_44_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "first_target_player": None,
                        "second_target_player": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="fewer_than_two_legal_players",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_players",
            legal_refs=legal,
            zones=("player",),
            minimum=2,
            maximum=2,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose two distinct target players for {BIOMANTIC_MASTERY_NAME} "
                "(first, then second)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": BIOMANTIC_MASTERY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BIOMANTIC_MASTERY_OP,
                    "p2_b4_44_version": 1,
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
        if effect.get("p2_b4_44_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_44_version for Biomantic Mastery"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_biomantic_mastery_players(context, active_seat=actor)
        first, second = _extract_two_players(response)
        if first not in legal or second not in legal:
            raise SemanticChoiceError(
                f"Illegal target player(s) for {BIOMANTIC_MASTERY_NAME}: {first}, {second}"
            )
        if first == second:
            raise SemanticChoiceError(
                f"{BIOMANTIC_MASTERY_NAME} requires two distinct target players"
            )
        turn_seq = _current_turn_sequence(context)
        intent = BiomanticMasteryIntent(
            actor=actor,
            source_ref=source_ref,
            first_target_player=first,
            second_target_player=second,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_44_CHOICE_HANDLERS = (
    AwakenSkyTyrantChoiceHandler(),
    BiomanticMasteryChoiceHandler(),
)


# === p2_b6_34_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "card_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class LayDownArmsChoiceHandler:
    handler_id: str = LAY_DOWN_ARMS_HANDLER_ID
    operation: str = LAY_DOWN_ARMS_OP
    capability: str = LAY_DOWN_ARMS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 119.1", "CR 202.3", "CR 406.1", "CR 608.2b", "CR 701.10")
    capability_dependencies: tuple[str, ...] = (LAY_DOWN_ARMS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_lay_down_arms_targets(host_or_query, controller)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        plains_count = count_plains_controlled(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=f"{LAY_DOWN_ARMS_NAME}: Choose target creature with mana value {plains_count} or less.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": LAY_DOWN_ARMS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "plains_count": plains_count,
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
        legal = set(legal_lay_down_arms_targets(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Lay Down Arms target: {target_ref}")
        intent = LayDownArmsIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class VolcanicSpiteChoiceHandler:
    handler_id: str = VOLCANIC_SPITE_HANDLER_ID
    operation: str = VOLCANIC_SPITE_OP
    capability: str = VOLCANIC_SPITE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 608.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (VOLCANIC_SPITE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_volcanic_spite_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{VOLCANIC_SPITE_NAME}: Choose target creature, planeswalker, or battle.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VOLCANIC_SPITE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": VOLCANIC_SPITE_DAMAGE_AMOUNT,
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
        legal = set(legal_volcanic_spite_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Volcanic Spite target: {target_ref}")
        intent = VolcanicSpiteDamageIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            damage=VOLCANIC_SPITE_DAMAGE_AMOUNT,
        )
        next_effect = FrozenMap(
            {
                "op": VOLCANIC_SPITE_TUCK_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(next_effect,))


@dataclass(frozen=True)
class VolcanicSpiteTuckChoiceHandler:
    handler_id: str = VOLCANIC_SPITE_TUCK_HANDLER_ID
    operation: str = VOLCANIC_SPITE_TUCK_OP
    capability: str = VOLCANIC_SPITE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 608.2", "CR 701.1")
    capability_dependencies: tuple[str, ...] = (VOLCANIC_SPITE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if volcanic_spite_did_fizzle(host_or_query, controller, source_ref):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="spell_fizzled"),
                continuation_effect=FrozenMap({}),
            )
        hand_refs = legal_hand_card_refs(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{VOLCANIC_SPITE_NAME}: You may put a card from your hand on the bottom of your library. If you do, draw a card.",
            choice=ScalarChoice(
                field_name="card_ref",
                legal_values=(VOLCANIC_SPITE_OPTION_DECLINE, *hand_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VOLCANIC_SPITE_NAME,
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
        raw_choice = _extract_single_ref(response, "card_ref")
        if raw_choice == VOLCANIC_SPITE_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    VolcanicSpiteTuckIntent(
                        controller=controller,
                        source_ref=source_ref,
                        card_ref="",
                    ),
                )
            )
        hand_refs = set(legal_hand_card_refs(host_or_query, controller))
        if raw_choice not in hand_refs:
            raise SemanticChoiceError(f"Illegal hand card for Volcanic Spite: {raw_choice}")
        return SemanticChoiceCompletion(
            intents=(
                VolcanicSpiteTuckIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_ref=raw_choice,
                ),
            )
        )


P2_B6_34_CHOICE_HANDLERS: tuple[Any, ...] = (
    LayDownArmsChoiceHandler(),
    VolcanicSpiteChoiceHandler(),
    VolcanicSpiteTuckChoiceHandler(),
)
