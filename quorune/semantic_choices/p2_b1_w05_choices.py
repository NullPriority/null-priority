"""Stage B semantic choice handlers for P2 Batch 1 ``p2-sb-06``.

1. Shaun, Father of Synths
   - ``ShaunAttackCopyChoiceHandler`` (select target attacking legendary creature other than Shaun)
   - ``ShaunAttackCopyDestChoiceHandler`` (declare player/planeswalker/battle the Synth token attacks)
2. The Motherlode, Excavator
   - ``MotherlodeEtbEnergyChoiceHandler`` (choose target opponent)
   - ``MotherlodeAttackPayChoiceHandler`` (optional single {E}{E}{E}{E} payment)
   - ``MotherlodeReflexiveTargetChoiceHandler`` (choose target nonbasic land defending player controls)
3. Admiral Brass, Unsinkable
   - ``AdmiralBrassReanimateChoiceHandler`` (optional target Pirate creature card in your graveyard)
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
from ..semantic_runtime.p2_b1_w05_runtime import (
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


__all__ = [
    "AdmiralBrassReanimateChoiceHandler",
    "MotherlodeAttackPayChoiceHandler",
    "MotherlodeEtbEnergyChoiceHandler",
    "MotherlodeReflexiveTargetChoiceHandler",
    "ShaunAttackCopyChoiceHandler",
    "ShaunAttackCopyDestChoiceHandler",
]
