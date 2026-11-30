"""Distinct names and their resolving, ordinary-price copies from outside the game."""
from dataclasses import dataclass
import json
from pathlib import Path
from types import MappingProxyType
from uuid import UUID

from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .library_selection import LibrarySelectionObjectIdentity


MARKER = "distinct_named_card_copy"
HISTORY = "distinct_named_card_copy_history_v1"
PENDING = "distinct_named_card_copy_pending_v1"
CAPABILITY = "resolution.copy.distinct_named_card_outside_paid_cast"
DEPENDENCIES = (CAPABILITY, "activation.tap_untap_cost.haste", "target.revalidate_resolution")


def _load_named_card_choices():
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    if (not isinstance(data, dict) or set(data) != {"schema_version", "choices"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1):
        raise ValueError("Invalid named-copy choice authority")
    choices = data["choices"]
    if not isinstance(choices, list) or len(choices) != 6:
        raise ValueError("Named-copy choice authority requires six ordered choices")

    names = {}
    for choice in choices:
        if not isinstance(choice, dict) or set(choice) != {"name", "oracle_id"}:
            raise ValueError("Invalid named-copy choice")
        name, oracle_id = choice["name"], choice["oracle_id"]
        if (type(name) is not str or not name or name.strip() != name
                or type(oracle_id) is not str or str(UUID(oracle_id)) != oracle_id):
            raise ValueError("Invalid named-copy choice identity")
        names[name] = oracle_id
    if len(names) != len(choices) or len(set(names.values())) != len(choices):
        raise ValueError("Named-copy choices must have distinct names and Oracle identities")
    return MappingProxyType(names)


NAMES = _load_named_card_choices()
PRINTED = (
    "choose a card name that hasn't been chosen from among disenchant, braingeyser, terror, "
    "shivan dragon, regrowth, and black lotus. create a copy of the card with the chosen "
    "name. you may cast the copy."
)
REMINDER = " (you still pay its costs.)"


def instruction(player="$controller"):
    return {"op": "choose_card_name", "player": player, MARKER: {"schema_version": 1, "names": list(NAMES)}}


def uses_named_copy(effect):
    return MARKER in effect


def validate_instruction(effect, *, player="$controller"):
    spec = effect.get(MARKER)
    if (not isinstance(spec, (dict, FrozenMap)) or type(spec.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(instruction(player))):
        raise ValueError("The named copy requires its complete original choice list")


def node_capabilities(*, effects, target_schema, active_zone, cost_schema):
    if len(effects) != 1 or target_schema is not None or active_zone != "battlefield":
        raise ValueError("The named copy requires its untargeted battlefield activation")
    validate_instruction(effects[0])
    if cost_schema.get("tap_source") is not True or cost_schema.get("text") != "{T}":
        raise ValueError("The named copy requires its exact tap cost")
    return DEPENDENCIES


def program_dependencies(program):
    if not any(uses_named_copy(effect) for effect in program.effects):
        return ()
    from ..semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID

    if (program.event != "activate" or program.event_condition is not None
            or len(program.handlers) > 1 or any(
                handler.get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID for handler in program.handlers
            )):
        raise ValueError("The named copy requires its complete activated program")
    return node_capabilities(effects=program.effects, target_schema=program.target_schema,
                             active_zone=program.active_zone, cost_schema=program.cost_schema or {})


def is_closed_named_copy_program(program):
    try:
        required = program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def catalog_records(db):
    records = tuple(db.by_oracle_id(oracle_id) for oracle_id in NAMES.values())
    if any(record is None or record.name != name or record.layout != "normal" or record.faces
           for name, record in zip(NAMES, records, strict=True)):
        raise ValueError("The pinned catalog lacks the complete single-face named-copy cohort")
    return records


def catalog_record(db, name):
    record = db.by_oracle_id(NAMES[name])
    if record is None or record.name != name or record.layout != "normal" or record.faces:
        raise GameRuleError("The original named card is unavailable in this catalog")
    return record


def _history(value):
    if (not isinstance(value, (list, tuple)) or any(type(name) is not str or name not in NAMES for name in value)
            or len(value) != len(set(value))):
        raise GameRuleError("Distinct named-copy history contains an invalid choice")
    return tuple(value)


def _live_history(source):
    record = source.annotations.get(HISTORY)
    if record is None:
        return ()
    if not isinstance(record, dict) or set(record) != {"incarnation", "names"}:
        raise GameRuleError("Named-copy history lost its source identity")
    return _history(record["names"]) if record["incarnation"] == source.logical_object_id else ()


def capture_named_copy_history(program, source):
    if program is None or not any(uses_named_copy(effect) for effect in program.effects):
        return {}
    program_dependencies(program)
    return {HISTORY: list(_live_history(source))}


def _require_resolving_item(host, item, actor):
    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.controller != actor or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True or not item.source_object_id
            or not item.context.get("source_logical_object_id") or HISTORY not in item.context):
        raise GameRuleError("The named copy lost its exact resolving activation")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not is_closed_named_copy_program(program)
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("The resolving activation does not authorize a named copy")
    return item


def _item_by_ref(host, stack_ref):
    return next((item for item in host.state.stack if item.ref == stack_ref), None)


def _live_source(host, item):
    source = host.state.cards.get(item.source_object_id)
    if (source is not None and source.zone == "battlefield"
            and source.logical_object_id == item.context["source_logical_object_id"]):
        return source
    return None


def remaining_names(host, item, actor):
    item = _require_resolving_item(host, item, actor)
    names = _history(item.context[HISTORY])
    source = _live_source(host, item)
    if source is not None and _live_history(source) != names:
        raise GameRuleError("The resolving activation has stale source history")
    return tuple(name for name in NAMES if name not in names)


def _consume_name(host, item, name):
    names = [*_history(item.context[HISTORY]), name]
    source = _live_source(host, item)
    incarnation = item.context["source_logical_object_id"]
    if source is not None:
        source.annotations[HISTORY] = {"incarnation": incarnation, "names": list(names)}
    for other in host.state.stack:
        if (other.source_object_id == item.source_object_id
                and other.context.get("source_logical_object_id") == incarnation
                and HISTORY in other.context):
            other.context[HISTORY] = list(names)


def _pending_card(host, item, actor, ref):
    item = _require_resolving_item(host, item, actor)
    try:
        identity = LibrarySelectionObjectIdentity.from_dict(item.context[PENDING])
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError("The named copy lost its committed identity") from exc
    card = host.state.cards.get(identity.object_id)
    if (card is None or card.zone != "outside" or not card.is_card_copy
            or card.owner != actor or card.controller != actor
            or card.ref != identity.ref or card.logical_object_id != identity.logical_object_id
            or ref != identity.ref or NAMES.get(card.printed_name) != card.oracle_id
            or card.printed_name not in _history(item.context[HISTORY])):
        raise GameRuleError("Only the currently authorized outside copy can be cast")
    return card


def require_outside_cast_copy(host, actor, ref):
    item = next((item for item in reversed(host.state.stack)
                 if item.context.get("currently_resolving") and PENDING in item.context), None)
    return _pending_card(host, item, actor, ref)


def create_named_copy(host, intent):
    item = _require_resolving_item(host, _item_by_ref(host, intent.stack_ref), intent.actor)
    if PENDING in item.context or intent.name not in remaining_names(host, item, intent.actor):
        raise GameRuleError("Choose one remaining name for the original source incarnation")
    catalog = catalog_record(host.card_db, intent.name)
    from ..model import CardInstance
    printed = CardInstance(
        object_id=catalog.oracle_id, ref=catalog.oracle_id, oracle_id=catalog.oracle_id,
        printed_name=catalog.name, owner=intent.actor, controller=intent.actor, zone="outside",
    )
    copied = host._create_copy_object(
        controller=intent.actor, source=None, characteristics=host._copyable_characteristics(printed),
        object_kind="card_copy", zone="outside", catalog_original=catalog,
    )
    _consume_name(host, item, intent.name)
    item.context[PENDING] = LibrarySelectionObjectIdentity(copied.object_id, copied.logical_object_id, copied.ref).to_dict()
    host._log(intent.actor, "copy.named_outside", f"{intent.actor} chose {intent.name}.",
              {"name": intent.name, "stack": item.ref}, importance=2)
    return (copied.ref,)


def _option_pairs(host, item, actor, ref):
    from .casting.proposal import build_cast_offer

    copied = _pending_card(host, item, actor, ref)
    proposal = build_cast_offer(host, actor, copied, resolving_payment="paid", resolving_origin="outside")
    if proposal.offer is None:
        return ()
    offer = proposal.offer.to_dict(include_fingerprint=False)
    return tuple(({
        **price, "id": f"named-outside:{copied.ref}:{price['id']}", "card": copied.ref,
        "label": f"{copied.printed_name} — {price.get('label', offer['label'])}",
    }, price["id"]) for price in offer["cost_options"])


def cast_options(host, *, item, actor, ref):
    return tuple(option for option, _ in _option_pairs(host, item, actor, ref))


def execute_settlement(host, intent):
    item = _require_resolving_item(host, _item_by_ref(host, intent.stack_ref), intent.actor)
    card = _pending_card(host, item, intent.actor, intent.ref)
    if intent.response is None:
        from ..game_object_store import GameObjectStore

        GameObjectStore(host).commit(removals=(card.object_id,))
    else:
        pairs = _option_pairs(host, item, intent.actor, intent.ref)
        if discover_options_fingerprint(tuple(option for option, _ in pairs)) != intent.options_fingerprint:
            raise GameRuleError("The named copy cast choices changed")
        response = thaw_value(intent.response)
        price_id = response.get("cost_option")
        if (response.get("card", intent.ref) != intent.ref or response.get("from", "outside") != "outside"
                or response.get("face") is not None or response.get("cast_method") is not None):
            raise GameRuleError("The chosen named copy or casting method changed")
        matching = tuple(price for offer, price in pairs if price_id in (None, offer["id"]))
        if len(matching) != 1:
            raise GameRuleError("Choose one currently issued price for the named copy")
        response.update(card=intent.ref, cost_option=matching[0], auto_pay=True)
        response["from"] = "outside"
        from .resolving_cast_payments import commit_resolving_cast

        commit_resolving_cast(host, actor=intent.actor, response=response, origin="outside",
                              payment_id=f"{item.ref}:named-outside:{card.logical_object_id}",
                              force_without_mana_cost=False, replacement_selections=intent.replacement_selections)
        from ..zone_object_state import mark_cast_named_outside_copy

        spell = host.state.cards[card.object_id]
        if spell.zone != "stack" or not any(
            row.card_object_id == spell.object_id and row.kind == "spell"
            and row.context.get("cast_origin") == "outside" for row in host.state.stack
        ):
            raise GameRuleError("The named copy did not become an actual spell")
        mark_cast_named_outside_copy(spell, intent.stack_ref)
    # A replacement-driven payment retry may restore the stack's stored objects.
    del _item_by_ref(host, intent.stack_ref).context[PENDING]


@dataclass(frozen=True, slots=True)
class CreateNamedCardCopyIntent:
    actor: str
    stack_ref: str
    name: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.actor, self.stack_ref, self.name)):
            raise ValueError("The named copy selection requires its actor, stack, and name")
        if self.name not in NAMES:
            raise ValueError("The chosen name is outside its fixed catalog list")


