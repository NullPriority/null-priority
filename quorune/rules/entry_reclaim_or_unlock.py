"""One self-entry resolution choice between an owned enchantment and a locked Room door."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap
from ..shared_type_doors import ROOM_UNLOCK_EVENT_CAPABILITY, SHARED_TYPE_FORM_CAPABILITY, shared_type_doors_enabled
from .effect_shape_walkers import nested_effects


FIELD = "entry_reclaim_or_unlock"
OPTIONS = "_entry_reclaim_options"
CAPABILITY = "resolution.choice.entry_enchantment_return_or_room_unlock"
MECHANIC = "entry-enchantment-return-or-room-unlock"
TEMPLATE = "entry-enchantment-return-or-room-unlock-v1"
EVENT = "permanent.enter.self"
CHOICE_PROMPT = "Choose an enchantment card to return or a Room door to unlock."
DEPENDENCIES = (CAPABILITY, SHARED_TYPE_FORM_CAPABILITY, ROOM_UNLOCK_EVENT_CAPABILITY,
                "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                "zone.single_owner_move.fixed_destination", "zone.change.destination_replacement")


def entry_reclaim_choice_effect(player="$controller"):
    return {"op": "choose_option", "player": player, FIELD: 1}


def entry_reclaim_choice_capabilities(effects, target_schema, mechanics, cost_schema):
    if (target_schema is not None or cost_schema is not None or MECHANIC not in mechanics or len(effects) != 1
            or type(effects[0].get(FIELD)) is not int or FrozenMap(effects[0]) != FrozenMap(entry_reclaim_choice_effect())):
        return ()
    return DEPENDENCIES


def entry_reclaim_choice_runtime_dependencies(program):
    if (MECHANIC not in program.coverage and CAPABILITY not in program.capability_dependencies
            and not any(FIELD in effect for effect in nested_effects((*program.effects, *program.handlers)))):
        return ()
    required = entry_reclaim_choice_capabilities(program.effects, program.target_schema, program.coverage, program.cost_schema)
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or not program.ability_id.startswith("trigger:") or program.event_condition is not None
            or program.handlers or program.trigger_limit is not None or program.requires_arbiter
            or program.destination is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("The entry choice requires its original untargeted creature arrival")
    return required


def require_entry_reclaim_stack(host, item, actor):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.kind != "triggered_ability" or item.controller != actor or item.targets or item.modes
            or item.context.get("currently_resolving") is not True or item.context.get("event") != "permanent.enter"
            or actor not in host.active_seats or program is None or not host.semantic_program_is_current_trusted(program)
            or not entry_reclaim_choice_runtime_dependencies(program)):
        raise ValueError("The entry choice lost its original resolving ability and controller")
    return program


@dataclass(frozen=True, slots=True)
class EntryReclaimOption:
    ref: str
    identity: ContinuousObjectIdentity
    label: str
    door: str | None = None

    def __post_init__(self):
        if (type(self.ref) is not str or not self.ref or type(self.label) is not str or not self.label
                or not isinstance(self.identity, ContinuousObjectIdentity)
                or self.door is not None and (type(self.door) is not str or not self.door)):
            raise ValueError("An entry choice requires an exact public card or Room door")

    @property
    def key(self):
        return f"return:{self.ref}" if self.door is None else f"unlock:{self.ref}:{self.door}"

    def to_dict(self):
        return {"ref": self.ref, "identity": self.identity.to_dict(), "label": self.label, "door": self.door}

    @classmethod
    def from_dict(cls, row):
        if not isinstance(row, Mapping) or set(row) != {"ref", "identity", "label", "door"}:
            raise ValueError("The chosen entry result has invalid fields")
        return cls(row["ref"], ContinuousObjectIdentity.from_dict(row["identity"]), row["label"], row["door"])


@dataclass(frozen=True, slots=True)
class EntryRoomUnlockIntent:
    actor: str
    stack_ref: str
    selected: EntryReclaimOption

    def __post_init__(self):
        if (type(self.actor) is not str or not self.actor or type(self.stack_ref) is not str or not self.stack_ref
                or not isinstance(self.selected, EntryReclaimOption) or self.selected.door is None):
            raise ValueError("The unpaid Room result requires the original selected door")


def bind_entry_reclaim_choice(host, item, effect):
    if FIELD not in effect:
        return effect
    program = require_entry_reclaim_stack(host, item, item.controller)
    if type(effect[FIELD]) is not int or FrozenMap(effect) != FrozenMap(program.effects[0]):
        raise ValueError("The entry choice is not the original printed result")
    from .room_unlock import current_effect_room_doors

    actor = item.controller
    player = host.state.players[actor]
    options = []
    for object_id in player.zones["graveyard"]:
        card = host.state.cards.get(object_id)
        if card is None or card.owner != actor or card.zone != "graveyard" or card.face_down or not card.is_card_object:
            continue
        visible = host._public_object_query_result(card)
        if "enchantment" in visible.types:
            options.append(EntryReclaimOption(card.ref, ContinuousObjectIdentity(card.object_id, card.logical_object_id),
                                              f"Return {visible.printed_name}"))
    if shared_type_doors_enabled(host.state):
        for object_id in player.zones["battlefield"]:
            card = host.state.cards.get(object_id)
            doors = current_effect_room_doors(host, card, actor)
            if doors is not None:
                identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
                options.extend(EntryReclaimOption(card.ref, identity, f"Unlock {door}", door) for door in doors.locked)
    return {**effect, OPTIONS: [option.to_dict() for option in options]}


def _read_options(effect, actor):
    if (set(effect) != {"op", "player", FIELD, OPTIONS} or type(effect.get(FIELD)) is not int
            or {key: item for key, item in effect.items() if key != OPTIONS} != entry_reclaim_choice_effect(actor)
            or not isinstance(effect[OPTIONS], (list, tuple))):
        raise ValueError("The entry choice requires its closed resolving option list")
    options = tuple(EntryReclaimOption.from_dict(row) for row in effect[OPTIONS])
    if len({option.key for option in options}) != len(options):
        raise ValueError("Entry choices must have distinct public identities")
    return options


def _require_choice_actor(query, stack_ref, program_id, actor, controller):
    stack = query.stack_object(stack_ref)
    if (stack is None or stack.kind != "triggered_ability" or stack.semantic_key != program_id or stack.targets or stack.modes
            or actor != controller or actor != stack.controller or actor not in query.active_seats):
        raise ValueError("The original controller must choose the entry result")


def prepare_entry_reclaim_choice(effect, context):
    from ..semantic_choices.model import AutoContinue, ScalarChoice, SemanticChoicePreparation, SemanticChoiceRequest

    _require_choice_actor(context.query, context.stack_ref, context.semantic_program_id, context.actor, context.stack_controller)
    options = _read_options(effect, context.actor)
    if not options:
        return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue("Neither entry result is currently possible"))
    return SemanticChoicePreparation(request=SemanticChoiceRequest(
        prompt=CHOICE_PROMPT, choice=ScalarChoice(field_name="choice", legal_values=tuple(option.key for option in options)),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": "choose_option",
                                 "options": [{"id": row.key, "label": row.label} for row in options]}),
    ), continuation_effect=FrozenMap(effect))


def complete_entry_reclaim_choice(continuation, response, query):
    from ..semantic_choices.model import SemanticChoiceCompletion
    from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent, RecordChoiceIntent

    frame = continuation.semantic_frame
    actor = frame.controller
    _require_choice_actor(query, continuation.stack_ref, frame.semantic_program_id, actor, frame.controller)
    options = _read_options(continuation.effect, actor)
    fields = {"action", "action_id", "reason", "choice_schema", "label", "choice"}
    option = next((row for row in options if row.key == response.get("choice")), None)
    if frame.stack_object != continuation.stack_ref or option is None or set(response) - fields:
        raise ValueError("Choose one of the authenticated entry results")
    noticed = RecordChoiceIntent(actor=actor, event_code="semantic.option.chosen", message=f"{actor} chose {option.label}.",
                                 details=FrozenMap({"stack": continuation.stack_ref, "choice": option.key}))
    if option.door is not None:
        intent = EntryRoomUnlockIntent(actor, continuation.stack_ref, option)
    else:
        row = query.object(option.ref, zones=("graveyard",))
        if (row is None or row.owner != actor or "enchantment" not in row.types or row.face_down
                or (row.object_id, row.logical_object_id) != (option.identity.object_id, option.identity.logical_object_id)):
            return SemanticChoiceCompletion(intents=(noticed,))
        intent = MoveObjectsSimultaneouslyIntent(actor=actor, object_refs=(option.ref,), expected_zones=("graveyard",),
                                                 destination="hand", reason=CHOICE_PROMPT, owned_only=True)
    return SemanticChoiceCompletion(intents=(noticed, intent))
