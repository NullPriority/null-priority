"""Read sealed declaration snapshots; commit no game state or trigger batches."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from ..affected_permanents import AffectedPermanentSetSpec
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..attack_batch_model import (ATTACK_BATCH_CONDITION,ATTACK_BATCH_CONTEXT,QualifiedAttackBatchSpec,
    QUALIFIED_ATTACK_BATCH_CAPABILITY,attack_batch_conditions)
from ..attack_batch_model import (
    ATTACKED_PERMANENT_CAPABILITY,
    AttackedPermanentSpec,
    ATTACHED_PLAYER_ATTACK_VARIANT,
    DECLARED_ATTACK_POWER_CAPABILITY,
    DECLARED_ATTACK_POWER_COVERAGE,
    DECLARED_ATTACK_POWER_FIELD,
    DIRECT_PLAYER_ATTACK_CAPABILITY,
    DIRECT_PLAYER_ATTACK_EVENT,
    DIRECT_PLAYER_ATTACK_VARIANTS,
    declared_attack_power_condition,
    direct_player_attack_condition,
)
from ..attack_recipient_model import AttackRecipient, AttackRecipientKind, AttackTransitionError
from ..attack_transition_model import AttackTransitionAssignment, AttackTransitionEvent
from ..fixed_token_production import gold_token_effect
from ..initiative_model import TAKE_INITIATIVE_CAPABILITY
from ..qualified_attack_model import ATTACK_FACT_PREFIX,ATTACK_FACT_COLLECTIONS,ATTACK_FACT_BOOLEANS,ATTACK_FACT_NUMBERS
from ..object_query import ObjectQueryResult,object_matches_query
from ..replacement.immutable import FrozenMap, thaw_value


DECLARED_ATTACK_COUNTER_FIELD = "declared_attack_counter_members"
DECLARED_ATTACK_COUNTER_REFERENCE = "$event.declared_attack_counter_members"
DECLARED_ATTACK_COUNTER_CAPABILITY = "counter.producer.declared_attack_group"
ATTACKING_OPPONENT_TOKEN_FIELD = "attacking_opponent_token_version"
ATTACKING_OPPONENT_TOKEN_CAPABILITY = "token.creation.attacked_player_attacking_opponent"
ATTACHED_PLAYER_ATTACK_DRAW_CAPABILITY = "trigger.effect.enchanted_player_attack_draw"
ATTACHED_PLAYER_ATTACK_DRAW_FIELD = "enchanted_player_attack_draw_version"
ATTACHED_PLAYER_ATTACK_DRAW_DEPENDENCIES = (
    ATTACHED_PLAYER_ATTACK_DRAW_CAPABILITY, DIRECT_PLAYER_ATTACK_CAPABILITY,
    "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.draw.library_to_hand",
)
OTHER_ATTACK_DRAW_VARIANT = "other_player_declared_attack_draw"
OTHER_ATTACK_DRAW_FIELD = "other_attack_draw_version"
OTHER_ATTACK_DRAW_CAPABILITY = "trigger.effect.other_declared_attack_draw"
OTHER_ATTACK_DRAW_DEPENDENCIES = (
    OTHER_ATTACK_DRAW_CAPABILITY, "trigger.event.normalized_public_action",
    "trigger.placement.apnap", "zone.draw.library_to_hand",
)


def other_attack_draw_condition():
    return {"all": [
        {"field": "controller", "op": "ne", "value": "$source.controller"},
        {"field": "attacker_count", "op": "gte", "value": 2},
    ]}


def other_attack_draw_effect():
    return {"op": "draw", OTHER_ATTACK_DRAW_FIELD: 1}


def other_attack_draw_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .effect_shape_walkers import contains_nested_key

    if (OTHER_ATTACK_DRAW_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), OTHER_ATTACK_DRAW_FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(other_attack_draw_condition())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or not {"one_or_more_event_batch", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or len(program.effects) != 1 or dict(program.effects[0]) != other_attack_draw_effect()
            or type(program.effects[0][OTHER_ATTACK_DRAW_FIELD]) is not int):
        raise ValueError("An attack draw requires one other-player declaration and a resolution-only recipient check")
    return OTHER_ATTACK_DRAW_DEPENDENCIES


def bind_other_attack_draw(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    if (dict(effect) != other_attack_draw_effect() or type(effect[OTHER_ATTACK_DRAW_FIELD]) is not int
            or item.kind != "triggered_ability" or context.get("event") != "creature.attacks"
            or context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("The attack draw lost its original resolving trigger")
    required = other_attack_draw_program_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies):
        raise ValueError("The resolving attack draw lacks its committed declaration authority")
    attack = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    attacker = attack.active_player
    if (attack.transition_id != context.get("event_id") or context.get("controller") != attacker
            or type(context.get("attacker_count")) is not int
            or context["attacker_count"] != len(attack.assignments) or len(attack.assignments) < 2):
        raise ValueError("The attack draw lost its complete declaration")
    if attacker not in host.active_seats or any(
        assignment.recipient.kind is AttackRecipientKind.PLAYER
        and assignment.recipient.reference == item.controller for assignment in attack.assignments
    ):
        return None
    return {"op": "draw", "player": attacker, "count": 1, "private": True}


def attacking_opponent_token_effects(version=1):
    if version == 1:
        token = gold_token_effect()
    elif version == 2:
        from ..fixed_token_production import TOKEN_LITERAL_NAME_VERSION_FIELD, fixed_ordinary_token_name

        token = {
            "op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name("Zombie"),
            "quantity": 1, "characteristics": {
                "type_line": "Token Creature — Zombie", "colors": ["B"], "power": "2", "toughness": "2",
                TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
            },
        }
    else:
        raise ValueError("The attacked-player token result version is unsupported")
    return token, {**token, ATTACKING_OPPONENT_TOKEN_FIELD: version}


ATTACKER_OFFER_DEPS = (DIRECT_PLAYER_ATTACK_CAPABILITY, "effect.choice.optional_fixed")


def attacker_offer_effects():
    zombie, _ = attacking_opponent_token_effects(2)
    return ({"op": "offer_optional_effect", "player": "$context.player", "effects": [
        {**zombie, "controller": "$context.player", "tapped": True},
    ]},)


def attacker_offer_closed(effects):
    if len(effects) != 1 or not isinstance(effects[0], Mapping) or effects[0].get("op") != "offer_optional_effect":
        return False
    if tuple(thaw_value(e) for e in effects) != attacker_offer_effects():
        return False
    token = effects[0]["effects"][0]
    return token["tapped"] is True and type(token["quantity"]) is int



def attacking_opponent_token_effects_are_closed(effects):
    return (len(effects) == 2
            and all(isinstance(effect, Mapping) for effect in effects)
            and type(effects[1].get(ATTACKING_OPPONENT_TOKEN_FIELD)) is int
            and effects[1][ATTACKING_OPPONENT_TOKEN_FIELD] in (1, 2)
            and all(type(effect.get("quantity")) is int for effect in effects)
            and tuple(thaw_value(effect) for effect in effects)
            == attacking_opponent_token_effects(effects[1][ATTACKING_OPPONENT_TOKEN_FIELD]))


def bind_attacking_opponent_token(host, item, effect):
    if ATTACKING_OPPONENT_TOKEN_FIELD not in effect:
        return effect
    from .casting.public_conditions import current_creature_attacking_controller

    context = item.context
    attacker, defender = context.get("player"), context.get("defender")
    version = effect[ATTACKING_OPPONENT_TOKEN_FIELD]
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Attacking-opponent creation requires its exact token version")
    token, expected = attacking_opponent_token_effects(version)
    if (context.get("event") != DIRECT_PLAYER_ATTACK_EVENT
            or context.get("currently_resolving") is not True
            or attacker not in host.seats or defender not in host.seats or attacker == defender
            or not attacking_opponent_token_effects_are_closed((token, effect))):
        raise ValueError("Attacking-opponent creation needs its original direct-player attack")
    if version == 1:
        if item.kind != "triggered_ability":
            raise ValueError("Gold creation requires its original attack trigger")
    else:
        program = host.semantics.get(item.semantic_key) if item.semantic_key else None
        copied_from = context.get("copied_from_stack")
        if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
                or item.kind == "triggered_ability_copy" and (
                    type(copied_from) is not str or not copied_from or copied_from == item.ref)
                or item.targets or type(context.get("attacker_count")) is not int or context["attacker_count"] < 1
                or program is None or not host.semantic_program_is_current_trusted(program)
                or tuple(map(FrozenMap, program.effects)) != (FrozenMap(token), FrozenMap(expected))
                or not set(qualified_attack_batch_runtime_dependencies(program)) <= set(program.capability_dependencies)):
            raise ValueError("Zombie creation requires the exact trusted resolving attack and its sealed actor")
    if (attacker == item.controller or attacker != host.state.active_player
            or attacker not in host.active_seats or defender not in host.active_seats
            or not current_creature_attacking_controller(host, defender)):
        return None
    return {**token, "controller": attacker}


def attacking_opponent_draw_effects():
    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        {"op": "draw", ATTACHED_PLAYER_ATTACK_DRAW_FIELD: 1},
    )


def _attacking_opponent_draw_program_dependencies(program):
    from .rdup_3_common import attached_player_attack_program_dependencies

    return attached_player_attack_program_dependencies(
        program,
        capability=ATTACHED_PLAYER_ATTACK_DRAW_CAPABILITY,
        field=ATTACHED_PLAYER_ATTACK_DRAW_FIELD,
        expected_effects=attacking_opponent_draw_effects(),
        first_effect_check=lambda eff: type(eff["count"]) is int and eff["private"] is True,
        dependencies=ATTACHED_PLAYER_ATTACK_DRAW_DEPENDENCIES,
        error_message="Enchanted-player draws require their original untargeted direct-player attack",
    )


def bind_attacking_opponent_draw(host, item, effect):
    if ATTACHED_PLAYER_ATTACK_DRAW_FIELD not in effect:
        return effect
    attacker = resolving_attacking_opponent(
        host, item, effect, ATTACHED_PLAYER_ATTACK_DRAW_FIELD,
        attacking_opponent_draw_effects()[1], _attacking_opponent_draw_program_dependencies,
    )
    if attacker is None:
        return None
    return {"op": "draw", "player": attacker, "count": 1, "private": True}


def resolving_attacking_opponent(host, item, effect, field, expected, dependencies):
    from .casting.public_conditions import current_creature_attacking_controller

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    attacker, defender = context.get("player"), context.get("defender")
    copied_from = context.get("copied_from_stack")
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or (item.kind == "triggered_ability_copy" and (
                type(copied_from) is not str or not copied_from or copied_from == item.ref))
            or context.get("event") != DIRECT_PLAYER_ATTACK_EVENT or context.get("currently_resolving") is not True
            or item.targets or type(attacker) is not str or attacker not in host.seats
            or type(defender) is not str or defender not in host.seats or attacker == defender
            or type(context.get("attacker_count")) is not int or context["attacker_count"] < 1
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not (required := dependencies(program))
            or not set(required) <= set(program.capability_dependencies)
            or type(effect[field]) is not int or effect != expected):
        raise ValueError("Enchanted-player result lost its original resolving attack trigger")
    if (attacker == item.controller or attacker != host.state.active_player
            or attacker not in host.active_seats or defender not in host.active_seats
            or not current_creature_attacking_controller(host, defender)):
        return None
    return attacker


def declared_attack_counter_set():
    return AffectedPermanentSetSpec(query=ObjectQuerySpec(zones=("battlefield",)))


def declared_attack_counter_effect():
    return {"op": "place_counters_on_set", "source": "$source",
            "set": {"kind": "declared_attack_group", "schema_version": 1},
            "counter": "+1/+1", "amount": 1, DECLARED_ATTACK_COUNTER_FIELD: DECLARED_ATTACK_COUNTER_REFERENCE}


def resolved_declared_attack_counter_effect(effect, *, source_ref):
    if not isinstance(effect, Mapping):
        raise ValueError("Declared attack counters require one versioned effect")
    raw = thaw_value(effect)
    members = raw.get(DECLARED_ATTACK_COUNTER_FIELD)
    raw[DECLARED_ATTACK_COUNTER_FIELD] = DECLARED_ATTACK_COUNTER_REFERENCE
    expected = {**declared_attack_counter_effect(), "source": source_ref}
    if (raw != expected or type(raw["amount"]) is not int
            or type(raw["set"]["schema_version"]) is not int):
        raise ValueError("Declared attack counters lost their exact compiled group")
    return validate_declared_attack_counter_members(members)


def declared_attack_counter_effect_capabilities(effect):
    if (isinstance(effect, Mapping) and thaw_value(effect) == declared_attack_counter_effect()
            and type(effect["amount"]) is int and type(effect["set"]["schema_version"]) is int):
        return ("counter.producer.fixed_permanent_set_effect", DECLARED_ATTACK_COUNTER_CAPABILITY)
    return ()


def declared_attack_counter_condition(condition):
    specs = attack_batch_conditions(condition)
    if len(specs) != 1:
        raise ValueError("Declared attack counters require one sealed attack predicate")
    spec = specs[0]
    types = spec.query.subtypes_all
    if (spec.grouping != "declaration" or spec.minimum != 1 or spec.exclude_source
            or len(types) != 1 or canonical_creature_subtype(types[0]) != types[0]
            or spec.query != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), subtypes_all=types)):
        raise ValueError("Declared attack counters require one fixed matching subtype")
    canonical = {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": ATTACK_BATCH_CONDITION, "op": "gte", "value": 1, "attack_batch": spec.to_dict()},
    ]}
    if thaw_value(condition) != canonical:
        raise ValueError("Declared attack counters require the original controller relation")
    return canonical["all"][1]


ATTACK_PAIR_MEMBERS = "declared_attack_pair"


def attack_pair_condition():
    spec = QualifiedAttackBatchSpec(
        ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)), 2, schema_version=2,
    )
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": ATTACK_BATCH_CONDITION, "op": "eq", "value": 2, "attack_batch": spec.to_dict()},
    ]}


def attack_pair_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .delayed_counter_shapes import (
        PAIR_CAPABILITY, STRIKE_FIELD, WATCH_FIELD, attack_pair_capabilities,
    )
    from .effect_shape_walkers import contains_nested_key

    if not (PAIR_CAPABILITY in getattr(program, "capability_dependencies", ())
            or any(contains_nested_key(program.effects, key) for key in (STRIKE_FIELD, WATCH_FIELD))
            or any(spec.schema_version == 2 for spec in attack_batch_conditions(program.event_condition))):
        return ()
    required = attack_pair_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(program.event_condition) != attack_pair_condition()
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or "intervening_condition" in program.coverage
            or not {"one_or_more_event_batch", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)):
        raise ValueError("The declared pair requires one untargeted grant, draw and combat watch")
    return required


def _attack_pair(source, context):
    condition = attack_pair_condition()["all"][1]
    members = qualified_attack_incarnations(source, condition, context)
    if (len(members) != 2 or "attack_transition" not in context or context.get("controller") != source.controller
            or type(context.get("attacker_count")) is not int
            or context["attacker_count"] != len(context[ATTACK_BATCH_CONTEXT])):
        raise ValueError("An attack pair requires two original members of the same declaration")
    return members


def resolving_attack_pair(host, item, actor):
    from types import SimpleNamespace

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not (required := attack_pair_program_dependencies(program))
            or not set(required) <= set(program.capability_dependencies)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or item.controller != actor or context.get("currently_resolving") is not True
            or context.get("event") != "creature.attacks"
            or ("copied_from_stack" not in context and actor != context.get("controller"))):
        raise ValueError("Attack pair lost its original resolving trigger")
    members = _attack_pair(SimpleNamespace(controller=context.get("controller")), context)
    attack = AttackTransitionEvent.from_dict(context["attack_transition"])
    if (attack.turn_sequence != host.state.turn_sequence
            or members != validate_declared_attack_counter_members(context.get(ATTACK_PAIR_MEMBERS))):
        raise ValueError("Attack pair disagrees with its original declaration")
    participants = {row.reference: row for row in attack.participants}
    return tuple(participants[ref] for ref, _ in members)


def declared_attack_counter_context(program, source, context):
    from .delayed_counter_shapes import PAIR_CAPABILITY

    if PAIR_CAPABILITY in getattr(program, "capability_dependencies", ()):
        attack_pair_program_dependencies(program)
        return {ATTACK_PAIR_MEMBERS: _attack_pair(source, context)}
    if len(program.effects) != 1 or not declared_attack_counter_effect_capabilities(program.effects[0]):
        return {}
    condition = declared_attack_counter_condition(program.event_condition)
    members = qualified_attack_incarnations(source, condition, context)
    if not members:
        raise ValueError("Declared attack counter trigger lost all matching declaration members")
    return {DECLARED_ATTACK_COUNTER_FIELD: members}


@dataclass(frozen=True, slots=True)
class DeclaredAttackGroups:
    """CR 508.3. A nonempty Commander transition has exactly one attacking seat."""

    event: AttackTransitionEvent | None
    by_recipient: tuple[tuple[AttackRecipient, tuple[AttackTransitionAssignment, ...]], ...] = field(init=False)

    def __post_init__(self):
        if self.event is not None and not isinstance(self.event, AttackTransitionEvent):
            raise AttackTransitionError("Attack groups require a completed transition")
        groups: dict[AttackRecipient, list[AttackTransitionAssignment]] = {}
        references, incarnations = {}, {}
        for assignment in self.assignments:
            _index_recipient(assignment.recipient, references, incarnations)
            groups.setdefault(assignment.recipient, []).append(assignment)
        object.__setattr__(self, "by_recipient", tuple(
            (recipient, tuple(group)) for recipient, group in groups.items()
        ))

    @property
    def assignments(self) -> tuple[AttackTransitionAssignment, ...]:
        return self.event.assignments if self.event is not None else ()

    @property
    def attacking_players(self) -> tuple[str, ...]:
        if self.event is not None and self.event.shared_combat is not None:
            return self.event.shared_combat.attacking
        return (self.event.active_player,) if self.event is not None else ()

    def members(self, recipient: AttackRecipient | None = None):
        if self.event is None:
            return
        participants = {participant.object_id: participant for participant in self.event.participants}
        for assignment in self.assignments:
            if recipient is not None and assignment.recipient != recipient:
                continue
            yield participants[assignment.attacker_object_id], assignment.recipient

    def attacks_with(
        self, player: str, recipient: AttackRecipient | None = None,
    ) -> tuple[AttackTransitionAssignment, ...]:
        if player not in self.attacking_players:
            return ()
        controllers = {row.object_id: row.controller for row in self.event.participants}
        return tuple(row for row in self.assignments
                     if controllers[row.attacker_object_id] == player
                     and (recipient is None or row.recipient == recipient))


def _index_recipient(recipient, references, incarnations):
    if recipient.kind is AttackRecipientKind.PLAYER:
        return
    if (references.setdefault(recipient.reference, recipient) != recipient
            or incarnations.setdefault(recipient.logical_object_id, recipient) != recipient):
        raise AttackTransitionError("An attacked permanent must retain one reference, incarnation and defender")


def attacks_current_monarch(recipient, monarch):
    """Attacking a permanent defended by the monarch is not attacking the player."""
    return (recipient.kind is AttackRecipientKind.PLAYER and type(monarch) is str
            and bool(monarch) and recipient.reference == monarch)


def declared_attack_groups(event: AttackTransitionEvent | DeclaredAttackGroups | None) -> DeclaredAttackGroups:
    """None denotes no declaration. Neither live attack edges nor observers add occurrences."""
    return event if isinstance(event, DeclaredAttackGroups) else DeclaredAttackGroups(event)


def seal_attack_declaration(event, characteristic_contexts):
    return tuple(FrozenMap({
        "reference": member.reference,
        "logical_object_id": member.logical_object_id,
        "controller": member.controller,
        "recipient_kind": recipient.kind.value,
        "recipient": recipient.reference,
        "recipient_logical_object_id": recipient.logical_object_id,
        "defending_player": recipient.defending_player,
        "characteristics": dict(characteristic_contexts[member.object_id]),
    }) for member, recipient in declared_attack_groups(event).members())


SOLE_PLAYER_ATTACK_FIELD = "controlled_sole_attacker_of_player"


def sole_player_attack_condition():
    return {"field": SOLE_PLAYER_ATTACK_FIELD, "op": "eq", "value": True}


def _sole_player_attack(context):
    """CR 508.3a. Use the complete declaration, including teammates' assignments."""
    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    groups = declared_attack_groups(transition)
    member = next(((attacker, recipient) for attacker, recipient in groups.members()
                   if attacker.reference == context.get("card")), None)
    if member is None:
        raise ValueError("The attack occurrence is absent from its declaration")
    attacker, recipient = member
    if (transition.transition_id != context.get("event_id")
            or attacker.controller != context.get("controller")
            or recipient.reference != context.get("defender")
            or recipient.defending_player != context.get("defending_player")
            or context.get("attacked_recipient_kind", recipient.kind.value) != recipient.kind.value):
        raise ValueError("The player attack lost its original assignment")
    if recipient.kind is not AttackRecipientKind.PLAYER or any(
        other.object_id != attacker.object_id for other, _ in groups.members(recipient)
    ):
        return None
    return attacker, recipient.reference


