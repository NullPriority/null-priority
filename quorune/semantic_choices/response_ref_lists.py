"""Multi-ref, list, tuple, and pair choice response extractors and normalizers."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Mapping as TypingMapping

from .model import SemanticChoiceError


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


def shared_extract_selected_refs_895a3c83(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, TypingMapping):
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
    if isinstance(response, TypingMapping):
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


def shared_extract_str_tuple_3b3656ea(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x)
    if isinstance(response, TypingMapping):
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


def shared_extract_str_tuple_f5cc5943(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x is not None and str(x))
    return ()


def shared_extract_selected_refs_477bc153(response: Any) -> tuple[str, ...]:
    if isinstance(response, TypingMapping):
        raw = response.get("objects") or response.get("selected_refs") or ()
    else:
        raw = getattr(response, "selected_refs", ()) or ()
    return tuple(str(r) for r in raw)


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


def shared_parse_selected_triples(raw: Any) -> list[tuple[str, str, str]]:
    result: list[tuple[str, str, str]] = []
    if not raw:
        return result
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 3:
            result.append((str(entry[0]), str(entry[1]), str(entry[2])))
    return result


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


def library_selection_identity(row: Any) -> Any:
    """Build a LibrarySelectionObjectIdentity from a choice object row."""
    from ..rules.library_selection import LibrarySelectionObjectIdentity

    return LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref)


def library_selection_identities(rows: Iterable[Any]) -> tuple[Any, ...]:
    """Build LibrarySelectionObjectIdentity values for each choice object row."""
    return tuple(library_selection_identity(row) for row in rows)


def ref_and_logical_identities(rows: Iterable[Any]) -> tuple[tuple[Any, Any], ...]:
    """Extract (ref, logical_object_id) identity tuples for each row."""
    return tuple((row.ref, row.logical_object_id) for row in rows)


def controller_ref_and_logical_identities(
    rows: Iterable[Any],
) -> tuple[tuple[Any, Any, Any], ...]:
    """Extract (controller, ref, logical_object_id) offer tuples for each row."""
    return tuple((row.controller, row.ref, row.logical_object_id) for row in rows)


def bottom_to_top_cards_ordering_choice(group: Any, *, visibility: str) -> Any:
    """Build a bottom-to-top cards OrderingChoice for an arrival-order group."""
    from ..replacement.immutable import FrozenMap
    from .model import OrderingChoice

    return OrderingChoice(
        "cards",
        group.refs,
        visibility=visibility,
        schema_extras=FrozenMap({"order": "bottom_to_top"}),
    )
