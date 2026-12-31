"""Read current recipient facts and compute excess from committed damage."""

from dataclasses import dataclass

from .native_rules import native
committed_lethal_excess = native.committed_lethal_excess
committed_permanent_damage_totals = native.committed_permanent_damage_totals

from .errors import GameRuleError
from .object_predicate import ObjectQuerySpec
from .replacement.immutable import FrozenMap, thaw_value
from .rules.committed_quantity_followups import CommittedQuantityFollowup


BITE_EXCESS_ELF_FIELD = "creature_power_bite_committed_excess_elf_warriors"
BITE_EXCESS_ELF_CAPABILITY = "damage.result.creature_bite_excess_elf_warriors"
BITE_EXCESS_ELF_TEMPLATE = "creature-power-bite-excess-elf-warriors-v1"

PERMANENT_EXCESS_TREASURE_FIELD = "committed_permanent_excess_tapped_treasures_version"
PERMANENT_EXCESS_TREASURE_CAPABILITY = "damage.result.committed_permanent_excess_tapped_treasures"
PERMANENT_EXCESS_TREASURE_TEMPLATE = "damage-fixed-permanent-excess-tapped-treasures-v1"

EXCESS_TRAMPLE_FIELD = "committed_excess_power_and_trample_version"
EXCESS_TRAMPLE_CAPABILITY = "damage.result.committed_excess_power_and_trample"
EXCESS_TRAMPLE_MECHANIC = "committed-excess-power-and-trample"
EXCESS_TRAMPLE_TEMPLATE = "damage-targeted-creature-committed-excess-power-and-trample-v1"


@dataclass(frozen=True, slots=True)
class RecipientExcessDamage:
    object_id: str
    logical_object_id: str
    amount: int


@dataclass(frozen=True, slots=True)
class ExcessThreshold:
    creature: tuple[int, int, bool] | None
    loyalty: int | None
    defense: int | None

    def __post_init__(self):
        if self.creature is not None:
            toughness, marked, marked_deathtouch = self.creature
            if (type(toughness) is not int or type(marked) is not int or marked < 0
                    or type(marked_deathtouch) is not bool):
                raise ValueError("Invalid creature damage threshold")
        for count in (self.loyalty, self.defense):
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("Invalid permanent counter threshold")

    @classmethod
    def capture(cls, host, object_id, logical_id):
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "battlefield" or card.logical_object_id != logical_id:
            raise ValueError("Committed damage excess lost its original recipient")
        data = host._effective_card_data(card)
        types, _, _ = host._type_parts(str(data.get("type_line") or ""))
        creature = None
        if "creature" in types:
            creature = (host._numeric_stat(object_id, "toughness"), card.marked_damage, card.deathtouch_damage)
        loyalty = card.counters.get("loyalty", 0) if "planeswalker" in types else None
        defense = card.counters.get("defense", 0) if "battle" in types else None
        return cls(creature, loyalty, defense)

    def excess(self, total: int, has_deathtouch: bool) -> int | None:
        if type(total) is not int or total < 0 or type(has_deathtouch) is not bool:
            raise ValueError("Invalid simultaneous damage facts")
        return committed_lethal_excess(
            total, self.creature, self.loyalty, self.defense, has_deathtouch,
        )


def committed_recipient_excess(host, events):
    """Read the post-prevention, pre-damage state for each finalized recipient."""
    results = []
    for object_id, logical_id, dealt, has_deathtouch in committed_permanent_damage_totals(events):
        threshold = ExcessThreshold.capture(host, object_id, logical_id)
        amount = threshold.excess(dealt, has_deathtouch)
        if amount is not None:
            results.append(RecipientExcessDamage(object_id, logical_id, amount))
    return tuple(results)


def _bite_elf_token():
    from .compiler.token_templates import fixed_token_creation_effect_template
    from .rules.committed_quantity_followups import fixed_quantity_effect

    token = fixed_token_creation_effect_template("Create a 1/1 green Elf Warrior creature token.")
    return fixed_quantity_effect(token.effect)