def sole_player_attack_recheck(host, context):
    """CR 603.4. Only the other creatures attacking that player are a live condition."""
    from ..event_counter_reference import EVENT_COUNTER_CONTEXT
    from .casting.public_conditions import current_creature_attacking_controller

    occurrence = _sole_player_attack(context)
    if occurrence is None or context.get("event") != "creature.attacks":
        raise ValueError("The intervening condition requires the original sole player attack")
    attacker, defender = occurrence
    if context.get(EVENT_COUNTER_CONTEXT) != {
        "reference": attacker.reference, "logical_object_id": attacker.logical_object_id,
    }:
        raise ValueError("The player attack lost its declared creature incarnation")
    return not current_creature_attacking_controller(
        host, defender, exclude_logical_object_id=attacker.logical_object_id,
    )


def direct_player_attack_facts(
    event: AttackTransitionEvent | DeclaredAttackGroups | None, initiative_holder: str | None,
) -> tuple[FrozenMap, ...]:
    groups = declared_attack_groups(event)
    if not groups.attacking_players:
        return ()
    counts = sorted((player, target.reference, count)
                    for player in groups.attacking_players
                    for target, _ in groups.by_recipient
                    if target.kind is AttackRecipientKind.PLAYER
                    and (count := len(groups.attacks_with(player, target))))
    return tuple(FrozenMap({
        "player": player, "defender": defender, "attacker_count": count,
        "defender_has_initiative": defender == initiative_holder,
    }) for player, defender, count in counts)


