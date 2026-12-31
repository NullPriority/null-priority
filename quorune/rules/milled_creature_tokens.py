"""Fixed token production from the actual destinations of a committed Mill."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import fixed_followup_capabilities, fixed_quantity_effect, quantity_followup_from_count
from .effect_shape_walkers import nested_effects
from .rdup_4_common import is_closed_redirection_program
from .spell_closure_common import is_unconditional_direct_spell_program


MILLED_CREATURE_TOKEN_CAPABILITY = "zone.mill.committed_creature_graveyard_tokens"
PUBLIC_CREATURE_TOKEN_CAPABILITY = "zone.mill.committed_creature_public_tokens"
PUBLIC_CREATURE_TOKEN_TEMPLATE = "source-attack-mill-public-creature-tokens-v1"


@dataclass(frozen=True, slots=True)
class MilledPublicCreatureTokens:
    """CR 701.17c follows the physical card even when it arrives in public exile."""

    token: Mapping
    kind = "public_creature_card_tokens"
    count = 3

    def __post_init__(self):
        from ..fixed_token_production import (
            fixed_creature_token_characteristics, fixed_ordinary_token_name, literal_token_name_version,
        )

        token = fixed_quantity_effect(self.token)
        subtypes = "Necron Warrior"
        expected = FrozenMap({
            "op": "create_token", "controller": "$controller", "quantity": 1,
            "name": fixed_ordinary_token_name(subtypes),
            "characteristics": fixed_creature_token_characteristics(
                ("Artifact", "Creature"), subtypes, ["B"], "2", "2",
            ),
        })
        if token != expected or literal_token_name_version(token["characteristics"]) != 1:
            raise ValueError("The public Mill result requires its exact untapped artifact creature definition")
        object.__setattr__(self, "token", token)

    def effect(self):
        return {"op": "mill", "player": "$controller", "count": self.count,
                "followup": {"kind": self.kind, "schema_version": 1, "token": thaw_value(self.token)}}

    @classmethod
    def from_effect(cls, effect, *, actor=None):
        followup = effect["followup"]
        if (not isinstance(followup, Mapping) or type(followup.get("schema_version")) is not int
                or type(effect.get("count")) is not int):
            raise ValueError("A fixed public Mill requires integer count and result version")
        result = cls(followup.get("token"))
        expected = result.effect()
        if actor is not None:
            expected["player"] = actor
            effect = {k: v for k, v in effect.items() if k not in {"reason", "_replacement_selections"}}
        if FrozenMap(effect) != FrozenMap(expected):
            raise ValueError("The public Mill result requires its original single controller and amount")
        return result

    @property
    def dependencies(self):
        from .committed_mill_cards import PUBLIC_MILLED_CARDS_CAPABILITY

        return (PUBLIC_CREATURE_TOKEN_CAPABILITY, PUBLIC_MILLED_CARDS_CAPABILITY, "zone.mill.fixed",
                "zone.change.destination_replacement", *fixed_followup_capabilities(self.token))

    def from_committed_result(self, host, result):
        from ..milling import MillResult, current_public_milled_card

        if not isinstance(result, MillResult) or result.requested_count != self.count:
            raise GameRuleError("Expected the original controller Mill receipt")
        count = 0
        for outcome in result.cards:
            card = current_public_milled_card(host, result.player, outcome, require_current=True)
            if card is not None:
                types, _, _ = host._type_parts(host._effective_card_data(card)["type_line"])
                count += int("creature" in types)
        return quantity_followup_from_count(self.token, count)


@dataclass(frozen=True, slots=True)
class MilledCreatureTokens:
    token: Mapping
    schema_version: int = 1

    def __post_init__(self):
        token = fixed_quantity_effect(self.token)
        definition = token.get("characteristics", {})
        if (type(self.schema_version) is not int or self.schema_version != 1
                or token.get("op") != "create_token" or token.get("tapped") is not True
                or not str(definition.get("type_line", "")).startswith("Token Creature — ")):
            raise ValueError("Committed creature Mill requires one ordinary tapped creature token definition")
        object.__setattr__(self, "token", token)

    def to_dict(self):
        return {"schema_version": self.schema_version, "token": thaw_value(self.token)}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"schema_version", "token"}:
            raise ValueError("Committed creature Mill has a closed token descriptor")
        return cls(value["token"], value["schema_version"])

    def effect(self):
        return {"op": "mill", "scope": "all_active_players", "count": CastXAmountSpec().to_dict(),
                "followup": self.to_dict()}

    @property
    def dependencies(self):
        return (MILLED_CREATURE_TOKEN_CAPABILITY, DECLARED_AMOUNT_CAPABILITY, "zone.mill.fixed",
                "zone.change.destination_replacement", *fixed_followup_capabilities(self.token))

    def from_committed_results(self, host, results):
        from ..milling import MillResult, current_public_milled_card

        count = 0
        for result in results:
            if not isinstance(result, MillResult):
                raise GameRuleError("Committed creature tokens require the typed Mill results")
            for outcome in result.cards:
                if outcome.destination != "graveyard":
                    continue
                card = current_public_milled_card(host, result.player, outcome)
                if card is None:
                    raise GameRuleError("A committed Mill card lost its public graveyard incarnation")
                values = host._effective_card_data(card)
                types, _, _ = host._type_parts(str(values.get("type_line") or ""))
                count += int("creature" in types)
        return quantity_followup_from_count(self.token, count)


def uses_milled_creature_tokens(effect):
    from .committed_mill_cards import uses_committed_mill_result, uses_milled_mana_damage
    from .milled_permanent_recovery import uses_milled_permanent_recovery
    from .sphinx_attack_mill_cast import FIELD as SPHINX_MILL_FIELD
    if isinstance(effect, Mapping) and isinstance(effect.get('followup'), Mapping) and SPHINX_MILL_FIELD in effect['followup']:
        return False

    return (
        isinstance(effect, Mapping) and effect.get("op") == "mill"
        and "followup" in effect and not uses_committed_mill_result(effect) and not uses_milled_permanent_recovery(effect) and not uses_milled_mana_damage(effect)
    )


def milled_creature_token_node_capabilities(effects, target_schema):
    if len(effects) != 1 or target_schema is not None or not uses_milled_creature_tokens(effects[0]):
        return ()
    effect, = effects
    try:
        if not isinstance(effect["followup"], Mapping):
            return ()
        if effect["followup"].get("kind") == MilledPublicCreatureTokens.kind:
            return MilledPublicCreatureTokens.from_effect(effect).dependencies
        result = MilledCreatureTokens.from_dict(effect["followup"])
        amount = CastXAmountSpec.from_dict(effect["count"])
        if amount != CastXAmountSpec() or dict(effect) != result.effect():
            return ()
    except (KeyError, TypeError, ValueError):
        return ()
    return result.dependencies


def milled_creature_token_program_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))
                   if uses_milled_creature_tokens(effect))
    declared = set(program.capability_dependencies)
    if not marked and not declared.intersection({MILLED_CREATURE_TOKEN_CAPABILITY, PUBLIC_CREATURE_TOKEN_CAPABILITY}):
        return ()
    required = milled_creature_token_node_capabilities(program.effects, program.target_schema)
    if PUBLIC_CREATURE_TOKEN_CAPABILITY in required:
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        if (marked != tuple(program.effects) or MILLED_CREATURE_TOKEN_CAPABILITY in declared
                or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or program.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}
                or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Public creature Mill tokens require one current source attack")
        return (*required, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
                "trigger.placement.apnap")
    if (not required or marked != tuple(program.effects)
            or PUBLIC_CREATURE_TOKEN_CAPABILITY in declared
            or not is_unconditional_direct_spell_program(program, check_cost_schema=False)):
        raise ValueError("Committed creature Mill requires the exact original declared-X spell")
    return required


def is_closed_milled_creature_token_program(program):
    return is_closed_redirection_program(program, milled_creature_token_program_dependencies)
