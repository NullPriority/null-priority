"""Shared TypingMapping choice-extractor helpers (overflow from semantic_choice_helpers_01)."""
from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from typing import Any, Mapping as TypingMapping, NoReturn

from .model import SemanticChoiceError


def shared_extract_coerced_single_ref(
    response: Any, primary_keys: tuple[str, ...],
    list_keys: tuple[str, ...] = ("selected_refs", "target_refs", "refs"), *,
    first_present_key: bool = False, check_str_nonempty: bool = False,
    require_nonempty_top_list: bool = False, unsupported_label: str = "choice",
) -> str:
    if isinstance(response, TypingMapping):
        for key in primary_keys:
            if first_present_key:
                if key in response:
                    val = response[key]
                    if val is None:
                        return ""
                    return (str(val[0]) if val else "") if isinstance(val, (list, tuple)) else str(val)
            elif check_str_nonempty:
                val = response.get(key)
                if val is not None and str(val):
                    return str(val)
            elif key in response and response[key]:
                return str(response[key])
        for key in list_keys:
            val = response.get(key)
            if isinstance(val, (list, tuple)) and val:
                return str(val[0])
        return ""
    if isinstance(response, (list, tuple)) and (not require_nonempty_top_list or response):
        return str(response[0]) if response else ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported {unsupported_label} response: {type(response).__name__}")


def shared_extract_flat_str_choice(
    response: Any, keys: tuple[str, ...], *, strip: bool = False, error_label: str = "player choice",
) -> str:
    if isinstance(response, TypingMapping):
        for key in keys:
            val = response.get(key)
            if isinstance(val, str):
                text = val.strip() if strip else val
                if text:
                    return text
        return ""
    if isinstance(response, str):
        return response.strip() if strip else response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported {error_label} response: {type(response).__name__}")


def shared_extract_target_ref_from_item_and_effect(
    item: Any, effect: TypingMapping[str, Any],
    effect_keys: tuple[str, ...], target_keys: tuple[str, ...],
) -> str:
    def _from_entry(entry: Any, allow_attr: bool) -> str | None:
        if isinstance(entry, str) and entry.strip():
            return entry.strip()
        if isinstance(entry, TypingMapping):
            ref = next((entry.get(k) for k in target_keys if entry.get(k)), None)
            if ref:
                return str(ref).strip()
        if allow_attr:
            ref = getattr(entry, "ref", None) or getattr(entry, "object_id", None)
            if ref:
                return str(ref).strip()
        return None

    for key in effect_keys:
        found = _from_entry(effect.get(key), False)
        if found:
            return found
    for target in getattr(item, "targets", ()) or ():
        found = _from_entry(target, True)
        if found:
            return found
    return ""


def shared_extract_optional_str_recursive_tm(
    response: Any, field_names: tuple[str, ...], *,
    fallback_keys: tuple[str, ...] = (), empty_value: str | None = None,
    allow_list: bool = True, first_elem_only: bool = False, coerce_first_elem: bool = False,
    max_one_error: str | None = None, drop_keys_on_recurse: bool = False,
) -> str | None:
    def _walk(value: Any, active_keys: tuple[str, ...]) -> Any:
        if value is None:
            return empty_value
        if isinstance(value, str):
            return value if value else empty_value
        if allow_list and isinstance(value, (list, tuple)):
            if max_one_error is not None and len(value) > 1:
                raise SemanticChoiceError(max_one_error.format(length=len(value)))
            if first_elem_only:
                return (str(value[0]) if value else empty_value) if coerce_first_elem else (str(value[0]) if value and value[0] else empty_value)
            for item in value:
                if item is not None and str(item):
                    return str(item)
            return empty_value
        if isinstance(value, TypingMapping):
            for key in active_keys:
                if key in value:
                    return _walk(value[key], fallback_keys if drop_keys_on_recurse else active_keys)
            return empty_value
        raise SemanticChoiceError(f"Unsupported choice response: {type(value).__name__}")

    return _walk(response, (*field_names, *fallback_keys))


