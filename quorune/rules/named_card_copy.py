"""Resolving casts of Oracle, public-zone and noted graveyard card copies."""
from dataclasses import dataclass
from enum import Enum
import json
from pathlib import Path
from types import MappingProxyType
from uuid import UUID

from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, immutable_fingerprint, thaw_value
from .library_selection import LibrarySelectionObjectIdentity
from .linked_exile_copy_cast import LINKED_EXILE_CAST_PRODUCER, LINKED_EXILE_COPY_AUTHORITY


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


_SERIES = "resolving_card_copy_series_v1"


class CopyCastOrigin(Enum):
    # The outside key also participates in legacy payment IDs and option hashes.
    ORACLE_OUTSIDE = ("named-outside", "outside", "paid")
    EXILE = ("copy-exile", "exile", "paid")
    EXILED_GRAVEYARD = ("graveyard-copy", "exile", "free")
    LINKED_EXILE = (LINKED_EXILE_CAST_PRODUCER, "exile", "free")
    GRAVEYARD = ("copy-graveyard", "graveyard", "paid")
    GRAVEYARD_LKI = ("copy-noted", "graveyard", "free")

    def __init__(self, prefix, zone, payment):
        self.prefix = prefix
        self.zone = zone
        self.payment = payment


def _identity(card):
    return LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)


def _public_original(host, identity, zone, *, single_face=True):
    if not isinstance(identity, LibrarySelectionObjectIdentity):
        raise GameRuleError("Copy creation requires an original incarnation")
    card = host.state.cards.get(identity.object_id)
    if (card is None or not card.is_card_object or _identity(card) != identity
            or card.zone != zone or card.face_down or (single_face and card.active_face is not None)
            or card.object_id not in host.state.players[card.owner].zones[zone]):
        raise GameRuleError("The public copy original changed incarnation or zone")
    record = host.card_record(card)
    if record is None or (single_face and (record.faces or record.layout != "normal")):
        raise GameRuleError("Resolving card copies require a supported single-face original")
    return card


@dataclass(frozen=True, slots=True)
class GraveyardNote:
    """Server-owned CR 707.14 values captured immediately before departure."""

    original: LibrarySelectionObjectIdentity
    oracle_id: str
    owner: str
    values: FrozenMap

    def __post_init__(self):
        if (not isinstance(self.original, LibrarySelectionObjectIdentity)
                or not isinstance(self.values, FrozenMap)
                or any(type(field) is not str or not field for field in
                       (self.oracle_id, self.owner, self.values.get("name"), self.values.get("type_line")))):
            raise ValueError("A graveyard note needs the original card and its copiable values")

        from ..copy_value_types import validate_copy_fields

        from ..characteristic_evaluation import type_parts

        validate_copy_fields(self.values)
        if not {"instant", "sorcery"}.intersection(type_parts(self.values["type_line"])[0]):
            raise ValueError("Only an instant or sorcery can supply this graveyard note")

    @classmethod
    def capture(cls, host, identity):
        card = _public_original(host, identity, "graveyard")
        values = FrozenMap(host._copyable_characteristics(card))
        try:
            return cls(identity, card.oracle_id, card.owner, values)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc

    def to_dict(self):
        return {"original": self.original.to_dict(), "oracle_id": self.oracle_id,
                "owner": self.owner, "values": thaw_value(self.values)}

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict) or set(raw) != {"original", "oracle_id", "owner", "values"}:
            raise ValueError("Invalid graveyard note")
        return cls(LibrarySelectionObjectIdentity.from_dict(raw["original"]),
                   raw["oracle_id"], raw["owner"], FrozenMap(raw["values"]))

    def create_copy(self, host, actor):
        from ..model import CardInstance

        # Pass a detached identity to the existing copy owner. The physical card
        # may now be face down or have changed zones again. Never look it up.
        source = CardInstance(
            object_id=self.original.object_id, ref=self.original.ref, oracle_id=self.oracle_id,
            printed_name=self.values["name"], owner=self.owner, controller=self.owner, zone="graveyard",
        )
        return host._create_copy_object(
            controller=actor, source=source, characteristics=thaw_value(self.values),
            object_kind="card_copy", zone="graveyard",
        )


