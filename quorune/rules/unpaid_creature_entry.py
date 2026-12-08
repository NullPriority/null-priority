"""Read original creature entry groups from committed zone and cast facts."""

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar

from ..replacement.immutable import thaw_value
from ..source_entry_cast_information import EntryCastInformation


CAPABILITY = "trigger.event.unpaid_creature_entry_group"
CONDITION_FIELD = "unpaid_creature_entry_group_has_first_member"
GROUP_FIELD = "unpaid_creature_entry_members"
GRAVEYARD_COPY_CAPABILITY = "trigger.result.grouped_graveyard_creature_copy"
GRAVEYARD_COPY_CONDITION = "graveyard_creature_entry_group_has_first_member"
GRAVEYARD_COPY_GROUP = "graveyard_creature_entry_members"
GRAVEYARD_COPY_CHOICE = "graveyard_creature_entry_copy"
GRAVEYARD_COPY_COMMIT = "graveyard_creature_entry_copy_member"
GRAVEYARD_COPY_REF_PREFIX = "graveyard_arrival:"
GRAVEYARD_COPY_DEPS = (
    GRAVEYARD_COPY_CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "trigger.usage.once_per_turn", "token.creation.fixed_copy",
)

_GROUP = ContextVar("unpaid_creature_entry_group", default=None)
DEPS = (CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
        "trigger.placement.apnap", "casting.payment.mana_unit_counts", "zone.draw.library_to_hand")


def condition():
    return {"field": CONDITION_FIELD, "op": "eq", "value": True}


def reader_present(host):
    programs = getattr(getattr(host, "semantics", None), "programs_for_event", None)
    return callable(programs) and any(CAPABILITY in getattr(program, "capability_dependencies", ())
                                     and host.semantic_program_is_current_trusted(program)
                                     for program in programs("permanent.enter"))


def _entry_member(occurrence):
    info = EntryCastInformation.from_dict(occurrence.source_entry_cast_information)
    if (info.source.object_id, info.source.logical_object_id) != (occurrence.object_id, occurrence.current_logical_object_id):
        raise ValueError("Entry spend facts belong to another physical arrival")
    from ..zone_trigger_events import sealed_public_characteristic_facts

    facts = sealed_public_characteristic_facts(occurrence.current_characteristics)
    return {"identity": occurrence.current_logical_object_id, "controller": occurrence.current_controller,
            "creature": "creature" in facts["types"],
            "token": occurrence.token, "cast": info.cast is not None,
            "mana": sum(info.mana_spent_counts.amounts) if info.mana_spent_counts is not None else None}


@contextmanager
def capture_batch(host, occurrences):
    unpaid = reader_present(host)
    graveyard = graveyard_copy_reader_present(host)
    if not unpaid and not graveyard:
        yield
        return
    arrivals = tuple(row for row in occurrences if row.destination == "battlefield" and row.origin != "battlefield")
    members = tuple(map(_entry_member, arrivals)) if unpaid else ()
    copy_members = tuple(filter(None, map(_graveyard_copy_member, arrivals))) if graveyard else ()
    token = _GROUP.set((host, members, copy_members, arrivals))
    try:
        yield
    finally:
        _GROUP.reset(token)


def capture_group(host, context, occurrence):
    batch = _GROUP.get()
    if batch is not None and batch[0] is not host:
        batch = None
    result = context
    if reader_present(host):
        members = batch[1] if batch is not None else ()
        if not any(member["identity"] == occurrence.current_logical_object_id for member in members):
            members = (_entry_member(occurrence),)
        result = {**result, GROUP_FIELD: list(members)}
    if graveyard_copy_reader_present(host):
        if batch is not None and any(row.current_logical_object_id == occurrence.current_logical_object_id
                                     for row in batch[3]):
            copy_members = batch[2]
        else:
            member = _graveyard_copy_member(occurrence)
            copy_members = (member,) if member is not None else ()
        if copy_members:
            result = {**result, GRAVEYARD_COPY_GROUP: list(copy_members)}
    return result


def token_members(host, contexts):
    if not reader_present(host):
        return ()
    return tuple({"identity": entry["card_object_identity"], "controller": entry["controller"],
                  "creature": "creature" in entry["types"], "token": True, "cast": False, "mana": None}
                 for entries in contexts for entry in entries)


