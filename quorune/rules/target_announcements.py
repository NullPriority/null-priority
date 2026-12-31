from __future__ import annotations
from .rdup_5_common import is_closed_native_program

"""Public target occurrences sealed by authoritative stack target commits."""

from dataclasses import dataclass
from typing import Any, Mapping
from ..native_rules import native
native_protected_target_condition = native.native_protected_target_condition
native_protected_target_occurrence = native.native_protected_target_occurrence
from ..selection.target_query import target_identity_matches_snapshot


TARGET_ANNOUNCEMENT_CAPABILITY = 'trigger.event.normalized_target_announcement'
TARGET_ANNOUNCEMENT_EVENT = 'object.became_target'
PROTECTED_TARGET_ANNOUNCEMENT_EVENT = 'object.became_player_or_permanent_target.v1'
PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY = 'trigger.event.controller_or_controlled_permanent_target'
_PROTECTED_COPIED_KINDS = {'activated_ability_copy', 'triggered_ability_copy'}
protected_target_announcement_condition = native_protected_target_condition
TARGET_ANNOUNCING_PLAYER_DAMAGE_CAPABILITY = "trigger.targeted_controlled_dragon_damage_announcing_player"
TARGET_ANNOUNCING_PLAYER_DAMAGE_FIELD = "damage_target_announcing_player"
TARGET_ANNOUNCING_PLAYER_DAMAGE_DEPENDENCIES = (
    TARGET_ANNOUNCING_PLAYER_DAMAGE_CAPABILITY, TARGET_ANNOUNCEMENT_CAPABILITY,
    "trigger.effect.fixed_event", "trigger.placement.apnap", "damage.amount.positive",
    "damage.result.player_life", "damage.source.stack_current_or_lki",
)
SOURCE_ATTACK_OR_SPELL_TARGET_VARIANT = 'source_attacks_or_spell_target'
SOURCE_ATTACK_OR_SPELL_TARGET_TEMPLATE = 'fixed-counter-source-attack-or-spell-target-v1'
SOURCE_ATTACK_OR_SPELL_TARGET_CAPABILITIES = (
    'trigger.event.normalized_public_action', TARGET_ANNOUNCEMENT_CAPABILITY,
    'trigger.subscription.fixed_multi_event',
)


ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_CAPABILITY = "trigger.combat.attack_or_opponent_spell_target_modal"
ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_TEMPLATE = "attack-or-opponent-spell-target-modal-v1"


def source_targeted_by_spell_condition():
    return {'all': [
        {'field': 'card', 'op': 'eq', 'value': '$source.ref'},
        {'field': 'stack_kind', 'op': 'in', 'value': ['spell', 'spell_copy']},
    ]}


def controlled_dragon_opponent_target_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "subtypes", "op": "contains_any", "value": ["dragon"]},
        {"field": "stack_controller", "op": "ne", "value": "$source.controller"},
    ]}


ANNOUNCING_CONTROLLER_DESTROY_CAPABILITY = "trigger.becomes_target.opponent_destroy_nonland_permanent"
ANNOUNCING_CONTROLLER_DESTROY_TEMPLATE = "opposing-announcement-controller-nonland-destroy-v1"


def source_opponent_announcement_condition():
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "stack_controller", "op": "ne", "value": "$source.controller"},
    ]}


def announcing_controller_destroy_result():
    from ..compiler.direct_target import DirectPermanentTargetSpec

    spec = DirectPermanentTargetSpec(types_none=("land",), controller_seat="$context.stack_controller")
    return {"op": "destroy", "card": "$target.0"}, spec.to_target_schema()


def announcing_controller_destroy_dependencies():
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    _, schema = announcing_controller_destroy_result()
    return (ANNOUNCING_CONTROLLER_DESTROY_CAPABILITY, TARGET_ANNOUNCEMENT_CAPABILITY,
            "trigger.effect.fixed_event", "trigger.placement.apnap", "permanent.destroy.effect",
            "target.revalidate_resolution", *direct_target_predicate_capabilities(schema))