def _series_parent(host, item, actor):
    if (item is None or item is not _item_by_ref(host, item.ref)
            or item.kind not in {"spell", "spell_copy", "activated_ability", "activated_ability_copy",
                                 "triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True
            or actor != item.controller or actor not in host.active_seats
            or HISTORY in item.context or PENDING in item.context):
        raise GameRuleError("A card copy needs its own resolving controller and parent")
    if item.semantic_key is not None:
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or is_closed_named_copy_program(program)):
            raise GameRuleError("The public copy parent lost its original program")
    return item


def require_graveyard_copy_program(host, *, item, actor, scope=None):
    """Recheck the same instruction at creation, offer and suspended payment."""
    from .graveyard_copy_cast_model import GRAVEYARD_COPY_OPERATION, validate_graveyard_copy_effect

    _series_parent(host, item, actor)
    program = host.semantics.get(item.semantic_key) if item.semantic_key is not None else None
    if program is None:
        raise GameRuleError("A free graveyard copy needs an original program")
    effects = tuple(effect for effect in program.effects if effect.get("op") == GRAVEYARD_COPY_OPERATION
                    and (scope is None or effect.get("scope") == scope))
    if len(effects) != 1:
        raise GameRuleError("The resolving program does not authorize the copy scope")
    try:
        validate_graveyard_copy_effect(effects[0])
    except (TypeError, ValueError) as exc:
        raise GameRuleError("The original copy program changed") from exc
    return effects[0]


def begin_copy_series(host, *, item, actor, origin, originals):
    """Internal effect boundary. The resolving owner supplies the authorized
    order and sources, never the submitted cast response. Create them all
    before asking the first question, even if the first cost moves an original.
    """
    from .fuse import split_face_names

    selectable = origin is CopyCastOrigin.EXILED_GRAVEYARD
    count = 1
    if selectable:
        count = require_graveyard_copy_program(host, item=item, actor=actor)["copies"]
    else:
        _series_parent(host, item, actor)
    if (_SERIES in item.context or not isinstance(originals, tuple) or not originals
            or not isinstance(origin, CopyCastOrigin) or origin is CopyCastOrigin.ORACLE_OUTSIDE):
        raise GameRuleError("Expected one ordered public copy instruction")
    if origin is CopyCastOrigin.LINKED_EXILE:
        raise GameRuleError("Linked copy creation requires its original link receipt")
    noted = origin is CopyCastOrigin.GRAVEYARD_LKI
    if noted:
        if not all(isinstance(note, GraveyardNote) for note in originals):
            raise GameRuleError("Noted copies require captured graveyard characteristics")
    else:
        for identity in originals:
            original = _public_original(host, identity, origin.zone, single_face=False)
            if not selectable:
                record = host.card_record(original)
                if original.active_face is not None or not (
                    (record.layout == "normal" and not record.faces)
                    or (record.layout in {"modal_dfc", "transform"} and len(record.faces) == 2)
                    or split_face_names(record) is not None
                ):
                    raise GameRuleError("Unsupported ordered copy original")
        if selectable and len({identity.object_id for identity in originals}) != len(originals):
            raise GameRuleError("Repeated copies must come from the original instruction's count")
    with host.transaction():
        copies = tuple(
            original.create_copy(host, actor) if noted else host.create_card_copy(actor, original.object_id)
            for original in originals for _ in range(count)
        )
        if selectable:
            # The existing choice continuation owns the ordered remainder. Its
            # controller can choose any copy next, including the last one first.
            # Keeping a second fixed-order cursor would invalidate that choice.
            from ..zone_object_state import mark_resolving_graveyard_copy

            for card in copies:
                mark_resolving_graveyard_copy(card, item.ref)
            return tuple(card.ref for card in copies)
        entries = [{"copy": _identity(card).to_dict(), "oracle_id": card.oracle_id,
                    "values": immutable_fingerprint(card.annotations["copy_overrides"])}
                   for card in copies]
        instruction = {"actor": actor, "parent": item.stack_id, "origin": origin.name,
                       "program": item.semantic_key, "entries": entries}
        item.context[_SERIES] = {**instruction, "binding": immutable_fingerprint(instruction), "decisions": []}
        return (pending_copy_ref(host, item=item, actor=actor),)