def _row_recipient(row):
    return AttackRecipient(
        AttackRecipientKind(row["recipient_kind"]), row["recipient"],
        row["defending_player"], row["recipient_logical_object_id"],
    )


def _sealed_rows(context):
    rows=context.get(ATTACK_BATCH_CONTEXT)
    if not isinstance(rows,(tuple,list)) or not rows:raise ValueError('Qualified attack batch requires sealed declaration facts')
    seen=set();identities=set();controllers=set()
    references, incarnations = {}, {}
    for row in rows:
        if not isinstance(row,Mapping) or set(row)!={'reference','logical_object_id','controller','recipient_kind','recipient','recipient_logical_object_id','defending_player','characteristics'}:
            raise ValueError('Malformed sealed attacker')
        if any(type(row[k]) is not str or not row[k] for k in ('reference','logical_object_id','controller','recipient','defending_player')):
            raise ValueError('Sealed attacker identities must be nonempty strings')
        if row['reference'] in seen:raise ValueError('A declared attacker occurs once')
        seen.add(row['reference'])
        if row['logical_object_id'] in identities:raise ValueError('An attacker incarnation occurs once')
        identities.add(row['logical_object_id']);controllers.add(row['controller'])
        _index_recipient(_row_recipient(row), references, incarnations)
        facts=row['characteristics']
        expected={'version',*ATTACK_FACT_COLLECTIONS,*ATTACK_FACT_BOOLEANS,*ATTACK_FACT_NUMBERS}
        if not isinstance(facts,Mapping) or set(facts)!={ATTACK_FACT_PREFIX+k for k in expected}:
            raise ValueError('Sealed attacker characteristic fields changed')
        if type(facts[ATTACK_FACT_PREFIX+'version']) is not int or facts[ATTACK_FACT_PREFIX+'version']!=1:raise ValueError('Unknown sealed attacker version')
        for name in ATTACK_FACT_COLLECTIONS:
            values=facts[ATTACK_FACT_PREFIX+name]
            if not isinstance(values,(tuple,list)) or any(type(v) is not str or not v for v in values) or len(values)!=len(set(values)):
                raise ValueError('Sealed attacker collections must be distinct strings')
        if any(type(facts[ATTACK_FACT_PREFIX+name]) is not bool for name in ATTACK_FACT_BOOLEANS):raise ValueError('Sealed attacker state must be boolean')
        if 'creature' not in facts[ATTACK_FACT_PREFIX+'types'] or not facts[ATTACK_FACT_PREFIX+'attacking']:
            raise ValueError('Sealed declaration members must be attacking creatures')
        for name in ATTACK_FACT_NUMBERS:
            value=facts[ATTACK_FACT_PREFIX+name]
            if value is not None and type(value) is not int or name=='total_counters' and (type(value) is not int or value<0):
                raise ValueError('Sealed attacker numeric facts changed')
        if len(facts[ATTACK_FACT_PREFIX+'counter_names'])>facts[ATTACK_FACT_PREFIX+'total_counters']:
            raise ValueError('Sealed counter kinds exceed the public total')
    if len(controllers) != 1 and "attack_transition" not in context:
        raise ValueError("Multiple controllers require a sealed team declaration")
    # Legacy standalone rows have no transition. When supplied it is authoritative
    # for every member, including those outside the current occurrence's group.
    if ("attack_transition" in context) != ("event_id" in context):
        raise ValueError("Attack occurrence lost its transition or event identity")
    groups = None
    if "attack_transition" in context:
        event = AttackTransitionEvent.from_dict(context["attack_transition"])
        if context["event_id"] != event.transition_id:
            raise ValueError("Attack occurrence belongs to a different declaration")
        groups = declared_attack_groups(event)
        expected = tuple((p.reference, p.logical_object_id, p.controller, recipient)
                         for p, recipient in groups.members())
        actual = tuple((r["reference"], r["logical_object_id"], r["controller"], _row_recipient(r))
                       for r in rows)
        if actual != expected:
            raise ValueError("Sealed attack rows disagree with the original declaration")
    return rows, groups


