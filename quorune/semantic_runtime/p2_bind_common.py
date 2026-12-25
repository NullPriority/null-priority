"""Compatibility re-export for callers migrating to ``op_guarded_effect_binder``."""

from __future__ import annotations

from .op_guarded_effect_binder import make_op_guarded_effect_binder as make_p2_effect_binder

__all__ = ["make_p2_effect_binder"]