def _series_cursor(host, item, actor):
    _series_parent(host, item, actor)
    series = item.context.get(_SERIES)
    if (not isinstance(series, dict)
            or set(series) != {"actor", "parent", "origin", "program", "entries", "binding", "decisions"}
            or series["program"] != item.semantic_key
            or series["binding"] != immutable_fingerprint({
                key: value for key, value in series.items() if key not in {"binding", "decisions"}
            })
            or series["parent"] != item.stack_id or series["actor"] != actor
            or type(series["origin"]) is not str):
        raise GameRuleError("The resolving copy instruction changed")
    origin = CopyCastOrigin.__members__.get(series["origin"])
    entries, decisions = series["entries"], series["decisions"]
    if (origin not in (CopyCastOrigin.EXILE, CopyCastOrigin.GRAVEYARD, CopyCastOrigin.GRAVEYARD_LKI)
            or not isinstance(entries, list) or not entries or not isinstance(decisions, list)
            or any(choice not in ("cast", "decline") for choice in decisions)
            or len(decisions) >= len(entries)):
        raise GameRuleError("No further public copy decision is available")
    try:
        identities = [LibrarySelectionObjectIdentity.from_dict(row["copy"]) for row in entries]
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError("The ordered copy identities are unavailable") from exc
    if len({identity.object_id for identity in identities}) != len(entries):
        raise GameRuleError("A copy cannot be offered twice")
    index = len(decisions)
    identity, entry = identities[index], entries[index]
    card = host.state.cards.get(identity.object_id)
    if (card is None or _identity(card) != identity or not card.is_card_copy or card.face_down
            or card.owner != actor or card.controller != actor or card.zone != origin.zone
            or card.object_id not in host.state.players[actor].zones[origin.zone]
            or card.oracle_id != entry.get("oracle_id")
            or immutable_fingerprint(card.annotations.get("copy_overrides")) != entry.get("values")):
        raise GameRuleError("The offered card copy changed before settlement")
    return card, origin


def pending_copy_ref(host, *, item, actor):
    """Resume a controller's next decision from authoritative checkpoint state."""
    card, _ = _series_cursor(host, item, actor)
    return card.ref


def _pending_cast(host, item, actor, ref):
    if item is None or _SERIES not in item.context:
        return _pending_card(host, item, actor, ref), CopyCastOrigin.ORACLE_OUTSIDE
    card, origin = _series_cursor(host, item, actor)
    if card.ref != ref:
        raise GameRuleError("Only the next copy in this instruction can be settled")
    return card, origin


def _option_pairs(host, actor, copied, origin):
    from .casting.proposal import build_cast_offer

    from .casting.face_queries import offered_cast_methods

    record = host.card_record(copied)
    names = (None,)
    if origin in (CopyCastOrigin.EXILE, CopyCastOrigin.GRAVEYARD) and record.layout in {
        "modal_dfc", "transform", "split",
    }:
        names = tuple(name for method, name in offered_cast_methods(host, copied) if method is None)
    pairs = []
    for name in names:
        proposal = build_cast_offer(host, actor, copied, face_name=name,
                                    resolving_payment=origin.payment, resolving_origin=origin.zone)
        if proposal.offer is None:
            continue
        offer = proposal.offer.to_dict(include_fingerprint=False)
        suffix = f":face:{name}" if name is not None else ""
        for price in offer["cost_options"]:
            pairs.append(({
                **price, "id": f"{origin.prefix}:{copied.ref}{suffix}:{price['id']}", "card": copied.ref,
                **({"face": name} if name is not None else {}),
                "label": f"{name or copied.printed_name} — {price.get('label', offer['label'])}",
            }, price["id"]))
    return tuple(pairs)


def cast_options(host, *, item, actor, ref):
    card, origin = _pending_cast(host, item, actor, ref)
    return tuple(option for option, _ in _option_pairs(host, actor, card, origin))


