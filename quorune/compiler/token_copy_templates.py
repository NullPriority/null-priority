from __future__ import annotations

"""Compiler signatures and observer hooks for native copy lowering."""

from ..fixed_token_production import FixedTokenCreationTemplate
from ..native_rules import native
from ..token_copy_recipes import TokenCopyExceptionSpec
from .fixed_numbers import fixed_number


_compiler = native.TokenCopyCompiler


def _fixed_exception(text: str) -> TokenCopyExceptionSpec | None:
    return _compiler.fixed_exception(text)


def _token_copy_batch_template(text: str) -> FixedTokenCreationTemplate | None:
    return _compiler.batch(text)


def chosen_entry_token_copy_trigger_template(binding, body: str) -> FixedTokenCreationTemplate | None:
    return _compiler.chosen_entry(binding, body)


def _occurrence_controller_copy_template(text: str) -> FixedTokenCreationTemplate | None:
    return _compiler.occurrence(text)


def token_copy_recipe_template(text: str, *, source_name: str,
                               source_is_permanent: bool | None = None,
                               event: str | None = None,
                               event_variant: str | None = None,
                               source_attachment_relation=None) -> FixedTokenCreationTemplate | None:
    return _compiler.token_copy_recipe_template(text, source_name, source_is_permanent,
                                                event, event_variant, source_attachment_relation)


def source_death_copy_node(*, node_id, line, material_line, span, card_name,
                           capability_registry, capability_profile, residuals):
    return _compiler.source_death_copy_node(node_id, line, material_line, span, card_name,
                                            capability_registry, capability_profile, residuals)


def _target_player_copy_template(text, *, source_name):
    return _compiler.target_player(text, source_name)
