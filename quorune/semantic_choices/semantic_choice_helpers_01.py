"""Shared exact-clone helpers consolidated from p2_b*_choices.py (module semantic_choice_helpers_01)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Mapping as TypingMapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.semantic_runtime_helpers_03 import (
    shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref,
)
from .model import SemanticChoiceError

def shared_extract_str_01e289f5(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ""
                if isinstance(val, (list, tuple)):
                    return str(val[0]) if val else ""
                return str(val)
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_selected_refs_895a3c83(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "refs" in response:
            raw = response["refs"]
        elif "target_ref" in response:
            raw = (response["target_ref"],)
        elif "object_ref" in response:
            raw = (response["object_ref"],)
        elif "selected_ref" in response:
            raw = (response["selected_ref"],)
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,)
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


def shared_extract_selected_refs_0afef171(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "target_refs" in response:
            raw = response["target_refs"]
        elif "refs" in response:
            raw = response["refs"]
        elif "target_ref" in response:
            raw = (response["target_ref"],)
        elif "object_ref" in response:
            raw = (response["object_ref"],)
        elif "selected_ref" in response:
            raw = (response["selected_ref"],)
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,)
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


def shared_extract_single_ref_da9b516e(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "selected_ref", "ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single ref string response for '{field_name}', got {type(response).__name__}"
    )


def shared_resolve_choice_source_ids(effect: TypingMapping[str, Any], context: Any) -> tuple[str, str]:
    """Fill the missing legacy choice source identifier through the existing card lookup."""
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref


def shared_resolve_actor_d65c6cbd(effect: Mapping[str, Any], context: Any) -> str:
    actor = str(effect.get("_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor


def shared_extract_teamwork_fields_30ac214a(
    effect: Mapping[str, Any],
    default_threshold: int,
) -> tuple[int, bool, tuple[str, ...], bool]:
    threshold = int(effect.get("threshold", default_threshold))
    used_teamwork = bool(effect.get("used_teamwork", False))
    raw_refs = effect.get("teamwork_refs") or ()
    teamwork_refs = tuple(str(r) for r in raw_refs if r)
    already_paid = bool(effect.get("teamwork_already_paid", False))
    return threshold, used_teamwork, teamwork_refs, already_paid


def shared_extract_str_tuple_3b3656ea(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x)
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ()
                if isinstance(val, str):
                    return (val,) if val else ()
                if isinstance(val, (list, tuple)):
                    return tuple(str(x) for x in val if x)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_selected_refs_dffa2074(response: Mapping[str, Any], key: str) -> tuple[str, ...]:
    if key in response:
        raw = response[key]
    elif "selected" in response:
        raw = response["selected"]
    elif "value" in response:
        raw = response["value"]
    else:
        raw = ()
    if raw is None or raw == "":
        return ()
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if v)
    return ()


def shared_extract_ref_a51c3ee8(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single object ref response for '{field_name}', got {type(response).__name__}"
    )


def shared_host_from_context_29cd3880(context: Any) -> Any:
    query = getattr(context, "query", None)
    if query is not None:
        host = getattr(query, "host", None)
        if host is not None:
            return host
    return getattr(context, "host", None)


def shared_is_targetable_by_9f2f4d26(row: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in row.keywords}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def shared_row_mana_value_01e1a63a(row: Any) -> int:
    raw = row.mana_value
    if type(raw) is int:
        return max(0, raw)
    if type(raw) is float:
        return max(0, int(raw))
    return 0


def shared_extract_optional_str_ba64c083(response: Any, *field_names: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response if response else None
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                return str(val) if val is not None and str(val) else None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_mode_c8f0ab1d(response: Any) -> str:
    if isinstance(response, Mapping):
        for key in ("mode", "selected_mode", "value"):
            if key in response and response[key]:
                return str(response[key])
        return ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported mode response: {type(response).__name__}")


def shared_extract_str_tuple_f5cc5943(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x is not None and str(x))
    return ()


def shared_extract_selected_refs_477bc153(response: Any) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get("objects") or response.get("selected_refs") or ()
    else:
        raw = getattr(response, "selected_refs", ()) or ()
    return tuple(str(r) for r in raw)


# Recursive codecs keep each legacy key order, coercion and error contract.


def _extract_single_text(response: Any, field_name: str, expected_kind: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, TypingMapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_text(response[key], field_name, expected_kind)
    raise SemanticChoiceError(
        f"Expected single {expected_kind} for '{field_name}', got {response!r}"
    )


def shared_extract_single_ref_values(response: Any, field_name: str) -> str:
    return _extract_single_text(response, field_name, "object ref")


def shared_extract_single_text_value(response: Any, field_name: str) -> str:
    return _extract_single_text(response, field_name, "value")


def shared_extract_single_for_keys(
    response: Any,
    field_name: str,
    fallback_keys: tuple[str, ...],
    *,
    kind_label: str = "single-ref",
) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, TypingMapping):
        for key in (field_name, *fallback_keys):
            if key in response:
                return shared_extract_single_for_keys(
                    response[key],
                    field_name,
                    fallback_keys,
                    kind_label=kind_label,
                )
    raise SemanticChoiceError(f"Unsupported {kind_label} response: {type(response).__name__}")


def shared_extract_optional_ref_for_keys(
    response: Any,
    field_name: str,
    fallback_keys: tuple[str, ...],
    *,
    check_decline: bool = False,
) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, TypingMapping):
        for key in (field_name, *fallback_keys):
            if key in response:
                return shared_extract_optional_ref_for_keys(
                    response[key],
                    field_name,
                    fallback_keys,
                    check_decline=check_decline,
                )
        if check_decline and (response.get("decline") is True or response.get("skip") is True):
            return None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_flat_str_for_keys(
    response: Any,
    field_name: str,
    fallback_keys: tuple[str, ...],
    *,
    error_label: str = "scalar string",
) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, TypingMapping):
        for key in (field_name, *fallback_keys):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected {error_label} response for '{field_name}', got {type(response).__name__}"
    )


def shared_extract_single_ref_target_aliases(response: Any, field_name: str) -> str:
    return shared_extract_single_for_keys(
        response,
        field_name,
        (
            "target_ref",
            "object_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ),
    )


def shared_extract_optional_ref_with_card_alias(response: Any, field_name: str) -> str | None:
    return shared_extract_optional_ref_for_keys(
        response,
        field_name,
        (
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ),
    )


def shared_extract_optional_ref_chosen_first(response: Any, field_name: str) -> str | None:
    return shared_extract_optional_ref_for_keys(
        response,
        field_name,
        (
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ),
        check_decline=True,
    )


def shared_extract_string_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, TypingMapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return shared_extract_string_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


def shared_extract_str_tuple_recursive(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x is not None and str(x))
    if isinstance(response, TypingMapping):
        for key in field_names:
            if key in response:
                return shared_extract_str_tuple_recursive(response[key], *field_names)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_first_stripped_ref(response: Any, field_name: str = "target_ref") -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = shared_extract_first_stripped_ref(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, TypingMapping):
        for key in (field_name, "target_ref", "selected_ref", "chosen_ref", "ref"):
            if key in response:
                return shared_extract_first_stripped_ref(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return shared_extract_first_stripped_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def shared_extract_optional_ref_target_first(response: Any, field_name: str) -> str | None:
    return shared_extract_optional_ref_for_keys(
        response,
        field_name,
        (
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ),
    )


def shared_extract_multi_refs_with_decline(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "decline", "none"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, TypingMapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return shared_extract_multi_refs_with_decline(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


def shared_extract_first_stripped_ref_decline_first(
    response: Any,
    field_name: str = "target_ref",
) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = shared_extract_first_stripped_ref_decline_first(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, TypingMapping):
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        for key in (field_name, "target_ref", "selected_ref", "chosen_ref", "ref"):
            if key in response:
                return shared_extract_first_stripped_ref_decline_first(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return shared_extract_first_stripped_ref_decline_first(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def shared_extract_refs_target_object_selected(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(item) for item in response if item is not None and str(item))
    if isinstance(response, TypingMapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return shared_extract_refs_target_object_selected(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_scalar_choice_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, TypingMapping):
        for key in (field_name, "value", "choice", "selected", "ref", "target"):
            val = response.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0].strip()
    val = getattr(response, "value", None)
    if isinstance(val, str) and val.strip():
        return val.strip()
    values = getattr(response, "values", None)
    if isinstance(values, TypingMapping):
        inner = values.get(field_name)
        if isinstance(inner, str) and inner.strip():
            return inner.strip()
    raise SemanticChoiceError(f"Missing scalar choice value for field {field_name!r}.")


def shared_extract_ref_list_with_decline(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "none", "decline"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, TypingMapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return shared_extract_ref_list_with_decline(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


def shared_extract_single_ref_object_selected(response: Any, field_name: str) -> str:
    return shared_extract_single_for_keys(
        response,
        field_name,
        (
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
        ),
    )


def shared_optional_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def shared_extract_single_ref_refs_choices(response: Any, field_name: str) -> str:
    """Extract a single object ref from common response shapes."""
    raw: Any = None
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "refs" in response:
            raw = response["refs"]
        elif "ref" in response:
            raw = response["ref"]
        elif "value" in response:
            raw = response["value"]
        elif "choices" in response:
            raw = response["choices"]
    elif hasattr(response, field_name):
        raw = getattr(response, field_name)
    elif hasattr(response, "values") and not isinstance(response, (str, bytes)):
        raw = getattr(response, "values")
    else:
        raw = response

    if raw is None or raw == "" or raw == ():
        return ""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, (list, tuple, set, frozenset)):
        items = [str(r) for r in raw if r is not None and str(r)]
        if len(items) != 1:
            raise SemanticChoiceError(
                f"Expected exactly 1 object ref for {field_name!r}, got {len(items)}"
            )
        return items[0]
    raise SemanticChoiceError(
        f"Invalid object choice response for {field_name!r}: {response!r}"
    )


def shared_extract_optional_str_recursive(response: Any, *field_names: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                return shared_extract_optional_str_recursive(response[key], *field_names)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        raw = response.get(field_name)
        if raw is None and "value" in response:
            raw = response.get("value")
        return str(raw) if raw is not None else ""
    if hasattr(response, field_name):
        raw = getattr(response, field_name)
        return str(raw) if raw is not None else ""
    return str(response) if response is not None else ""


def shared_resolve_controller_from_effect_or_item(effect: Mapping[str, Any], item: Any) -> str:
    raw = str(effect.get("controller") or getattr(item, "controller", "") or "")
    if raw == "$controller":
        return str(getattr(item, "controller", "") or "")
    return raw


def shared_parse_selected_triples(raw: Any) -> list[tuple[str, str, str]]:
    result: list[tuple[str, str, str]] = []
    if not raw:
        return result
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 3:
            result.append((str(entry[0]), str(entry[1]), str(entry[2])))
    return result


def shared_extract_nonneg_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return default


def shared_eligible_graveyard_creature_candidates(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)
