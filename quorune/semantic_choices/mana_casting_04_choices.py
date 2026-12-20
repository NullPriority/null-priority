"""Consolidated P2 Stage B choices module: mana_casting_04_choices.

Bundles: p2_b3_08_choices, p2_b3_39_choices, p2_b5_11_choices, p2_b7_26_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.mana_casting_01_runtime import (
    DESECRATE_ADAMANT_DEPS,
    DESECRATE_ADAMANT_HANDLER_ID,
    DESECRATE_ADAMANT_OP,
    DESECRATE_EXILE_DEPS,
    DESECRATE_EXILE_HANDLER_ID,
    DESECRATE_EXILE_OP,
    DESECRATE_REALITY_NAME,
    DesecrateRealityAdamantReturnIntent,
    DesecrateRealityExileIntent,
    PERMANENT_TYPES,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.mana_casting_01_runtime import (
    ARCHPRIEST_COMBAT_DEPS,
    ARCHPRIEST_COMBAT_HANDLER_ID,
    ARCHPRIEST_COMBAT_OP,
    ARCHPRIEST_NAME,
    ArchpriestCombatBuffIntent,
    MANA_CANNONS_DEPS,
    MANA_CANNONS_NAME,
    MANA_CANNONS_TARGET_HANDLER_ID,
    MANA_CANNONS_TRIGGER_OP,
    ManaCannonsDamageIntent,
)
from ..semantic_runtime.mana_casting_03_runtime import (
    GALION_CAPABILITY,
    GALION_HANDLER_ID,
    GALION_NAME,
    GALION_OP,
    SHADOW_OF_THE_ENEMY_CAPABILITY,
    SHADOW_OF_THE_ENEMY_HANDLER_ID,
    SHADOW_OF_THE_ENEMY_NAME,
    SHADOW_OF_THE_ENEMY_OP,
    GalionElvenkingsButlerIntent,
    ShadowOfTheEnemyIntent,
    _current_turn_sequence,
    legal_galion_targets,
    legal_shadow_of_the_enemy_targets,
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
from ..semantic_runtime.mana_casting_sarkhan_settle_runtime import (
    SARKHANS_UNSEALING_4_6_CAPABILITY,
    SARKHANS_UNSEALING_4_6_HANDLER_ID,
    SARKHANS_UNSEALING_4_6_OP,
    SARKHANS_UNSEALING_7_PLUS_CAPABILITY,
    SARKHANS_UNSEALING_7_PLUS_HANDLER_ID,
    SARKHANS_UNSEALING_7_PLUS_OP,
    SARKHANS_UNSEALING_DAMAGE,
    SARKHANS_UNSEALING_NAME,
    SETTLE_THE_SCORE_CAPABILITY,
    SETTLE_THE_SCORE_HANDLER_ID,
    SETTLE_THE_SCORE_LOYALTY_COUNTERS,
    SETTLE_THE_SCORE_NAME,
    SETTLE_THE_SCORE_OP,
    SarkhansUnsealingPower4To6DamageIntent,
    SarkhansUnsealingPower7PlusDamageIntent,
    SettleTheScoreResolveIntent,
    _legal_any_targets,
    _legal_controlled_planeswalker_refs,
    _resolve_target_creature_ref,
)


# === p2_b3_08_choices ===
def _row_mana_value(row: Any) -> int | None:
    raw = getattr(row, "mana_value", None)
    if raw is None:
        raw = getattr(row, "cmc", None)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, float) and raw.is_integer():
        val = int(raw)
        return val if val >= 0 else None
    return None


def _legal_opponent_even_mv_rows(query: Any, opponent: str) -> list[Any]:
    rows = query.objects(zones=("battlefield",), controller=opponent)
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        mv = _row_mana_value(row)
        if mv is None or mv % 2 != 0:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords or "hexproof" in keywords:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _legal_graveyard_odd_mv_permanent_rows(query: Any, actor: str) -> list[Any]:
    rows = query.objects(zones=("graveyard",), owner=actor)
    legal: list[Any] = []
    for row in rows:
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if not PERMANENT_TYPES.intersection(types):
            continue
        mv = _row_mana_value(row)
        if mv is None or mv % 2 != 1:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _parse_selected_triples(raw: Any) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    for item in raw or ():
        if isinstance(item, (tuple, list)) and len(item) == 3:
            out.append((str(item[0]), str(item[1]), str(item[2])))
    return out


@dataclass(frozen=True, slots=True)
class DesecrateRealityExileChoiceHandler:
    requires_round_responder: bool = False
    operation: str = DESECRATE_EXILE_OP
    handler_id: str = DESECRATE_EXILE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.1", "202.3", "608.2b", "701.10a")
    capability_dependencies: tuple[str, ...] = DESECRATE_EXILE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_08_version",
        "controller",
        "stack_ref",
        "remaining_opponents",
        "current_opponent",
        "selected_targets",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("DesecrateRealityExileIntent",)
    replay_fixture: str = "desecrate-reality-exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_68",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or "")
        if not controller or not stack_ref:
            raise SemanticChoiceError("Desecrate Reality exile effect missing controller or stack_ref")
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the spell controller chooses Desecrate Reality targets")

        selected = _parse_selected_triples(effect.get("selected_targets"))
        if "remaining_opponents" not in effect:
            remaining = tuple(
                p for p in context.query.apnap_order
                if p != controller and p in context.query.active_seats
            )
        else:
            remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))

        while remaining:
            opp = remaining[0]
            rest = remaining[1:]
            if opp not in context.query.active_seats:
                remaining = rest
                continue
            rows = _legal_opponent_even_mv_rows(context.query, opp)
            if not rows:
                remaining = rest
                continue
            candidate_pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
            cont = FrozenMap({
                "op": self.operation,
                "p2_b3_08_version": 1,
                "controller": controller,
                "stack_ref": stack_ref,
                "remaining_opponents": rest,
                "current_opponent": opp,
                "selected_targets": tuple(selected),
                "_candidate_pairs": candidate_pairs,
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{DESECRATE_REALITY_NAME}: Exile up to one target permanent "
                        f"controlled by {opp} with an even mana value."
                    ),
                    choice=ObjectChoice(
                        "cards",
                        tuple(ref for ref, _ in candidate_pairs),
                        ("battlefield",),
                        minimum=0,
                        maximum=1,
                        optional=True,
                        visibility="public",
                        owner_relation="opponent",
                    ),
                ),
                continuation_effect=cont,
            )

        intents = (
            (DesecrateRealityExileIntent(actor=controller, stack_ref=stack_ref, targets=tuple(selected)),)
            if selected
            else ()
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap({
                **dict(effect),
                "controller": controller,
                "stack_ref": stack_ref,
                "selected_targets": tuple(selected),
            }),
            auto_continue=AutoContinue(reason="All opponents resolved for Desecrate Reality."),
            preparation_intents=intents,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        current_opponent = str(effect["current_opponent"])
        candidate_map = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        selected = _parse_selected_triples(effect.get("selected_targets"))

        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if chosen_raw is None:
            chosen_raw = ()
        if not isinstance(chosen_raw, (list, tuple)):
            raise SemanticChoiceError("Desecrate Reality target response must be a sequence")
        if len(chosen_raw) > 1:
            raise SemanticChoiceError("Desecrate Reality allows at most one target per opponent")
        for ref in chosen_raw:
            ref_s = str(ref)
            if ref_s not in candidate_map:
                raise SemanticChoiceError(f"Illegal Desecrate Reality target: {ref_s}")
            selected.append((current_opponent, ref_s, candidate_map[ref_s]))

        remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))
        if not remaining:
            intents = (
                (
                    DesecrateRealityExileIntent(
                        actor=str(effect["controller"]),
                        stack_ref=str(effect["stack_ref"]),
                        targets=tuple(selected),
                    ),
                )
                if selected
                else ()
            )
            return SemanticChoiceCompletion(intents=intents)

        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": self.operation,
                    "p2_b3_08_version": 1,
                    "controller": str(effect["controller"]),
                    "stack_ref": str(effect["stack_ref"]),
                    "remaining_opponents": remaining,
                    "selected_targets": tuple(selected),
                }),
            )
        )


@dataclass(frozen=True, slots=True)
class DesecrateRealityAdamantChoiceHandler:
    requires_round_responder: bool = False
    operation: str = DESECRATE_ADAMANT_OP
    handler_id: str = DESECRATE_ADAMANT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.4e", "202.3", "608.2c", "400.7")
    capability_dependencies: tuple[str, ...] = DESECRATE_ADAMANT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_08_version",
        "controller",
        "stack_ref",
        "colorless_spent",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("DesecrateRealityAdamantReturnIntent",)
    replay_fixture: str = "desecrate-reality-adamant"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_68",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or "")
        colorless_spent = int(effect.get("colorless_spent", 0))
        if not controller or not stack_ref:
            raise SemanticChoiceError("Desecrate Reality Adamant effect missing controller or stack_ref")
        if colorless_spent < 3:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Adamant not met (fewer than 3 colorless mana spent)."),
                preparation_intents=(),
            )
        rows = _legal_graveyard_odd_mv_permanent_rows(context.query, controller)
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="No odd mana value permanent cards in graveyard."),
                preparation_intents=(),
            )
        candidate_pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_08_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "colorless_spent": colorless_spent,
            "_candidate_pairs": candidate_pairs,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{DESECRATE_REALITY_NAME} (Adamant): Return a permanent card with "
                    f"an odd mana value from your graveyard to the battlefield."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(ref for ref, _ in candidate_pairs),
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                    owner_relation="self",
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        candidate_map = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if not isinstance(chosen_raw, (list, tuple)) or len(chosen_raw) != 1:
            raise SemanticChoiceError("Must select exactly one permanent card with odd mana value")
        ref_s = str(chosen_raw[0])
        if ref_s not in candidate_map:
            raise SemanticChoiceError(f"Illegal Desecrate Reality Adamant card: {ref_s}")
        return SemanticChoiceCompletion(
            intents=(
                DesecrateRealityAdamantReturnIntent(
                    actor=str(effect["controller"]),
                    stack_ref=str(effect["stack_ref"]),
                    card_ref=ref_s,
                    expected_logical_object_id=candidate_map[ref_s],
                ),
            )
        )


P2_B3_08_CHOICE_HANDLERS: tuple[Any, ...] = (
    DesecrateRealityExileChoiceHandler(),
    DesecrateRealityAdamantChoiceHandler(),
)


# === p2_b3_39_choices ===
@dataclass(frozen=True, slots=True)
class ManaCannonsTargetChoiceHandler:
    requires_round_responder: bool = False
    operation: str = MANA_CANNONS_TRIGGER_OP
    handler_id: str = MANA_CANNONS_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("105.2", "115.4", "120.3", "603.2")
    capability_dependencies: tuple[str, ...] = MANA_CANNONS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_39_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_ref",
        "spell_ref",
        "spell_name",
        "damage_amount",
        "target_object_id",
        "target_ref",
        "target_player",
        "eligible_refs",
        "eligible_object_ids",
        "eligible_players",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("ManaCannonsDamageIntent",)
    replay_fixture: str = "mana-cannons-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_99",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller may choose a target for Mana Cannons")

        damage_amount = int(effect.get("damage_amount", 0))
        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        target_player = effect.get("target_player")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_oids = tuple(str(o) for o in (effect.get("eligible_object_ids") or ()))
        eligible_players = tuple(str(p) for p in (effect.get("eligible_players") or ()))

        cont = FrozenMap({
            "p2_b3_39_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "source_object_id": effect.get("source_object_id"),
            "source_ref": effect.get("source_ref"),
            "spell_ref": effect.get("spell_ref"),
            "spell_name": effect.get("spell_name"),
            "damage_amount": damage_amount,
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "target_player": target_player,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": eligible_oids,
            "eligible_players": eligible_players,
        })

        if damage_amount <= 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{MANA_CANNONS_NAME} damage amount is 0."),
            )

        if target_player or target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{MANA_CANNONS_NAME} target is already bound."),
            )

        combined_refs = (*eligible_refs, *eligible_players)
        if not combined_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No legal targets for {MANA_CANNONS_NAME}."),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose any target for {MANA_CANNONS_NAME} ({damage_amount} damage).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=combined_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
                controller_relation="any",
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=cont)

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or context.stack_controller)
        stack_ref = str(continuation_effect.get("stack_ref") or context.stack_ref)
        damage_amount = int(continuation_effect.get("damage_amount", 0))
        target_object_id = continuation_effect.get("target_object_id")
        target_ref = continuation_effect.get("target_ref")
        target_player = continuation_effect.get("target_player")

        if damage_amount > 0 and not target_player and not target_object_id and not target_ref:
            eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
            eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))
            eligible_players = tuple(str(p) for p in (continuation_effect.get("eligible_players") or ()))
            combined = (*eligible_refs, *eligible_players)
            if combined:
                raw_choice = response.get("target_ref")
                if raw_choice is None:
                    raw_choice = response.get("target_player")
                if isinstance(raw_choice, (list, tuple)):
                    chosen = str(raw_choice[0]) if raw_choice else ""
                else:
                    chosen = str(raw_choice or "")
                if chosen not in combined:
                    raise SemanticChoiceError(f"Illegal {MANA_CANNONS_NAME} target: {chosen!r}")
                if chosen in eligible_players:
                    target_player = chosen
                else:
                    target_ref = chosen
                    idx = eligible_refs.index(chosen)
                    if idx < len(eligible_oids):
                        target_object_id = eligible_oids[idx]

        intent = ManaCannonsDamageIntent(
            actor=controller,
            stack_ref=stack_ref,
            damage_amount=damage_amount,
            source_object_id=continuation_effect.get("source_object_id"),
            source_ref=continuation_effect.get("source_ref"),
            spell_ref=continuation_effect.get("spell_ref"),
            spell_name=continuation_effect.get("spell_name"),
            target_object_id=target_object_id,
            target_ref=target_ref,
            target_player=target_player,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ArchpriestOfIonaCombatChoiceHandler:
    requires_round_responder: bool = False
    operation: str = ARCHPRIEST_COMBAT_OP
    handler_id: str = ARCHPRIEST_COMBAT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("507.1", "603.4", "613.1f", "613.4c", "700.8")
    capability_dependencies: tuple[str, ...] = ARCHPRIEST_COMBAT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_39_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "source_ref",
        "is_own_turn",
        "party_size",
        "has_full_party",
        "target_object_id",
        "target_ref",
        "eligible_refs",
        "eligible_object_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("ArchpriestCombatBuffIntent",)
    replay_fixture: str = "archpriest-of-iona-combat-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_99",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller may choose a target for Archpriest of Iona")

        is_own_turn = bool(effect.get("is_own_turn", True))
        has_full_party = bool(effect.get("has_full_party", False))
        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))
        eligible_oids = tuple(str(o) for o in (effect.get("eligible_object_ids") or ()))

        cont = FrozenMap({
            "p2_b3_39_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "source_object_id": effect.get("source_object_id"),
            "source_ref": effect.get("source_ref"),
            "is_own_turn": is_own_turn,
            "party_size": int(effect.get("party_size", 0)),
            "has_full_party": has_full_party,
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": eligible_oids,
        })

        if not is_own_turn:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{ARCHPRIEST_NAME} only triggers on your turn."),
            )

        if not has_full_party:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{ARCHPRIEST_NAME} intervening-if failed: controller lacks a full party."),
            )

        if target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{ARCHPRIEST_NAME} target is already bound."),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No legal creature targets for {ARCHPRIEST_NAME}."),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a target creature for {ARCHPRIEST_NAME} (+1/+1 and flying until end of turn).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=eligible_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
                controller_relation="any",
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=cont)

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or context.stack_controller)
        stack_ref = str(continuation_effect.get("stack_ref") or context.stack_ref)
        has_full_party = bool(continuation_effect.get("has_full_party", False))
        target_object_id = continuation_effect.get("target_object_id")
        target_ref = continuation_effect.get("target_ref")

        if has_full_party and not target_object_id and not target_ref:
            eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
            eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))
            if eligible_refs:
                raw_choice = response.get("target_ref")
                if isinstance(raw_choice, (list, tuple)):
                    chosen = str(raw_choice[0]) if raw_choice else ""
                else:
                    chosen = str(raw_choice or "")
                if chosen not in eligible_refs:
                    raise SemanticChoiceError(f"Illegal {ARCHPRIEST_NAME} target: {chosen!r}")
                target_ref = chosen
                idx = eligible_refs.index(chosen)
                if idx < len(eligible_oids):
                    target_object_id = eligible_oids[idx]

        intent = ArchpriestCombatBuffIntent(
            actor=controller,
            stack_ref=stack_ref,
            source_object_id=continuation_effect.get("source_object_id"),
            source_ref=continuation_effect.get("source_ref"),
            target_object_id=target_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_39_CHOICE_HANDLERS: tuple[Any, ...] = (
    ManaCannonsTargetChoiceHandler(),
    ArchpriestOfIonaCombatChoiceHandler(),
)


# === p2_b5_11_choices ===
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
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        for key in (field_name, "target_ref", "selected_ref", "chosen_ref", "ref"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _extract_single_player(response: Any, field_name: str = "target_player") -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_single_player(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        for key in (
            field_name,
            "target_player",
            "player",
            "seat",
            "chosen_player",
            "selected_player",
        ):
            if key in response:
                return _extract_single_player(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. Shadow of the Enemy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ShadowOfTheEnemyChoiceHandler:
    operation: str = SHADOW_OF_THE_ENEMY_OP
    handler_id: str = SHADOW_OF_THE_ENEMY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_graveyard_creatures_cast_any_mana"
    face_names: frozenset[str] = frozenset({SHADOW_OF_THE_ENEMY_NAME})
    rule_references: tuple[str, ...] = (
        "106.1",
        "115.1",
        "115.4",
        "400.7",
        "404.1",
        "406.1",
        "601.2",
        "601.2f",
        "608.2b",
    )
    capability_dependencies: tuple[str, ...] = (SHADOW_OF_THE_ENEMY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_11_version",
        "_actor",
        "_source_ref",
        "target_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "cards.zone",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "shadow_of_the_enemy_exile_and_cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_191",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_11_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_11_version for Shadow of the Enemy"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_shadow_of_the_enemy_targets(context, actor)

        if "target_player" in effect and effect.get("target_player"):
            preset = str(effect["target_player"])
            if preset not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal target player for {SHADOW_OF_THE_ENEMY_NAME}: {preset}"
                )
            intent = ShadowOfTheEnemyIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SHADOW_OF_THE_ENEMY_OP,
                        "p2_b5_11_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_player_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_players:
            intent = ShadowOfTheEnemyIntent(
                actor=actor,
                source_ref=source_ref,
                target_player="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SHADOW_OF_THE_ENEMY_OP,
                        "p2_b5_11_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_target_players",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="target_player",
            legal_values=legal_players,
            value_type="string",
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target player for {SHADOW_OF_THE_ENEMY_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": SHADOW_OF_THE_ENEMY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal_players,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SHADOW_OF_THE_ENEMY_OP,
                    "p2_b5_11_version": 1,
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
        if effect.get("p2_b5_11_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_11_version for Shadow of the Enemy"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_shadow_of_the_enemy_targets(context, actor)

        target_player = ""
        if "target_player" in effect and effect.get("target_player"):
            target_player = str(effect["target_player"])
        elif response is not None:
            target_player = _extract_single_player(response, "target_player")

        if target_player and target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal target player for {SHADOW_OF_THE_ENEMY_NAME}: {target_player}"
            )

        intent = ShadowOfTheEnemyIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Galion, Elvenking's Butler
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GalionElvenkingsButlerChoiceHandler:
    operation: str = GALION_OP
    handler_id: str = GALION_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_set_other_creature_base_pt"
    face_names: frozenset[str] = frozenset({GALION_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "508.1",
        "514.2",
        "603.2",
        "608.2b",
        "608.2h",
        "611.2a",
        "613.4b",
    )
    capability_dependencies: tuple[str, ...] = (GALION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_11_version",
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
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "galion_elvenkings_butler_base_pt"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_191",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_11_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_11_version for Galion, Elvenking's Butler"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_galion_targets(context, actor, source_ref)

        if "target_ref" in effect and effect.get("target_ref") is not None:
            preset = str(effect.get("target_ref") or "")
            if preset and preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {GALION_NAME}: {preset}"
                )
            intent = GalionElvenkingsButlerIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GALION_OP,
                        "p2_b5_11_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_bound" if preset else "optional_target_declined",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = GalionElvenkingsButlerIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GALION_OP,
                        "p2_b5_11_version": 1,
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
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose up to one other target creature you control for {GALION_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": GALION_NAME,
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
                    "op": GALION_OP,
                    "p2_b5_11_version": 1,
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
        if effect.get("p2_b5_11_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_11_version for Galion, Elvenking's Butler"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_galion_targets(context, actor, source_ref)

        target_ref = ""
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
        elif response is not None:
            target_ref = _extract_single_ref(response, "target_ref")

        if target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {GALION_NAME}: {target_ref}"
            )

        intent = GalionElvenkingsButlerIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_11_CHOICE_HANDLERS = (
    ShadowOfTheEnemyChoiceHandler(),
    GalionElvenkingsButlerChoiceHandler(),
)


# === p2_b7_26_choices ===
def _extract_single_string(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        if len(response) == 0:
            return ""
        raise SemanticChoiceError(
            f"Expected single string for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice", "target"):
            if key in response:
                return _extract_single_string(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected string response for '{field_name}', got {type(response).__name__}"
    )


class SarkhansUnsealingPower4To6ChoiceHandler:
    handler_id: str = SARKHANS_UNSEALING_4_6_HANDLER_ID
    operation: str = SARKHANS_UNSEALING_4_6_OP
    capability: str = SARKHANS_UNSEALING_4_6_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.4", "CR 120.3", "CR 601.2", "CR 603.2", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (SARKHANS_UNSEALING_4_6_CAPABILITY,)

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
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id

        legal_targets = _legal_any_targets(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SARKHANS_UNSEALING_NAME}: choose any target to be dealt 4 damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=legal_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SARKHANS_UNSEALING_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": SARKHANS_UNSEALING_DAMAGE,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        if request is None:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(),
            )
        legal_targets = tuple(request.choice.legal_values)
        selected = _extract_single_string(response, "target")
        if selected not in legal_targets:
            raise SemanticChoiceError(
                f"Illegal target for {SARKHANS_UNSEALING_NAME}: {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SarkhansUnsealingPower4To6DamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target=selected,
                    damage=SARKHANS_UNSEALING_DAMAGE,
                ),
            ),
            prepend_effects=(),
        )


class SarkhansUnsealingPower7PlusChoiceHandler:
    handler_id: str = SARKHANS_UNSEALING_7_PLUS_HANDLER_ID
    operation: str = SARKHANS_UNSEALING_7_PLUS_OP
    capability: str = SARKHANS_UNSEALING_7_PLUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 601.2", "CR 603.2", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (SARKHANS_UNSEALING_7_PLUS_CAPABILITY,)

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
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="non_targeting_damage_auto_resolve"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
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
                SarkhansUnsealingPower7PlusDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    damage=SARKHANS_UNSEALING_DAMAGE,
                ),
            ),
            prepend_effects=(),
        )


class SettleTheScoreChoiceHandler:
    handler_id: str = SETTLE_THE_SCORE_HANDLER_ID
    operation: str = SETTLE_THE_SCORE_OP
    capability: str = SETTLE_THE_SCORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 406.1", "CR 608.2", "CR 701.10")
    capability_dependencies: tuple[str, ...] = (SETTLE_THE_SCORE_CAPABILITY,)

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
        target_creature_ref = _resolve_target_creature_ref(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if target_creature_ref:
            cont["target_creature_ref"] = target_creature_ref

        pw_refs = _legal_controlled_planeswalker_refs(host_or_query, controller)
        if not pw_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_planeswalker_to_bolster"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{SETTLE_THE_SCORE_NAME}: choose a planeswalker you control "
                "to put two loyalty counters on."
            ),
            choice=ObjectChoice(
                field_name="planeswalker_ref",
                zones=("battlefield",),
                legal_refs=pw_refs,
                minimum=1,
                maximum=min(1, len(pw_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SETTLE_THE_SCORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_creature_ref": target_creature_ref,
                    "loyalty_counters": SETTLE_THE_SCORE_LOYALTY_COUNTERS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_creature_ref = _resolve_target_creature_ref(effect, item)
        if request is None:
            return SemanticChoiceCompletion(
                intents=(
                    SettleTheScoreResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_creature_ref=target_creature_ref,
                        planeswalker_ref="",
                        loyalty_counters=SETTLE_THE_SCORE_LOYALTY_COUNTERS,
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        selected_pw = _extract_single_string(response, "planeswalker_ref")
        if selected_pw not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal planeswalker ref for {SETTLE_THE_SCORE_NAME}: {selected_pw!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SettleTheScoreResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_creature_ref=target_creature_ref,
                    planeswalker_ref=selected_pw,
                    loyalty_counters=SETTLE_THE_SCORE_LOYALTY_COUNTERS,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_26_CHOICE_HANDLERS: tuple[Any, ...] = (
    SarkhansUnsealingPower4To6ChoiceHandler(),
    SarkhansUnsealingPower7PlusChoiceHandler(),
    SettleTheScoreChoiceHandler(),
)


__all__ = [
    "ArchpriestOfIonaCombatChoiceHandler",
    "ManaCannonsTargetChoiceHandler",
    "P2_B3_39_CHOICE_HANDLERS",
]
