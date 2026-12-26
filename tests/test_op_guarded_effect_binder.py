"""Unit tests for declarative extensions in op_guarded_effect_binder."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.op_guarded_effect_binder import (
    ContextField,
    OpBindRule,
    TargetFallback,
    coerce_list_or_empty,
    coerce_nonneg_int,
    coerce_str_or_empty,
    coerce_str_or_none,
    coerce_tuple_or_empty,
    from_fields_binder,
    from_versioned_actor_source,
    make_declarative_op_effect_binder,
    make_op_dispatch_binder,
    make_op_guarded_effect_binder,
    make_op_guarded_host_effect_binder,
)


def _item(*, context=None, targets=(), controller="p1", source_object_id="oid-1"):
    return SimpleNamespace(
        controller=controller,
        source_object_id=source_object_id,
        context=context,
        targets=targets,
    )


def _dict_base(_host, _item, raw_effect, op):
    bound = dict(raw_effect)
    bound["_op"] = op
    return bound


def test_context_field_when_modes():
    rule = OpBindRule(
        context_fields=(
            ContextField("present_key", when="present"),
            ContextField("not_none_key", when="not_none"),
            ContextField("truthy_key", when="truthy"),
        )
    )
    binder = make_declarative_op_effect_binder(
        {"op_a"},
        _dict_base,
        {"op_a": rule},
    )

    out = binder(
        None,
        _item(
            context={
                "present_key": None,
                "not_none_key": None,
                "truthy_key": "",
            }
        ),
        {"op": "op_a"},
    )
    assert out is not None
    assert "present_key" in out and out["present_key"] is None
    assert "not_none_key" not in out
    assert "truthy_key" not in out

    out2 = binder(
        None,
        _item(
            context={
                "present_key": False,
                "not_none_key": 0,
                "truthy_key": False,
            }
        ),
        {"op": "op_a"},
    )
    assert out2 is not None
    assert out2["present_key"] is False
    assert out2["not_none_key"] == 0
    assert "truthy_key" not in out2


def test_base_binder_return_arities():
    def _fields_3(_item, raw_effect, op):
        bound = dict(raw_effect)
        bound["op_seen"] = op
        return ("ctrl", "src", bound)

    def _fields_4(_item, raw_effect, op):
        bound = dict(raw_effect)
        bound["op_seen"] = op
        return ("ctrl", "src", "oid", bound)

    def _actor_tuple(_host, _item, raw_effect):
        bound = dict(raw_effect)
        bound["shape"] = "tuple"
        return (bound, "ctrl", "src")

    def _actor_dict(_host, _item, raw_effect):
        bound = dict(raw_effect)
        bound["shape"] = "dict"
        return bound

    b3 = make_declarative_op_effect_binder({"op_a"}, from_fields_binder(_fields_3))
    b4 = make_declarative_op_effect_binder({"op_a"}, from_fields_binder(_fields_4))
    assert b3(None, _item(), {"op": "op_a"}) == {"op": "op_a", "op_seen": "op_a"}
    assert b4(None, _item(), {"op": "op_a"}) == {"op": "op_a", "op_seen": "op_a"}

    bt = make_declarative_op_effect_binder(
        {"op_a"},
        from_versioned_actor_source("v", _actor_tuple),
    )
    bd = make_declarative_op_effect_binder(
        {"op_a"},
        from_versioned_actor_source("v", _actor_dict),
    )
    assert bt(None, _item(), {"op": "op_a", "v": 1}) == {"op": "op_a", "v": 1, "shape": "tuple"}
    assert bd(None, _item(), {"op": "op_a", "v": 1}) == {"op": "op_a", "v": 1, "shape": "dict"}

    with pytest.raises(SemanticNodeError, match="Unsupported v for op_a"):
        bt(None, _item(), {"op": "op_a", "v": 2})


def test_coerce_op_str_and_unknown_op_behavior():
    seen_ops = []

    def _record_base(_host, _item, raw_effect, op):
        seen_ops.append(op)
        return dict(raw_effect)

    binder_raw = make_declarative_op_effect_binder({""}, _record_base, coerce_op_str=False)
    binder_str = make_declarative_op_effect_binder({""}, _record_base, coerce_op_str=True)

    assert binder_raw(None, _item(), {"op": None}) is None
    assert seen_ops == []

    assert binder_str(None, _item(), {"op": None}) == {"op": None}
    assert seen_ops == [""]

    assert binder_str(None, _item(), {"op": "unknown"}) is None
    assert seen_ops == [""]

    # Version error preserves coerced op string when op is ""
    ver_binder = make_declarative_op_effect_binder(
        {""},
        from_versioned_actor_source("ver", lambda _h, _i, r: dict(r)),
        coerce_op_str=True,
    )
    with pytest.raises(SemanticNodeError, match="Unsupported ver for "):
        ver_binder(None, _item(), {"op": None, "ver": 9})


def test_coercions_and_alias_keys():
    assert coerce_list_or_empty(None) == []
    assert coerce_list_or_empty(("a", "b")) == ["a", "b"]
    assert coerce_tuple_or_empty(None) == ()
    assert coerce_tuple_or_empty(["x"]) == ("x",)
    assert coerce_str_or_empty(None) == ""
    assert coerce_str_or_empty(12) == "12"
    assert coerce_str_or_none("") is None
    assert coerce_str_or_none(None) is None
    assert coerce_str_or_none("ref:1") == "ref:1"
    assert coerce_nonneg_int(-3) == 0
    assert coerce_nonneg_int("5") == 5
    assert coerce_nonneg_int(0) == 0

    with pytest.raises(TypeError, match="bool"):
        coerce_nonneg_int(True)
    with pytest.raises(TypeError, match="bool"):
        coerce_nonneg_int(False)

    binder = make_declarative_op_effect_binder(
        {"op_a"},
        _dict_base,
        {
            "op_a": OpBindRule(
                context_fields=(
                    ContextField("x_value", keys=("x_value", "x"), when="not_none", coerce=coerce_nonneg_int),
                    ContextField("tap_refs", coerce=coerce_list_or_empty),
                    ContextField("tags", coerce=coerce_tuple_or_empty),
                    ContextField("label", coerce=coerce_str_or_empty),
                    ContextField("chosen_ref", coerce=coerce_str_or_none),
                ),
            )
        },
    )
    out = binder(
        None,
        _item(
            context={
                "x_value": None,
                "x": "4",
                "tap_refs": None,
                "tags": ["a"],
                "label": None,
                "chosen_ref": "",
            }
        ),
        {"op": "op_a"},
    )
    assert out is not None
    assert out["x_value"] == 4
    assert out["tap_refs"] == []
    assert out["tags"] == ("a",)
    assert out["label"] == ""
    assert out["chosen_ref"] is None


def test_target_fallback_ordering_and_overwrite():
    rule = OpBindRule(
        copy_context_keys=("note",),
        context_fields=(
            ContextField("target_ref", when="truthy", coerce=str),
            ContextField("amount", coerce=coerce_nonneg_int, overwrite=True),
        ),
        target_fallback=TargetFallback("target_ref", accept="str_only", guard="missing"),
        defaults={"target_ref": "default:target", "mode": "fallback"},
    )
    binder = make_declarative_op_effect_binder({"op_a"}, _dict_base, {"op_a": rule})

    # Context wins over targets[0], and overwrite=True replaces existing bound value
    out_ctx = binder(
        None,
        _item(context={"target_ref": "ctx:1", "amount": 9, "note": "hi"}, targets=("tgt:1",)),
        {"op": "op_a", "amount": 1},
    )
    assert out_ctx["target_ref"] == "ctx:1"
    assert out_ctx["amount"] == 9
    assert out_ctx["note"] == "hi"
    assert out_ctx["mode"] == "fallback"

    # targets[0] wins over default when context lacks target_ref
    out_tgt = binder(None, _item(context={}, targets=("tgt:2",)), {"op": "op_a"})
    assert out_tgt["target_ref"] == "tgt:2"

    # Non-string target ignored by str_only -> default fills
    out_def = binder(None, _item(context={}, targets=({"ref": "obj:1"},)), {"op": "op_a"})
    assert out_def["target_ref"] == "default:target"

    # ref_or_str + guard='falsy' overwrites empty string in bound
    ref_binder = make_declarative_op_effect_binder(
        {"op_b"},
        _dict_base,
        {
            "op_b": OpBindRule(
                target_fallback=TargetFallback("target_ref", accept="ref_or_str", guard="falsy")
            )
        },
    )
    out_ref = ref_binder(None, _item(targets=({"ref": "obj:9"},)), {"op": "op_b", "target_ref": ""})
    assert out_ref["target_ref"] == "obj:9"


def test_dispatch_binder_and_two_arg_delegate():
    def _two_arg_delegate(item, raw_effect):
        return {"op": raw_effect["op"], "controller": item.controller}

    def _three_arg_handler(_host, _item, raw_effect):
        return {"op": raw_effect["op"], "three": True}

    dispatch = make_op_dispatch_binder(
        {
            "two": lambda _host, item, raw: _two_arg_delegate(item, raw),
            "three": _three_arg_handler,
        }
    )
    assert dispatch(None, _item(controller="p2"), {"op": "two"}) == {"op": "two", "controller": "p2"}
    assert dispatch(None, _item(), {"op": "three"}) == {"op": "three", "three": True}
    assert dispatch(None, _item(), {"op": "missing"}) is None


def test_post_bind_and_default_rule():
    def _post(host, _item, _raw, op, bound):
        bound["post"] = f"{host}:{op}"
        return bound

    binder = make_declarative_op_effect_binder(
        {"op_a", "op_b"},
        _dict_base,
        rules={"op_a": OpBindRule(defaults={"kind": "a"})},
        default_rule=OpBindRule(defaults={"kind": "default"}),
        post_bind=_post,
    )
    assert binder("h", _item(), {"op": "op_a"})["kind"] == "a"
    assert binder("h", _item(), {"op": "op_b"})["kind"] == "default"
    assert binder("h", _item(), {"op": "op_b"})["post"] == "h:op_b"
    assert binder("h", _item(), {"op": "op_c"}) is None


def test_invalid_rule_literals_and_legacy_helpers_unchanged():
    with pytest.raises(ValueError, match="ContextField.when"):
        ContextField("k", when="sometimes")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="TargetFallback.accept"):
        TargetFallback("t", accept="int_only")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="TargetFallback.guard"):
        TargetFallback("t", guard="always")  # type: ignore[arg-type]

    legacy = make_op_guarded_effect_binder(
        {"op_x"},
        lambda _item, raw, op: ("c", "s", {**raw, "legacy": op}),
    )
    assert legacy(None, _item(), {"op": "op_x"}) == {"op": "op_x", "legacy": "op_x"}
    assert legacy(None, _item(), {"op": "other"}) is None

    legacy_host = make_op_guarded_host_effect_binder(
        {"op_y"},
        lambda host, _item, raw, op: {**raw, "host": host, "seen": op},
    )
    assert legacy_host("H", _item(), {"op": "op_y"}) == {"op": "op_y", "host": "H", "seen": "op_y"}
    assert legacy_host("H", _item(), {"op": "other"}) is None