def _row_matches(source,spec,row):
    if row['controller']!=source.controller or spec.exclude_source and row['reference']==source.ref:return False
    f={k.removeprefix(ATTACK_FACT_PREFIX):v for k,v in row['characteristics'].items()}
    state={name:f[name] for name in ATTACK_FACT_BOOLEANS-{'monstrous'}}
    candidate=ObjectQueryResult(row['logical_object_id'],row['reference'],'Declared attacker',row['controller'],row['controller'],'battlefield',
        types=tuple(f['types']),subtypes=tuple(f['subtypes']),supertypes=tuple(f['supertypes']),colors=tuple(f['colors']),keywords=tuple(f['keywords']),
        counters={name:1 for name in f['counter_names']},effective_power=f['power'],effective_toughness=f['toughness'],
        monstrous_value=1 if f['monstrous'] else None,logical_object_id=row['logical_object_id'],**state)
    query=spec.query
    if query.state_predicate is not None and query.state_predicate.minimum_total_counter_count is not None:
        if f['total_counters']<query.state_predicate.minimum_total_counter_count:return False
        state=query.state_predicate
        remaining=(state.entered_this_turn or state.counter_name is not None or any(getattr(state,name) is not None
            for name in ('tapped','attacking','blocking','enchanted','equipped','modified','monstrous')))
        query=replace(query,state_predicate=replace(state,minimum_total_counter_count=None) if remaining else None)
    return object_matches_query(candidate,query)


