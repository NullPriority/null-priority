"""Consolidated P2 Stage B choices module: tokens_counters_04_choices.

Bundles: p2_b1_w05_choices, p2_b3_07_choices, p2_b3_43_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.p2_b1_w05 import (
    ADMIRAL_BRASS_HANDLER_ID,
    ADMIRAL_BRASS_OP,
    ADMIRAL_BRASS_RUNTIME_DEPS,
    MOTHERLODE_ATTACK_HANDLER_ID,
    MOTHERLODE_ATTACK_OP,
    MOTHERLODE_ATTACK_RUNTIME_DEPS,
    MOTHERLODE_ETB_HANDLER_ID,
    MOTHERLODE_ETB_OP,
    MOTHERLODE_ETB_RUNTIME_DEPS,
    MOTHERLODE_REFLEXIVE_TARGET_HANDLER_ID,
    MOTHERLODE_REFLEXIVE_TARGET_OP,
    SHAUN_ATTACK_DEST_HANDLER_ID,
    SHAUN_ATTACK_DEST_OP,
    SHAUN_ATTACK_HANDLER_ID,
    SHAUN_ATTACK_OP,
    SHAUN_ATTACK_RUNTIME_DEPS,
)
from ..semantic_runtime.tokens_counters_14_runtime import (
    AdmiralBrassReanimateIntent,
    MotherlodeEtbEnergyIntent,
    MotherlodePayAndQueueReflexiveIntent,
    ShaunAttackCopySynthIntent,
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
from ..semantic_runtime.tokens_counters_gylwain_retether_runtime import (
    GYLWAIN_ETB_DEPS,
    GYLWAIN_ETB_HANDLER_ID,
    GYLWAIN_ETB_OP,
    GYLWAIN_NAME,
    GYLWAIN_ROLE_OPTIONS,
    RETETHER_DEPS,
    RETETHER_HANDLER_ID,
    RETETHER_NAME,
    RETETHER_OP,
    GylwainEtbRoleIntent,
    RetetherReturnAurasIntent,
    is_creature_type_line,
    retether_aura_candidates,
)
from .model import (
    AutoContinue,
    DecisionMapChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_16_runtime import (
    CONTRACTUAL_SAFEGUARD_ADDENDUM_CAPABILITY,
    CONTRACTUAL_SAFEGUARD_ADDENDUM_HANDLER_ID,
    CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
    CONTRACTUAL_SAFEGUARD_NAME,
    CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY,
    CONTRACTUAL_SAFEGUARD_SPREAD_HANDLER_ID,
    CONTRACTUAL_SAFEGUARD_SPREAD_KIND_HANDLER_ID,
    CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
    CONTRACTUAL_SAFEGUARD_SPREAD_OP,
    CRYPTIC_PURSUIT_DIES_CAPABILITY,
    CRYPTIC_PURSUIT_DIES_HANDLER_ID,
    CRYPTIC_PURSUIT_DIES_OP,
    CRYPTIC_PURSUIT_NAME,
    ContractualSafeguardShieldIntent,
    ContractualSafeguardSpreadIntent,
    CrypticPursuitExileIntent,
    is_creature_row,
)


# === p2_b1_w05_choices ===
def _row_types(row: Any) -> set[str]:
    return {str(t).casefold() for t in row.types}


def _row_subtypes(row: Any) -> set[str]:
    return {str(s).casefold() for s in row.subtypes}


def _row_supertypes(row: Any) -> set[str]:
    return {str(s).casefold() for s in row.supertypes}


def _row_is_targetable_by(row: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in row.keywords}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def _legal_shaun_targets(query: Any, actor: str, source_object_id: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if (
            row.phased_out
            or row.controller != actor
            or row.object_id == source_object_id
            or not row.attacking
        ):
            continue
        if "creature" in _row_types(row) and "legendary" in _row_supertypes(row) and _row_is_targetable_by(row, actor):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _legal_attack_recipients(query: Any, actor: str) -> tuple[str, ...]:
    recipients: list[str] = [seat for seat in query.active_seats if seat != actor]
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller == actor or row.controller not in query.active_seats:
            continue
        types = _row_types(row)
        if "planeswalker" in types:
            recipients.append(row.ref)
        elif "battle" in types and row.battle_protector != actor:
            recipients.append(row.ref)
    return tuple(sorted(set(recipients)))


@dataclass(frozen=True, slots=True)
class ShaunAttackCopyChoiceHandler:
    operation: str = SHAUN_ATTACK_OP
    handler_id: str = SHAUN_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1", "508.3c", "707.2", "707.9")
    capability_dependencies: tuple[str, ...] = SHAUN_ATTACK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w05_version",
        "player",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("prepend ShaunAttackCopyDestChoiceHandler",)
    replay_fixture: str = "shaun-father-of-synths"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_06",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_object_id = str(effect.get("source_object_id") or "")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Shaun attack copy effect is malformed")
        candidates = _legal_shaun_targets(context.query, player, source_object_id)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No other attacking legendary creature you control to copy."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may create a tapped and attacking nonlegendary Synth token copy of target attacking legendary creature you control other than Shaun.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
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
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Shaun attack copy continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one attacking legendary creature")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Target {ref!r} is not a legal Shaun copy target")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.controller != player
            or row.object_id == str(effect.get("source_object_id") or "")
            or row.logical_object_id != expected_logical
            or not row.attacking
            or "creature" not in _row_types(row)
            or "legendary" not in _row_supertypes(row)
        ):
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": SHAUN_ATTACK_DEST_OP,
                        "p2_b1_w05_version": 1,
                        "player": player,
                        "stack_ref": str(effect.get("stack_ref") or continuation.stack_ref),
                        "source_object_id": str(effect.get("source_object_id") or ""),
                        "target_ref": ref,
                        "expected_logical_object_id": expected_logical,
                    }
                ),
            )
        )


@dataclass(frozen=True, slots=True)
class ShaunAttackCopyDestChoiceHandler:
    operation: str = SHAUN_ATTACK_DEST_OP
    handler_id: str = SHAUN_ATTACK_DEST_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "707.2", "707.9")
    capability_dependencies: tuple[str, ...] = SHAUN_ATTACK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w05_version",
        "player",
        "stack_ref",
        "source_object_id",
        "target_ref",
        "expected_logical_object_id",
        "_recipients",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("ShaunAttackCopySynthIntent",)
    replay_fixture: str = "shaun-father-of-synths"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_06",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Shaun destination effect is malformed")
        recipients = _legal_attack_recipients(context.query, player)
        if not recipients:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal player, planeswalker, or battle to attack."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose which player, planeswalker, or battle the Synth token copy is attacking.",
                choice=ScalarChoice("defender", recipients),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_recipients": recipients}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        recipients = effect.get("_recipients")
        if type(player) is not str or player not in query.active_seats or not isinstance(recipients, (list, tuple)):
            raise SemanticChoiceError("Shaun destination continuation is invalid")
        defender = response.get("defender")
        if type(defender) is not str or defender not in recipients:
            raise SemanticChoiceError(f"Defender {defender!r} is not a legal attack recipient")
        intent = ShaunAttackCopySynthIntent(
            actor=player,
            stack_ref=str(effect.get("stack_ref") or continuation.stack_ref),
            target_ref=str(effect.get("target_ref") or ""),
            expected_logical_object_id=str(effect.get("expected_logical_object_id") or ""),
            source_object_id=str(effect.get("source_object_id") or ""),
            defending_recipient_ref=defender,
            reason="Shaun, Father of Synths",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. The Motherlode, Excavator
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MotherlodeEtbEnergyChoiceHandler:
    operation: str = MOTHERLODE_ETB_OP
    handler_id: str = MOTHERLODE_ETB_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1d", "603.2", "608.2b")
    capability_dependencies: tuple[str, ...] = MOTHERLODE_ETB_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w05_version",
        "player",
        "stack_ref",
        "_opponents",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("MotherlodeEtbEnergyIntent",)
    replay_fixture: str = "the-motherlode-excavator"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_06",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Motherlode ETB effect is malformed")
        opponents = tuple(seat for seat in context.query.active_seats if seat != player)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal target opponent."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose target opponent. You get {E} equal to the number of nonbasic lands that player controls.",
                choice=ScalarChoice("player", opponents),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_opponents": opponents}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        opponents = effect.get("_opponents")
        if type(player) is not str or player not in query.active_seats or not isinstance(opponents, (list, tuple)):
            raise SemanticChoiceError("Motherlode ETB continuation is invalid")
        target_opponent = response.get("player")
        if type(target_opponent) is not str or target_opponent not in opponents or target_opponent == player:
            raise SemanticChoiceError(f"Opponent {target_opponent!r} is not a legal target")
        intent = MotherlodeEtbEnergyIntent(
            actor=player,
            stack_ref=str(effect.get("stack_ref") or continuation.stack_ref),
            target_opponent=target_opponent,
            reason="The Motherlode, Excavator",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class MotherlodeAttackPayChoiceHandler:
    operation: str = MOTHERLODE_ATTACK_OP
    handler_id: str = MOTHERLODE_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1d", "603.12")
    capability_dependencies: tuple[str, ...] = MOTHERLODE_ATTACK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w05_version",
        "player",
        "defending_player",
        "energy_cost",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "energy_cost", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("prepend MotherlodeReflexiveTargetChoiceHandler",)
    replay_fixture: str = "the-motherlode-excavator"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_06",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        energy_cost = int(effect.get("energy_cost", 4))
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or energy_cost < 1
        ):
            raise SemanticChoiceError("Motherlode attack effect is malformed")
        available = int(context.query.player_counters(player).get("energy", 0))
        if available < energy_cost:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"Insufficient energy ({available}/{energy_cost}) to pay."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Pay {{{energy_cost}}} energy? When you do, destroy target nonbasic land defending player controls, and creatures that player controls without flying can't block this turn.",
                choice=ScalarChoice("choice", ("pay", "decline")),
                public_context=FrozenMap({"energy_cost": energy_cost}),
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
        energy_cost = int(effect.get("energy_cost", 4))
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Motherlode attack continuation is invalid")
        choice = response.get("choice")
        if choice not in ("pay", "decline"):
            raise SemanticChoiceError(f"Choice must be 'pay' or 'decline', got {choice!r}")
        if choice == "decline":
            return SemanticChoiceCompletion()
        available = int(query.player_counters(player).get("energy", 0))
        if available < energy_cost:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": MOTHERLODE_REFLEXIVE_TARGET_OP,
                        "p2_b1_w05_version": 1,
                        "player": player,
                        "defending_player": str(effect.get("defending_player") or ""),
                        "energy_cost": energy_cost,
                        "stack_ref": str(effect.get("stack_ref") or continuation.stack_ref),
                        "source_object_id": str(effect.get("source_object_id") or ""),
                        "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                    }
                ),
            )
        )


def _legal_motherlode_nonbasic_lands(query: Any, actor: str, defending_player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if (
            row.phased_out
            or row.controller != defending_player
            or "land" not in _row_types(row)
            or "basic" in _row_supertypes(row)
            or not _row_is_targetable_by(row, actor)
        ):
            continue
        rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class MotherlodeReflexiveTargetChoiceHandler:
    operation: str = MOTHERLODE_REFLEXIVE_TARGET_OP
    handler_id: str = MOTHERLODE_REFLEXIVE_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.12", "608.2b")
    capability_dependencies: tuple[str, ...] = MOTHERLODE_ATTACK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w05_version",
        "player",
        "defending_player",
        "energy_cost",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("MotherlodePayAndQueueReflexiveIntent",)
    replay_fixture: str = "the-motherlode-excavator"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_06",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        defending_player = str(effect.get("defending_player") or "")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Motherlode reflexive target effect is malformed")
        candidates = _legal_motherlode_nonbasic_lands(context.query, player, defending_player)
        if not candidates:
            # Energy is still paid; reflexive trigger has no legal target to put on the stack.
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
                auto_continue=AutoContinue(reason="Defending player controls no legal nonbasic lands."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose target nonbasic land {defending_player} controls for The Motherlode's reflexive trigger.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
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
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Motherlode reflexive target continuation is invalid")
        selected = response.get("cards", ())
        if not candidates:
            target_ref = None
            expected_logical = None
        else:
            if not isinstance(selected, (list, tuple)) or len(selected) != 1:
                raise SemanticChoiceError("Choose exactly one target nonbasic land")
            target_ref = selected[0]
            if type(target_ref) is not str or target_ref not in candidates:
                raise SemanticChoiceError(f"Land {target_ref!r} is not a legal nonbasic land target")
            expected_logical = candidates[target_ref]
        intent = MotherlodePayAndQueueReflexiveIntent(
            actor=player,
            stack_ref=str(effect.get("stack_ref") or continuation.stack_ref),
            energy_cost=int(effect.get("energy_cost", 4)),
            defending_player=str(effect.get("defending_player") or ""),
            target_land_ref=target_ref,
            expected_logical_object_id=expected_logical,
            source_object_id=str(effect.get("source_object_id") or ""),
            source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
            reason="The Motherlode, Excavator",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. Admiral Brass, Unsinkable
# ---------------------------------------------------------------------------


def _eligible_pirates(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        if "creature" in _row_types(row) and "pirate" in _row_subtypes(row):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class AdmiralBrassReanimateChoiceHandler:
    operation: str = ADMIRAL_BRASS_OP
    handler_id: str = ADMIRAL_BRASS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1h", "603.2", "613.4b")
    capability_dependencies: tuple[str, ...] = ADMIRAL_BRASS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w05_version",
        "player",
        "stack_ref",
        "optional",
        "subtype",
        "counter_kind",
        "base_power",
        "base_toughness",
        "grant_haste",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("AdmiralBrassReanimateIntent",)
    replay_fixture: str = "admiral-brass-unsinkable"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_06",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter_kind") or "finality")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats or counter != "finality":
            raise SemanticChoiceError("Admiral Brass combat effect is malformed")
        candidates = _eligible_pirates(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No Pirate creature card in your graveyard."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may return target Pirate creature card from your graveyard to the battlefield with a finality counter on it, base P/T 4/4, and haste until end of turn.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("graveyard",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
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
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Admiral Brass continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one Pirate creature card from your graveyard")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Admiral Brass target")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in _row_types(row)
            or "pirate" not in _row_subtypes(row)
        ):
            return SemanticChoiceCompletion()
        intent = AdmiralBrassReanimateIntent(
            actor=player,
            stack_ref=str(effect.get("stack_ref") or continuation.stack_ref),
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=str(effect.get("counter_kind") or "finality"),
            base_power=int(effect.get("base_power", 4)),
            base_toughness=int(effect.get("base_toughness", 4)),
            reason="Admiral Brass, Unsinkable",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b3_07_choices ===
def _query_type_line(row: Any, query: Any) -> str:
    tl = getattr(row, "type_line", None)
    if tl:
        return str(tl)
    types = getattr(row, "types", None)
    if types:
        return " ".join(str(t) for t in types)
    del query
    return ""


def _build_gylwain_intent(effect: Mapping[str, Any], role_name: str | None) -> GylwainEtbRoleIntent:
    return GylwainEtbRoleIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        entering_ref=str(effect.get("entering_ref") or ""),
        entering_logical_object_id=str(effect.get("entering_logical_object_id") or ""),
        role_name=role_name,
        reason=GYLWAIN_NAME,
    )


def _build_retether_intent(
    effect: Mapping[str, Any],
    assignments: tuple[tuple[str, str], ...],
) -> RetetherReturnAurasIntent:
    return RetetherReturnAurasIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        assignments=assignments,
        reason=RETETHER_NAME,
    )


@dataclass(frozen=True, slots=True)
class GylwainRoleChoiceHandler:
    requires_round_responder: bool = False
    operation: str = GYLWAIN_ETB_OP
    handler_id: str = GYLWAIN_ETB_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.10", "303.4g", "603.2", "700.2a", "704.5z")
    capability_dependencies: tuple[str, ...] = GYLWAIN_ETB_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_07_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "entering_ref",
        "entering_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("GylwainEtbRoleIntent",)
    replay_fixture: str = "gylwain-casting-director-etb-role"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_67",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only Gylwain's controller chooses the Role token")

        entering_ref = str(effect.get("entering_ref") or "")
        continuation = FrozenMap({
            "p2_b3_07_version": 1,
            "controller": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "entering_ref": entering_ref,
            "entering_logical_object_id": str(effect.get("entering_logical_object_id") or ""),
        })

        target = context.query.object(entering_ref, zones=("battlefield",)) if entering_ref else None
        if (
            target is None
            or bool(getattr(target, "phased_out", False))
            or not is_creature_type_line(_query_type_line(target, context.query))
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(_build_gylwain_intent(continuation, None),),
                auto_continue=AutoContinue(reason="Entering creature is no longer on the battlefield"),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a Role token to create attached to that creature.",
                choice=ScalarChoice(
                    field_name="role",
                    legal_values=GYLWAIN_ROLE_OPTIONS,
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation: Any, response: Any, query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        role = response.get("role") if isinstance(response, Mapping) else getattr(response, "value", None)
        if role not in GYLWAIN_ROLE_OPTIONS:
            raise SemanticChoiceError(f"Role choice {role!r} must be one of {GYLWAIN_ROLE_OPTIONS}")
        return SemanticChoiceCompletion(intents=(_build_gylwain_intent(effect, str(role)),))


@dataclass(frozen=True, slots=True)
class RetetherAuraAttachChoiceHandler:
    requires_round_responder: bool = False
    operation: str = RETETHER_OP
    handler_id: str = RETETHER_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("303.4f", "608.2c", "701.3a")
    capability_dependencies: tuple[str, ...] = RETETHER_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_07_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "legal_creatures_by_aura",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("RetetherReturnAurasIntent",)
    replay_fixture: str = "retether-return-auras-to-creatures"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_67",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only Retether's controller chooses which creatures its Auras enchant")

        state = getattr(context.query, "state", None)
        card_db = getattr(context.query, "card_db", None)
        candidates: list[tuple[str, list[str]]] = (
            retether_aura_candidates(state, card_db, controller)
            if state is not None
            else []
        )
        legal_map = FrozenMap({aura_ref: tuple(creatures) for aura_ref, creatures in candidates})
        continuation = FrozenMap({
            "p2_b3_07_version": 1,
            "controller": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "legal_creatures_by_aura": legal_map,
        })

        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(_build_retether_intent(continuation, ()),),
                auto_continue=AutoContinue(reason="No Aura cards in graveyard can enchant a creature on the battlefield"),
            )

        if all(len(creatures) == 1 for _, creatures in candidates):
            auto_assignments = tuple((aura_ref, creatures[0]) for aura_ref, creatures in candidates)
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(_build_retether_intent(continuation, auto_assignments),),
                auto_continue=AutoContinue(reason="Each returning Aura has a unique legal creature"),
            )

        aura_refs = tuple(aura_ref for aura_ref, _ in candidates)
        all_creatures = tuple(sorted({c for _, creatures in candidates for c in creatures}))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a creature for each returning Aura card to enchant.",
                choice=DecisionMapChoice(
                    field_name="assignments",
                    legal_refs=aura_refs,
                    required=len(aura_refs),
                    legal_values=all_creatures,
                    companion_schema=FrozenMap({
                        "legal_creatures_by_aura": {a: list(cs) for a, cs in candidates},
                    }),
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation: Any, response: Any, query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        legal_map = effect.get("legal_creatures_by_aura") or {}
        raw_map = response.get("assignments") if isinstance(response, Mapping) else getattr(response, "value", None)
        if not isinstance(raw_map, Mapping):
            raise SemanticChoiceError("Retether assignments must be a mapping of aura_ref -> creature_ref")
        if set(raw_map.keys()) != set(legal_map.keys()):
            raise SemanticChoiceError("Retether must assign every returnable Aura card exactly once")
        assignments: list[tuple[str, str]] = []
        for aura_ref in sorted(legal_map.keys()):
            chosen = str(raw_map[aura_ref])
            allowed = set(legal_map[aura_ref])
            if chosen not in allowed:
                raise SemanticChoiceError(f"Aura {aura_ref!r} cannot legally enchant creature {chosen!r}")
            assignments.append((aura_ref, chosen))
        return SemanticChoiceCompletion(intents=(_build_retether_intent(effect, tuple(assignments)),))


P2_B3_07_CHOICE_HANDLERS = (
    GylwainRoleChoiceHandler(),
    RetetherAuraAttachChoiceHandler(),
)


# === p2_b3_43_choices ===
def _creature_rows(query: Any, actor: str) -> tuple[Any, ...]:
    rows = query.objects(zones=("battlefield",), controller=actor)
    result = [
        row
        for row in rows
        if getattr(row, "controller", None) == actor and is_creature_row(row)
    ]
    return tuple(sorted(result, key=lambda r: str(r.ref)))


def _row_counter_kinds(row: Any) -> tuple[str, ...]:
    counters = getattr(row, "counters", None) or {}
    if not isinstance(counters, Mapping):
        return ()
    return tuple(
        sorted(
            str(kind)
            for kind, count in counters.items()
            if int(count or 0) > 0
        )
    )


def _creatures_with_counters(query: Any, actor: str) -> tuple[tuple[Any, tuple[str, ...]], ...]:
    out = []
    for row in _creature_rows(query, actor):
        kinds = _row_counter_kinds(row)
        if kinds:
            out.append((row, kinds))
    return tuple(out)


def _selected_object_ref(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        if field_name in response:
            val = response[field_name]
        else:
            val = response.get("selected") or response.get("objects") or response.get("refs")
    else:
        val = getattr(response, field_name, None) or getattr(response, "selected", None)
    if isinstance(val, (list, tuple)):
        if len(val) != 1:
            raise SemanticChoiceError("Expected exactly one selected object")
        val = val[0]
    if not isinstance(val, str) or not val:
        raise SemanticChoiceError("Selected object ref must be a non-empty string")
    return val


def _selected_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        if field_name in response:
            val = response[field_name]
        elif "value" in response:
            val = response["value"]
        else:
            val = response.get("choice")
    else:
        val = getattr(response, field_name, None) or getattr(response, "value", None)
    if not isinstance(val, str) or not val:
        raise SemanticChoiceError("Selected scalar choice must be a non-empty string")
    return val


# ---------------------------------------------------------------------------
# 1. Contractual Safeguard — Addendum
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ContractualSafeguardAddendumChoiceHandler:
    operation: str = CONTRACTUAL_SAFEGUARD_ADDENDUM_OP
    handler_id: str = CONTRACTUAL_SAFEGUARD_ADDENDUM_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.addendum_shield_counter"
    rule_references: tuple[str, ...] = ("122.1", "122.1c", "505.1")
    capability_dependencies: tuple[str, ...] = (CONTRACTUAL_SAFEGUARD_ADDENDUM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_43_version",
        "_actor",
        "_source_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "in_own_main_phase")
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "contractual-safeguard-addendum"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_103",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard addendum version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        if not actor:
            raise SemanticChoiceError("Contractual Safeguard addendum requires an actor")
        source_ref = str(effect.get("_source_ref") or "")
        in_main = bool(effect.get("_in_own_main_phase", False))
        if not in_main:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="Contractual Safeguard addendum did not trigger (not cast during your main phase).",
                ),
            )
        rows = _creature_rows(context.query, actor)
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="No creature controlled for Contractual Safeguard shield counter.",
                ),
            )
        if len(rows) == 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(
                    ContractualSafeguardShieldIntent(
                        actor=actor,
                        target_ref=str(rows[0].ref),
                        source_ref=source_ref,
                        amount=1,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="Only one creature controlled; placing shield counter on it.",
                ),
            )
        candidates = tuple(str(r.ref) for r in rows)
        continuation = FrozenMap({
            "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
            "p2_b3_43_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "_candidates": candidates,
        })
        choice = ObjectChoice(
            field_name="creature",
            legal_refs=candidates,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            visibility="actor_private",
            controller_relation="you",
        )
        request = SemanticChoiceRequest(
            prompt=f"{CONTRACTUAL_SAFEGUARD_NAME}: Choose a creature you control to get a shield counter.",
            choice=choice,
            public_context=FrozenMap({
                "card_name": CONTRACTUAL_SAFEGUARD_NAME,
                "in_own_main_phase": True,
            }),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Any,
        query: Any,
    ) -> SemanticChoiceCompletion:
        if continuation.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard addendum continuation version is invalid")
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        candidates = tuple(str(c) for c in (continuation.get("_candidates") or ()))
        selected = _selected_object_ref(response, "creature")
        if selected not in candidates:
            raise SemanticChoiceError(f"Selected creature {selected!r} is not a valid candidate")
        current_refs = {str(r.ref) for r in _creature_rows(query, actor)}
        if selected not in current_refs:
            raise SemanticChoiceError(f"Selected creature {selected!r} is no longer controlled")
        return SemanticChoiceCompletion(
            intents=(
                ContractualSafeguardShieldIntent(
                    actor=actor,
                    target_ref=selected,
                    source_ref=source_ref,
                    amount=1,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Contractual Safeguard — Choose creature with counter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ContractualSafeguardSpreadChoiceHandler:
    operation: str = CONTRACTUAL_SAFEGUARD_SPREAD_OP
    handler_id: str = CONTRACTUAL_SAFEGUARD_SPREAD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.spread_counter_kind"
    rule_references: tuple[str, ...] = ("122.1", "608.2d")
    capability_dependencies: tuple[str, ...] = (CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_43_version",
        "_actor",
        "_source_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "contractual-safeguard-spread"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_103",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard spread version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        if not actor:
            raise SemanticChoiceError("Contractual Safeguard spread requires an actor")
        source_ref = str(effect.get("_source_ref") or "")
        with_counters = _creatures_with_counters(context.query, actor)
        if not with_counters:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="No creature you control has any counters.",
                ),
            )
        if len(with_counters) == 1:
            row, kinds = with_counters[0]
            if len(kinds) == 1:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap({
                        "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
                        "p2_b3_43_version": 1,
                    }),
                    preparation_intents=(
                        ContractualSafeguardSpreadIntent(
                            actor=actor,
                            source_creature_ref=str(row.ref),
                            counter_kind=kinds[0],
                            source_ref=source_ref,
                        ),
                    ),
                    auto_continue=AutoContinue(
                        reason=f"Only one creature with counters ({kinds[0]}); spreading to each other creature.",
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="One creature with multiple counter kinds; choosing counter kind.",
                    prepend_effects=(
                        FrozenMap({
                            "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
                            "p2_b3_43_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "_source_creature_ref": str(row.ref),
                            "_counter_kinds": kinds,
                        }),
                    ),
                ),
            )
        candidates = tuple(str(row.ref) for row, _ in with_counters)
        continuation = FrozenMap({
            "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
            "p2_b3_43_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "_candidates": candidates,
        })
        choice = ObjectChoice(
            field_name="creature",
            legal_refs=candidates,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            visibility="actor_private",
            controller_relation="you",
        )
        request = SemanticChoiceRequest(
            prompt=f"{CONTRACTUAL_SAFEGUARD_NAME}: Choose a creature you control with a counter on it.",
            choice=choice,
            public_context=FrozenMap({"card_name": CONTRACTUAL_SAFEGUARD_NAME}),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Any,
        query: Any,
    ) -> SemanticChoiceCompletion:
        if continuation.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard spread continuation version is invalid")
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        candidates = tuple(str(c) for c in (continuation.get("_candidates") or ()))
        selected = _selected_object_ref(response, "creature")
        if selected not in candidates:
            raise SemanticChoiceError(f"Selected creature {selected!r} is not a valid candidate")
        matching = [
            (row, kinds)
            for row, kinds in _creatures_with_counters(query, actor)
            if str(row.ref) == selected
        ]
        if not matching:
            raise SemanticChoiceError(f"Selected creature {selected!r} no longer has counters")
        _row, kinds = matching[0]
        if len(kinds) == 1:
            return SemanticChoiceCompletion(
                intents=(
                    ContractualSafeguardSpreadIntent(
                        actor=actor,
                        source_creature_ref=selected,
                        counter_kind=kinds[0],
                        source_ref=source_ref,
                    ),
                )
            )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
                    "p2_b3_43_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_creature_ref": selected,
                    "_counter_kinds": kinds,
                }),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Contractual Safeguard — Choose counter kind on chosen creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ContractualSafeguardSpreadKindChoiceHandler:
    operation: str = CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP
    handler_id: str = CONTRACTUAL_SAFEGUARD_SPREAD_KIND_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.spread_counter_kind_select"
    rule_references: tuple[str, ...] = ("122.1", "608.2d")
    capability_dependencies: tuple[str, ...] = (CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_43_version",
        "_actor",
        "_source_ref",
        "_source_creature_ref",
        "_counter_kinds",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_creature_ref")
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "contractual-safeguard-spread-kind"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_103",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard spread kind version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_creature_ref = str(effect.get("_source_creature_ref") or "")
        kinds = tuple(str(k) for k in (effect.get("_counter_kinds") or ()))
        if not kinds:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="No counter kinds available on chosen creature."),
            )
        if len(kinds) == 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(
                    ContractualSafeguardSpreadIntent(
                        actor=actor,
                        source_creature_ref=source_creature_ref,
                        counter_kind=kinds[0],
                        source_ref=source_ref,
                    ),
                ),
                auto_continue=AutoContinue(reason=f"Only one counter kind ({kinds[0]}); spreading."),
            )
        continuation = FrozenMap({
            "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
            "p2_b3_43_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "_source_creature_ref": source_creature_ref,
            "_counter_kinds": kinds,
        })
        choice = ScalarChoice(
            field_name="counter_kind",
            legal_values=kinds,
        )
        request = SemanticChoiceRequest(
            prompt=f"{CONTRACTUAL_SAFEGUARD_NAME}: Choose a kind of counter to put on each other creature you control.",
            choice=choice,
            public_context=FrozenMap({
                "card_name": CONTRACTUAL_SAFEGUARD_NAME,
                "source_creature_ref": source_creature_ref,
            }),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Any,
        query: Any,
    ) -> SemanticChoiceCompletion:
        if continuation.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard spread kind continuation version is invalid")
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        source_creature_ref = str(continuation.get("_source_creature_ref") or "")
        kinds = tuple(str(k) for k in (continuation.get("_counter_kinds") or ()))
        selected = _selected_scalar(response, "counter_kind")
        if selected not in kinds:
            raise SemanticChoiceError(f"Counter kind {selected!r} is not on the chosen creature")
        return SemanticChoiceCompletion(
            intents=(
                ContractualSafeguardSpreadIntent(
                    actor=actor,
                    source_creature_ref=source_creature_ref,
                    counter_kind=selected,
                    source_ref=source_ref,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 4. Cryptic Pursuit — Face-down creature dies trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrypticPursuitDiesChoiceHandler:
    operation: str = CRYPTIC_PURSUIT_DIES_OP
    handler_id: str = CRYPTIC_PURSUIT_DIES_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.dies_face_down_exile_cast"
    rule_references: tuple[str, ...] = ("400.7", "603.6c", "700.4", "708.1")
    capability_dependencies: tuple[str, ...] = (CRYPTIC_PURSUIT_DIES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_43_version",
        "_actor",
        "_source_ref",
        "_died_card_ref",
        "_died_card_owner",
        "_died_logical_object_id",
        "_was_face_down",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card", "annotations")
    replay_fixture: str = "cryptic-pursuit-dies"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_103",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Cryptic Pursuit dies effect version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        died_card_ref = str(effect.get("_died_card_ref") or "")
        died_card_owner = str(effect.get("_died_card_owner") or actor)
        died_logical_id = str(effect.get("_died_logical_object_id") or "")
        was_face_down = bool(effect.get("_was_face_down", True))
        if not was_face_down or not died_card_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CRYPTIC_PURSUIT_DIES_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="Cryptic Pursuit trigger skipped (not a face-down creature or missing ref).",
                ),
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap({
                "op": CRYPTIC_PURSUIT_DIES_OP,
                "p2_b3_43_version": 1,
            }),
            preparation_intents=(
                CrypticPursuitExileIntent(
                    actor=actor,
                    died_card_ref=died_card_ref,
                    died_card_owner=died_card_owner,
                    died_logical_object_id=died_logical_id,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{CRYPTIC_PURSUIT_NAME}: checking whether died face-down card is an instant or sorcery.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Any,
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Cryptic Pursuit dies trigger auto-continues and expects no response")


P2_B3_43_CHOICE_HANDLERS = (
    ContractualSafeguardAddendumChoiceHandler(),
    ContractualSafeguardSpreadChoiceHandler(),
    ContractualSafeguardSpreadKindChoiceHandler(),
    CrypticPursuitDiesChoiceHandler(),
)


__all__ = [
    "AdmiralBrassReanimateChoiceHandler",
    "MotherlodeAttackPayChoiceHandler",
    "MotherlodeEtbEnergyChoiceHandler",
    "MotherlodeReflexiveTargetChoiceHandler",
    "ShaunAttackCopyChoiceHandler",
    "ShaunAttackCopyDestChoiceHandler",
    "ContractualSafeguardAddendumChoiceHandler",
    "ContractualSafeguardSpreadChoiceHandler",
    "ContractualSafeguardSpreadKindChoiceHandler",
    "CrypticPursuitDiesChoiceHandler",
    "P2_B3_43_CHOICE_HANDLERS",
]
