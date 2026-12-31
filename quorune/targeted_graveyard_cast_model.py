from __future__ import annotations

"""Closed instruction and continuation data for one resolving graveyard cast."""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib

from .replacement.immutable import FrozenMap, freeze_value, thaw_value
from .util import stable_json

GRAVEYARD_CAST_OPERATION = "cast_targeted_graveyard_spell"
GRAVEYARD_CAST_CAPABILITY = "casting.resolution.targeted_graveyard"
GRAVEYARD_CAST_MECHANIC = "targeted-resolving-graveyard-cast"
GRAVEYARD_CAST_FIELDS = frozenset({"op", "player", "card", "owner_relation", "exile_on_graveyard"})
GRAVEYARD_CAST_MAXIMUM = "mana_value_maximum"
OWNED_ENTRY_INSTANT_CAST_FIELD = "owned_entry_instant_cast_version"
OWNED_TRIGGER_CAST_FIELD = "owned_trigger_cast_scope"
EXILE_INSTANT_SORCERY_ONLY = "artifact_instant_sorcery_exile_nonpermanent"
_OWNED_TRIGGER_FILTERS = {
    EXILE_INSTANT_SORCERY_ONLY: (("artifact", "instant", "sorcery"), None),
    "instant_sorcery": (("instant", "sorcery"), None),
    "instant_sorcery_mv3": (("instant", "sorcery"), 3),
    "instant_sorcery_mv4": (("instant", "sorcery"), 4),
    "artifact_instant_sorcery_mv4": (("artifact", "instant", "sorcery"), 4),
}


def owned_trigger_cast_schema(scope):
    if type(scope) is not str or scope not in _OWNED_TRIGGER_FILTERS:
        raise ValueError("Unknown owned graveyard target filter")
    types, maximum = _OWNED_TRIGGER_FILTERS[scope]
    return {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
            "types_any": list(types), "count": 1, **({"mana_value_max": maximum} if maximum else {})}


def owned_cast_occurrence(event, condition):
    if event == "permanent.enter.self":
        return condition is None
    if event == "creature.attacks":
        return condition == {"field": "card", "op": "eq", "value": "$source.ref"}
    return event == "damage.dealt.self" and FrozenMap(condition or {}) == FrozenMap({"all": [
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
    ]})


def owned_entry_instant_cast_effect():
    return {"op": GRAVEYARD_CAST_OPERATION, "player": "$controller", "card": "$target.0",
            "owner_relation": "you", "exile_on_graveyard": True, OWNED_ENTRY_INSTANT_CAST_FIELD: 1}