def shared_extract_optional_single_ref_from_field(
    response: Any, field_name: str, *, require_mapping: bool = True, allow_empty_tokens: bool = False,
    non_mapping_error: str = "expected response mapping",
    bad_list_error: str = "Expected 0 or 1 card ref for {field!r}, got {raw!r}",
    top_bad_list_error: str | None = None,
    bad_type_error: str = "Expected string, list, or None for {field!r}, got {raw!r}",
) -> str | None:
    from_mapping = require_mapping
    if require_mapping:
        if not isinstance(response, TypingMapping):
            raise SemanticChoiceError(non_mapping_error)
        raw = response.get(field_name)
    else:
        if allow_empty_tokens and (response is None or response == "" or response == [] or response == ()):
            return None
        if isinstance(response, TypingMapping):
            from_mapping = True
            raw = response.get(field_name)
        elif isinstance(response, (str, list, tuple)):
            raw = response
        else:
            raise SemanticChoiceError(non_mapping_error.format(field=field_name, type=type(response).__name__))
    if raw is None or (allow_empty_tokens and (raw == "" or raw == [] or raw == ())):
        return None
    if isinstance(raw, str):
        return raw if raw else None
    if isinstance(raw, (list, tuple)):
        if len(raw) == 0:
            return None
        if len(raw) == 1 and isinstance(raw[0], str) and (allow_empty_tokens or raw[0]):
            return raw[0]
        tmpl = top_bad_list_error if (top_bad_list_error is not None and not from_mapping) else bad_list_error
        raise SemanticChoiceError(tmpl.format(field=field_name, raw=raw, length=len(raw)))
    raise SemanticChoiceError(bad_type_error.format(field=field_name, raw=raw))


def shared_extract_optional_single_ref_recursive(
    response: Any, field_name: str, fallback_keys: tuple[str, ...], *,
    secondary_list_keys: tuple[str, ...] = (), empty_value: str | None = None,
    allow_none: bool = True, allow_empty_list: bool = True, require_nonempty: bool = False,
    allow_int: bool = False, decline_tokens: tuple[str, ...] = (),
    recurse_single_list: bool = False, first_nonempty_list: bool = False,
    list_error: str | None = None,
    error_template: str = "Unsupported optional single-ref response: {type}",
) -> Any:
    keys = (field_name, *fallback_keys)

    def _walk(value: Any) -> Any:
        if allow_none and value is None:
            return empty_value
        if isinstance(value, str):
            if decline_tokens and value.lower() in decline_tokens:
                return empty_value
            if not require_nonempty or value:
                return value
        elif allow_int and isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        elif isinstance(value, (list, tuple)):
            if first_nonempty_list:
                for item in value:
                    if item is not None and str(item):
                        return str(item)
            else:
                if allow_empty_list and len(value) == 0:
                    return empty_value
                if len(value) == 1:
                    if recurse_single_list:
                        return _walk(value[0])
                    if isinstance(value[0], str):
                        return empty_value if (decline_tokens and value[0].lower() in decline_tokens) else value[0]
                if list_error is not None:
                    raise SemanticChoiceError(list_error.format(field=field_name, response=value, length=len(value)))
        elif isinstance(value, TypingMapping):
            for key in keys:
                if key in value:
                    return _walk(value[key])
            for key in secondary_list_keys:
                sub = value.get(key)
                if isinstance(sub, (list, tuple)) and len(sub) == 1 and isinstance(sub[0], str):
                    return sub[0]
        raise SemanticChoiceError(error_template.format(field=field_name, type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_validated_ref_list(
    response: Any, field_name: str, *, fallback_keys: tuple[str, ...] = (),
    source_mode: str = "mapping_get", seq_mode: str = "coerced",
    strip: bool = False, falsy_as_empty: bool = False, allow_none: bool = True,
    falsy_raw_as_empty: bool = False, empty_tokens_as_empty: bool = False,
    allow_scalar_fallback: bool = False, return_empty_on_bad_type: bool = False,
    bad_payload_error: str = "Invalid selection payload for {field!r}: {raw!r}",
    bad_elem_error: str = "All refs in '{field}' must be strings",
    bad_resp_error: str = "Unsupported choice response: {type}",
) -> tuple[str, ...]:
    if source_mode == "mapping_get":
        if not isinstance(response, TypingMapping):
            raise SemanticChoiceError(bad_resp_error.format(field=field_name, type=type(response).__name__))
        raw = response.get(field_name)
    elif source_mode == "mapping_or_attr":
        raw = response.get(field_name) if isinstance(response, TypingMapping) else getattr(response, field_name, None)
    elif source_mode == "mapping_or_self":
        if empty_tokens_as_empty and (response is None or response == "" or response == [] or response == ()):
            return ()
        raw = response.get(field_name, ()) if isinstance(response, TypingMapping) else response
    elif source_mode == "mapping_keys":
        if response is None:
            return ()
        if isinstance(response, TypingMapping):
            for key in (field_name, *fallback_keys):
                if key in response:
                    raw = response[key]
                    break
            else:
                return ()
        elif isinstance(response, (str, list, tuple)):
            raw = response
        else:
            raise SemanticChoiceError(bad_resp_error.format(field=field_name, type=type(response).__name__))
    else:
        raise ValueError(f"Unknown source_mode: {source_mode}")

    if (allow_none and raw is None) or (falsy_raw_as_empty and not raw):
        return ()
    if empty_tokens_as_empty and (raw is None or raw == "" or raw == [] or raw == ()):
        return ()
    if isinstance(raw, str):
        token = raw.strip() if strip else raw
        return (token,) if token else ()
    if seq_mode == "str_only" and isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if isinstance(v, str) and v)
    if seq_mode == "all_str" and isinstance(raw, (list, tuple)):
        if not all(isinstance(r, str) for r in raw):
            raise SemanticChoiceError(bad_elem_error.format(field=field_name, raw=raw))
        return tuple(raw)
    if seq_mode == "sequence_strip" and isinstance(raw, Sequence) and not isinstance(raw, (bytes, bytearray)):
        tokens = ((str(e or "") if falsy_as_empty else (str(e) if e is not None else "")).strip() for e in raw)
        return tuple(t for t in tokens if t)
    if seq_mode == "str_truthy" and isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if str(v))
    if seq_mode == "coerced" and isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if v)
    if allow_scalar_fallback and source_mode == "mapping_keys" and isinstance(response, TypingMapping):
        return (str(raw),)
    if return_empty_on_bad_type:
        return ()
    raise SemanticChoiceError(bad_payload_error.format(field=field_name, raw=raw, type=type(raw).__name__))


