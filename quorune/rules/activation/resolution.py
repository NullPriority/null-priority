from __future__ import annotations

from dataclasses import dataclass

from ...replacement.immutable import FrozenMap, thaw_value
from ...defined_token_faces import DEFINED_TOKEN_TRANSFORM_KEY
from ...fixed_token_production import SHARD_RESOLUTION_KEY
from ..attachment_actions import FORTIFY_RESULT, FORTIFY_SEMANTIC_KEY, EQUIP_SEMANTIC_KEY, PLANESWALKER_EQUIP_RESULT, PLANESWALKER_EQUIP_SEMANTIC_KEY


_HISTORICAL_GAIN_LIFE_KEY = "builtin:food"
_EXPLORE_KEYS = frozenset(
    {"builtin:explore-target", "builtin:map-explore"}
)
_JUNK_IMPULSE_KEY = "builtin:fixed-impulse-access:1:turn"


@dataclass(frozen=True, slots=True)
class BuiltinActivationResolution:
    effects: tuple[FrozenMap, ...]
    note: str

    def effect_dicts(self) -> list[dict[str, object]]:
        return [thaw_value(effect) for effect in self.effects]


def builtin_activation_resolution(
    semantic_key: str | None,
    controller: str,
) -> BuiltinActivationResolution | None:
    """Lower generic activation semantics into immutable resolution effects."""

    if semantic_key == DEFINED_TOKEN_TRANSFORM_KEY:
        return BuiltinActivationResolution(
            effects=(FrozenMap({'op':'transform','card':'$source.zone_object',
                                'expected_transform_count':'$source.transform_count'}),),
            note='Defined token transform ability resolved',
        )
    if semantic_key == _HISTORICAL_GAIN_LIFE_KEY:
        return _gain_life_resolution(controller, 3, reason="Food token")
    if semantic_key and semantic_key.startswith("builtin:gain-life:"):
        amount_text = semantic_key.rsplit(":", 1)[1]
        if not amount_text.isdigit():
            return None
        return _gain_life_resolution(
            controller,
            int(amount_text),
            reason="activated ability",
        )
    if semantic_key == SHARD_RESOLUTION_KEY or (semantic_key and semantic_key.startswith("builtin:draw:")):
        scry_first = semantic_key == SHARD_RESOLUTION_KEY
        amount_text = "1" if scry_first else semantic_key.rsplit(":", 1)[1]
        if not amount_text.isdigit() or int(amount_text) < 1:
            return None
        before_draw = (FrozenMap({"op": "scry", "player": controller, "count": 1}),) if scry_first else ()
        return BuiltinActivationResolution(
            effects=(
                *before_draw,
                FrozenMap(
                    {
                        "op": "draw",
                        "player": controller,
                        "count": int(amount_text),
                        "private": True,
                    }
                ),
            ),
            note="Scry and draw ability resolved" if scry_first else "Built-in draw ability resolved",
        )
    if semantic_key in _EXPLORE_KEYS:
        return BuiltinActivationResolution(
            effects=(
                FrozenMap(
                    {
                        "op": "explore",
                        "player": controller,
                        "card": "$target.0",
                    }
                ),
            ),
            note="Built-in target-explore ability resolved",
        )
    if semantic_key == _JUNK_IMPULSE_KEY:
        return BuiltinActivationResolution(
            effects=(
                FrozenMap(
                    {
                        "op": "fixed_impulse_access",
                        "player": controller,
                        "count": 1,
                        "duration": "until_end_of_turn",
                    }
                ),
            ),
            note="Built-in Junk impulse access resolved",
        )
    if semantic_key == FORTIFY_SEMANTIC_KEY:
        return BuiltinActivationResolution(
            effects=(FrozenMap({
                "op": "attach", "attachment_kind": "fortification",
                "source": "$source.zone_object", "target": "$target.0",
                "reason": "Fortify", FORTIFY_RESULT: 1,
            }),),
            note="Built-in Fortify ability resolved",
        )
    if semantic_key == PLANESWALKER_EQUIP_SEMANTIC_KEY:
        return BuiltinActivationResolution(
            effects=(FrozenMap({
                "op": "attach",
                "equipment": "$source.zone_object",
                "creature": "$target.0",
                "reason": "Equip",
                PLANESWALKER_EQUIP_RESULT: 1,
            }),),
            note="Built-in Equip planeswalker ability resolved",
        )
    if semantic_key == EQUIP_SEMANTIC_KEY:
        return BuiltinActivationResolution(
            effects=(
                FrozenMap(
                    {
                        "op": "attach",
                        "equipment": "$source",
                        "creature": "$target.0",
                        "reason": "Equip",
                    }
                ),
            ),
            note="Built-in Equip ability resolved",
        )
    if semantic_key == "builtin:fixed-basic-land-search:1:tapped":
        return BuiltinActivationResolution(
            effects=(FrozenMap({"op": "search", "zone": "library",
                "selector": {"types": ["land"], "supertypes": ["basic"]},
                "count": {"minimum": 1, "maximum": 1}, "destination": "battlefield",
                "shuffle_after": True, "enters_tapped_override": True}),),
            note="Built-in basic land search resolved",
        )
    if semantic_key == "builtin:fixed-target-counter:+1/+1:1":
        return BuiltinActivationResolution(
            effects=(FrozenMap({"op": "place_counters", "card": "$target.0",
                "counter": "+1/+1", "amount": 1, "source": "$source"}),),
            note="Built-in fixed target counter resolved",
        )
    return None


def is_builtin_activation_semantic(semantic_key: str | None) -> bool:
    return builtin_activation_resolution(semantic_key, "_") is not None


def _gain_life_resolution(
    controller: str,
    amount: int,
    *,
    reason: str,
) -> BuiltinActivationResolution:
    return BuiltinActivationResolution(
        effects=(
            FrozenMap(
                {
                    "op": "life",
                    "player": controller,
                    "delta": amount,
                    "reason": reason,
                }
            ),
        ),
        note="Built-in gain-life ability resolved",
    )


__all__ = [
    "BuiltinActivationResolution",
    "builtin_activation_resolution",
    "is_builtin_activation_semantic",
]