def _attack_occurrence(spec, context):
    rows, groups = _sealed_rows(context)
    occurrence = next((row for row in rows if row["reference"] == context.get("card")), None)
    if occurrence is None:
        raise ValueError("Attack occurrence is absent from its sealed declaration")
    recipient = _row_recipient(occurrence)
    required = {
        "controller": occurrence["controller"],
        "defending_player": recipient.defending_player,
        "attacked_recipient_logical_object_id": recipient.logical_object_id,
        "attacked_recipient_kind": recipient.kind.value,
        "defender": recipient.reference,
    }
    if any(context.get(key, value) != value for key, value in required.items()):
        raise ValueError("Attack occurrence differs from its sealed declaration")
    if isinstance(spec, AttackedPermanentSpec):
        if (groups is None or context.get("event", "creature.attacks") != "creature.attacks"
                or not {"controller", "defending_player"} <= context.keys()):
            raise ValueError("An attacked source requires its completed attack transition")
        allowed = (spec.kind,)
    elif spec.grouping == "declaration":
        return rows, occurrence, recipient
    else:
        allowed = {
            "player": (AttackRecipientKind.PLAYER,),
            "player_or_planeswalker": (AttackRecipientKind.PLAYER, AttackRecipientKind.PLANESWALKER),
            "opponent_or_their_planeswalker": (AttackRecipientKind.PLAYER, AttackRecipientKind.PLANESWALKER),
        }[spec.grouping]
    if not {"attacked_recipient_kind", "defender"} <= context.keys():
        raise ValueError("Grouped attack lost its recipient")
    if recipient.kind not in allowed:
        return (), occurrence, None
    if groups is None:
        # Historical standalone snapshots have no transition to index.
        selected = tuple(row for row in rows if _row_recipient(row) == recipient)
    else:
        by_reference = {row["reference"]: row for row in rows}
        selected = tuple(by_reference[member.reference] for member, _ in groups.members(recipient))
    return selected, occurrence, recipient


def _qualified_attack_matching_rows(source, condition, context):
    spec = QualifiedAttackBatchSpec.from_dict(condition["attack_batch"])
    rows, occurrence, recipient = _attack_occurrence(spec, context)
    if spec.grouping == "opponent_or_their_planeswalker":
        if occurrence["defending_player"] == source.controller:
            return
        from types import SimpleNamespace
        source = SimpleNamespace(controller=occurrence["controller"], ref=getattr(source, "ref", None))
    if recipient is None or not _row_matches(source, spec, occurrence):
        return
    for row in rows:
        if _row_matches(source, spec, row):
            yield row


def qualified_attack_match_count(source, condition, context):
    return sum(1 for _ in _qualified_attack_matching_rows(source, condition, context))


def qualified_attack_incarnations(source, condition, context):
    """Retain the same declaration membership used to qualify the trigger."""
    return tuple((row['reference'], row['logical_object_id'])
                 for row in _qualified_attack_matching_rows(source, condition, context))


def validate_declared_attack_counter_members(members):
    if not isinstance(members, (tuple, list)) or not members:
        raise ValueError("Attack counters require sealed declaration members")
    references = set()
    incarnations = set()
    normal = []
    for pair in members:
        if (not isinstance(pair, (tuple, list)) or len(pair) != 2
                or any(type(term) is not str or not term for term in pair)):
            raise ValueError("Attack counter member identity is malformed")
        reference, logical = pair
        if reference in references or logical in incarnations:
            raise ValueError("An attack counter member must occur only once")
        references.add(reference)
        incarnations.add(logical)
        normal.append((reference, logical))
    return tuple(normal)