def shared_extract_recursive_strict_refs(
    response: Any, field_name: str, fallback_keys: tuple[str, ...], *,
    allow_none: bool = False, allow_str: bool = False, strict_elements: bool = True,
    decline_token: str | None = None, check_decline_flags: bool = False,
    return_empty_on_miss: bool = False,
    elem_error: str = "Expected string ref in list, got {elem_type}",
    error_template: str = "Unsupported multi-ref response: {type}",
) -> tuple[str, ...]:
    keys = (field_name, *fallback_keys)

    def _walk(value: Any) -> tuple[str, ...]:
        if allow_none and value is None:
            return ()
        if allow_str and isinstance(value, str):
            return (() if value == decline_token else (value,)) if decline_token is not None else ((value,) if value else ())
        if isinstance(value, (list, tuple)):
            if not strict_elements:
                return tuple(str(x) for x in value if x is not None and str(x))
            out: list[str] = []
            for elem in value:
                if not isinstance(elem, str):
                    raise SemanticChoiceError(elem_error.format(elem_type=type(elem).__name__, elem=elem))
                if decline_token is None or elem != decline_token:
                    out.append(elem)
            return tuple(out)
        if isinstance(value, TypingMapping):
            for key in keys:
                if key in value:
                    return _walk(value[key])
            if (check_decline_flags and (value.get("decline") is True or value.get("skip") is True)) or return_empty_on_miss:
                return ()
        raise SemanticChoiceError(error_template.format(type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_bool_strict(
    response: Any, keys: tuple[str, ...], *, default: bool | None = None,
    default_on_non_mapping: bool = True, recursive: bool = False,
    true_tokens: tuple[str, ...] = (), false_tokens: tuple[str, ...] = (),
    check_decline_flags: bool = False, confirm_fallback: bool = False,
    allow_none_false: bool = False, bad_value_error: str = "{field} must be a bool",
    error_template: str = "Unsupported boolean response: {type}", field_name: str = "",
) -> bool:
    def _walk(value: Any) -> bool:
        if allow_none_false and value is None:
            return False
        if isinstance(value, bool):
            return value
        if true_tokens and isinstance(value, str):
            low = value.strip().lower()
            if low in true_tokens:
                return True
            if not false_tokens or low in false_tokens:
                return False
        if isinstance(value, TypingMapping):
            for key in keys:
                if key in value:
                    if recursive:
                        return _walk(value[key])
                    val = value[key]
                    if isinstance(val, bool):
                        return val
                    if true_tokens and isinstance(val, str):
                        return val.strip().lower() in true_tokens
                    if default is not None and not bad_value_error:
                        continue
                    if not true_tokens:
                        raise SemanticChoiceError(bad_value_error.format(field=field_name, type=type(val).__name__))
            if confirm_fallback and "confirm" in value and isinstance(value["confirm"], bool):
                return value["confirm"]
            if check_decline_flags and (value.get("decline") is True or value.get("skip") is True):
                return False
            if default is not None:
                return default
        elif default is not None and default_on_non_mapping:
            return default
        raise SemanticChoiceError(error_template.format(type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_normalized_mode_for_keys(
    response: Any, keys: tuple[str, ...], normalizer: Callable[[Any], str | None], *,
    recursive: bool = False, require_str_in_mapping: bool = False,
    skip_none_in_mapping: bool = False, allow_int: bool = False,
    allow_none_result: str | None = None,
    error_template: str = "Unsupported mode response: {response!r}",
) -> str:
    def _walk(value: Any) -> str:
        if allow_none_result is not None and value is None:
            return allow_none_result
        if isinstance(value, str) or (allow_int and isinstance(value, int) and not isinstance(value, bool)):
            result = normalizer(value)
            if result is not None:
                return result
        if isinstance(value, TypingMapping):
            for key in keys:
                if key not in value or (skip_none_in_mapping and value[key] is None):
                    continue
                if recursive:
                    return _walk(value[key])
                if require_str_in_mapping and not isinstance(value[key], str):
                    continue
                result = normalizer(value[key])
                if result is not None:
                    return result
        raise SemanticChoiceError(error_template.format(type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_nonempty_str_for_keys(
    response: Any, keys: tuple[str, ...], *, strip: bool = False, recursive: bool = False,
    first_present_key: bool = False, return_empty_top_str: bool = False,
    skip_none_in_mapping: bool = False, allow_single_seq: bool = False,
    allow_attr_values: bool = False, attr_field_name: str = "",
    error_template: str = "Expected nonempty string for '{field}', got {response!r}",
    field_name: str = "",
) -> str:
    def _clean(raw: Any) -> str | None:
        return (raw.strip() if strip else raw) or None if isinstance(raw, str) else None

    def _walk(value: Any) -> str:
        if return_empty_top_str and isinstance(value, str):
            return value.strip() if strip else value
        cleaned = _clean(value)
        if cleaned is not None:
            return cleaned
        if isinstance(value, TypingMapping):
            for key in keys:
                if key not in value or (skip_none_in_mapping and value[key] is None):
                    continue
                item = value[key]
                if recursive:
                    return _walk(item)
                cleaned = _clean(item)
                if cleaned is not None:
                    return cleaned
                if allow_single_seq and isinstance(item, (list, tuple)) and len(item) == 1 and isinstance(item[0], str):
                    return item[0].strip() if strip else item[0]
                if first_present_key:
                    break
        if allow_attr_values:
            cleaned = _clean(getattr(value, "value", None))
            if cleaned is not None:
                return cleaned
            values = getattr(value, "values", None)
            if isinstance(values, TypingMapping):
                cleaned = _clean(values.get(attr_field_name))
                if cleaned is not None:
                    return cleaned
        raise SemanticChoiceError(error_template.format(field=field_name, type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_strict_choice_value(
    answer: Any, field_name: str, *, require_mapping: bool = False,
    len_error: str = "requires exactly 1 choice for {field}",
    invalid_error: str = "invalid answer for {field}: {answer!r}",
) -> str:
    if isinstance(answer, TypingMapping):
        val = answer.get(field_name)
    elif require_mapping:
        raise SemanticChoiceError(invalid_error.format(field=field_name, answer=answer))
    else:
        val = answer
    if isinstance(val, (list, tuple)):
        if len(val) != 1:
            raise SemanticChoiceError(len_error.format(field=field_name, answer=answer, length=len(val)))
        val = val[0]
    if type(val) is not str or not val:
        raise SemanticChoiceError(invalid_error.format(field=field_name, answer=answer))
    return val


def shared_extract_enum_from_mapping_or_attr(
    response: Any, field_name: str, legal_values: Collection[str], *,
    upper: bool = False, replace_spaces: bool = False, type_error: str, illegal_error: str,
) -> str:
    if isinstance(response, TypingMapping):
        raw = response.get(field_name)
    else:
        raw = getattr(response, "value", None)
        if raw is None and hasattr(response, "values") and isinstance(getattr(response, "values"), TypingMapping):
            raw = getattr(response, "values").get(field_name)
    if not isinstance(raw, str):
        raise SemanticChoiceError(type_error)
    val = raw.strip().upper() if upper else raw.strip().casefold()
    if replace_spaces:
        val = val.replace(" ", "_")
    if val not in legal_values:
        raise SemanticChoiceError(illegal_error.format(raw=raw))
    return val


def shared_extract_flat_single_ref_or_empty(
    response: Any, field_name: str, fallback_keys: tuple[str, ...], *,
    allow_empty: bool = False, empty_value: Any = "", return_empty_on_miss: bool = False,
    missing_error: str = "Expected non-empty ref for '{field}'",
    error_template: str = "Expected single ref string response for '{field}', got {type}",
) -> Any:
    def _is_empty(val: Any) -> bool:
        return val is None or val == "" or val == [] or val == ()

    if _is_empty(response):
        if allow_empty:
            return empty_value
        raise SemanticChoiceError(missing_error.format(field=field_name))
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, TypingMapping):
        for key in (field_name, *fallback_keys):
            if key not in response:
                continue
            val = response.get(key)
            if _is_empty(val):
                if allow_empty:
                    return empty_value
                continue
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
        if allow_empty or return_empty_on_miss:
            return empty_value
    raise SemanticChoiceError(error_template.format(field=field_name, type=type(response).__name__))


def shared_extract_unique_str_refs(
    response: Any, field_name: str, fallback_keys: tuple[str, ...] = (), *,
    require_mapping: bool = False, allow_str: bool = False, strict_type: bool = False,
    legal_set: set[str] | frozenset[str] | None = None, max_items: int | None = None,
    non_mapping_error: str = "response must be a mapping",
    bad_seq_error: str = "expected a list or tuple of refs",
    bad_entry_error: str = "ref entries must be non-empty strings",
    illegal_error: str = "Illegal ref {item!r}", duplicate_error: str = "Duplicate ref {item!r}",
    max_error: str = "Too many refs: {length}",
) -> tuple[str, ...]:
    if require_mapping:
        if not isinstance(response, TypingMapping):
            raise SemanticChoiceError(non_mapping_error)
        raw = response.get(field_name)
        if raw is None:
            return ()
    else:
        if response is None:
            return ()
        raw = next((response[k] for k in (field_name, *fallback_keys) if k in response), ()) if isinstance(response, TypingMapping) else response
    if allow_str and isinstance(raw, str):
        items: list[Any] = [raw] if raw else []
    elif isinstance(raw, (str, bytes)) or not isinstance(raw, (list, tuple)):
        raise SemanticChoiceError(bad_seq_error.format(type=type(raw).__name__))
    else:
        items = list(raw)
    refs: list[str] = []
    seen: set[str] = set()
    for item in items:
        if (type(item) is not str if strict_type else not isinstance(item, str)) or not item:
            raise SemanticChoiceError(bad_entry_error)
        if legal_set is not None and item not in legal_set:
            raise SemanticChoiceError(illegal_error.format(item=item))
        if item in seen:
            raise SemanticChoiceError(duplicate_error.format(item=item))
        seen.add(item)
        refs.append(item)
    if max_items is not None and len(refs) > max_items:
        raise SemanticChoiceError(max_error.format(length=len(refs)))
    return tuple(refs)


def shared_extract_dedup_coerced_refs(
    raw: Any, *, skip_none: bool = True, allow_str: bool = True,
    fallback: tuple[str, ...] | None = None, error_template: str = "Unsupported ref list: {type}",
) -> tuple[str, ...]:
    if raw is None and fallback is None:
        return ()
    if allow_str and isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        result: list[str] = []
        seen: set[str] = set()
        for item in raw:
            if skip_none and item is None:
                continue
            s = str(item)
            if s and s not in seen:
                seen.add(s)
                result.append(s)
        return tuple(result)
    if fallback is not None:
        return fallback
    raise SemanticChoiceError(error_template.format(type=type(raw).__name__))


def shared_extract_normalized_scalar_from_mapping_or_attr(
    response: Any, field_name: str, *, casefold: bool = False,
    check_values_attr: bool = False, falsy_as_empty: bool = False, return_on_mapping_miss: bool = True,
) -> str:
    def _fmt(val: Any, *, use_falsy: bool = falsy_as_empty) -> str:
        text = str(val or "").strip() if use_falsy else (str(val).strip() if val is not None else "")
        return text.casefold() if casefold else text.lower()

    if isinstance(response, TypingMapping):
        if falsy_as_empty:
            for key in (field_name, "value"):
                if key in response:
                    return _fmt(response[key])
            if return_on_mapping_miss:
                return ""
        else:
            val = response.get(field_name)
            return _fmt(response.get("value") if val is None and "value" in response else val)
    if check_values_attr and hasattr(response, "values") and isinstance(getattr(response, "values"), TypingMapping):
        return _fmt(getattr(response, "values").get(field_name))
    if hasattr(response, field_name):
        return _fmt(getattr(response, field_name), use_falsy=False)
    return ""


def shared_extract_str_pair_for_keys(
    response: Any, pair_keys: tuple[str, str], list_keys: tuple[str, ...], *,
    require_nonempty_pair: bool = False, coerce_items: bool = False, recursive: bool = False,
    pair_error: str = "requires two values", missing_key_error: str | None = None,
    length_error: str | None = None, unsupported_error: str = "Unsupported pair response: {type}",
) -> tuple[str, str]:
    def _is_str_pair(val: Any) -> bool:
        return isinstance(val, (list, tuple)) and len(val) == 2 and isinstance(val[0], str) and isinstance(val[1], str)

    def _walk(value: Any) -> tuple[str, str]:
        if isinstance(value, TypingMapping):
            k1, k2 = pair_keys
            if require_nonempty_pair and (k1 in value or k2 in value):
                first, second = str(value.get(k1) or ""), str(value.get(k2) or "")
                if not first or not second:
                    raise SemanticChoiceError(pair_error)
                return first, second
            if not require_nonempty_pair and isinstance(value.get(k1), str) and isinstance(value.get(k2), str):
                return value[k1], value[k2]
            for key in list_keys:
                if key in value:
                    raw = value[key]
                    if recursive:
                        return _walk(raw)
                    if _is_str_pair(raw):
                        return raw[0], raw[1]
            if missing_key_error is not None:
                raise SemanticChoiceError(missing_key_error)
        if isinstance(value, (list, tuple)):
            if coerce_items:
                items = [str(x) for x in value if x is not None and str(x)]
                if len(items) != 2:
                    raise SemanticChoiceError((length_error or unsupported_error).format(length=len(items), response=value, type=type(value).__name__))
                return items[0], items[1]
            if _is_str_pair(value):
                return value[0], value[1]
        raise SemanticChoiceError(unsupported_error.format(type=type(value).__name__, response=value))

    return _walk(response)


def shared_extract_mapping_optional_ref(
    response: TypingMapping[str, Any], field_name: str, *, require_nonempty_list_elem: bool = False,
) -> str | None:
    value = response.get(field_name)
    if isinstance(value, str) and value:
        return value
    if isinstance(value, (list, tuple)) and len(value) == 1 and isinstance(value[0], str):
        return value[0] if (not require_nonempty_list_elem or value[0]) else None
    return None


def shared_extract_mapping_str_tuple(
    response: Any, key: str, *, fallback: tuple[str, ...] = (), allow_sets: bool = False,
    require_all_str: bool = False, truthy_raw: bool = False,
) -> tuple[str, ...]:
    if isinstance(response, TypingMapping):
        raw = response.get(key) or () if truthy_raw else response.get(key)
        seq_types: tuple[type, ...] = (list, tuple, set, frozenset) if allow_sets else (list, tuple)
        if isinstance(raw, seq_types):
            if require_all_str:
                if all(isinstance(r, str) for r in raw):
                    return tuple(raw)
            else:
                return tuple(str(x) for x in raw if x)
    return fallback


def shared_extract_mapping_scalar(
    response: Any, field_name: str, *, fallback_keys: tuple[str, ...] = (),
    allow_non_mapping: bool = False, coerce_str: bool = False, falsy_as_empty: bool = False,
    missing_value: Any = None, raise_on_missing: bool = False,
    error_template: str = "Missing scalar choice response for {field!r}",
) -> Any:
    if isinstance(response, TypingMapping):
        for key in (field_name, *fallback_keys):
            if key in response:
                val = response[key]
                return str(val or "") if (coerce_str and falsy_as_empty) else (str(val) if coerce_str else val)
        if raise_on_missing:
            raise SemanticChoiceError(error_template.format(field=field_name, mapping=dict(response)))
        return missing_value
    if allow_non_mapping:
        return str(response or "") if (coerce_str and falsy_as_empty) else (str(response) if coerce_str else response)
    raise SemanticChoiceError(error_template.format(field=field_name, mapping=response))


def shared_extract_flat_mapping_str(
    response: Any, field_name: str, fallback_keys: tuple[str, ...] = (), *,
    strip: bool = False, allow_none_empty: bool = False, allow_non_mapping: bool = False,
    falsy_fallback: bool = False, coerce_str: bool = False,
    type_error: str | None = None,
    empty_error: str = "Expected non-empty string for {field!r}, got {raw!r}",
) -> str:
    if allow_none_empty and response is None:
        return ""
    if isinstance(response, TypingMapping):
        if falsy_fallback:
            raw: Any = None
            for key in (field_name, *fallback_keys):
                raw = response.get(key)
                if raw:
                    break
            else:
                raw = ""
        else:
            raw = response.get(field_name)
            if raw is None and fallback_keys:
                for key in fallback_keys:
                    if key in response:
                        raw = response[key]
                        break
    elif allow_non_mapping:
        raw = response
    elif isinstance(response, str):
        raw = response
    else:
        raise SemanticChoiceError((type_error or empty_error).format(field=field_name, raw=response))
    if allow_none_empty and raw is None:
        return ""
    if coerce_str:
        text = str(raw).strip() if strip else str(raw)
    else:
        if not isinstance(raw, str):
            raise SemanticChoiceError((type_error or empty_error).format(field=field_name, raw=raw))
        text = raw.strip() if strip else raw
    if not text:
        raise SemanticChoiceError(empty_error.format(field=field_name, raw=raw))
    return text


def shared_extract_int_answer(
    response: Any, field_name: str, fallback_keys: tuple[str, ...] = (), *,
    allow_attr: bool = False, default_on_none: int | None = None, allow_digit_str: bool = False,
    min_value: int | None = None, recursive: bool = False, value_fallback_if_none: bool = False,
    missing_error: str | None = None, bool_error: str | None = None,
    type_error: str = "Expected integer for {field!r}, got {raw!r}",
    range_error: str = "{field} must be non-negative",
) -> int:
    def _validate(raw: Any) -> int:
        if default_on_none is not None and raw is None:
            return default_on_none
        if isinstance(raw, bool):
            raise SemanticChoiceError((bool_error or type_error).format(field=field_name, raw=raw, type=type(raw).__name__))
        if isinstance(raw, int):
            if min_value is not None and raw < min_value:
                raise SemanticChoiceError(range_error.format(field=field_name, raw=raw, min_value=min_value))
            return raw
        if allow_digit_str and isinstance(raw, str) and raw.strip().isdigit():
            val = int(raw.strip())
            if min_value is not None and val < min_value:
                raise SemanticChoiceError(range_error.format(field=field_name, raw=val, min_value=min_value))
            return val
        raise SemanticChoiceError(type_error.format(field=field_name, raw=raw, type=type(raw).__name__))

    if recursive:
        def _walk(val: Any) -> int:
            if default_on_none is not None and val is None:
                return default_on_none
            if isinstance(val, TypingMapping):
                for key in (field_name, *fallback_keys):
                    if key in val:
                        return _walk(val[key])
                return default_on_none if default_on_none is not None else _validate(None)
            return _validate(val)
        return _walk(response)

    if isinstance(response, TypingMapping):
        if value_fallback_if_none:
            raw = response.get(field_name)
            if raw is None and "value" in response:
                raw = response["value"]
            return _validate(raw)
        if allow_attr:
            return _validate(response.get(field_name, default_on_none))
        for key in (field_name, *fallback_keys):
            if key in response:
                return _validate(response[key])
        if missing_error is not None:
            raise SemanticChoiceError(missing_error.format(field=field_name, mapping=dict(response)))
        return _validate(None)
    if allow_attr:
        return _validate(getattr(response, field_name, default_on_none))
    return _validate(response)


def shared_extract_bool_tokens(
    response: Any, field_name: str, fallback_str_fn: Callable[[Any, str], str], *,
    true_tokens: tuple[str, ...] = ("true", "yes", "1"),
    false_tokens: tuple[str, ...] = ("false", "no", "0"),
    raw_fallback_error: str | None = None,
    error_template: str = "Expected boolean/yes-no choice for {field!r}, got {response!r}",
) -> bool:
    if isinstance(response, TypingMapping) and field_name in response:
        raw = response[field_name]
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            val = raw.strip().lower()
            if val in true_tokens:
                return True
            if val in false_tokens:
                return False
    text = fallback_str_fn(response, field_name).strip().lower()
    if text in true_tokens:
        return True
    if text in false_tokens:
        return False
    tmpl = raw_fallback_error if raw_fallback_error is not None else error_template
    raise SemanticChoiceError(tmpl.format(field=field_name, response=response, raw=text))


def shared_resolve_source_ref(effect: TypingMapping[str, Any], item: Any) -> str:
    return str(effect.get("source_ref") or getattr(item, "ref", "") or "")


def shared_continuation_reason(continuation: Any, default: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None)
    return str(label) if isinstance(label, str) and label else default


def shared_library_selection_identity_dict(row: Any) -> dict[str, str]:
    from ..rules.library_selection import LibrarySelectionObjectIdentity

    return LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref).to_dict()


def shared_revealed_library_entry_intent(
    effect: Any, actor: str, selected_refs: tuple[str, ...], reason: str,
) -> Any:
    from ..public_zone_moves import PublicBattlefieldController
    from ..replacement.immutable import FrozenMap
    from ..semantic_runtime.revealed_remainder_intent import RevealedBattlefieldMoveIntent
    from .revealed_entry_choices import revealed_entry_inputs

    retained = revealed_entry_inputs(effect, selected_refs)
    orders = retained.get("timestamp_orders", ())
    if not isinstance(orders, (tuple, list)) or any(
        not isinstance(row, (tuple, list)) or len(row) != 2 or not isinstance(row[1], (tuple, list))
        for row in orders
    ):
        raise SemanticChoiceError("Invalid entry timestamp order")
    return RevealedBattlefieldMoveIntent(
        actor=actor,
        object_refs=selected_refs,
        expected_zones=("library",),
        destination="battlefield",
        reason=reason,
        owned_only=True,
        battlefield_controller=PublicBattlefieldController.ACTOR,
        timestamp_orders=tuple((seat, tuple(refs)) for seat, refs in orders),
        aura_targets=FrozenMap(retained["aura_targets"]),
        battle_protectors=FrozenMap(retained["battle_protectors"]),
        replacement_selections=tuple(retained["replacement_selections"]),
    )


def shared_normalize_ref_list(
    raw: Any,
    legal_set: set[str] | frozenset[str] | None = None,
    *,
    field_name: str,
    dedupe: bool = True,
    reject_duplicates: bool = False,
    allow_empty_str: bool = False,
    bad_seq_error: str = "{field_name} must be a list or tuple of object refs",
) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        if allow_empty_str and not raw:
            return ()
        items = [raw]
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        raise SemanticChoiceError(bad_seq_error.format(field_name=field_name))
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if type(item) is not str or not item:
            raise SemanticChoiceError(f"{field_name} entries must be non-empty strings")
        if legal_set is not None and item not in legal_set:
            raise SemanticChoiceError(f"Illegal ref {item!r} in {field_name}")
        if reject_duplicates and item in seen:
            raise SemanticChoiceError(f"Duplicate ref {item!r} in {field_name}")
        if not dedupe or item not in seen:
            seen.add(item)
            result.append(item)
    return tuple(result)


def shared_row_mana_value_with_cmc(
    row: Any,
    *,
    require_int_float: bool = False,
    require_nonnegative: bool = False,
    coerce_fallback: bool = False,
    default: int | None = None,
) -> int | None:
    if coerce_fallback:
        for attr in ("mana_value", "cmc"):
            val = getattr(row, attr, None)
            if val is not None:
                try:
                    return int(val)
                except (TypeError, ValueError):
                    pass
        return default
    raw = getattr(row, "mana_value", None)
    if raw is None:
        raw = getattr(row, "cmc", None)
    if isinstance(raw, bool):
        return default
    if isinstance(raw, int):
        return raw if (not require_nonnegative or raw >= 0) else default
    if isinstance(raw, float) and (not require_int_float or raw.is_integer()):
        val = int(raw)
        return val if (not require_nonnegative or val >= 0) else default
    return default


def shared_resolve_mana_spent(
    effect: TypingMapping[str, Any],
    context: Any,
    card_by_ref: Callable[[Any, str], Any],
    *,
    source_ref: str | None = None,
    effect_keys: tuple[str, ...] = ("mana_spent_to_cast", "mana_spent", "total_mana_spent"),
    annotation_keys: tuple[str, ...] = ("mana_spent_to_cast", "mana_spent", "total_mana_spent"),
    x_base: int | None = None,
) -> int:
    for key in effect_keys:
        raw = effect.get(key)
        if raw is not None:
            return max(0, int(raw))
    if x_base is not None and "x_value" in effect and effect["x_value"] is not None:
        return max(0, x_base + int(effect["x_value"]))
    ref = str(effect.get("_source_ref") or "") if source_ref is None else source_ref
    card = card_by_ref(context, ref)
    if card is not None:
        anns = getattr(card, "annotations", None)
        if isinstance(anns, TypingMapping):
            for key in annotation_keys:
                if key in anns and anns[key] is not None:
                    return max(0, int(anns[key]))
    return 0


def shared_automatic_preparation(
    effect: TypingMapping[str, Any],
    reason: str,
    *,
    intents: Sequence[Any] = (),
    prepend_effects: Sequence[Any] = (),
    freeze_prepend: bool = False,
) -> Any:
    from ..replacement.immutable import FrozenMap
    from .model import automatic_preparation

    prepended = tuple(FrozenMap(step) for step in prepend_effects) if freeze_prepend else prepend_effects
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        intents=intents,
        reason=reason,
        prepend_effects=prepended,
    )


def shared_controlled_creature_rows(
    query: Any,
    controller: str,
    *,
    case_insensitive: bool = False,
    exclude_phased_out: bool = False,
    sort: bool = True,
) -> tuple[Any, ...]:
    rows = [
        row
        for row in query.objects(zones=("battlefield",), controller=controller)
        if (not exclude_phased_out or not row.phased_out)
        and (
            "creature" in {str(t).casefold() for t in row.types}
            if case_insensitive
            else "creature" in row.types
        )
    ]
    if sort:
        rows.sort(key=lambda row: row.ref)
    return tuple(rows)


def shared_eligible_creature_logical_mv_map(
    query: Any,
    player: str,
    *,
    exclude_object_id: str | None = None,
) -> Any:
    from ..replacement.immutable import FrozenMap

    rows = {}
    for row in query.objects(zones=("battlefield",)):
        if (
            row.phased_out
            or row.controller != player
            or "creature" not in row.types
            or (exclude_object_id is not None and row.object_id == exclude_object_id)
        ):
            continue
        rows[row.ref] = (row.logical_object_id, row.mana_value if type(row.mana_value) is int else 0)
    return FrozenMap(rows)


def reject_auto_continue_response(message: str) -> NoReturn:
    raise SemanticChoiceError(message)


def describe_choice_passthrough(handler: Any) -> dict[str, Any]:
    return {
        "handler_id": handler.handler_id,
        "operation": handler.operation,
        "schema_version": handler.schema_version,
        "capability_dependencies": list(handler.capability_dependencies),
    }


def build_auto_prepare_with_source(
    effect: TypingMapping[str, Any],
    item: Any,
    *,
    reason: str,
    target_ref: str | None = None,
) -> Any:
    from ..replacement.immutable import FrozenMap
    from .model import automatic_preparation, choice_source_binding

    controller, source_ref = choice_source_binding(effect, item)
    source_object_id = str(
        effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    cont = dict(effect)
    cont["controller"] = controller
    cont["source_ref"] = source_ref
    if source_object_id:
        cont["source_object_id"] = source_object_id
    if target_ref is not None:
        cont["target_ref"] = target_ref
    return automatic_preparation(reason=reason, continuation_effect=FrozenMap(cont))
