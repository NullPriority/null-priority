from __future__ import annotations

"""Closed values permitted by already-bound event-player result layouts."""

from collections.abc import Mapping
from dataclasses import dataclass

from .fractional_quantity_model import HalfQuantitySpec, HALF_LIFE_CAPABILITY
from .public_history_query_model import PublicHistoryQuerySpec
from .replacement.immutable import thaw_value


SPELL_CAST_COUNT_LIFE_KIND = "current_turn_spell_count_life"
SPELL_CAST_COUNT_HISTORY = PublicHistoryQuerySpec("spell_cast", relation="controller")


@dataclass(frozen=True, slots=True)
class SpellCastCountLifeSpec:
    recipient: str
    schema_version: int = 1

    def __post_init__(self):
        if (
            type(self.recipient) is not str or self.recipient not in {"controller", "event_caster"}
            or type(self.schema_version) is not int or self.schema_version != 1
        ):
            raise ValueError("Spell-count life requires an exact recipient and version")

    @property
    def player(self):
        return "$controller" if self.recipient == "controller" else "$context.player"

    @property
    def event_condition(self):
        if self.recipient == "controller":
            return {"field": "controller", "op": "eq", "value": "$source.controller"}
        return None

    @property
    def amount_field(self):
        return "delta" if self.recipient == "controller" else "amount"

    def effect(self):
        return {
            "op": "life" if self.recipient == "controller" else "lose_life",
            "player": self.player,
            self.amount_field: {
                "kind": SPELL_CAST_COUNT_LIFE_KIND, "schema_version": self.schema_version,
                "recipient": self.recipient,
            },
        }

    @classmethod
    def from_effect(cls, effect):
        raw = effect.get("delta", effect.get("amount"))
        if not isinstance(raw, Mapping) or set(raw) != {"kind", "schema_version", "recipient"}:
            raise ValueError("Spell-count life requires one closed amount operand")
        if raw["kind"] != SPELL_CAST_COUNT_LIFE_KIND:
            raise ValueError("Unexpected spell-count life amount")
        spec = cls(raw["recipient"], raw["schema_version"])
        if thaw_value(effect) != spec.effect():
            raise ValueError("Spell-count life requires its matching life result and player")
        return spec


EQUIPPED_COMBAT_HAND_COUNT_KIND = "equipped_combat_hand_count"


@dataclass(frozen=True, slots=True)
class EquippedCombatHandCountSpec:
    role: str
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.role) is not str or self.role not in {"damaged_player", "trigger_controller"}
                or type(self.schema_version) is not int or self.schema_version != 1):
            raise ValueError("Equipped combat hand size requires its exact result role and version")

    @property
    def amount_field(self):
        return "amount" if self.role == "damaged_player" else "delta"

    def effect(self):
        amount = {"kind": EQUIPPED_COMBAT_HAND_COUNT_KIND, "schema_version": self.schema_version, "role": self.role}
        if self.role == "damaged_player":
            return {"op": "damage", "source": "$source", "target": "$context.target", "amount": amount}
        return {"op": "life", "player": "$controller", "delta": amount}

    @classmethod
    def from_effect(cls, effect):
        amount = effect.get("amount", effect.get("delta"))
        if (not isinstance(amount, Mapping) or set(amount) != {"kind", "schema_version", "role"}
                or amount["kind"] != EQUIPPED_COMBAT_HAND_COUNT_KIND):
            raise ValueError("Equipped combat hand size requires its original amount operand")
        spec = cls(amount["role"], amount["schema_version"])
        if thaw_value(effect) != spec.effect():
            raise ValueError("Equipped combat hand size requires its matching exact result and participant")
        return spec


def uses_equipped_combat_hand_count(effect):
    return isinstance(effect, Mapping) and any(
        isinstance(effect.get(field), Mapping) and effect[field].get("kind") == EQUIPPED_COMBAT_HAND_COUNT_KIND
        for field in ("amount", "delta")
    )