def current_declared_attack_counter_recipients(members, find_public_object):
    """Resolve only original attacking incarnations which remain available."""
    selected = []
    for reference, logical in validate_declared_attack_counter_members(members):
        current = find_public_object(reference)
        if (current is not None and current.zone == "battlefield"
                and not current.phased_out and current.logical_object_id == logical):
            if current.ref != reference:
                raise ValueError("The attack counter binding disagrees with the original reference")
            selected.append(current)
    return tuple(selected)


def attack_batch_aggregation_scope(program, context):
    spec = AttackedPermanentSpec.subscription(program.event_condition)
    if spec is None:
        specs = attack_batch_conditions(program.event_condition)
        if not specs or specs[0].grouping == "declaration":
            return {}
        spec, = specs
    elif not spec.grouped:
        raise ValueError("An individual creature attack cannot be coalesced")
    _, _, recipient = _attack_occurrence(spec, context)
    if recipient is None:
        raise ValueError("Grouped attack recipient is outside the subscription")
    return {
        "attacked_recipient_kind": recipient.kind.value,
        "attacked_recipient": recipient.reference,
        "attacked_recipient_logical_object_id": recipient.logical_object_id,
    }


def declared_attack_power_total(context, *, source_object_id, source_logical_object_id, controller):
    """Read the signed power sum of the original declaration, across all defenders."""
    event = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    participants = {row.object_id: row for row in event.participants}
    source = participants.get(source_object_id)
    assignment = next((row for row in event.assignments if row.attacker_object_id == source_object_id), None)
    if (
        context.get("event_id") != event.transition_id
        or context.get("controller") != controller
        or source is None
        or source.controller != controller
        or source.logical_object_id != source_logical_object_id
        or source.reference != context.get("card")
        or assignment is None
        or assignment.recipient.reference != context.get("defender")
        or assignment.recipient.defending_player != context.get("defending_player")
        or assignment.recipient.kind.value != context.get("attacked_recipient_kind")
    ):
        raise ValueError("Declared attack power lost the source's original declaration")

    powers = tuple(participants[row.attacker_object_id].power for row in event.assignments)
    if any(power is None for power in powers):
        raise ValueError("Declared attack power requires resolved power for each attacker")
    return sum(powers)


def attack_declaration_condition_actual(host, condition, *, source, context):
    from ..qualified_attack_model import (
        ATTACK_FACT_EQUAL_POWER_TOUGHNESS,
        declared_attacker_has_equal_power_and_toughness,
    )
    from .attacked_player_life import (
        ATTACKED_PLAYER_LIFE_FIELD,
        MOST_LIFE_ATTACK_FIELD,
        attacked_player_life_holds,
        source_attacks_player_with_most_life,
    )
    from .qualified_attacks import FIRST_SOURCE_ATTACK_FIELD, first_source_declared_attack_holds
    from ..extra_combat_model import FIRST_COMBAT_PHASE_FIELD, first_combat_phase_holds

    field = condition.get("field")
    if spec := AttackedPermanentSpec.from_condition(condition):
        members, _, recipient = _attack_occurrence(spec, context)
        return True, recipient is not None and bool(members) and (
            recipient.reference == source.ref
            and recipient.logical_object_id == source.logical_object_id
        )
    if field == FIRST_COMBAT_PHASE_FIELD:
        from ..native_rules import native
        native_first_equipped_combat_condition_closed = native.native_first_equipped_combat_condition_closed

        if not native_first_equipped_combat_condition_closed(thaw_value(condition), True):
            raise ValueError("First-combat Equipment requires the exact combat ordinal condition")
        return True, first_combat_phase_holds(host.state)
    from .declared_attack_stats import HIGHER_LIFE_FIELD, higher_life_attack

    if field == HIGHER_LIFE_FIELD:
        return True, higher_life_attack(host, condition, source, context)
    if field == ATTACKED_PLAYER_LIFE_FIELD:
        return True, attacked_player_life_holds(
            host, context, source_object_id=source.object_id, controller=source.controller,
        )
    if field == MOST_LIFE_ATTACK_FIELD:
        return True, source_attacks_player_with_most_life(
            host, context, source_object_id=source.object_id,
        )
    if field == FIRST_SOURCE_ATTACK_FIELD:
        return True, first_source_declared_attack_holds(host, condition, context, source)
    if field == ATTACK_FACT_EQUAL_POWER_TOUGHNESS:
        return True, declared_attacker_has_equal_power_and_toughness(context)
    if field == ATTACK_BATCH_CONDITION:
        spec, = attack_batch_conditions(condition)
        if spec.schema_version == 2 and "attack_transition" not in context:
            raise ValueError("Exact attack counts require a completed declaration")
        return True, qualified_attack_match_count(source, condition, context)
    if field == SOLE_PLAYER_ATTACK_FIELD:
        if condition != sole_player_attack_condition() or condition["value"] is not True:
            raise ValueError("A sole player attack needs its closed declaration condition")
        return True, context.get("controller") == source.controller and _sole_player_attack(context) is not None
    from . import source_attack_legendary_coattacker

    if field in (source_attack_legendary_coattacker.EQUIPPED_FIELD, source_attack_legendary_coattacker.SOURCE_FIELD):
        return True, source_attack_legendary_coattacker.declared_holds(host, source, condition, context)
    if field == source_attack_legendary_coattacker.FIELD:
        return True, source_attack_legendary_coattacker.holds(source, condition, context)
    from .source_commander_attack import (
        FIELD as SOURCE_COMMANDER_ATTACK_FIELD, SOLO_FIELD,
        controlled_commander_attacks_alone, source_commander_attack_holds,
    )

    if field == SOLO_FIELD:
        return True, controlled_commander_attacks_alone(host, source, condition, context)

    if field == SOURCE_COMMANDER_ATTACK_FIELD:
        return True, source_commander_attack_holds(host, source, condition, context)
    if field == DECLARED_ATTACK_POWER_FIELD:
        return True, declared_attack_power_total(
            context, source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id, controller=source.controller,
        )
    return False, None


def _declared_attack_power_minimum(condition):
    condition = thaw_value(condition)
    try:
        minimum = condition["all"][1]["value"]
    except (TypeError, IndexError, KeyError) as exc:
        raise ValueError("Declared attack power requires its closed source condition") from exc
    if condition != declared_attack_power_condition(minimum):
        raise ValueError("Declared attack power requires its closed source condition")
    return minimum