EQUIPPED_PLAYER_COMBAT_DAMAGE = FrozenMap({"all": [
    {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
    {"field": "target_kind", "op": "eq", "value": "player"},
    {"field": "combat", "op": "truthy", "value": True},
]})


def surveil_graveyard_cast_effects():
    return (
        {"op": "surveil", "player": "$controller", "count": 2},
        {"op": GRAVEYARD_CAST_OPERATION, "player": "$controller", "owner_relation": "you",
         "exile_on_graveyard": True, GRAVEYARD_CAST_MAXIMUM: 2},
    )


PAID_RELATIVE_CAST_OPERATION = "cast_paid_attack_graveyard_spell"
PAID_RELATIVE_CAST = "paid_relative_cast_counter_version"
PAID_RELATIVE_CAST_CAPABILITY = "trigger.attack.graveyard_cast_mv_le_power_exile_rider_counter"
PAID_RELATIVE_CAST_REWARD = FrozenMap({
    "op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1", "amount": 1, "source": "$source",
})


def paid_relative_cast_profile_blocker(effects, profile):
    """This paid source-power cast has a distinct operation and marker."""
    if profile != "commander_review" and any(
        effect.get("op") == PAID_RELATIVE_CAST_OPERATION or PAID_RELATIVE_CAST in effect
        for effect in effects
    ):
        return f"profile:paid_relative_cast:{profile}"
    return None


def paid_relative_cast_effect():
    return {"op": PAID_RELATIVE_CAST_OPERATION, "player": "$controller", "card": "$target.0",
            "owner_relation": "you", "exile_on_graveyard": True, PAID_RELATIVE_CAST: 1}


PAID_ATTACK_CAST = "paid_attack_graveyard_cast_version"


def paid_attack_cast_effect():
    return {"op": GRAVEYARD_CAST_OPERATION, "player": "$controller", "owner_relation": "you",
            "exile_on_graveyard": True, PAID_ATTACK_CAST: 1}


def is_bounded_graveyard_cast(effect):
    return isinstance(effect, Mapping) and (GRAVEYARD_CAST_MAXIMUM in effect or PAID_ATTACK_CAST in effect)


def _validate_bounded_graveyard_cast(effect, *, resolved):
    paid = PAID_ATTACK_CAST in effect
    expected = paid_attack_cast_effect() if paid else surveil_graveyard_cast_effects()[1]
    if resolved:
        player = effect.get("player")
        if type(player) is not str or not player or player.startswith("$"):
            raise ValueError("The bounded graveyard cast requires its resolving player")
        expected["player"] = player
        if "card" in effect:
            card = effect["card"]
            if type(card) is not str or not card or card.startswith("$"):
                raise ValueError("The bounded graveyard cast requires its current selection")
            expected["card"] = card
    if (effect != expected or type(effect.get(PAID_ATTACK_CAST if paid else GRAVEYARD_CAST_MAXIMUM)) is not int
            or effect.get("exile_on_graveyard") is not True):
        raise ValueError("The bounded graveyard cast instruction changed")
FIRST_PAID_GRAVEYARD_CAST_FIELD = "first_paid_cast_version"
FIRST_PAID_GRAVEYARD_CAST_CAPABILITY = "casting.resolution.targeted_graveyard_first_paid"
ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD = "any_type_paid_cast_version"
ANY_TYPE_PAID_GRAVEYARD_CAST_CAPABILITY = "casting.resolution.targeted_graveyard_paid_any_type"


def first_paid_graveyard_cast(effect):
    return FIRST_PAID_GRAVEYARD_CAST_FIELD in effect


def first_paid_graveyard_cast_effect():
    return {"op": GRAVEYARD_CAST_OPERATION, "player": "$controller", "card": "$target.0",
            "owner_relation": "you", "exile_on_graveyard": False, FIRST_PAID_GRAVEYARD_CAST_FIELD: 1}


def any_type_paid_graveyard_cast(effect):
    return ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD in effect


def any_type_paid_graveyard_cast_effect():
    return {"op": GRAVEYARD_CAST_OPERATION, "player": "$controller", "card": "$target.0",
            "owner_relation": "any", "exile_on_graveyard": True, ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD: 1}


OPPONENT_CAST_CAPABILITY = "casting.resolution.opponent_graveyard_set"


def opponent_cast_effect():
    return {"op": GRAVEYARD_CAST_OPERATION, "player": "$controller", "per_opponent_cast": True,
            "owner_relation": "opponent", "exile_on_graveyard": True}


def validate_graveyard_cast_effect(effect, *, resolved=False):
    from .rules.subtype_graveyard_play import FIELD as SUBTYPE_PLAY, validate_subtype_graveyard_play

    if isinstance(effect, Mapping) and (
            effect.get("op") == PAID_RELATIVE_CAST_OPERATION or PAID_RELATIVE_CAST in effect):
        expected = paid_relative_cast_effect()
        if resolved:
            for key in ("player", "card"):
                value = effect.get(key)
                if type(value) is not str or not value or value.startswith("$"):
                    raise ValueError("The paid attack cast requires its resolving actor and target")
                expected[key] = value
        if (effect != expected or type(effect[PAID_RELATIVE_CAST]) is not int
                or effect.get("exile_on_graveyard") is not True):
            raise ValueError("The paid source-power cast requires its owned target, exile and counter")
        return
    if isinstance(effect, Mapping) and "defending_graveyard_cast_version" in effect:
        field = "defending_graveyard_cast_version"
        if (set(effect) != GRAVEYARD_CAST_FIELDS | {field} or type(effect[field]) is not int or effect[field] != 1
                or effect["op"] != GRAVEYARD_CAST_OPERATION or effect["owner_relation"] != "opponent"
                or effect["exile_on_graveyard"] is not False
                or (not resolved and (effect["player"], effect["card"]) != ("$controller", "$target.0"))
                or (resolved and any(type(effect[k]) is not str or not effect[k] or effect[k].startswith("$")
                                     for k in ("player", "card")))):
            raise ValueError("A defending-player graveyard cast requires its exact free nonland card permission")
        return
    if isinstance(effect, Mapping) and SUBTYPE_PLAY in effect:
        validate_subtype_graveyard_play(effect, resolved=resolved)
        return
    if isinstance(effect, Mapping) and "per_opponent_cast" in effect:
        expected = opponent_cast_effect()
        if resolved:
            player = effect.get("player")
            if type(player) is not str or not player or player.startswith("$"):
                raise ValueError("Missing resolving controller")
            expected["player"] = player
            if "card" in effect:
                if type(effect["card"]) is not str or not effect["card"]:
                    raise ValueError("Missing graveyard selection")
                expected["card"] = effect["card"]
        if (effect != expected or effect.get("per_opponent_cast") is not True
                or effect.get("exile_on_graveyard") is not True):
            raise ValueError("Opponent graveyard cast permission changed")
        return
    if is_bounded_graveyard_cast(effect):
        _validate_bounded_graveyard_cast(effect, resolved=resolved)
        return
    if not isinstance(effect, Mapping):
        raise ValueError("The resolving graveyard cast instruction must be a mapping")
    paid = first_paid_graveyard_cast(effect)
    any_type = any_type_paid_graveyard_cast(effect)
    if paid and any_type:
        raise ValueError("Graveyard cast payment authorities cannot be combined")
    owned_instant = OWNED_ENTRY_INSTANT_CAST_FIELD in effect
    fields = GRAVEYARD_CAST_FIELDS
    if OWNED_TRIGGER_CAST_FIELD in effect:
        owned_trigger_cast_schema(effect[OWNED_TRIGGER_CAST_FIELD])
        if (owned_instant or paid or any_type or effect.get("owner_relation") != "you"
                or effect.get("exile_on_graveyard") is not True):
            raise ValueError("An owned trigger requires its original free cast and exile destination")
        fields |= {OWNED_TRIGGER_CAST_FIELD}
    if owned_instant:
        fields |= {OWNED_ENTRY_INSTANT_CAST_FIELD}
        marker = effect[OWNED_ENTRY_INSTANT_CAST_FIELD]
        if (type(marker) is not int or marker != 1 or paid or any_type
                or effect.get("owner_relation") != "you" or effect.get("exile_on_graveyard") is not True):
            raise ValueError("The owned instant cast requires the original free cast and exile binding")
    if paid:
        fields |= {FIRST_PAID_GRAVEYARD_CAST_FIELD}
    if any_type:
        fields |= {ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD}
    if (set(effect) != fields or effect["op"] != GRAVEYARD_CAST_OPERATION
            or effect["owner_relation"] not in ("any", "opponent", "you")
            or type(effect["exile_on_graveyard"]) is not bool):
        raise ValueError("The resolving graveyard cast instruction changed")
    if paid:
        version = effect[FIRST_PAID_GRAVEYARD_CAST_FIELD]
        if type(version) is not int or version != 1 or effect["owner_relation"] != "you" or effect["exile_on_graveyard"]:
            raise ValueError("The first paid graveyard cast requires the exact owned-card permission")
    elif any_type:
        version = effect[ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD]
        if type(version) is not int or version != 1 or effect["owner_relation"] != "any" or not effect["exile_on_graveyard"]:
            raise ValueError("Any-type spending requires its exact public graveyard cast and exile rider")
    elif effect["owner_relation"] == "you" and not effect["exile_on_graveyard"]:
        raise ValueError("The free owned graveyard cast requires its exile rider")
    if resolved:
        if any(type(effect[key]) is not str or not effect[key] for key in ("player", "card")):
            raise ValueError("The graveyard cast requires a bound controller and card")
    elif effect["player"] != "$controller" or effect["card"] != "$target.0":
        raise ValueError("The graveyard cast requires the declared target and resolving controller")


def graveyard_cast_options_fingerprint(options):
    return hashlib.sha256(stable_json([thaw_value(option) for option in options]).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class GraveyardCastIntent:
    stack_ref: str
    effect: FrozenMap
    logical_object_id: str
    options_fingerprint: str
    response: FrozenMap
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    assist_payment: FrozenMap | None = None

    def __post_init__(self):
        validate_graveyard_cast_effect(self.effect, resolved=True)
        if self.effect.get("card") is None:
            raise ValueError("The resolving graveyard cast intent requires its selected card")
        if not isinstance(self.effect, FrozenMap):
            object.__setattr__(self, "effect", FrozenMap(self.effect))
        if isinstance(self.response, Mapping) and not isinstance(self.response, FrozenMap):
            object.__setattr__(self, "response", FrozenMap(self.response))
        if (any(type(value) is not str or not value for value in
                (self.stack_ref, self.logical_object_id, self.options_fingerprint))
                or not isinstance(self.effect, FrozenMap) or not isinstance(self.response, FrozenMap)
                or any(key.startswith("_") for key in self.response)):
            raise ValueError("The resolving graveyard cast intent is malformed")
        selections = freeze_value(self.replacement_selections, field="resolving graveyard cast replacements")
        if not isinstance(selections, tuple) or any(
            not isinstance(selection, FrozenMap) and (type(selection) is not str or not selection)
            for selection in selections
        ):
            raise ValueError("The resolving cast requires canonical replacement selections")
        object.__setattr__(self, "replacement_selections", selections)
        if self.assist_payment is not None:
            from .rules.casting.assist_frame import AssistCastFrame, assist_mana_bundle
            from .errors import GameRuleError

            payment = self.assist_payment
            try:
                if not isinstance(payment, Mapping) or set(payment) != {"frame", "caster_payment"}:
                    raise ValueError("Resolving Assist payment has unknown fields")
                frame = AssistCastFrame.from_dict(payment["frame"])
                if (frame.resolving_choice is None or frame.stage != "caster_payment"
                        or frame.caster != self.effect["player"] or frame.source_ref != self.effect["card"]):
                    raise ValueError("Resolving Assist payment changed its original intent")
                assist_mana_bundle(payment["caster_payment"])
            except GameRuleError as exc:
                raise ValueError(str(exc)) from exc
            object.__setattr__(self, "assist_payment", FrozenMap(payment))

    def identity(self):
        return {"stack_ref": self.stack_ref, "effect": thaw_value(self.effect),
                "logical_object_id": self.logical_object_id, "options_fingerprint": self.options_fingerprint,
                "response": thaw_value(self.response),
                **({"assist_payment":thaw_value(self.assist_payment)} if self.assist_payment is not None else {})}


def decode_graveyard_cast_identity(value):
    fields = {"stack_ref", "effect", "logical_object_id", "options_fingerprint", "response"}
    if (not isinstance(value, Mapping)
            or set(value) not in (fields, fields | {"assist_payment"})
            or not all(isinstance(value[key], Mapping) for key in ("effect", "response"))):
        raise ValueError("The graveyard cast continuation identity is malformed")
    return GraveyardCastIntent(
        value["stack_ref"], FrozenMap(value["effect"]), value["logical_object_id"],
        value["options_fingerprint"], FrozenMap(value["response"]), assist_payment=value.get("assist_payment"),
    ).identity()
