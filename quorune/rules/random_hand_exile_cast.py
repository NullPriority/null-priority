"""One public random reveal, spell permission for its exile incarnation and delayed return."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from ..linked_exile_return_model import ExiledObjectIdentity
from ..replacement.immutable import FrozenMap, thaw_value

CAPABILITY = "activated.sorcery.random_opponent_hand_exile_free_cast_return"
OPERATION = "reveal_random_hand_exile_cast"
RETURN_OPERATION = "return_uncast_random_hand_exile"
TEMPLATE = "random-hand-exile-free-cast-return-v1"
MECHANIC = "random-hand-exile-free-cast-return"
DEPENDENCIES = (
    CAPABILITY, "target.revalidate_resolution", "trigger.placement.apnap",
    "zone.change.destination_replacement", "zone.linked_exile_return.fixed",
    "casting.permission.one_shot_exile_without_mana",
)
PRICE = "{3}{U}"
BODY = (
    "Target opponent reveals a card at random from their hand. If it's an instant or sorcery card, "
    "exile it. You may cast it without paying its mana cost for as long as it remains exiled. "
    "At the beginning of the next end step, if you haven't cast it, return it to its owner's hand."
)
SOURCE = PRICE + ": " + BODY + " Activate only as a sorcery."
PENDING = "pending_random_hand_exile"
PERMISSION = "random_hand_exile_cast"
DELAYED_MARKER = "uncast_random_hand_exile_due"
RETURN_LABEL = "Return the uncast exiled card to its owner's hand"


def target():
    return {"zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1}


def instruction(player="$target.0"):
    return {
        "op": OPERATION, "schema_version": 1, "player": player,
        "delay": {"op": RETURN_OPERATION, "when": "next_end_step", "if": "uncast_by_controller",
                  "destination": "owner_hand"},
    }


def validate_instruction(effect):
    if not isinstance(effect, Mapping):
        raise ValueError("Expected a random hand instruction")
    player = effect.get("player")
    body = {k: v for k, v in effect.items() if k not in {"_runtime_source", "_replacement_selections", "reason"}}
    if (type(player) is not str or not player or type(body.get("schema_version")) is not int
            or FrozenMap(body) != FrozenMap(instruction(player))):
        raise ValueError("Random hand exile requires the whole instruction and no submitted selection")
    return player


def _original_activation(ability):
    return (
        ability.cost_text == PRICE and ability.effect_text == SOURCE.split(": ", 1)[1]
        and ability.zones == ("battlefield",) and ability.sorcery_speed is True
        and ability.mana_ability is False and ability.compiled_cost and not ability.activation_conditions
        and ability.activation_limit is None and not ability.chooses_activation_x
    )


def template(ability, *, source_line, public_timing=None):
    if public_timing is not None or source_line != SOURCE or not _original_activation(ability):
        return None
    return TEMPLATE, (instruction(),), target(), (MECHANIC, "cr-115-targets")


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (not {MECHANIC, "cr-115-targets"} <= set(mechanic_ids)
            or len(effects) != 1 or not isinstance(effects[0], Mapping)
            or type(effects[0].get("schema_version")) is not int
            or FrozenMap(effects[0]) != FrozenMap(instruction())
            or thaw_value(target_schema) != target() or type(target_schema["count"]) is not int):
        return ()
    return DEPENDENCIES


def _valid_cost(cost):
    from ..replacement.immutable import immutable_fingerprint

    original = {
        "text": PRICE, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 1, "W": 0},
        "complex_symbols": [], "tap_source": False, "untap_source": False, "discard_source": False,
        "sacrifice_source": False, "exile_source": False, "life_payment": 0, "energy_payment": 0,
        "loyalty_delta": None, "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
    }
    return isinstance(cost, Mapping) and immutable_fingerprint(cost) == immutable_fingerprint(original)


def _mentions(effects, mechanics):
    return MECHANIC in mechanics or any(isinstance(e, Mapping) and e.get("op") in (
        OPERATION, RETURN_OPERATION,
    ) for e in effects)


def activation_gate(*, effects, active_zone, cost_schema, target_schema, mechanics,
                    capability_registry, capability_profile):
    from ..compiler.dependency_gate import DependencyGate, explicit_capabilities_gate

    if not _mentions(effects, mechanics):
        return None
    deps = node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if not deps or active_zone != "battlefield" or not _valid_cost(cost_schema):
        return DependencyGate(blockers=("capability:" + CAPABILITY,))
    return explicit_capabilities_gate(
        deps, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not _mentions(program.effects, program.coverage)):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    deps = node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not deps or program.event != "activate" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.trigger_limit is not None
            or program.provenance.get("template_id") != TEMPLATE or len(program.handlers) != 1
            or not _valid_cost(program.cost_schema) or not set(deps) <= set(program.capability_dependencies)):
        raise ValueError("Unsealed random hand exile activation")
    ability, = activated_abilities_from_descriptors(program.handlers)
    if (not _original_activation(ability) or ability.builtin_semantic_key != program.key
            or ability.target_schema != FrozenMap(target()) or not _valid_cost(activated_ability_cost(ability))):
        raise ValueError("Random hand exile lost its activation price, timing or target")
    return deps


def require_activation(host, intent):
    from ..team import TeamLedger

    item = host.state.stack[-1] if host.state.stack else None
    source = intent.source
    source_card = host.state.cards.get(source.object_id)
    if (item is None or item.ref != source.stack_ref or item.controller != intent.actor
            or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.source_object_id != source.object_id or not source.logical_object_id
            or source_card is None or source_card.ref != source.card_ref
            or item.context.get("source_logical_object_id") != source.logical_object_id
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (intent.player,)
            or not TeamLedger.read(host.state).are_opponents(intent.actor, intent.player)):
        raise GameRuleError("Random hand exile lost its resolving activation, source or opponent")
    program = host.semantics.get(item.semantic_key)
    try:
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not runtime_dependencies(program)):
            raise ValueError("Random hand exile requires its trusted activation")
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return item


def _selection(item, card):
    return {"stack": item.ref, "controller": item.controller, "player": card.owner,
            "object_id": card.object_id, "ref": card.ref, "identity": card.logical_object_id}


def pending_selection(host, item, intent):
    """Resume only the live hand object retained at the replacement boundary."""
    if PENDING not in item.context:
        if intent.replacement_selections:
            raise GameRuleError("Unexpected random exile continuation")
        return None
    saved = item.context[PENDING]
    if not isinstance(saved, Mapping) or type(saved.get("object_id")) is not str:
        raise GameRuleError("Malformed random exile continuation")
    card = host.state.cards.get(saved["object_id"])
    if (not intent.replacement_selections or card is None or saved != _selection(item, card)
            or card.owner != intent.player or card.zone != "hand"
            or card.object_id not in host.state.players[intent.player].zones["hand"]):
        raise GameRuleError("Stale random exile continuation")
    return card


@dataclass(frozen=True, slots=True)
class ExileReceipt:
    identity: ExiledObjectIdentity
    controller: str
    owner: str
    activation: str

    def __post_init__(self):
        if (not isinstance(self.identity, ExiledObjectIdentity) or self.owner == self.controller
                or any(type(v) is not str or not v for v in (self.controller, self.owner, self.activation))):
            raise ValueError("Malformed random hand exile receipt")

    def to_dict(self):
        return {"schema_version": 1, "identity": self.identity.to_dict(), "controller": self.controller,
                "owner": self.owner, "activation": self.activation}

    @classmethod
    def from_dict(cls, raw):
        if (not isinstance(raw, Mapping) or set(raw) != {
                "schema_version", "identity", "controller", "owner", "activation"}
                or type(raw["schema_version"]) is not int or raw["schema_version"] != 1):
            raise ValueError("Malformed random hand exile receipt")
        return cls(ExiledObjectIdentity.from_dict(raw["identity"]), raw["controller"], raw["owner"], raw["activation"])

    def matches(self, card):
        return (self.identity.matches_exiled_card(card) and card.owner == self.owner
                and card.is_card_object and not card.face_down)

    def delayed_effect(self):
        return {"op": RETURN_OPERATION, "receipt": self.to_dict()}


def resolve_revealed_card(host, item, intent, card):
    from ..trigger_processing import schedule_delayed_trigger
    from ..zone_transitions import ZoneTransitionOwner

    if not card.is_card_object or not {"instant", "sorcery"}.intersection(host._effective_type_parts(card)[0]):
        if PENDING in item.context:
            raise GameRuleError("The selected hand card changed during replacement")
        return None
    previous = card.zone_change_counter
    item.context[PENDING] = _selection(item, card)
    moved = ZoneTransitionOwner(host).move_card(
        card.object_id, "exile", reason=intent.reason, semantic_events=True,
        replacement_selections=tuple(thaw_value(value) for value in intent.replacement_selections),
    )
    item.context.pop(PENDING)
    if (moved is None or moved.object_id != card.object_id or host.state.cards.get(moved.object_id) is not moved
            or moved.owner != intent.player or not moved.is_card_object or moved.zone != "exile"
            or moved.face_down or moved.zone_change_counter != previous + 1
            or moved.object_id not in host.state.players[moved.owner].zones["exile"]
            or intent.actor not in host.active_seats or moved.owner not in host.active_seats):
        return None
    receipt = ExileReceipt(ExiledObjectIdentity(moved.object_id, moved.ref, moved.logical_object_id),
                           intent.actor, moved.owner, item.ref)
    trigger = schedule_delayed_trigger(
        host, controller=intent.actor, label=RETURN_LABEL, event_kind="step.begin",
        condition={DELAYED_MARKER: 1}, source_object_id=intent.source.object_id,
        source_logical_object_id=intent.source.logical_object_id,
        referred_object_ids=(moved.object_id,), once=True,
        stack_template={"context": {"dynamic_effects": [receipt.delayed_effect()]}},
    )
    moved.annotations[PERMISSION] = {"delay": trigger.ref, "receipt": receipt.to_dict()}
    return moved.ref


def _delayed_receipt(trigger):
    effects = trigger.stack_template.get("context", {}).get("dynamic_effects")
    if (trigger.condition != {DELAYED_MARKER: 1} or type(trigger.condition[DELAYED_MARKER]) is not int
            or trigger.event_kind != "step.begin" or trigger.once is not True or trigger.expires_turn_sequence is not None
            or not isinstance(effects, (list, tuple)) or len(effects) != 1 or not isinstance(effects[0], Mapping)):
        raise ValueError("Random exile requires one independent end step")
    receipt = ExileReceipt.from_dict(effects[0].get("receipt"))
    if (effects[0] != receipt.delayed_effect() or trigger.controller != receipt.controller
            or tuple(trigger.referred_object_ids) != (receipt.identity.object_id,)):
        raise ValueError("Random exile delayed identity mismatch")
    return receipt


def _current_grant(state, seat, card):
    raw = card.annotations.get(PERMISSION)
    if (not isinstance(raw, Mapping) or set(raw) != {"delay", "receipt"} or type(raw["delay"]) is not str
            or seat not in state.players or not state.players[seat].in_game):
        return None
    try:
        receipt = ExileReceipt.from_dict(raw["receipt"])
        if (receipt.controller != seat or not receipt.matches(card)
                or not receipt.matches(state.cards.get(card.object_id))
                or state.cards[card.object_id].annotations.get(PERMISSION) != raw
                or receipt.owner not in state.players or not state.players[receipt.owner].in_game
                or card.object_id not in state.players[receipt.owner].zones["exile"]):
            return None
        # Spent one-shots remain authenticated receipts, including a countered return.
        row, = (trigger for trigger in state.delayed_triggers if trigger.ref == raw["delay"])
        return row if _delayed_receipt(row) == receipt else None
    except (ValueError, TypeError, KeyError):
        return None


def current_permission(state, seat, card):
    if _current_grant(state, seat, card) is None:
        return None
    return {"player": seat, "zone": "exile", "allow_spell": True, "allow_land": False,
            "without_mana_cost": True, "allows_other_spell_costs": False, "duration": "while_exiled",
            "random_hand_exile_identity": card.logical_object_id}


def commit_cast(state, seat, card):
    """Call inside the cast transaction before the object leaves exile, for any base price."""
    row = _current_grant(state, seat, card)
    if row is not None:
        row.active = False
        card.annotations.pop(PERMISSION)


def check_end_step(state, trigger, context):
    receipt = _delayed_receipt(trigger)
    if (context.get("phase"), context.get("step")) != ("ending", "end_step"):
        return None
    # Only a cast by this beneficiary retires the delay early. A missing
    # object leaves the condition true but cannot be returned on resolution.
    return trigger.active and receipt.controller in state.players and state.players[receipt.controller].in_game


def apply_return(host, effect, *, actor, operation, reason):
    from .scope_store_common import resolving_stack_item
    from ..trigger_processing import validate_delayed_receipt
    from ..zone_transitions import ZoneTransitionOwner

    try:
        _, item = resolving_stack_item(host, effect)
        if (operation != RETURN_OPERATION or item is None or item.controller != actor
                or item.context.get("currently_resolving") is not True or item.context.get("event") != "step.begin"
                or set(effect) - {"op", "receipt", "reason", "_runtime_source", "_replacement_selections"}):
            raise ValueError("The return requires its resolving delayed trigger")
        validate_delayed_receipt(host.state, item)
        row, = (t for t in host.state.delayed_triggers if t.ref == item.context["delayed_trigger_ref"])
        receipt = _delayed_receipt(row)
        if (row.active or effect.get("op") != RETURN_OPERATION or ExileReceipt.from_dict(effect["receipt"]) != receipt
                or thaw_value(item.context.get("dynamic_effects")) != [receipt.delayed_effect()]):
            raise ValueError("Mismatched random exile delayed instruction")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    card = host.state.cards.get(receipt.identity.object_id)
    if not receipt.matches(card) or _current_grant(host.state, receipt.controller, card) is not row:
        return None
    return ZoneTransitionOwner(host).move_card(
        card.object_id, "hand", reason=reason, semantic_events=True,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
    )