def declared_attack_power_recheck(program, context, *, source_object_id, controller):
    minimum = _declared_attack_power_minimum(program.event_condition)
    return declared_attack_power_total(
        context, source_object_id=source_object_id,
        source_logical_object_id=context.get("source_logical_object_id"), controller=controller,
    ) >= minimum


def _mentions_declared_attack_power(value):
    if isinstance(value, Mapping):
        return value.get("field") == DECLARED_ATTACK_POWER_FIELD or any(
            _mentions_declared_attack_power(child) for child in value.values()
        )
    return isinstance(value, (list, tuple)) and any(_mentions_declared_attack_power(child) for child in value)


def _mentions_declared_attack_counter_group(value):
    if isinstance(value, Mapping):
        return (DECLARED_ATTACK_COUNTER_FIELD in value or value.get("kind") == "declared_attack_group"
                or any(_mentions_declared_attack_counter_group(child) for child in value.values()))
    if isinstance(value, (list, tuple)):
        return any(_mentions_declared_attack_counter_group(child) for child in value)
    return type(value) is str and value == DECLARED_ATTACK_COUNTER_REFERENCE


def _optional_attack_batch_strike_dependencies(program):
    from ..attack_batch_model import OPTIONAL_ATTACK_BATCH_STRIKE_CAPABILITY, OPTIONAL_ATTACK_BATCH_STRIKE_COVERAGE
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .fixed_effect_clause_shapes import fixed_optional_effect_node_capabilities

    if (OPTIONAL_ATTACK_BATCH_STRIKE_CAPABILITY not in program.capability_dependencies
            and OPTIONAL_ATTACK_BATCH_STRIKE_COVERAGE not in program.coverage):
        return ()
    effect = {
        "op": "offer_optional_effect", "player": "$controller",
        "effects": [{"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Double Strike"}],
    }
    target = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
              "combat_state": "attacking", "count": 1}
    if (program.event != "creature.attacks" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or len(program.effects) != 1
            or FrozenMap(program.effects[0]) != FrozenMap(effect) or program.target_schema is None
            or type(program.target_schema.get("count")) is not int or FrozenMap(program.target_schema) != FrozenMap(target)
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch",
                    OPTIONAL_ATTACK_BATCH_STRIKE_COVERAGE}.issubset(program.coverage)):
        raise ValueError("The optional attacking creature result needs its original coalesced declaration and current target")
    required = fixed_optional_effect_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=("fixed-optional-effect-choice", "cr-611-continuous-effects", "cr-115-targets", "double-strike"),
    )
    if not required:
        raise ValueError("The optional result lost its typed target and double strike authority")
    return (OPTIONAL_ATTACK_BATCH_STRIKE_CAPABILITY, *required)


def recheck_equipped_first_combat_phase(host, program, context):
    from ..attack_transition_model import AttackTransitionEvent
    from ..extra_combat_model import equipped_first_combat_program_dependencies, first_combat_phase_holds

    equipped_first_combat_program_dependencies(program)
    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    if context.get("event") != "creature.attacks" or context.get("event_id") != transition.transition_id:
        raise ValueError("First-combat Equipment lost its original declaration")
    return (transition.turn_sequence == host.state.turn_sequence
            and transition.active_player == host.state.active_player and first_combat_phase_holds(host.state))


def _attacked_permanent_runtime_dependencies(program):
    spec = AttackedPermanentSpec.subscription(program.event_condition)
    if spec is None and ATTACKED_PERMANENT_CAPABILITY not in getattr(program, "capability_dependencies", ()):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    draw = {"op": "draw", "player": "$controller", "count": 1, "private": True}
    if (spec is None or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or ("one_or_more_event_batch" in program.coverage) != spec.grouped
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or "intervening_condition" in program.coverage or program.trigger_limit is not None
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or len(program.effects) != 1 or program.effects[0] != draw
            or type(program.effects[0]["count"]) is not int or program.effects[0]["private"] is not True):
        raise ValueError("An attacked source requires its original multiplicity and fixed draw")
    return (ATTACKED_PERMANENT_CAPABILITY, "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.draw.library_to_hand")


def _attached_player_attack_runtime_dependencies(program, condition, effects, target, cost, handlers):
    from .effect_shape_walkers import contains_nested_key

    attached_player = direct_player_attack_condition(ATTACHED_PLAYER_ATTACK_VARIANT)
    if condition == attached_player:
        from ..attached_defender import is_attacker_choice
        from ..target_controller_information import is_occurrence_controller_reference

        if is_attacker_choice(program):
            return (DIRECT_PLAYER_ATTACK_CAPABILITY, "permanent.tap_state.optional_choice",
                    "attachment.reference.current_or_lki")
        if (program.event == "creature.attacks" and program.active_zone == "battlefield"
                and target is None and cost is None and not handlers and len(effects) == 1):
            effect, = effects
            if (effect == {"op": "place_counters", "card": "$event.counter_object", "counter": "+1/+1",
                           "amount": 1, "source": "$source"} and type(effect["amount"]) is int
                    or is_occurrence_controller_reference(effect.get("player")) and effect.get("op") == "life"
                    and type(effect.get("delta")) is int and effect["delta"] == 1):
                return ("trigger.event.normalized_public_action", "attachment.reference.current_or_lki")
    if attacker_offer_closed(effects):
        if ((program.event, program.active_zone, condition) != (DIRECT_PLAYER_ATTACK_EVENT, "battlefield", attached_player)
                or target is not None or cost is not None or handlers):
            raise ValueError("The optional token requires a direct attack on the enchanted player")
        return ATTACKER_OFFER_DEPS
    if (condition == attached_player or contains_nested_key((effects, target, cost, handlers), ATTACKING_OPPONENT_TOKEN_FIELD)
            or ATTACKING_OPPONENT_TOKEN_CAPABILITY in getattr(program, "capability_dependencies", ())):
        if ((program.event, program.active_zone, condition) != (DIRECT_PLAYER_ATTACK_EVENT, "battlefield", attached_player)
                or target is not None or cost is not None or handlers
                or not attacking_opponent_token_effects_are_closed(effects)):
            raise ValueError("Attached-player attack creation requires the original two untargeted instructions")
        return (DIRECT_PLAYER_ATTACK_CAPABILITY, ATTACKING_OPPONENT_TOKEN_CAPABILITY)
    return None