def uses_spell_cast_count_life(effect):
    return isinstance(effect, Mapping) and any(
        isinstance(effect.get(field), Mapping) and effect[field].get("kind") == SPELL_CAST_COUNT_LIFE_KIND
        for field in ("amount", "delta")
    )


DAMAGED_PLAYER_ARTIFACT_TREASURES = "damaged_player_artifact_treasures"
DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY = "resolution.event_player.current_or_last_artifact_treasures"
DAMAGED_PLAYER_ARTIFACT_TREASURE_TEMPLATE = "damaged-player-artifact-treasures-v1"
DAMAGED_PLAYER_ARTIFACT_TREASURE_CONTEXT = "damaged_player_artifact_treasure_observation"


def damaged_player_artifact_treasure_effect():
    from .fixed_token_production import treasure_token_effect

    return {**treasure_token_effect(1),
            "quantity": {"kind": DAMAGED_PLAYER_ARTIFACT_TREASURES, "schema_version": 1}}


def uses_damaged_player_artifact_treasures(effect):
    return (isinstance(effect, Mapping) and isinstance(effect.get("quantity"), Mapping)
            and effect["quantity"].get("kind") == DAMAGED_PLAYER_ARTIFACT_TREASURES)


@dataclass(frozen=True, slots=True)
class DamagedPlayerArtifactObservation:
    player: str
    event_id: str
    last_known_count: int | None = None
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1
                or type(self.player) is not str or not self.player
                or type(self.event_id) is not str or not self.event_id
                or self.last_known_count is not None
                and (type(self.last_known_count) is not int or self.last_known_count < 0)):
            raise ValueError("Artifact observation requires an exact damage event and nonnegative count")

    def to_dict(self):
        return {"schema_version": 1, "player": self.player, "event_id": self.event_id,
                "last_known_count": self.last_known_count}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"schema_version", "player", "event_id", "last_known_count"}:
            raise ValueError("Damaged player artifact observation fields are closed")
        return cls(**value)


def event_result_value_capabilities(operation, field, value, *, committed_damage=False):
    if type(value) is int:
        return () if value > 0 and not committed_damage else None
    if isinstance(value, Mapping) and value.get('kind') == 'public_query_effect_amount':
        from .query_effect_amount_model import PublicQueryAmountSpec, PUBLIC_QUERY_AMOUNT_CAPABILITY
        if committed_damage or (operation, field) not in {
            ('draw', 'count'), ('life', 'delta'), ('lose_life', 'amount'), ('damage', 'amount'),
        }:
            return None
        try:spec = PublicQueryAmountSpec.from_dict(value)
        except (TypeError, ValueError):return None
        return (PUBLIC_QUERY_AMOUNT_CAPABILITY,) if spec.schema_version == 1 and spec.coefficient > 0 else None
    if isinstance(value,Mapping) and value.get('kind')=='scalar_effect_amount':
        from .scalar_effect_amount_model import ScalarEffectAmountSpec,ScalarAmountOrigin,SCALAR_AMOUNT_CAPABILITY
        from .cast_event_amounts import CAST_MANA_VALUE_CAPABILITY
        try:spec=ScalarEffectAmountSpec.from_dict(value)
        except (TypeError,ValueError):return None
        if committed_damage:
            from .received_damage_model import RECEIVED_DAMAGE_CAPABILITY
            return (SCALAR_AMOUNT_CAPABILITY, RECEIVED_DAMAGE_CAPABILITY) if (
                (operation, field) == ('damage', 'amount')
                and spec == ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT)
            ) else None
        if (spec.origin is not ScalarAmountOrigin.CAST_SPELL_MANA_VALUE or spec.coefficient not in {1,2}
                or (operation,field) not in {('draw','count'),('life','delta'),('lose_life','amount'),('damage','amount')}):return None
        return (SCALAR_AMOUNT_CAPABILITY,CAST_MANA_VALUE_CAPABILITY)
    if committed_damage:
        return None
    if operation != 'lose_life' or field != 'amount':
        return None
    try:
        HalfQuantitySpec.from_dict(value)
    except (TypeError, ValueError):
        return None
    return (HALF_LIFE_CAPABILITY,)