def announcing_controller_destroy_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    schema = getattr(program, "target_schema", None) or {}
    if (ANNOUNCING_CONTROLLER_DESTROY_CAPABILITY not in program.capability_dependencies
            and (getattr(program, "provenance", None) or {}).get("template_id") != ANNOUNCING_CONTROLLER_DESTROY_TEMPLATE
            and "$context.stack_controller" not in (schema.get("controller_seat"), schema.get("owner_seat"))):
        return ()
    effect, expected = announcing_controller_destroy_result()
    if ((program.event, program.active_zone) != (TARGET_ANNOUNCEMENT_EVENT, "battlefield")
            or thaw_value(program.event_condition) != source_opponent_announcement_condition()
            or stable_json(thaw_value(schema)) != stable_json(expected)
            or thaw_value(program.effects) != [effect] or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or program.destination is not None
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "destroy", "cr-115-targets",
                    "trigger-event-normalized-target-announcement"}.issubset(program.coverage)):
        raise ValueError("Nonland destruction requires the exact opposing source target occurrence")
    return announcing_controller_destroy_dependencies()


def is_closed_announcing_controller_destroy(program):
    return is_closed_native_program(announcing_controller_destroy_program_dependencies, program)


def target_announcing_player_damage_effect():
    return {"op": "damage", "target": "$context.stack_controller", "source": "$source", "amount": 3,
            TARGET_ANNOUNCING_PLAYER_DAMAGE_FIELD: 1}


def target_announcing_player_damage_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap
    from .effect_shape_walkers import nested_effects

    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if TARGET_ANNOUNCING_PLAYER_DAMAGE_FIELD in effect)
    if not marked and TARGET_ANNOUNCING_PLAYER_DAMAGE_CAPABILITY not in program.capability_dependencies:
        return ()
    if (len(marked) != 1 or marked != tuple(program.effects)
            or type(marked[0][TARGET_ANNOUNCING_PLAYER_DAMAGE_FIELD]) is not int
            or type(marked[0].get("amount")) is not int
            or FrozenMap(marked[0]) != FrozenMap(target_announcing_player_damage_effect())
            or (program.event, program.active_zone) != (TARGET_ANNOUNCEMENT_EVENT, "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(controlled_dragon_opponent_target_condition())
            or program.cost_schema is not None or program.target_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Announcing-player damage needs the original nontargeted controlled Dragon trigger")
    return TARGET_ANNOUNCING_PLAYER_DAMAGE_DEPENDENCIES


def is_closed_target_announcing_player_damage(program):
    return is_closed_native_program(target_announcing_player_damage_dependencies, program)


def source_attack_or_spell_target_condition():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    return fixed_event_subscription_condition((
        FixedEventSubscription('creature.attacks', {'field': 'card', 'op': 'eq', 'value': '$source.ref'}),
        FixedEventSubscription(TARGET_ANNOUNCEMENT_EVENT, source_targeted_by_spell_condition()),
    ))


def attack_or_opponent_spell_target_modal_condition():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    target = source_targeted_by_spell_condition()
    target["all"].append({"field": "stack_controller", "op": "ne", "value": "$source.controller"})
    return fixed_event_subscription_condition((
        FixedEventSubscription("creature.attacks", {"field": "card", "op": "eq", "value": "$source.ref"}),
        FixedEventSubscription(TARGET_ANNOUNCEMENT_EVENT, target),
    ))


def attack_or_opponent_spell_target_modal_schema():
    from ..fixed_top_exile import CHOSEN_IMPULSE_MECHANIC, CHOSEN_IMPULSE_SCOPE, FIXED_TOP_EXILE_OPERATION
    from ..impulse_access_model import ImpulseAccessDuration

    return {"mode_count": 1, "min_modes": 1, "max_modes": 1, "modes": {
        "mode_1": {"groups": [], "effects": [{"op": "damage_each_opponent", "source": "$source", "amount": 3}],
                   "mechanics": ["cr-120-damage"]},
        "mode_2": {"groups": [], "effects": [{"op": FIXED_TOP_EXILE_OPERATION, "schema_version": 2,
                   "player": "$controller", "scope": CHOSEN_IMPULSE_SCOPE, "count": 2,
                   "duration": ImpulseAccessDuration.END_OF_NEXT_TURN.value}],
                   "mechanics": [CHOSEN_IMPULSE_MECHANIC]},
    }}


def attack_or_opponent_spell_target_modal_dependencies():
    from .modal_node_capabilities import modal_schema_runtime_dependencies

    return tuple(sorted({ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_CAPABILITY, "trigger.effect.fixed_event",
                         "trigger.placement.apnap", *SOURCE_ATTACK_OR_SPELL_TARGET_CAPABILITIES,
                         *modal_schema_runtime_dependencies(attack_or_opponent_spell_target_modal_schema())}))


def source_attack_or_spell_target_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap
    from .token_creation_capability_shapes import _fixed_token_effect_closure

    schema, condition = program.target_schema, program.event_condition
    if (ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_CAPABILITY in program.capability_dependencies
            or program.provenance.get("template_id") == ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_TEMPLATE
            or (program.event == "creature.attacks" and schema is not None
                and FrozenMap(condition or {}) == FrozenMap(attack_or_opponent_spell_target_modal_condition()))):
        if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or FrozenMap(condition or {}) != FrozenMap(attack_or_opponent_spell_target_modal_condition())
                or FrozenMap(schema or {}) != FrozenMap(attack_or_opponent_spell_target_modal_schema())
                or program.effects or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
                or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription"} <= set(program.coverage)):
            raise ValueError("Source attack and opponent spell modes require both original subscriptions and results")
        return attack_or_opponent_spell_target_modal_dependencies()

    template = SOURCE_ATTACK_OR_SPELL_TARGET_TEMPLATE.replace('fixed-counter-', 'fixed-typed-effect-', 1)
    marked = template in str(program.provenance.get('template_id') or '').split('+')
    condition = program.event_condition or {}
    if not marked and (program.event != 'creature.attacks' or 'event_subscriptions' not in condition):
        return ()
    matched = FrozenMap(condition) == FrozenMap(source_attack_or_spell_target_condition())
    if not marked and not matched:
        return ()
    if (not matched or (program.event, program.active_zone) != ('creature.attacks', 'battlefield')
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, 'fixed_multi_event_subscription'} <= set(program.coverage)
            or len(program.effects) != 1 or program.effects[0].get('op') != 'create_token'):
        raise ValueError('Fixed token creation requires the complete source attack and spell-target subscriptions')
    token = _fixed_token_effect_closure(program.effects[0])
    if token is None:
        raise ValueError('Source attack and spell-target subscriptions require one fixed token definition')
    return (*SOURCE_ATTACK_OR_SPELL_TARGET_CAPABILITIES, *token[0])


@dataclass(frozen=True, slots=True)
class TargetAnnouncement:
    stack_ref: str
    stack_controller: str
    stack_kind: str
    target_ref: str
    target_controller: str
    target_logical_object_id: str
    types: tuple[str, ...]

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (
            self.stack_ref, self.stack_controller, self.stack_kind, self.target_ref,
            self.target_controller, self.target_logical_object_id,
        )) or self.stack_kind not in {'spell', 'spell_copy', 'activated_ability', 'triggered_ability', *_PROTECTED_COPIED_KINDS}:
            raise ValueError('Target announcement requires a closed stack and target identity')

    def to_context(self) -> dict[str, Any]:
        return {
            'schema_version': 1, 'stack': self.stack_ref,
            'stack_controller': self.stack_controller, 'stack_kind': self.stack_kind,
            'card': self.target_ref, 'controller': self.target_controller,
            'card_object_identity': self.target_logical_object_id, 'types': list(self.types),
        }