def exile_copy_origin(card):
    from .graveyard_copy_cast_model import GRAVEYARD_COPY_PARENT_FIELD

    linked = LINKED_EXILE_COPY_AUTHORITY in card.annotations
    graveyard = GRAVEYARD_COPY_PARENT_FIELD in card.annotations
    if linked == graveyard:
        raise GameRuleError("An offered copy needs exactly one current casting grant")
    return CopyCastOrigin.LINKED_EXILE if linked else CopyCastOrigin.EXILED_GRAVEYARD


def _require_exile_copy(host, card, actor):
    if (card is None or card.face_down or not card.is_card_copy or card.zone != "exile"
            or card.controller != actor or card.owner != actor or actor not in host.active_seats
            or card.object_id not in host.state.players[actor].zones["exile"]):
        raise GameRuleError("The offered copy left its controller's public exile")
    return exile_copy_origin(card)


def _copy_progress(card, actor, parent):
    """The v5 exile-cast wire carries one copy and its resolving parent."""
    from ..discover_model import ExileCastProgress

    return ExileCastProgress(None, (_identity(card),), card.ref, actor, "free", parent)


def exile_copy_options(host, *, item, actor, refs, origin):
    """Price the ordered remainder using each producer's existing proof."""
    from ..discover_casting import discover_cast_options

    if origin not in (CopyCastOrigin.EXILED_GRAVEYARD, CopyCastOrigin.LINKED_EXILE):
        raise GameRuleError("Only authorized free copies can use an exile offer")
    by_ref = {card.ref: card for card in host.state.cards.values()
              if card.is_card_copy and card.zone == origin.zone and card.owner == actor}
    options = []
    for ref in refs:
        card = by_ref.get(ref)
        if _require_exile_copy(host, card, actor) is not origin:
            raise GameRuleError("A resolving copy changed its controller, visibility or grant")
        progress = _copy_progress(card, actor, item.ref)
        options.extend(discover_cast_options(host, item=item, actor=actor,
                                             effect={"progress": progress.to_dict()}))
    return tuple(options)


def _matches_exile_response(cast, ref):
    return (cast.get("card", ref) == ref and cast.get("from", "exile") == "exile"
            and cast.get("cast_method") is None
            and type(cast.get("x", 0)) is int and cast.get("x", 0) == 0)


def select_copy_cast(*, actor, stack_ref, refs, options, cast, query):
    """Choose one offered object. Leave its siblings in their original order."""
    from collections.abc import Mapping
    from ..discover_model import DiscoverCastIntent

    if not isinstance(cast, Mapping):
        raise ValueError("A resolving copy cast requires a price selection")
    selected = cast.get("cost_option")
    matches = tuple(row for row in options if selected is None or row["id"] == selected)
    if len(matches) != 1:
        raise ValueError("Select one current copy and its price")
    option, = matches
    ref = option["card"]
    card = query.object(ref, zones=("exile",))
    if ref not in refs or card is None or not _matches_exile_response(cast, ref):
        raise ValueError("The cast must use the offered exiled copy and zero X")
    group = tuple(row for row in options if row["card"] == ref)
    intent = DiscoverCastIntent(
        actor, stack_ref, _copy_progress(card, actor, stack_ref),
        discover_options_fingerprint(group), FrozenMap({**cast, "cost_option": option["id"]}),
    )
    return intent, tuple(row for row in refs if row != ref)


def _settle_exile_offer(host, intent):
    # Retain the original option hashes, faces, replacement continuation and
    # payment IDs for both existing producers. This lookup validates the
    # resolving parent and copy stamp (or linked receipt) before pricing.
    from ..discover_casting import _discover_cast_option_pairs, require_discover_resolution

    progress = intent.progress
    if progress.copy_parent_ref != intent.stack_ref or progress.supplier != intent.actor:
        raise GameRuleError("A copy can only be cast by its resolving controller")
    item = require_discover_resolution(host, actor=intent.actor, stack_ref=intent.stack_ref, progress=progress)
    pairs = _discover_cast_option_pairs(host, item=item, actor=intent.actor, effect={"progress": progress.to_dict()})
    card = host.state.cards[progress.candidate.object_id]
    origin = _require_exile_copy(host, card, intent.actor)
    if origin is CopyCastOrigin.EXILED_GRAVEYARD:
        require_graveyard_copy_program(host, item=item, actor=intent.actor)
    option = _selected_price(intent, pairs)
    response = thaw_value(intent.response)
    if not _matches_exile_response(response, card.ref):
        raise GameRuleError("The chosen exiled copy, price or casting method changed")
    if option.get("face") is not None:
        response["face"] = option["face"]
    with host.transaction():
        _commit_copy(host, item, intent, card, origin, response, option["id"])


