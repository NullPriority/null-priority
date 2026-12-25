"""Single-value, optional-ref, scalar, int, and bool choice response extractors."""
from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from typing import Any, Mapping as TypingMapping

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
    item: Any, effect: Mapping[str, Any],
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
        if raw is None and hasattr(response, "values") and isinstance(getattr(response, "values"), Mapping):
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
    if check_values_attr and hasattr(response, "values") and isinstance(getattr(response, "values"), Mapping):
        return _fmt(getattr(response, "values").get(field_name))
    if hasattr(response, field_name):
        return _fmt(getattr(response, field_name), use_falsy=False)
    return ""


def shared_extract_mapping_optional_ref(
    response: Mapping[str, Any], field_name: str, *, require_nonempty_list_elem: bool = False,
) -> str | None:
    value = response.get(field_name)
    if isinstance(value, str) and value:
        return value
    if isinstance(value, (list, tuple)) and len(value) == 1 and isinstance(value[0], str):
        return value[0] if (not require_nonempty_list_elem or value[0]) else None
    return None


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


def shared_extract_str_01e289f5(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, TypingMapping):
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


def shared_extract_single_ref_da9b516e(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, TypingMapping):
        for key in (field_name, "target_ref", "selected_ref", "ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single ref string response for '{field_name}', got {type(response).__name__}"
    )


def shared_extract_ref_a51c3ee8(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, TypingMapping):
        for key in (field_name, "selected_ref", "ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single object ref response for '{field_name}', got {type(response).__name__}"
    )


def shared_extract_optional_str_ba64c083(response: Any, *field_names: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response if response else None
    if isinstance(response, TypingMapping):
        for key in field_names:
            if key in response:
                val = response[key]
                return str(val) if val is not None and str(val) else None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_mode_c8f0ab1d(response: Any) -> str:
    if isinstance(response, TypingMapping):
        for key in ("mode", "selected_mode", "value"):
            if key in response and response[key]:
                return str(response[key])
        return ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported mode response: {type(response).__name__}")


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
    if isinstance(response, TypingMapping):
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
    if isinstance(response, TypingMapping):
        for key in field_names:
            if key in response:
                return shared_extract_optional_str_recursive(response[key], *field_names)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def shared_extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, TypingMapping):
        raw = response.get(field_name)
        if raw is None and "value" in response:
            raw = response.get("value")
        return str(raw) if raw is not None else ""
    if hasattr(response, field_name):
        raw = getattr(response, field_name)
        return str(raw) if raw is not None else ""
    return str(response) if response is not None else ""


def shared_extract_nonneg_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return default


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
