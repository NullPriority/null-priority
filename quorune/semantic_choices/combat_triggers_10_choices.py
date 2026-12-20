"""Consolidated P2 Stage B choices module: combat_triggers_10_choices.

Bundles: p2_b2_25_choices, p2_b2_35_choices, p2_b4_01_choices, p2_b6_56_choices, p2_b7_24_choices, p2_b7_39_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_wayta_sergeant_runtime import (
    SONTARAN_BATTALION_DEPS,
    SONTARAN_BATTALION_HANDLER_ID,
    SONTARAN_BATTALION_OP,
    SONTARAN_NAME,
    SontaranGeneralBattalionIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_05_runtime import (
    KATE_STEWART_ATTACK_HANDLER_ID,
    KATE_STEWART_ATTACK_OP,
    KATE_STEWART_NAME,
    KATE_STEWART_RUNTIME_DEPS,
    KateStewartPayAndPumpIntent,
    THRILL_KILL_DISCARD_HANDLER_ID,
    THRILL_KILL_DISCARD_OP,
    THRILL_KILL_NAME,
    THRILL_KILL_RUNTIME_DEPS,
    ThrillKillPaySquadCostIntent,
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
from ..semantic_runtime.combat_triggers_10_runtime import (
    DONAL_CAPABILITY,
    DONAL_HANDLER_ID,
    DONAL_NAME,
    DONAL_OP,
    SMOKE_BLESSING_DEATH_HANDLER_ID,
    SMOKE_BLESSING_DEATH_OP,
    SMOKE_BLESSING_TOKEN_NAME,
    SMOKE_SPIRITS_AID_CAPABILITY,
    SMOKE_SPIRITS_AID_HANDLER_ID,
    SMOKE_SPIRITS_AID_NAME,
    SMOKE_SPIRITS_AID_OP,
    DonalHeraldOfWingsCopyIntent,
    SmokeBlessingDeathIntent,
    SmokeSpiritsAidIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_16_runtime import (
    MAEVE_CAPABILITY,
    MAEVE_HANDLER_ID,
    MAEVE_NAME,
    MAEVE_OP,
    SPLIT_DECISION_CAPABILITY,
    SPLIT_DECISION_HANDLER_ID,
    SPLIT_DECISION_NAME,
    SPLIT_DECISION_OP,
    SPLIT_DECISION_OPTIONS,
    SPLIT_DECISION_VOTE_HANDLER_ID,
    SPLIT_DECISION_VOTE_OP,
    MaeveInsidiousSingerGoadIntent,
    SplitDecisionResolveIntent,
    _battlefield_creature_refs,
    _current_turn_sequence,
    _legal_instant_or_sorcery_stack_refs,
    _voting_order,
)
from ..semantic_runtime.combat_triggers_19_runtime import (
    ELEMENTAL_UPRISING_CAPABILITY,
    ELEMENTAL_UPRISING_HANDLER_ID,
    ELEMENTAL_UPRISING_NAME,
    ELEMENTAL_UPRISING_OP,
    SWEEP_AWAY_CAPABILITY,
    SWEEP_AWAY_DEST_HAND,
    SWEEP_AWAY_DEST_LIBRARY_TOP,
    SWEEP_AWAY_DESTINATIONS,
    SWEEP_AWAY_HANDLER_ID,
    SWEEP_AWAY_NAME,
    SWEEP_AWAY_OP,
    ElementalUprisingIntent,
    SweepAwayIntent,
    _card_by_ref,
    is_creature_attacking,
    is_land_controlled_by,
    is_target_creature,
)
from ..semantic_runtime.combat_triggers_vigor_agrus_runtime import (
    AGRUS_KOS_CAPABILITY,
    AGRUS_KOS_HANDLER_ID,
    AGRUS_KOS_NAME,
    AGRUS_KOS_OP,
    VIGOR_MORTIS_CAPABILITY,
    VIGOR_MORTIS_HANDLER_ID,
    VIGOR_MORTIS_NAME,
    VIGOR_MORTIS_OP,
    AgrusKosAttackPumpIntent,
    VigorMortisIntent,
    _resolve_target_ref,
    _was_green_spent,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
)


# === p2_b2_25_choices ===
def _legal_opponent_creature_rows(query: Any, opponent: str) -> list[Any]:
    rows = query.objects(zones=("battlefield",), controller=opponent)
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords or "hexproof" in keywords:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _build_intent(effect: Mapping[str, Any], selected: list[tuple[str, str, str]]) -> SontaranGeneralBattalionIntent:
    return SontaranGeneralBattalionIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        targets=tuple(selected),
        reason=SONTARAN_NAME,
    )


def _parse_selected(raw: Any) -> list[tuple[str, str, str]]:
    result: list[tuple[str, str, str]] = []
    if not raw:
        return result
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 3:
            result.append((str(entry[0]), str(entry[1]), str(entry[2])))
    return result


@dataclass(frozen=True, slots=True)
class SontaranGeneralBattalionChoiceHandler:
    requires_round_responder: bool = False
    operation: str = SONTARAN_BATTALION_OP
    handler_id: str = SONTARAN_BATTALION_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1a", "608.2b", "701.15a", "701.15b")
    capability_dependencies: tuple[str, ...] = SONTARAN_BATTALION_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_25_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "remaining_opponents",
        "current_opponent",
        "selected_targets",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("SontaranGeneralBattalionIntent",)
    replay_fixture: str = "sontaran-general-battalion"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_39",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller chooses Sontaran General targets")

        # Handle direct pre-bound stack targets (if targets were already supplied on the stack item).
        prebound = effect.get("prebound_targets")
        if prebound:
            selected: list[tuple[str, str, str]] = []
            seen_opp: set[str] = set()
            all_rows = {r.ref: r for r in context.query.objects(zones=("battlefield",))}
            for ref in prebound:
                row = all_rows.get(str(ref))
                if row is None or row.controller == controller or row.controller in seen_opp:
                    continue
                seen_opp.add(row.controller)
                selected.append((row.ref, str(row.logical_object_id), str(row.controller)))
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Resolved Sontaran General pre-bound targets."),
                preparation_intents=(_build_intent({**dict(effect), "controller": controller}, selected),),
            )

        selected = _parse_selected(effect.get("selected_targets"))
        if "remaining_opponents" not in effect:
            remaining = tuple(p for p in context.query.apnap_order if p != controller and p in context.query.active_seats)
        else:
            remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))

        # Advance past departed opponents or opponents with zero legal creature targets.
        while remaining:
            opp = remaining[0]
            rest = remaining[1:]
            if opp not in context.query.active_seats:
                remaining = rest
                continue
            rows = _legal_opponent_creature_rows(context.query, opp)
            if not rows:
                remaining = rest
                continue
            candidate_pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
            cont = FrozenMap({
                "op": self.operation,
                "p2_b2_25_version": 1,
                "controller": controller,
                "stack_ref": str(effect["stack_ref"]),
                "source_object_id": str(effect.get("source_object_id") or ""),
                "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                "remaining_opponents": rest,
                "current_opponent": opp,
                "selected_targets": tuple(selected),
                "_candidate_pairs": candidate_pairs,
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{SONTARAN_NAME}: Choose up to one target creature controlled by {opp} to goad (it can't block this turn).",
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

        # All opponents processed: emit the single combined execution intent.
        intent = _build_intent({**dict(effect), "controller": controller}, selected)
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap({**dict(effect), "controller": controller, "selected_targets": tuple(selected)}),
            auto_continue=AutoContinue(reason="All opponents resolved for Sontaran General battalion."),
            preparation_intents=(intent,),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        current_opponent = str(effect["current_opponent"])
        candidate_map = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        selected = _parse_selected(effect.get("selected_targets"))

        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if chosen_raw is None:
            chosen_raw = ()
        if not isinstance(chosen_raw, (list, tuple)):
            raise SemanticChoiceError("Sontaran General target response must be a sequence")
        if len(chosen_raw) > 1:
            raise SemanticChoiceError("Sontaran General allows at most one target creature per opponent")
        for ref in chosen_raw:
            ref_s = str(ref)
            if ref_s not in candidate_map:
                raise SemanticChoiceError(f"Illegal Sontaran General target: {ref_s}")
            selected.append((ref_s, candidate_map[ref_s], current_opponent))

        remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))
        if not remaining:
            intent = _build_intent(effect, selected)
            return SemanticChoiceCompletion(intents=(intent,))

        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": self.operation,
                    "p2_b2_25_version": 1,
                    "controller": str(effect["controller"]),
                    "stack_ref": str(effect["stack_ref"]),
                    "source_object_id": str(effect.get("source_object_id") or ""),
                    "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                    "remaining_opponents": remaining,
                    "selected_targets": tuple(selected),
                }),
            )
        )


P2_B2_25_CHOICE_HANDLERS = (
    SontaranGeneralBattalionChoiceHandler(),
)


# === p2_b2_35_choices ===
@dataclass(frozen=True, slots=True)
class ThrillKillSquadDiscardChoiceHandler:
    operation: str = THRILL_KILL_DISCARD_OP
    handler_id: str = THRILL_KILL_DISCARD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("601.2f", "601.2h", "701.9a", "702.157a")
    capability_dependencies: tuple[str, ...] = THRILL_KILL_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_35_version",
        "player",
        "squad_count",
        "_spell_ref",
        "_legal_discard_refs",
        "_can_pay_mana",
    )
    private_data: tuple[str, ...] = ("_legal_discard_refs",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ThrillKillPaySquadCostIntent",)
    replay_fixture: str = "thrill-kill-disciple"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_50",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        squad_count = effect.get("squad_count")
        legal_refs = effect.get("_legal_discard_refs")
        can_pay = bool(effect.get("_can_pay_mana"))
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(squad_count) is not int
            or squad_count < 0
            or not isinstance(legal_refs, (list, tuple))
        ):
            raise SemanticChoiceError("Thrill-Kill Disciple Squad discard effect is malformed")
        if squad_count == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Squad paid 0 times."),
            )
        legal_tuple = tuple(str(ref) for ref in legal_refs if type(ref) is str and ref)
        if not can_pay or len(legal_tuple) < squad_count:
            reason = (
                f"Cannot pay {{{squad_count}}} for {THRILL_KILL_NAME} Squad."
                if not can_pay
                else f"Not enough cards in hand to discard {squad_count} for {THRILL_KILL_NAME} Squad."
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=reason),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{THRILL_KILL_NAME}: Discard {squad_count} card(s) to pay Squad "
                    f"({squad_count}x {{1}}, Discard a card)."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(legal_tuple)),
                    ("hand",),
                    minimum=squad_count,
                    maximum=squad_count,
                    optional=False,
                    visibility="actor_private",
                    owner_relation="you",
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        squad_count = effect.get("squad_count")
        legal_refs = effect.get("_legal_discard_refs")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(squad_count) is not int
            or not isinstance(legal_refs, (list, tuple))
        ):
            raise SemanticChoiceError("Thrill-Kill Disciple Squad continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != squad_count:
            raise SemanticChoiceError(f"Choose exactly {squad_count} card(s) to discard for Squad")
        legal_set = {str(ref) for ref in legal_refs if type(ref) is str and ref}
        if len(set(selected)) != len(selected) or any(
            type(ref) is not str or ref not in legal_set for ref in selected
        ):
            raise SemanticChoiceError("Squad discard selection contains invalid or duplicate cards")
        intent = ThrillKillPaySquadCostIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            spell_ref=str(effect.get("_spell_ref") or ""),
            squad_count=squad_count,
            discard_refs=tuple(selected),
            reason=THRILL_KILL_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class KateStewartAttackChoiceHandler:
    operation: str = KATE_STEWART_ATTACK_OP
    handler_id: str = KATE_STEWART_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1", "508.3a", "603.2", "118.12", "611.2c", "613.4c", "122.1")
    capability_dependencies: tuple[str, ...] = KATE_STEWART_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_35_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_source_ref",
        "_can_pay_eight",
        "_current_x",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("KateStewartPayAndPumpIntent",)
    replay_fixture: str = "kate-stewart"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_50",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        can_pay = bool(effect.get("_can_pay_eight"))
        current_x = effect.get("_current_x", 0)
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Kate Stewart attack effect is malformed")
        if not can_pay:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"Cannot pay {{8}} for {KATE_STEWART_NAME}."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KATE_STEWART_NAME}: You may pay {{8}}. If you do, attacking creatures get "
                    f"+{current_x}/+{current_x} until end of turn (X = time counters among permanents you control)."
                ),
                choice=ScalarChoice("decision", legal_values=("pay", "decline")),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Kate Stewart attack continuation is invalid")
        decision = response.get("decision")
        if decision not in ("pay", "decline"):
            raise SemanticChoiceError(f"Invalid Kate Stewart choice {decision!r}; expected 'pay' or 'decline'")
        if decision == "decline":
            return SemanticChoiceCompletion()
        intent = KateStewartPayAndPumpIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            source_ref=str(effect.get("_source_ref") or ""),
            reason=KATE_STEWART_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_35_CHOICE_HANDLERS = (
    ThrillKillSquadDiscardChoiceHandler(),
    KateStewartAttackChoiceHandler(),
)


# === p2_b4_01_choices ===
@dataclass(frozen=True, slots=True)
class SmokeSpiritsAidChoiceHandler:
    operation: str = SMOKE_SPIRITS_AID_OP
    handler_id: str = SMOKE_SPIRITS_AID_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.create_attached_aura_tokens"
    rule_references: tuple[str, ...] = ("111.10a", "303.4f", "608.2b")
    capability_dependencies: tuple[str, ...] = (SMOKE_SPIRITS_AID_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_01_version",
        "_actor",
        "_source_ref",
        "_x_value",
        "_target_refs",
        "_target_logical_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "x_value")
    mutation_path: tuple[str, ...] = ("zones", "battlefield", "annotations")
    replay_fixture: str = "smoke-spirits-aid"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_121",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_01_version") != 1:
            raise SemanticChoiceError("Smoke Spirits' Aid effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Smoke Spirits' Aid requires a valid actor")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = max(0, int(effect.get("_x_value", effect.get("x_value", 0)) or 0))
        target_refs = tuple(str(r) for r in (effect.get("_target_refs") or ()))
        target_loids = tuple(str(l) for l in (effect.get("_target_logical_ids") or ()))
        intent = SmokeSpiritsAidIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=target_refs,
            target_logical_ids=target_loids,
            x_value=x_value,
            reason=SMOKE_SPIRITS_AID_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{SMOKE_SPIRITS_AID_NAME}: create up to {x_value} {SMOKE_BLESSING_TOKEN_NAME} Aura token(s)",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Smoke Spirits' Aid resolves with already-declared targets")


@dataclass(frozen=True, slots=True)
class SmokeBlessingDeathChoiceHandler:
    operation: str = SMOKE_BLESSING_DEATH_OP
    handler_id: str = SMOKE_BLESSING_DEATH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.aura_enchanted_creature_dies"
    rule_references: tuple[str, ...] = ("603.2", "111.10a")
    capability_dependencies: tuple[str, ...] = (SMOKE_SPIRITS_AID_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_01_version",
        "_actor",
        "_aura_ref",
        "_enchanted_ref",
        "_enchanted_controller",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("aura_ref", "enchanted_ref")
    mutation_path: tuple[str, ...] = ("life", "zones", "battlefield")
    replay_fixture: str = "smoke-blessing-death"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_121",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_01_version") != 1:
            raise SemanticChoiceError("Smoke Blessing death trigger version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Smoke Blessing death trigger requires a valid actor")
        enchanted_controller = str(effect.get("_enchanted_controller") or "")
        intent = SmokeBlessingDeathIntent(
            actor=actor,
            aura_ref=str(effect.get("_aura_ref") or ""),
            enchanted_ref=str(effect.get("_enchanted_ref") or ""),
            enchanted_controller=enchanted_controller,
            reason=SMOKE_BLESSING_TOKEN_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{SMOKE_BLESSING_TOKEN_NAME}: deal 1 damage to {enchanted_controller} and create a Treasure token",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Smoke Blessing death trigger does not pause for a player choice")


@dataclass(frozen=True, slots=True)
class DonalHeraldOfWingsChoiceHandler:
    operation: str = DONAL_OP
    handler_id: str = DONAL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.copy_creature_spell_once_per_turn"
    rule_references: tuple[str, ...] = ("603.2", "707.10")
    capability_dependencies: tuple[str, ...] = (DONAL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_01_version",
        "_actor",
        "_source_object_id",
        "_source_stack_ref",
        "_spell_snapshot",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("source_stack_ref",)
    mutation_path: tuple[str, ...] = ("stack", "stats")
    replay_fixture: str = "donal-herald-of-wings"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_121",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_01_version") != 1:
            raise SemanticChoiceError("Donal, Herald of Wings effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Donal, Herald of Wings requires a valid actor")
        source_oid = str(effect.get("_source_object_id") or "")
        source_stack_ref = str(effect.get("_source_stack_ref") or "")
        snap = dict(effect.get("_spell_snapshot") or {})

        # Support direct auto-continue when caller explicitly sets _copy_chosen.
        if "_copy_chosen" in effect:
            chosen = bool(effect["_copy_chosen"])
            intent = DonalHeraldOfWingsCopyIntent(
                actor=actor,
                source_object_id=source_oid,
                source_stack_ref=source_stack_ref,
                copy_chosen=chosen,
                spell_snapshot=snap,
                reason=DONAL_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{DONAL_NAME}: {'copy' if chosen else 'decline to copy'} {source_stack_ref}",
                ),
            )

        cont = FrozenMap(
            {
                "op": self.operation,
                "p2_b4_01_version": 1,
                "_actor": actor,
                "_source_object_id": source_oid,
                "_source_stack_ref": source_stack_ref,
                "_spell_snapshot": FrozenMap(snap),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{DONAL_NAME}: Copy {snap.get('label') or source_stack_ref} "
                    "as a 1/1 Spirit in addition to its other types?"
                ),
                choice=ScalarChoice(
                    field_name="copy",
                    legal_values=("yes", "no"),
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        actor = str(eff["_actor"])
        raw_choice = response.get("copy")
        if raw_choice not in ("yes", "no", True, False):
            raise SemanticChoiceError(f"Invalid Donal copy choice: {raw_choice!r}")
        chosen = raw_choice in ("yes", True)
        intent = DonalHeraldOfWingsCopyIntent(
            actor=actor,
            source_object_id=str(eff.get("_source_object_id") or ""),
            source_stack_ref=str(eff.get("_source_stack_ref") or ""),
            copy_chosen=chosen,
            spell_snapshot=dict(eff.get("_spell_snapshot") or {}),
            reason=DONAL_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_01_CHOICE_HANDLERS = (
    SmokeSpiritsAidChoiceHandler(),
    SmokeBlessingDeathChoiceHandler(),
    DonalHeraldOfWingsChoiceHandler(),
)


# === p2_b6_56_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "vote", "outcome"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "selected_ref", "ref", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single ref response for '{field_name}', got {type(response).__name__}"
    )


class MaeveInsidiousSingerChoiceHandler:
    handler_id: str = MAEVE_HANDLER_ID
    operation: str = MAEVE_OP
    capability: str = MAEVE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 508.1d", "CR 603.7", "CR 701.15")
    capability_dependencies: tuple[str, ...] = (MAEVE_CAPABILITY,)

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
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        legal_refs = _battlefield_creature_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="No legal target creature on the battlefield to goad."
                ),
                continuation_effect=FrozenMap({}),
            )

        bound_target = effect.get("target_ref")
        if isinstance(bound_target, str) and bound_target in legal_refs:
            intent = MaeveInsidiousSingerGoadIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=bound_target,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"Target creature {bound_target} already bound for {MAEVE_NAME}."
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=f"{MAEVE_NAME}: Choose target creature to goad.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAEVE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "turn_sequence": turn_seq,
                    "legal_refs": tuple(legal_refs),
                }
            ),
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
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        legal_refs = _battlefield_creature_refs(host_or_query)
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal goad target '{target_ref}'; legal creatures: {legal_refs}"
            )
        intent = MaeveInsidiousSingerGoadIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class SplitDecisionChoiceHandler:
    handler_id: str = SPLIT_DECISION_HANDLER_ID
    operation: str = SPLIT_DECISION_OP
    capability: str = SPLIT_DECISION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 115.1", "CR 701.12", "CR 707.10")
    capability_dependencies: tuple[str, ...] = (SPLIT_DECISION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_order = effect.get("order")
        order = (
            tuple(str(s) for s in raw_order)
            if isinstance(raw_order, (list, tuple)) and raw_order
            else _voting_order(host_or_query, controller)
        )
        legal_refs = _legal_instant_or_sorcery_stack_refs(
            host_or_query,
            exclude_ref=source_ref,
        )
        bound_target = effect.get("target_ref")
        if isinstance(bound_target, str) and bound_target in legal_refs:
            # Target already bound; go straight to the first voter's vote choice.
            return SplitDecisionVoteChoiceHandler().prepare(
                host_or_query,
                item,
                {
                    "op": SPLIT_DECISION_VOTE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": bound_target,
                    "order": order,
                    "votes": (),
                },
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="No legal instant or sorcery spell on the stack."
                ),
                continuation_effect=FrozenMap({}),
            )

        request = SemanticChoiceRequest(
            prompt=f"{SPLIT_DECISION_NAME}: Choose target instant or sorcery spell.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("stack",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "order": order,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SPLIT_DECISION_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "order": order,
                    "legal_refs": legal_refs,
                }
            ),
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
        raw_order = effect.get("order")
        order = (
            tuple(str(s) for s in raw_order)
            if isinstance(raw_order, (list, tuple)) and raw_order
            else _voting_order(host_or_query, controller)
        )
        legal_refs = _legal_instant_or_sorcery_stack_refs(
            host_or_query,
            exclude_ref=source_ref,
        )
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Split Decision target '{target_ref}'; legal spells: {legal_refs}"
            )
        next_effect = FrozenMap(
            {
                "op": SPLIT_DECISION_VOTE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
                "order": order,
                "votes": (),
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


class SplitDecisionVoteChoiceHandler:
    handler_id: str = SPLIT_DECISION_VOTE_HANDLER_ID
    operation: str = SPLIT_DECISION_VOTE_OP
    capability: str = SPLIT_DECISION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 701.12", "CR 707.10")
    capability_dependencies: tuple[str, ...] = (SPLIT_DECISION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        raw_order = effect.get("order")
        order = (
            tuple(str(s) for s in raw_order)
            if isinstance(raw_order, (list, tuple)) and raw_order
            else _voting_order(host_or_query, controller)
        )
        raw_votes = effect.get("votes") or ()
        votes = tuple((str(v[0]), str(v[1])) for v in raw_votes)
        voted_seats = {seat for seat, _ in votes}
        next_voter = next((seat for seat in order if seat not in voted_seats), None)

        if next_voter is None:
            intent = SplitDecisionResolveIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                order=order,
                votes=votes,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="All players have voted."),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=f"{SPLIT_DECISION_NAME} (Will of the council): {next_voter}, vote for denial or duplication on {target_ref}.",
            choice=ScalarChoice(
                field_name="vote",
                legal_values=SPLIT_DECISION_OPTIONS,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "voter": next_voter,
                    "order": order,
                    "votes": tuple(FrozenMap({"player": s, "vote": v}) for s, v in votes),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SPLIT_DECISION_VOTE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "order": order,
                    "votes": votes,
                    "voter": next_voter,
                }
            ),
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
        target_ref = str(effect.get("target_ref") or "")
        raw_order = effect.get("order")
        order = (
            tuple(str(s) for s in raw_order)
            if isinstance(raw_order, (list, tuple)) and raw_order
            else _voting_order(host_or_query, controller)
        )
        raw_votes = effect.get("votes") or ()
        votes = tuple((str(v[0]), str(v[1])) for v in raw_votes)
        voted_seats = {seat for seat, _ in votes}
        voter = str(
            effect.get("voter")
            or next((seat for seat in order if seat not in voted_seats), controller)
        )

        vote = _extract_scalar(response, "vote")
        if vote not in SPLIT_DECISION_OPTIONS:
            raise SemanticChoiceError(
                f"Invalid vote '{vote}'; expected one of {SPLIT_DECISION_OPTIONS}"
            )
        updated_votes = (*votes, (voter, vote))
        updated_voted = {seat for seat, _ in updated_votes}
        remaining = next((seat for seat in order if seat not in updated_voted), None)

        if remaining is not None:
            next_effect = FrozenMap(
                {
                    "op": SPLIT_DECISION_VOTE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "order": order,
                    "votes": updated_votes,
                    "voter": remaining,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        new_targets: tuple[str, ...] = ()
        if isinstance(response, Mapping):
            raw_nt = response.get("new_targets")
            if isinstance(raw_nt, (list, tuple)) and all(isinstance(t, str) for t in raw_nt):
                new_targets = tuple(raw_nt)

        intent = SplitDecisionResolveIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            order=order,
            votes=updated_votes,
            new_targets=new_targets,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_56_CHOICE_HANDLERS: tuple[Any, ...] = (
    MaeveInsidiousSingerChoiceHandler(),
    SplitDecisionChoiceHandler(),
    SplitDecisionVoteChoiceHandler(),
)


# === p2_b7_24_choices ===
def _extract_destination(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("destination", "value", "choice"):
            if key in response:
                return _extract_destination(response[key])
    raise SemanticChoiceError(
        f"Expected destination string for '{SWEEP_AWAY_NAME}', got {response!r}"
    )


@dataclass(frozen=True)
class SweepAwayChoiceHandler:
    handler_id: str = SWEEP_AWAY_HANDLER_ID
    operation: str = SWEEP_AWAY_OP
    capability: str = SWEEP_AWAY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 400.7",
        "CR 401.2",
        "CR 508.1",
        "CR 608.2",
        "CR 701.1",
    )
    capability_dependencies: tuple[str, ...] = (SWEEP_AWAY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_card = _card_by_ref(host_or_query, target_ref)

        if target_card is None or not is_target_creature(host_or_query, target_card):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sweep_away_illegal_or_missing_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SweepAwayIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        destination=SWEEP_AWAY_DEST_HAND,
                        was_attacking=False,
                    ),
                ),
            )

        explicit_attacking = (
            bool(effect["is_attacking"]) if "is_attacking" in effect else None
        )
        attacking = is_creature_attacking(
            host_or_query,
            target_card,
            explicit_attacking=explicit_attacking,
        )
        if not attacking:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sweep_away_return_to_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SweepAwayIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        destination=SWEEP_AWAY_DEST_HAND,
                        was_attacking=False,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_ref"] = target_ref
        continuation["was_attacking"] = True

        request = SemanticChoiceRequest(
            prompt=(
                f"{SWEEP_AWAY_NAME}: Target creature ({target_ref}) is attacking. "
                f"Put it on top of its owner's library instead of returning it to hand?"
            ),
            choice=ScalarChoice(
                field_name="destination",
                legal_values=SWEEP_AWAY_DESTINATIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SWEEP_AWAY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "was_attacking": True,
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
        target_ref = str(effect.get("target_ref") or "")
        was_attacking = bool(effect.get("was_attacking", False))
        destination = _extract_destination(response)
        if destination not in SWEEP_AWAY_DESTINATIONS:
            raise SemanticChoiceError(
                f"Illegal destination for {SWEEP_AWAY_NAME}: {destination!r}"
            )
        if destination == SWEEP_AWAY_DEST_LIBRARY_TOP and not was_attacking:
            raise SemanticChoiceError(
                f"{SWEEP_AWAY_NAME} may only put an attacking creature on top of its owner's library"
            )
        return SemanticChoiceCompletion(
            intents=(
                SweepAwayIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    destination=destination,
                    was_attacking=was_attacking,
                ),
            ),
        )


@dataclass(frozen=True)
class ElementalUprisingChoiceHandler:
    handler_id: str = ELEMENTAL_UPRISING_HANDLER_ID
    operation: str = ELEMENTAL_UPRISING_OP
    capability: str = ELEMENTAL_UPRISING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 205.1b",
        "CR 305.7",
        "CR 509.1c",
        "CR 613.4b",
        "CR 702.10",
    )
    capability_dependencies: tuple[str, ...] = (ELEMENTAL_UPRISING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_card = _card_by_ref(host_or_query, target_ref)
        legal = is_land_controlled_by(host_or_query, target_card, controller)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "elemental_uprising_animate_land"
                    if legal
                    else "elemental_uprising_illegal_or_missing_target"
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                ElementalUprisingIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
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
        raise SemanticChoiceError(
            f"{ELEMENTAL_UPRISING_NAME} has no interactive choice to complete"
        )


P2_B7_24_CHOICE_HANDLERS = (
    SweepAwayChoiceHandler(),
    ElementalUprisingChoiceHandler(),
)


# === p2_b7_39_choices ===
class VigorMortisChoiceHandler:
    handler_id: str = VIGOR_MORTIS_HANDLER_ID
    operation: str = VIGOR_MORTIS_OP
    capability: str = VIGOR_MORTIS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.4e",
        "CR 122.1a",
        "CR 608.2",
        "CR 608.2b",
        "CR 614.1c",
    )
    capability_dependencies: tuple[str, ...] = (VIGOR_MORTIS_CAPABILITY,)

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
        green_spent = _was_green_spent(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        cont["green_spent"] = green_spent

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_vigor_mortis"),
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
        green_spent = _was_green_spent(effect, item)
        intent = VigorMortisIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            green_spent=green_spent,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class AgrusKosAttackPumpChoiceHandler:
    handler_id: str = AGRUS_KOS_HANDLER_ID
    operation: str = AGRUS_KOS_OP
    capability: str = AGRUS_KOS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 508.1",
        "CR 603.2",
        "CR 608.2",
        "CR 611.2",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (AGRUS_KOS_CAPABILITY,)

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
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_agrus_kos_attack_pump"),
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
        intent = AgrusKosAttackPumpIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_39_CHOICE_HANDLERS: tuple[Any, ...] = (
    VigorMortisChoiceHandler(),
    AgrusKosAttackPumpChoiceHandler(),
)


__all__ = [
    "P2_B2_25_CHOICE_HANDLERS",
    "SontaranGeneralBattalionChoiceHandler",
    "KateStewartAttackChoiceHandler",
    "P2_B2_35_CHOICE_HANDLERS",
    "ThrillKillSquadDiscardChoiceHandler",
]