def _dispatch_protected_target_occurrence(host, item, ref, snapshot, card, trigger_batch, sources, seen_controllers=None):
    if (snapshot.get('category') == 'player' and snapshot.get('controller') == ref
            and snapshot.get('ref') == ref and ref in host.active_seats):
        controller, logical = ref, None
    elif (card is not None and snapshot.get('category') == 'permanent'
            and snapshot.get('ref') == ref and snapshot.get('object_id') == card.object_id
            and type(snapshot.get('zone_change_counter')) is int):
        controller, logical = card.controller, card.logical_object_id
    else:
        return
    if seen_controllers is not None:
        if controller in seen_controllers:
            return
        seen_controllers.add(controller)
    occurrence = native_protected_target_occurrence(
        item.ref, item.stack_id, item.controller, item.kind, ref, controller, logical,
    )
    if occurrence is not None:
        host._dispatch_semantic_event(
            PROTECTED_TARGET_ANNOUNCEMENT_EVENT, occurrence, trigger_batch=trigger_batch, **sources,
        )


def dispatch_target_announcements(
    host: Any, item: Any, *, previous_targets: tuple[str, ...] = (),
    previous_target_snapshots: Mapping[str, Any] | None = None,
    trigger_batch: list[Any] | None = None,
    collect_ward: bool = False,
    chooser: str | None = None,
    chose_targets: bool = True,
    excluded_name: str | None = None,
) -> None:
    """A stack object targets each new current subject once per occurrence."""
    from .event_subscriptions import event_has_capability_subscriber
    from .bounty_target_and_death import TARGET_CAP as BOUNTY_TARGET_CAP

    from ..stack_target_change_model import GREATEST_REVEAL_CAPABILITY, TARGET_CHOICE_EVENT

    # Apply the printed exception to the abilities of current permanents,
    # independently of which subjects newly became targets (including Ward).
    sources = {}
    excluded = set()
    if excluded_name is not None:
        observers = host._semantic_event_sources()
        excluded = {
            source.ref for source in observers if source.zone == "battlefield"
            and host._effective_card_data(source).get("name") == excluded_name
        }
        sources["sources"] = [source for source in observers if source.ref not in excluded]

    # This event belongs to the whole announcement, even when no permanent
    # became a new target (a player, stack object, or zone card was chosen).
    if (chose_targets and item.targets
            and event_has_capability_subscriber(host, TARGET_CHOICE_EVENT, GREATEST_REVEAL_CAPABILITY)):
        actor = item.controller if chooser is None else chooser
        if actor not in host.active_seats:
            raise ValueError("A target choice requires an active player")
        host._dispatch_semantic_event(TARGET_CHOICE_EVENT, {
            "stack": item.ref, "stack_controller": item.controller, "stack_kind": item.kind,
            "chooser": actor, "stack_id": item.stack_id,
        }, trigger_batch=trigger_batch, **sources)

    protected = event_has_capability_subscriber(host, PROTECTED_TARGET_ANNOUNCEMENT_EVENT,
                                               PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY)
    copied_ability = item.kind in _PROTECTED_COPIED_KINDS
    copied_subscribed = copied_ability and any(
        event_has_capability_subscriber(host, TARGET_ANNOUNCEMENT_EVENT, capability)
        for capability in (TARGET_ANNOUNCEMENT_CAPABILITY, BOUNTY_TARGET_CAP, TARGET_ANNOUNCING_PLAYER_DAMAGE_CAPABILITY)
    )
    previous = set(previous_targets)
    snapshots = item.context.get('target_snapshots', {})
    announced = []
    seen_protected_controllers = set()
    for ref in dict.fromkeys(item.targets):
        snapshot = snapshots.get(ref) if isinstance(snapshots, Mapping) else None
        if not isinstance(snapshot, Mapping) or not target_identity_matches_snapshot(host, ref, snapshot):
            continue
        if ref in previous:
            if previous_target_snapshots is None:
                continue
            old = previous_target_snapshots.get(ref)
            if isinstance(old, Mapping) and target_identity_matches_snapshot(host, ref, old):
                continue
        card = next((card for card in host.state.cards.values() if card.ref == ref and
            card.zone == 'battlefield' and not card.phased_out), None)
        if protected:
            _dispatch_protected_target_occurrence(host, item, ref, snapshot, card, trigger_batch, sources, seen_protected_controllers)
        if card is None:
            continue
        if copied_ability and not copied_subscribed:
            if collect_ward:
                announced.append(ref)
            continue
        types, subtypes, _ = host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
        occurrence = TargetAnnouncement(
            item.ref, item.controller, item.kind, card.ref, card.controller,
            card.logical_object_id, tuple(sorted(types)),
        )
        host._dispatch_semantic_event(
            TARGET_ANNOUNCEMENT_EVENT, occurrence.to_context(), trigger_batch=trigger_batch,
            target_announcement_subtypes=tuple(sorted(subtypes)), **sources,
        )
        if collect_ward:
            announced.append(ref)
    if excluded:
        announced = [ref for ref in announced if ref not in excluded]
    if announced:
        from ..trigger_processing import collect_ward_occurrences

        collect_ward_occurrences(host, item, target_refs=tuple(announced))


def _detects_targets_before_payment(host: Any) -> bool:
    return getattr(host.state, 'target_announcement_timing_version', None) == 1


def announce_initial_target_triggers(host: Any, item: Any | None) -> bool:
    """Detect initial targeting while the announced battlefield objects are current."""
    if item is None or not _detects_targets_before_payment(host):
        return False
    from ..trigger_processing import collect_ward_occurrences

    dispatch_target_announcements(host, item)
    collect_ward_occurrences(host, item)
    return True


def dispatch_legacy_paid_target_announcements(host: Any, item: Any, *, trigger_batch: list[Any]) -> None:
    if not _detects_targets_before_payment(host):
        dispatch_target_announcements(host, item, trigger_batch=trigger_batch)


def collect_legacy_paid_ward_occurrences(host: Any, item: Any) -> None:
    if not _detects_targets_before_payment(host):
        from ..trigger_processing import collect_ward_occurrences

        collect_ward_occurrences(host, item)
