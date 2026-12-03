"""Closed timing for an APNAP object payment with a fixed life-loss result."""

from collections.abc import Mapping


APNAP_OBJECT_PAYMENT_CAPABILITY = 'choice.apnap.optional_object_payment_or_life_loss'
TWO_CARD_DISCARD_PAYMENT_CAPABILITY = "choice.apnap.optional_two_card_discard_or_life_loss"
ORDER_GRAVEYARD_ARRIVALS = "order_graveyard_arrivals"
DECLINED_LIFE_LOSS = 'declined_life_loss'
COUNTED_DECLINE_CAPABILITY = "choice.apnap.nontoken_sacrifice_or_graveyard_life_loss"
COUNTED_DECLINE_TEMPLATE = "opponent-nontoken-sacrifice-or-graveyard-life-loss-v1"
_COUNTED_SCOPE = "controller_graveyard_instant_or_sorcery_count"


def object_payment_cardinalities(count):
    return (0, count)


def apnap_object_payment_dependencies(effect):
    if not isinstance(effect, Mapping) or DECLINED_LIFE_LOSS not in effect:
        return ()
    amount = effect[DECLINED_LIFE_LOSS]
    if isinstance(amount, Mapping):
        validate_counted_decline_sacrifice_effect(effect)
        from .characteristic_fragments import characteristic_quantity_capabilities
        from .query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY

        return (APNAP_OBJECT_PAYMENT_CAPABILITY, COUNTED_DECLINE_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY,
                DECLARED_AMOUNT_CAPABILITY,
                *characteristic_quantity_capabilities(counted_decline_quantity()))
    payment = (effect.get('zone'), effect.get('then'), effect.get('hidden', False))
    count = effect.get('count')
    if (effect.get('op') != 'choose_cards_apnap'
            or effect.get('players') not in ('all', 'opponents')
            or payment not in (('hand', 'discard', True), ('battlefield', 'sacrifice', False))
            or type(effect.get('hidden', False)) is not bool
            or type(count) is not int or count not in (1, 2)
            or type(amount) is not int or amount <= 0 or not isinstance(effect.get('predicate'), Mapping)
            or {'target', 'exclude_ref', 'fallback_effects', 'require_full_count'} & set(effect)):
        raise ValueError('APNAP optional payment requires a closed object choice and fixed life loss')
    if count == 1:
        return (APNAP_OBJECT_PAYMENT_CAPABILITY,)
    from .object_predicate import ObjectQuerySpec

    if (payment != ("hand", "discard", True) or effect["players"] != "opponents"
            or ObjectQuerySpec.from_dict(effect["predicate"]) != ObjectQuerySpec(zones=("hand",))):
        raise ValueError("A two-card payment requires each opponent's own unqualified hidden hand")
    return APNAP_OBJECT_PAYMENT_CAPABILITY, TWO_CARD_DISCARD_PAYMENT_CAPABILITY


OTHER_PLAYER_SACRIFICE_SCOPE = "other_players"
OTHER_PLAYER_SACRIFICE_CAPABILITY = "choice.affected_player.other_players_sacrifice"
OTHER_PLAYER_SACRIFICE_TYPES = ("creature", "artifact", "enchantment")


def validate_other_player_sacrifice(effect, *, actor):
    from .object_predicate import ObjectQuerySpec

    if (set(effect) != {"op", "actor", "players", "zone", "predicate", "count", "then", "prompt"}
            or effect["op"] != "choose_cards_apnap" or effect["actor"] != actor
            or effect["players"] != OTHER_PLAYER_SACRIFICE_SCOPE or effect["zone"] != "battlefield"
            or type(effect["count"]) is not int or effect["count"] != 1 or effect["then"] != "sacrifice"
            or type(effect["prompt"]) is not str or not effect["prompt"]):
        raise ValueError("Other players must choose their own single untargeted sacrifice")
    predicate = ObjectQuerySpec.from_dict(effect["predicate"])
    if not any(predicate == ObjectQuerySpec(zones=("battlefield",), types_all=(category,))
               for category in OTHER_PLAYER_SACRIFICE_TYPES):
        raise ValueError("Other-player sacrifice requires one fixed displayed permanent type")


def uses_counted_decline_loss(effect):
    return isinstance(effect, Mapping) and isinstance(effect.get(DECLINED_LIFE_LOSS), Mapping)


def counted_decline_loss(coefficient, *, stack_ref=None):
    if type(coefficient) is not int or not 1 <= coefficient <= 3:
        raise ValueError("Counted APNAP loss requires a supported positive multiplier")
    if stack_ref is not None and (type(stack_ref) is not str or not stack_ref):
        raise ValueError("Counted APNAP loss requires its original stack identity")
    return {"schema_version": 1, "scope": _COUNTED_SCOPE, "coefficient": coefficient,
            **({"stack_ref": stack_ref} if stack_ref is not None else {})}


def validate_counted_decline_loss(value, *, bound):
    if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
            or ("stack_ref" in value) != bound):
        raise ValueError("Counted APNAP loss requires an exact versioned amount")
    expected = counted_decline_loss(value.get("coefficient"), stack_ref=value.get("stack_ref"))
    if value != expected:
        raise ValueError("Counted APNAP loss changed its exact public scope")
    return expected


def counted_decline_quantity():
    from .characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from .object_predicate import ObjectQuerySpec

    return CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("graveyard",), types_any=("instant", "sorcery"), token=False),
        schema_version=2,
    )


def counted_decline_sacrifice_effect(coefficient, *, actor="$controller"):
    from .object_predicate import ObjectQuerySpec

    return {
        "op": "choose_cards_apnap", "actor": actor, "players": "opponents", "zone": "battlefield",
        "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), token=False).to_dict(),
        "count": 1, "then": "sacrifice",
        "prompt": "Choose a nontoken creature to sacrifice, or decline and lose life.",
        DECLINED_LIFE_LOSS: counted_decline_loss(coefficient),
    }


def validate_counted_decline_sacrifice_effect(effect, *, actor="$controller"):
    from .replacement.immutable import FrozenMap

    amount = validate_counted_decline_loss(effect.get(DECLINED_LIFE_LOSS), bound=False)
    if (type(effect.get("count")) is not int
            or FrozenMap(effect) != FrozenMap(counted_decline_sacrifice_effect(amount["coefficient"], actor=actor))):
        raise ValueError("Counted APNAP loss requires an optional nontoken creature sacrifice by each opponent")
    return amount