def execute_settlement(host, intent):
    from ..discover_model import DiscoverCastIntent

    if isinstance(intent, DiscoverCastIntent):
        return _settle_exile_offer(host, intent)
    item = _item_by_ref(host, intent.stack_ref)
    card, origin = _pending_cast(host, item, intent.actor, intent.ref)
    if origin is CopyCastOrigin.ORACLE_OUTSIDE:
        if intent.response is None:
            from ..game_object_store import GameObjectStore

            GameObjectStore(host).commit(removals=(card.object_id,))
        else:
            _cast_copy(host, item, intent, card, origin)
        del _item_by_ref(host, intent.stack_ref).context[PENDING]
        return None

    # A declined in-game copy remains until the normal state-based check.
    # Payment retries can restore the stack's stored objects, so reacquire
    # the parent before recording the decision or offering the next copy.
    with host.transaction():
        if intent.response is not None:
            _cast_copy(host, item, intent, card, origin)
        parent = _series_parent(host, _item_by_ref(host, intent.stack_ref), intent.actor)
        series = parent.context[_SERIES]
        series["decisions"].append("decline" if intent.response is None else "cast")
        index = len(series["decisions"])
        if index < len(series["entries"]):
            return (pending_copy_ref(host, item=parent, actor=intent.actor),)
    return ()


def _selected_price(intent, pairs):
    if discover_options_fingerprint(tuple(option for option, _ in pairs)) != intent.options_fingerprint:
        raise GameRuleError("The card copy cast choices changed")
    price_id = intent.response.get("cost_option")
    face = intent.response.get("face")
    matching = tuple(price for offer, price in pairs if price_id in (None, offer["id"])
                     and face in (None, offer.get("face")))
    if len(matching) != 1:
        raise GameRuleError("Choose one currently issued price for the copy")
    return matching[0]


def _cast_copy(host, item, intent, card, origin):
    pairs = _option_pairs(host, intent.actor, card, origin)
    selected = _selected_price(intent, tuple((offer, (offer, price)) for offer, price in pairs))
    offer, price = selected
    response = thaw_value(intent.response)
    if (response.get("card", intent.ref) != intent.ref or response.get("from", origin.zone) != origin.zone
            or response.get("cast_method") is not None):
        raise GameRuleError("The chosen copy or casting method changed")
    if offer.get("face") is not None:
        response["face"] = offer["face"]
    _commit_copy(host, item, intent, card, origin, response, price)


def _commit_copy(host, item, intent, card, origin, response, price):
    from .resolving_cast_payments import commit_resolving_cast

    before = {row.ref for row in host.state.stack}
    response.update(card=card.ref, cost_option=price, auto_pay=True)
    response["from"] = origin.zone
    commit_resolving_cast(host, actor=intent.actor, response=response, origin=origin.zone,
                          payment_id=f"{item.ref}:{origin.prefix}:{card.logical_object_id}",
                          force_without_mana_cost=origin.payment == "free",
                          replacement_selections=intent.replacement_selections)
    spell = host.state.cards[card.object_id]
    row = next((row for row in host.state.stack if row.ref not in before and row.card_object_id == spell.object_id
                and row.kind == "spell" and row.context.get("cast_origin") == origin.zone), None)
    if (spell.zone != "stack" or row is None or spell.owner != intent.actor
            or row.controller != intent.actor):
        raise GameRuleError("The card copy did not become an actual spell")
    if origin is CopyCastOrigin.ORACLE_OUTSIDE:
        from ..zone_object_state import mark_cast_named_outside_copy

        mark_cast_named_outside_copy(spell, intent.stack_ref)
    elif row.default_destination == "battlefield":
        from ..zone_object_state import mark_resolving_graveyard_copy

        mark_resolving_graveyard_copy(spell, intent.stack_ref, zone="stack")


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