@dataclass(frozen=True, slots=True)
class SettleNamedCardCopyIntent:
    actor: str
    stack_ref: str
    ref: str
    options_fingerprint: str | None = None
    response: FrozenMap | None = None
    replacement_selections: tuple = ()

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.actor, self.stack_ref, self.ref)):
            raise ValueError("The named copy settlement requires its exact source and copy")
        if self.response is None:
            if self.options_fingerprint is not None or self.replacement_selections:
                raise ValueError("Retiring a named copy requires no casting payment")
        elif (not isinstance(self.response, FrozenMap)
                or any(type(key) is not str or key.startswith("_") for key in self.response)
                or type(self.options_fingerprint) is not str or len(self.options_fingerprint) != 64
                or any(c not in "0123456789abcdef" for c in self.options_fingerprint)):
            raise ValueError("The named copy cast requires its original price fingerprint and submitted choices")
        from ..semantic_runtime.zone_move_intent import _freeze_replacement_selections
        object.__setattr__(self, "replacement_selections", _freeze_replacement_selections(
            self.replacement_selections, family="named copy casting",
        ))

    def identity(self):
        return {"actor": self.actor, "stack_ref": self.stack_ref, "ref": self.ref,
                "options_fingerprint": self.options_fingerprint,
                "response": thaw_value(self.response) if self.response is not None else None}


def validate_settlement_identity(value):
    if not isinstance(value, dict) or set(value) != {"actor", "stack_ref", "ref", "options_fingerprint", "response"}:
        raise ValueError("The named copy settlement requires its closed identity")
    response = value["response"]
    return SettleNamedCardCopyIntent(
        value["actor"], value["stack_ref"], value["ref"], value["options_fingerprint"],
        FrozenMap(response) if response is not None else None,
    ).identity()