def condition_actual(value, context, source):
    if thaw_value(value) != condition() or type(value["value"]) is not bool:
        raise ValueError("Unpaid creature arrivals require their exact occurrence condition")
    members = context.get(GROUP_FIELD)
    if not isinstance(members, (list, tuple)) or not members:
        raise ValueError("Unpaid creature arrivals require the original entry batch")
    arrivals = []
    seen = set()
    for member in members:
        if (not isinstance(member, Mapping)
                or set(member) != {"identity", "controller", "creature", "token", "cast", "mana"}
                or any(type(member[field]) is not str or not member[field] for field in ("identity", "controller"))
                or any(type(member[field]) is not bool for field in ("creature", "token", "cast"))
                or member["mana"] is not None and (type(member["mana"]) is not int or member["mana"] < 0)
                or member["identity"] in seen):
            raise ValueError("Malformed original creature arrival")
        seen.add(member["identity"])
        if (member["identity"] == source.logical_object_id
                or member["controller"] == source.controller and member["creature"] and not member["token"]):
            arrivals.append(member)
    return bool(arrivals and arrivals[0]["identity"] == context.get("card_object_identity")
                and all(not member["cast"] or member["mana"] == 0 for member in arrivals))


def runtime_dependencies(program):
    raw = thaw_value(program.event_condition)
    if (CAPABILITY not in getattr(program, "capability_dependencies", ())
            and (not isinstance(raw, dict) or raw.get("field") != CONDITION_FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or raw != condition() or type(raw["value"]) is not bool
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or thaw_value(program.effects) != [{"op":"draw","player":"$controller","count":1,"private":True}]):
        raise ValueError("Unpaid creature entry requires the exact grouped draw trigger")
    return DEPS


def graveyard_copy_reader_present(host):
    from .event_subscriptions import event_has_capability_subscriber

    from .graveyard_entry_counters import CAPABILITY as GRAVEYARD_ENTRY_COUNTER
    return (event_has_capability_subscriber(host, "permanent.enter", GRAVEYARD_COPY_CAPABILITY)
            or event_has_capability_subscriber(host, "permanent.enter", GRAVEYARD_ENTRY_COUNTER))


def _graveyard_copy_member(occurrence):
    if not occurrence.card_object or occurrence.token:
        return None
    source = occurrence.source_entry_cast_information
    cast = EntryCastInformation.from_dict(source) if source is not None else None
    if cast is not None and (cast.source.object_id, cast.source.logical_object_id) != (
            occurrence.object_id, occurrence.current_logical_object_id):
        raise ValueError("Graveyard arrival cast facts belong to another incarnation")
    if occurrence.origin != "graveyard" and not (occurrence.origin == "stack" and cast is not None
                                                   and cast.cast is not None and cast.cast.origin == "graveyard"):
        return None
    from ..zone_trigger_events import sealed_public_characteristic_facts

    if "creature" not in sealed_public_characteristic_facts(occurrence.current_characteristics)["types"]:
        return None
    return {"object_id": occurrence.object_id, "identity": occurrence.current_logical_object_id,
            "controller": occurrence.current_controller}


def graveyard_copy_condition():
    return {"field": GRAVEYARD_COPY_CONDITION, "op": "eq", "value": True}


def graveyard_copy_effect():
    return {"op": "choose_option", "player": "$controller", GRAVEYARD_COPY_CHOICE: 1}


def graveyard_copy_program_dependencies(program):
    raw = thaw_value(program.event_condition)
    marked = any(GRAVEYARD_COPY_CHOICE in effect for effect in program.effects)
    if (not marked and GRAVEYARD_COPY_CAPABILITY not in program.capability_dependencies
            and (not isinstance(raw, Mapping) or raw.get("field") != GRAVEYARD_COPY_CONDITION)):
        return ()
    from .trigger_limits import TriggerLimitSpec

    if (raw != graveyard_copy_condition() or raw["value"] is not True
            or (program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or thaw_value(program.trigger_limit) != TriggerLimitSpec().to_dict()
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or thaw_value(program.effects) != [graveyard_copy_effect()]
            or type(program.effects[0].get(GRAVEYARD_COPY_CHOICE)) is not int
            or "intervening_condition" not in program.coverage):
        raise ValueError("Graveyard arrival copy requires its exact once-per-turn untargeted trigger")
    return GRAVEYARD_COPY_DEPS


def is_closed_graveyard_copy_program(program):
    try:
        required = graveyard_copy_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def graveyard_copy_members(context, *, controller, excluded_id):
    if type(controller) is not str or not controller or type(excluded_id) is not str or not excluded_id:
        raise ValueError("Graveyard arrival copy requires its original source and controller")
    matches = []
    seen = set()
    members = context.get(GRAVEYARD_COPY_GROUP, ())
    if not isinstance(members, (list, tuple)):
        raise ValueError("Graveyard arrivals require their original public entry batch")
    for member in members:
        if (not isinstance(member, Mapping) or set(member) != {"object_id", "identity", "controller"}
                or any(type(value) is not str or not value for value in member.values())
                or member["identity"].rpartition("@")[0] != member["object_id"]
                or member["object_id"] in seen):
            raise ValueError("A graveyard arrival has an invalid original incarnation")
        seen.add(member["object_id"])
        if member["object_id"] != excluded_id and member["controller"] == controller:
            matches.append(member)
    return tuple(matches)


def graveyard_copy_condition_actual(condition, context, source):
    if thaw_value(condition) != graveyard_copy_condition():
        raise ValueError("Graveyard arrivals require their exact original condition")
    members = graveyard_copy_members(context, controller=source.controller, excluded_id=source.object_id)
    return bool(members and members[0]["identity"] == context.get("card_object_identity"))


def graveyard_copy_reference_key(identity):
    return GRAVEYARD_COPY_REF_PREFIX + identity


def _trusted_graveyard_copy_item(host, item, actor):
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (program is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or not is_closed_graveyard_copy_program(program) or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("Graveyard arrival copy requires its original trusted resolving trigger")
    return graveyard_copy_members(
        item.context.get("event_context", item.context), controller=actor, excluded_id=item.source_object_id,
    )


def bind_graveyard_copy_choice(host, item, effect):
    if GRAVEYARD_COPY_CHOICE not in effect:
        return effect
    from ..token_copy_recipes import TokenCopyRecipeSpec
    from ..token_copy_references import COPY_REFERENCE_CONTEXT

    actor = item.controller
    if type(effect.get(GRAVEYARD_COPY_CHOICE)) is not int or effect[GRAVEYARD_COPY_CHOICE] != 1:
        raise ValueError("Graveyard arrival choice has an unsupported version")
    if effect.get("player") not in (actor, "$controller") or effect.get("op") != "choose_option":
        raise ValueError("Graveyard arrival choice changed actor or operation")
    members = _trusted_graveyard_copy_item(host, item, actor)
    references = item.context.get(COPY_REFERENCE_CONTEXT, {})
    options, results = [], {}
    for member in members:
        key = graveyard_copy_reference_key(member["identity"])
        reference = references[key]
        ref = reference["ref"]
        label = reference["snapshot"]["characteristics"]["name"]
        options.append({"id": ref, "label": f"{label} ({ref})"})
        results[ref] = [{"op": "create_token", "controller": actor, "quantity": 1,
                         "copy_spec": TokenCopyRecipeSpec("event_object").to_dict(), GRAVEYARD_COPY_COMMIT: key}]
    return {"op": "choose_option", "player": actor, "prompt": "Choose one qualifying creature to copy.",
            "options": options, "then_by_choice": results}


def selected_graveyard_copy_reference(host, item, effect, actor):
    from ..token_copy_references import named_occurrence_copy_reference

    members = _trusted_graveyard_copy_item(host, item, actor)
    key = effect[GRAVEYARD_COPY_COMMIT]
    if (type(key) is not str or key not in {graveyard_copy_reference_key(row["identity"]) for row in members}
            or effect.get("controller") != actor or type(effect.get("quantity")) is not int
            or effect["quantity"] != 1):
        raise ValueError("The selected copy model must be one qualifying original graveyard arrival")
    return named_occurrence_copy_reference(host, item, key)
