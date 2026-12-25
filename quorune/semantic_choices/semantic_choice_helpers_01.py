"""Shared exact-clone helpers consolidated from p2_b*_choices.py (module semantic_choice_helpers_01)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable, Mapping as TypingMapping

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


def shared_extract_selected_refs_for_keys(
    response: Any, field_name: str, list_keys: tuple[str, ...],
    single_keys: tuple[str, ...] = (), *, unsupported_label: str = "choice",
) -> tuple[str, ...]:
    if isinstance(response, TypingMapping):
        for key in (field_name, *list_keys):
            if key in response:
                raw = response[key]
                break
        else:
            for key in single_keys:
                if key in response:
                    raw = (response[key],)
                    break
            else:
                raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,)
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported {unsupported_label} response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


def shared_extract_strict_ref_tuple_for_keys(
    response: Any, field_name: str, fallback_keys: tuple[str, ...], *,
    allow_none: bool = True, decline_tokens: tuple[str, ...] = (), allow_sets: bool = False,
    skip_empty: bool = False, reject_empty: bool = False, dedup: bool = False,
    return_empty_on_miss: bool = False,
    entry_error: str = "Multi-ref response entries must be strings",
    error_template: str = "Unsupported multi-ref response: {type}", label: str = "",
) -> tuple[str, ...]:
    keys = (field_name, *fallback_keys)
    seq_types: tuple[type, ...] = (list, tuple, set, frozenset) if allow_sets else (list, tuple)

    def _walk(value: Any) -> tuple[str, ...]:
        if allow_none and value is None:
            return ()
        if isinstance(value, str):
            if decline_tokens:
                return () if value.lower() in decline_tokens else (value,)
            return (value,) if value else ()
        if isinstance(value, seq_types):
            out: list[str] = []
            for entry in value:
                if not isinstance(entry, str) or (reject_empty and not entry):
                    raise SemanticChoiceError(entry_error.format(
                        field=field_name, entry=entry, entry_type=type(entry).__name__, response=value, label=label,
                    ))
                if (skip_empty and not entry) or (dedup and entry in out):
                    continue
                out.append(entry)
            return tuple(out)
        if isinstance(value, TypingMapping):
            for key in keys:
                if key in value:
                    return _walk(value[key])
            if return_empty_on_miss:
                return ()
        raise SemanticChoiceError(error_template.format(
            field=field_name, type=type(value).__name__, response=value, label=label,
        ))

    return _walk(response)


def shared_extract_coerced_ref_tuple_for_keys(
    response: Any, field_name: str, fallback_keys: tuple[str, ...], *,
    strip: bool = False, dedup: bool = False, skip_falsy: bool = False,
    return_empty_on_unsupported: bool = False,
    error_template: str = "Unsupported choice response: {type}",
) -> tuple[str, ...]:
    keys = (field_name, *fallback_keys)

    def _walk(value: Any) -> tuple[str, ...]:
        if value is None:
            return ()
        if isinstance(value, str):
            text = value.strip() if strip else value
            return (text,) if text else ()
        if isinstance(value, (list, tuple)):
            out: list[str] = []
            for item in value:
                if (not item) if skip_falsy else (item is None):
                    continue
                s = str(item).strip() if strip else str(item)
                if s and (not dedup or s not in out):
                    out.append(s)
            return tuple(out)
        if isinstance(value, TypingMapping):
            for key in keys:
                if key in value:
                    return _walk(value[key])
            return ()
        if return_empty_on_unsupported:
            return ()
        raise SemanticChoiceError(error_template.format(type=type(value).__name__))

    return _walk(response)


def shared_extract_attr_or_mapping_refs(response: Any, field_name: str, *, single: bool = False) -> Any:
    raw: Any = None
    if isinstance(response, TypingMapping):
        keys = (field_name, "refs", "ref", "value", "choices") if single else (field_name, "refs", "value", "choices")
        for key in keys:
            if key in response:
                raw = response[key]
                break
    elif hasattr(response, field_name):
        raw = getattr(response, field_name)
    elif hasattr(response, "values") and not isinstance(response, (str, bytes)):
        raw = getattr(response, "values")
    else:
        raw = response
    if raw is None or raw == "" or raw == ():
        if single:
            raise SemanticChoiceError(f"Expected exactly 1 object ref for {field_name!r}, got empty response")
        return ()
    if isinstance(raw, str):
        return raw if single else (raw,)
    if isinstance(raw, (list, tuple, set, frozenset)):
        items = tuple(str(r) for r in raw if r is not None and str(r))
        if single:
            if len(items) != 1:
                raise SemanticChoiceError(f"Expected exactly 1 object ref for {field_name!r}, got {len(items)}")
            return items[0]
        return items
    raise SemanticChoiceError(f"Invalid object choice response for {field_name!r}: {response!r}")


def shared_extract_first_stripped_ref_for_keys(
    response: Any, field_name: str, primary_keys: tuple[str, ...],
    secondary_keys: tuple[str, ...] = ("target_refs", "selected_refs", "chosen_refs", "refs"),
    *, decline_first: bool = False,
) -> str:
    all_primary = (field_name, *primary_keys)

    def _walk(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, (list, tuple)):
            for item in value:
                found = _walk(item)
                if found:
                    return found
            return ""
        if isinstance(value, TypingMapping):
            if decline_first and (value.get("decline") is True or value.get("skip") is True):
                return ""
            for key in all_primary:
                if key in value:
                    return _walk(value[key])
            for key in secondary_keys:
                if key in value:
                    return _walk(value[key])
            return ""
        raise SemanticChoiceError(f"Unsupported choice response: {type(value).__name__}")

    return _walk(response)


def shared_extract_single_ref_for_keys(
    response: Any, field_names: str | tuple[str, ...], fallback_keys: tuple[str, ...], *,
    allow_none: bool = False, allow_empty_list: bool = False, non_empty: bool = False,
    strip: bool = False, decline_tokens: tuple[str, ...] = (), list_error: str | None = None,
    error_template: str = "Unsupported single-ref response: {type}",
) -> str:
    keys = (*( (field_names,) if isinstance(field_names, str) else field_names ), *fallback_keys)
    label = field_names if isinstance(field_names, str) else (field_names[0] if field_names else "")

    def _walk(value: Any) -> str:
        if allow_none and value is None:
            return ""
        if isinstance(value, str):
            if decline_tokens:
                return "" if value.lower() in decline_tokens else value
            text = value.strip() if strip else value
            if not non_empty or text:
                return text
        elif isinstance(value, (list, tuple)):
            if allow_empty_list and not value:
                return ""
            if len(value) == 1 and isinstance(value[0], str):
                text = value[0].strip() if strip else value[0]
                if not non_empty or text:
                    return text
            if list_error is not None:
                raise SemanticChoiceError(list_error.format(field=label, response=value, length=len(value)))
        elif isinstance(value, TypingMapping):
            for key in keys:
                if key in value:
                    return _walk(value[key])
        raise SemanticChoiceError(error_template.format(field=label, type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_flat_single_ref_for_keys(
    response: Any, field_name: str, fallback_keys: tuple[str, ...], *,
    non_empty: bool = False, error_template: str = "Expected single ref for '{field}', got {type}",
) -> str:
    if isinstance(response, str) and (not non_empty or response):
        return response
    if isinstance(response, TypingMapping):
        for key in (field_name, *fallback_keys):
            val = response.get(key)
            if isinstance(val, str) and (not non_empty or val):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    raise SemanticChoiceError(error_template.format(field=field_name, type=type(response).__name__, response=response))


def shared_extract_optional_ref_strict_for_keys(
    response: Any, field_name: str, fallback_keys: tuple[str, ...], *,
    empty_value: str | None = None, strip: bool = False, decline_tokens: tuple[str, ...] = (),
    empty_seq_and_str_as_empty: bool = False, allow_single_none: bool = False,
    preserve_empty_list_elem: bool = False, reject_duplicates: bool = False,
    check_decline_truthy: bool = False, return_empty_on_miss: bool = False,
    return_empty_on_empty_mapping: bool = False, raise_on_bad_list: bool = False,
    list_error: str | None = None,
    error_template: str = "Expected optional object ref for '{field}', got {response!r}",
) -> Any:
    keys = (field_name, *fallback_keys)

    def _walk(value: Any) -> Any:
        if value is None or (empty_seq_and_str_as_empty and (value == "" or value == [] or value == ())):
            return empty_value
        if isinstance(value, str):
            text = value.strip() if strip else value
            if decline_tokens:
                return empty_value if text.lower() in decline_tokens else text
            return text if text else empty_value
        if isinstance(value, (list, tuple)):
            if reject_duplicates:
                if not all(isinstance(r, str) for r in value):
                    raise SemanticChoiceError(f"Expected string refs for '{field_name}', got {value!r}")
                if len(set(value)) != len(value):
                    raise SemanticChoiceError(f"Duplicate refs for '{field_name}': {value!r}")
                if len(value) > 1:
                    raise SemanticChoiceError(f"Expected at most 1 ref for '{field_name}', got {len(value)}")
                return value[0] if value else empty_value
            if not value:
                return empty_value
            if len(value) == 1 and isinstance(value[0], str):
                text = value[0].strip() if strip else value[0]
                return text if (preserve_empty_list_elem or text) else empty_value
            if allow_single_none and len(value) == 1 and value[0] is None:
                return empty_value
            if raise_on_bad_list and list_error is not None:
                raise SemanticChoiceError(list_error.format(field=field_name, response=value, length=len(value)))
        elif isinstance(value, TypingMapping):
            if check_decline_truthy and value.get("decline"):
                return empty_value
            for key in keys:
                if key in value:
                    return _walk(value[key])
            if return_empty_on_miss or (return_empty_on_empty_mapping and not value):
                return empty_value
        raise SemanticChoiceError(error_template.format(field=field_name, type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_scalar_for_keys(
    response: Any, field_name: str, fallback_keys: tuple[str, ...], *,
    recursive: bool = False, allow_single_seq: bool = False, lower: bool = False,
    error_template: str = "Unsupported scalar response for {field}: {type}",
) -> str:
    keys = (field_name, *fallback_keys)

    def _walk(value: Any) -> str:
        if isinstance(value, str):
            return value.lower() if lower else value
        if allow_single_seq and isinstance(value, (list, tuple)) and len(value) == 1 and isinstance(value[0], str):
            return value[0].lower() if lower else value[0]
        if isinstance(value, TypingMapping):
            for key in keys:
                if key in value:
                    if recursive:
                        return _walk(value[key])
                    item = value[key]
                    if isinstance(item, str):
                        return item.lower() if lower else item
        raise SemanticChoiceError(error_template.format(field=field_name, type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_bool_for_keys(
    response: Any, keys: tuple[str, ...], *, true_tokens: tuple[str, ...] = (),
    false_tokens: tuple[str, ...] = (), allow_none: bool = False, default: bool = False,
    error_template: str = "Unsupported boolean response: {response!r}", field_name: str = "",
) -> bool:
    def _walk(value: Any) -> bool:
        if allow_none and value is None:
            return default
        if isinstance(value, bool):
            return value
        if (true_tokens or false_tokens) and isinstance(value, str):
            low = value.strip().lower()
            if low in true_tokens:
                return True
            if low in false_tokens:
                return False
        if isinstance(value, TypingMapping):
            for key in keys:
                if key in value:
                    return _walk(value[key])
        raise SemanticChoiceError(error_template.format(field=field_name, response=value, type=type(value).__name__))

    return _walk(response)


def shared_require_continuation_player_and_candidates(
    continuation: Any,
    query: Any,
    *,
    error_message: str,
    candidates_key: str = "_candidates",
    error_cls: type[Exception] = SemanticChoiceError,
) -> tuple[TypingMapping[str, Any], str, TypingMapping[str, Any]]:
    effect = continuation.effect
    player = effect.get("player")
    candidates = effect.get(candidates_key)
    if (
        type(player) is not str
        or player not in query.active_seats
        or not isinstance(candidates, TypingMapping)
    ):
        raise error_cls(error_message)
    return effect, player, candidates


def shared_extract_single_candidate_card_ref(
    response: TypingMapping[str, Any],
    candidates: TypingMapping[str, Any],
    *,
    count_message: str,
    illegal_message_fmt: str,
    error_cls: type[Exception] = SemanticChoiceError,
) -> tuple[str, Any]:
    selected = response.get("cards", ())
    if not isinstance(selected, (list, tuple)) or len(selected) != 1:
        raise error_cls(count_message)
    ref = selected[0]
    if type(ref) is not str or ref not in candidates:
        raise error_cls(illegal_message_fmt.format(ref=ref))
    return ref, candidates[ref]


def shared_validate_frozen_instruction_optional_single_card(
    effect: TypingMapping[str, Any],
    base: TypingMapping[str, Any],
    player: str,
    query: Any,
    response: TypingMapping[str, Any],
    *,
    instruction_fn: Callable[[str], TypingMapping[str, Any]],
    frozen_map_cls: type[Any] = FrozenMap,
    unavailable_message: str,
    count_message: str,
    illegal_message: str,
    error_cls: type[Exception] = SemanticChoiceError,
) -> str | None:
    if (
        "candidates" not in effect
        or type(base.get("schema_version")) is not int
        or base != frozen_map_cls(instruction_fn(player))
        or player not in query.active_seats
    ):
        raise error_cls(unavailable_message)
    selected = response.get("cards")
    if not isinstance(selected, (list, tuple)) or len(selected) > 1:
        raise error_cls(count_message)
    if not selected:
        return None
    ref, = selected
    if type(ref) is not str or ref not in effect["candidates"]:
        raise error_cls(illegal_message)
    return ref


def shared_resolve_typed_candidate_row(
    query: Any,
    player: str,
    ref: str,
    expected_logical: Any,
    *,
    zones: tuple[str, ...],
    required_type: str,
) -> Any | None:
    row = query.object(ref, zones=zones)
    if (
        row is None
        or row.owner != player
        or row.logical_object_id != expected_logical
        or required_type not in {str(t).casefold() for t in row.types}
    ):
        return None
    return row