def bite_excess_elf_capabilities(effects, target_schema, mechanics):
    from .creature_power_damage_model import CREATURE_POWER_DAMAGE_MECHANIC
    from .rules.committed_quantity_followups import fixed_followup_capabilities
    from .rules.creature_power_damage_capability_shapes import fixed_creature_power_damage_node_capabilities

    if len(effects) != 1:
        return ()
    effect, = effects
    expected = {"op": "creature_power_damage", "kind": "bite", "source": "$target.0",
                "target": "$target.1", "target_must_be_creature": True, "source_lki": None,
                BITE_EXCESS_ELF_FIELD: 1}
    schema = {"groups": [
        {"id": name, "zones": ["battlefield"], "categories": ["permanent"],
         "types_any": ["creature"], "controller_relation": controller, "count": 1}
        for name, controller in (("fighter", "you"), ("recipient", "opponent"))
    ]}
    if (type(effect.get(BITE_EXCESS_ELF_FIELD)) is not int or effect.get("target_must_be_creature") is not True
            or thaw_value(effect) != expected or thaw_value(target_schema) != schema
            or not {CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage", "cr-111-tokens"} <= set(mechanics)):
        return ()
    base = {key: value for key, value in expected.items() if key != BITE_EXCESS_ELF_FIELD}
    required = fixed_creature_power_damage_node_capabilities(
        effects=(base,), target_schema=schema, mechanic_ids=mechanics,
    )
    if not required:
        return ()
    return (BITE_EXCESS_ELF_CAPABILITY, *required, *fixed_followup_capabilities(_bite_elf_token()))


def bite_excess_elf_program_dependencies(program):
    from .rules.effect_shape_walkers import nested_effects

    if (BITE_EXCESS_ELF_CAPABILITY not in program.capability_dependencies
            and not any(BITE_EXCESS_ELF_FIELD in effect for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = bite_excess_elf_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack") or program.handlers
            or program.cost_schema is not None or program.event_condition is not None
            or not program.ability_id.startswith("spell:")):
        raise ValueError("Excess Elf Warriors require their complete original controlled-creature damage spell")
    return required


def bite_excess_elf_target_identity(host, effect, actor):
    from .continuous_effect_state import ResolutionEffectSource

    source = ResolutionEffectSource.from_effect(effect)
    item = next((candidate for candidate in host.state.stack if candidate.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    required = bite_excess_elf_program_dependencies(program) if program is not None else ()
    if (not required or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (effect.get("source"), effect.get("target"))
            or not host.semantic_program_is_current_trusted(program) or not set(required) <= set(program.capability_dependencies)
            or type(effect.get(BITE_EXCESS_ELF_FIELD)) is not int or effect[BITE_EXCESS_ELF_FIELD] != 1):
        raise GameRuleError("Excess Elf Warriors lost their original resolving spell and lawful creature roles")
    target = next((card for card in host.state.cards.values() if card.ref == effect["target"]), None)
    return target.logical_object_id if target is not None else None


def excess_for_incarnation(excess, original_recipient):
    """Read the original permanent's result without re-evaluating its changed characteristics."""
    return sum(row.amount for row in excess if row.logical_object_id == original_recipient)


def bite_excess_elf_followup(excess, original_recipient):
    from .rules.committed_quantity_followups import quantity_followup_from_count

    amount = excess_for_incarnation(excess, original_recipient)
    return quantity_followup_from_count(_bite_elf_token(), amount)


def _permanent_excess_treasure():
    from .fixed_token_production import treasure_token_effect
    from .rules.committed_quantity_followups import fixed_quantity_effect

    return fixed_quantity_effect({**treasure_token_effect(1), "tapped": True})


def permanent_excess_treasure_capabilities(effects, target_schema, mechanics):
    from .rules.committed_quantity_followups import fixed_followup_capabilities
    from .rules.damage_capability_shapes import fixed_damage_node_capabilities

    if len(effects) != 1:
        return ()
    effect, = effects
    base = {"op": "damage", "source": "$source", "target": "$target.0", "amount": 5}
    if (type(effect.get(PERMANENT_EXCESS_TREASURE_FIELD)) is not int or type(effect.get("amount")) is not int
            or thaw_value(effect) != {**base, PERMANENT_EXCESS_TREASURE_FIELD: 1}
            or not {"cr-120-damage", "cr-115-targets", "cr-111-tokens"} <= set(mechanics)):
        return ()
    schema = {"zones": ["player", "battlefield"], "categories": ["player", "permanent"],
              "predicate": "damageable", "count": 1}
    if thaw_value(target_schema) != schema or type(target_schema.get("count")) is not int:
        return ()
    required = fixed_damage_node_capabilities(effects=(base,), target_schema=schema, mechanic_ids=mechanics)
    if not required:
        return ()
    return (PERMANENT_EXCESS_TREASURE_CAPABILITY, *required, *fixed_followup_capabilities(_permanent_excess_treasure()))


def permanent_excess_treasure_program_dependencies(program):
    from .rules.effect_shape_walkers import nested_effects

    if (PERMANENT_EXCESS_TREASURE_CAPABILITY not in program.capability_dependencies
            and not any(PERMANENT_EXCESS_TREASURE_FIELD in effect for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = permanent_excess_treasure_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack") or program.handlers
            or program.cost_schema is not None or program.event_condition is not None
            or not program.ability_id.startswith("spell:")):
        raise ValueError("Excess Treasure requires the original fixed any-target damage spell")
    return required


def require_permanent_excess_treasure_authority(host, effect, actor):
    from .continuous_effect_state import ResolutionEffectSource

    source = ResolutionEffectSource.from_effect(effect)
    item = next((candidate for candidate in host.state.stack if candidate.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    required = permanent_excess_treasure_program_dependencies(program) if program is not None else ()
    if (not required or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (effect.get("target"),)
            or not host.semantic_program_is_current_trusted(program) or not set(required) <= set(program.capability_dependencies)
            or type(effect.get(PERMANENT_EXCESS_TREASURE_FIELD)) is not int or effect[PERMANENT_EXCESS_TREASURE_FIELD] != 1
            or type(effect.get("amount")) is not int or effect["amount"] != 5):
        raise GameRuleError("Excess Treasure must come from its trusted original damage spell")


def permanent_excess_treasure_followup(excess):
    from .rules.committed_quantity_followups import quantity_followup_from_count

    return quantity_followup_from_count(_permanent_excess_treasure(), sum(row.amount for row in excess))


def excess_trample_followup(actor, amount):
    if type(amount) is not int or amount < 0:
        raise GameRuleError("Committed excess must be a nonnegative quantity")
    return CommittedQuantityFollowup((FrozenMap({
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": ObjectQuerySpec(
            zones=("battlefield",), controller=actor, types_all=("creature",),
        ).to_dict(),
        "power": amount, "toughness": 0, "keywords": ["Trample"],
    }),))
