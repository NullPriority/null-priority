"""Lower the source-bound Mentor keyword into its ordinary triggered program."""

from quorune.characteristic_evaluation import type_parts

from .context import PackError


_MENTOR = "ability.trigger.mentor.v1"
_MENTOR_CAPABILITIES = {"counter.producer.mentor"}


def _version_one(value):
    return type(value) is int and value == 1


def _native_source(context, ability, role):
    if (context.schema_version not in {5, 6} or context.current_face is None
            or context.current_face.face_id != "front" or not context.is_current_face(ability)):
        return False
    prefix = f"{context.record.oracle_id}:{role}:front:n"
    number = ability.key.removeprefix(prefix)
    return (
        ability.key.startswith(prefix) and number.isascii() and number.isdecimal()
        and number[0] != "0" and len(number) <= 10 and int(number) <= 2**32 - 1
        and ability.active_zone == "battlefield" and not ability.requires_arbiter
        and ability.trust_level == "trusted" and ability.trigger_limit is None
        and ability.target_schema is None and ability.cost_schema is None
        and ability.destination is None and ability.provenance.get("face_id") == "front"
    )


def lower_mentor(context, ability):
    if not any(handler.get("handler_id") == _MENTOR for handler in ability.handlers):
        return None
    if (
        not _native_source(context, ability, "static")
        or "creature" not in type_parts(context.current_face.type_line)[0]
        or ability.event != "continuous" or ability.event_condition is not None or ability.effects
        or ability.provenance.get("template_id") != "printed-keyword-list-v1"
        or len(ability.handlers) != 1
        or set(ability.coverage) != {"generated_oracle_ir", "runtime_static_handler", "mentor"}
        or set(ability.capability_dependencies) != _MENTOR_CAPABILITIES
    ):
        raise PackError("Mentor requires its exact printed trigger-bearing source")
    handler = ability.handlers[0]
    value = (handler.get("fragment") or {}).get("value") or {}
    if (
        not _version_one(handler.get("schema_version"))
        or not _version_one(value.get("schema_version"))
        or not _version_one(value.get("amount"))
        or handler != {
            "handler_id": _MENTOR, "event": "continuous", "schema_version": 1,
            "fragment": {
                "kind": "combat_keyword_trigger",
                "value": {"kind": "mentor", "amount": 1, "schema_version": 1},
            },
        }
    ):
        raise PackError("unsupported Mentor source component")
    return {
        "kind": {"kind": "triggered", "event": "self_attacked"},
        "targets": ["mentor_attacking_creature"],
        "instructions": [
            {"op": "add_counters", "target": 0, "count": 1, "kind": "plus_one_plus_one"},
        ],
        "printed_keyword": "mentor",
    }