def _direct_player_attack_event_dependencies(program, condition):
    from .faction_trigger_model import faction_condition
    from .faction_trigger_shapes import faction_branch_for_program
    from .karazikar_attacks import runtime_dependencies as paired_attack_dependencies

    if required := paired_attack_dependencies(program):
        return required
    if thaw_value(condition) == faction_condition("Enclave"):
        faction_branch_for_program(program)
        return (DIRECT_PLAYER_ATTACK_CAPABILITY,)
    for variant in DIRECT_PLAYER_ATTACK_VARIANTS:
        if (program.event == DIRECT_PLAYER_ATTACK_EVENT and program.active_zone == "battlefield"
                and condition == direct_player_attack_condition(variant)):
            return ((DIRECT_PLAYER_ATTACK_CAPABILITY, TAKE_INITIATIVE_CAPABILITY)
                    if variant == "controller_attacks_initiative_holder" else (DIRECT_PLAYER_ATTACK_CAPABILITY,))
    raise ValueError("Direct player attack requires a closed battlefield subscription")


def qualified_attack_batch_runtime_dependencies(program):
    from .attack_event_results import player_attack_mode_dependencies
    from .defended_attack_draw import attack_aura_dependencies

    if required := attack_aura_dependencies(program):
        return required

    from .delayed_counter_shapes import monarch_attack_dependencies

    if required := monarch_attack_dependencies(program):
        return required
    if required := attack_pair_program_dependencies(program):
        return required
    if required := player_attack_mode_dependencies(program):
        return required
    if required := _attacked_permanent_runtime_dependencies(program):
        return required
    from .source_attack_legendary_coattacker import runtime_dependencies as legendary_coattacker_dependencies

    if required := legendary_coattacker_dependencies(program):
        return required
    from ..extra_combat_model import equipped_first_combat_program_dependencies
    from .modified_attack_extra_combat import modified_attack_extra_combat_program_dependencies

    if modified := modified_attack_extra_combat_program_dependencies(program):
        return modified
    if equipped_first := equipped_first_combat_program_dependencies(program):
        return equipped_first
    from .source_commander_attack import (
        controlled_commander_solo_runtime_dependencies, source_commander_attack_runtime_dependencies,
    )

    if required := controlled_commander_solo_runtime_dependencies(program):
        return required
    if required := source_commander_attack_runtime_dependencies(program):
        return required
    from .source_counter_attacking_tokens import source_counter_attacking_tokens_program_dependencies

    if required := source_counter_attacking_tokens_program_dependencies(program):
        return required
    from .event_subscriptions import (
        EVENT_SUBSCRIPTIONS_FIELD, FixedEventSubscriptionSet, opponent_attack_draw_cast_runtime_dependencies,
    )
    from .per_opponent_attacking_tokens import declared_defender_token_program_dependencies

    if required := declared_defender_token_program_dependencies(program):
        return required
    from .attacker_declared_defender_token import program_dependencies as attacker_declared_defender_token_dependencies

    if required := attacker_declared_defender_token_dependencies(program):
        return required
    if optional_strike := _optional_attack_batch_strike_dependencies(program):
        return optional_strike
    condition = program.event_condition
    effects = getattr(program, "effects", ())
    target = getattr(program, "target_schema", None)
    cost = getattr(program, "cost_schema", None)
    handlers = getattr(program, "handlers", ())
    from .attack_discard import dependencies as attack_discard_dependencies
    if required := attack_discard_dependencies(program):
        return required
    from .attack_sacrifice_combat_mana import dependencies as attack_sac_mana_dependencies
    if required := attack_sac_mana_dependencies(program):
        return required
    if required := _attacking_opponent_draw_program_dependencies(program):
        return required
    from .attacking_opponent_untap import untap_program_dependencies

    if required := untap_program_dependencies(program):
        return required
    if required := _attached_player_attack_runtime_dependencies(program, condition, effects, target, cost, handlers):
        return required
    if isinstance(condition, Mapping) and EVENT_SUBSCRIPTIONS_FIELD in condition:
        subscriptions = FixedEventSubscriptionSet.from_condition(condition)
        if subscriptions is not None and any(
            child.event.removesuffix(".self") == DIRECT_PLAYER_ATTACK_EVENT for child in subscriptions.subscriptions
        ):
            if required := opponent_attack_draw_cast_runtime_dependencies(program, subscriptions):
                return required
            raise ValueError("Direct player attack requires one closed event subscription")
    if program.event.removesuffix(".self") == DIRECT_PLAYER_ATTACK_EVENT:
        return _direct_player_attack_event_dependencies(program, condition)
    specs=attack_batch_conditions(condition)
    if specs and (program.event!='creature.attacks' or 'one_or_more_event_batch' not in program.coverage):
        raise ValueError('Qualified attack batches require declared-attack coalescing')
    if DECLARED_ATTACK_POWER_COVERAGE in program.coverage or _mentions_declared_attack_power(program.event_condition):
        if (
            program.event != "creature.attacks" or program.active_zone != "battlefield"
            or not {"intervening_condition", DECLARED_ATTACK_POWER_COVERAGE} <= set(program.coverage)
            or "one_or_more_event_batch" in program.coverage
        ):
            raise ValueError("Declared attack power requires one source attack with a resolution recheck")
        _declared_attack_power_minimum(program.event_condition)
        return (DECLARED_ATTACK_POWER_CAPABILITY,)
    from .declared_attack_stats import program_dependencies as declared_attack_stats_dependencies

    if required := declared_attack_stats_dependencies(program):
        return required
    if specs and specs[0].grouping == "opponent_or_their_planeswalker":
        raise ValueError("Opponent recipient groups require a sealed declared attack grant")
    extras = (target, cost, handlers)
    if _mentions_declared_attack_counter_group(extras):
        raise ValueError("Declared attack counters belong only to the original effect")
    declared = DECLARED_ATTACK_COUNTER_CAPABILITY in getattr(program, "capability_dependencies", ())
    if declared or _mentions_declared_attack_counter_group(effects):
        required = declared_attack_counter_effect_capabilities(effects[0]) if len(effects) == 1 else ()
        if (not required or program.active_zone != "battlefield" or program.event != "creature.attacks"
                or "one_or_more_event_batch" not in program.coverage
                or extras[0] is not None or extras[1] is not None or extras[2]):
            raise ValueError("Declared attack counters need one complete untargeted attack result")
        declared_attack_counter_condition(program.event_condition)
        return (QUALIFIED_ATTACK_BATCH_CAPABILITY, *required)
    return (QUALIFIED_ATTACK_BATCH_CAPABILITY,) if specs else ()
