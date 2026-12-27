from __future__ import annotations

"""Immutable fixed copy recipes; this module owns no game-state mutation."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Sequence

from .native_rules import native
from .ability_fragments import GrantedTriggeredAbilitySpec


class TokenCopyRecipeError(ValueError):
    """A copy instruction exceeds its explicitly represented vocabulary."""


RETAINED_LEGEND_PARTNER_VERSION = 6
SIGNED_COPY_BASE_STATS_VERSION = 7
NAMED_LEGENDARY_RETURN_COPY_VERSION = 8
NAMED_LEGENDARY_COPY_VERSION = 9
ADDITIVE_COLOR_COPY_EXCEPTION_VERSION = 10
LEGENDARY_COPY_EXCEPTION_VERSION = 11
_NAMED_LEGENDARY_COPY_VERSIONS = frozenset({NAMED_LEGENDARY_RETURN_COPY_VERSION, NAMED_LEGENDARY_COPY_VERSION})


def retained_legend_rule_fragment():
    from .legend_rule_model import LegendRuleExemptionSpec
    from .object_predicate import ObjectQuerySpec

    return LegendRuleExemptionSpec("controller", ObjectQuerySpec(zones=("battlefield",)))


@dataclass(frozen=True, slots=True)
class TokenCopyExceptionSpec:
    remove_legendary: bool = False
    add_card_types: tuple[str, ...] = ()
    add_subtypes: tuple[str, ...] = ()
    creature_subtypes: tuple[str, ...] | None = None
    colors: tuple[str, ...] | None = None
    power: int | None = None
    toughness: int | None = None
    add_keywords: tuple[str, ...] = ()
    add_ability_fragments: tuple[Mapping[str, Any], ...] = ()
    schema_version: int = 1
    remove_mana_cost: bool = False
    name: str | None = None
    card_types: tuple[str, ...] | None = None
    retain_source_stats: bool = False
    add_supertypes: tuple[str, ...] = ()

    add_colors: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        native.TokenCopyExceptions.validate(self)

    def to_dict(self) -> dict[str, Any]:
        return native.TokenCopyExceptions.to_dict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TokenCopyExceptionSpec":
        return native.TokenCopyExceptions.from_dict(cls, value)


GRAVEYARD_TARGET_TOKEN_COPY_VERSION = 6
EQUIPPED_TOKEN_COPY_VERSION = 7
POST_ENTRY_COPY_GRANT_VERSION = 8
NAMED_ADDITIVE_COPY_VERSION = 9
ENCHANTED_ARTIFACT_COPY_VERSION = 10
_ATTACHMENT_COPY_VERSIONS = frozenset({3, EQUIPPED_TOKEN_COPY_VERSION, ENCHANTED_ARTIFACT_COPY_VERSION})
EQUIPPED_TOKEN_COPY_CAPABILITY = "token.creation.equipped_nonlegendary_haste_copy"
GRAVEYARD_TARGET_TOKEN_COPY_ORIGIN = "graveyard_target"


def graveyard_target_token_copy_schema():
    from .rules.graveyard_card_targets import PublicGraveyardCardTargetKind, PublicGraveyardCardTargetSpec

    return PublicGraveyardCardTargetSpec(PublicGraveyardCardTargetKind.CREATURE_CARD, "you").to_target_schema()


@dataclass(frozen=True, slots=True)
class TokenCopyRecipeSpec:
    origin: str
    exception: TokenCopyExceptionSpec = TokenCopyExceptionSpec()
    cleanup: str = "none"
    temporary_keywords: tuple[str, ...] = ()
    keyword_duration: str = "zone_object"
    schema_version: int = 1
    creation_origin: str | None = None
    attachment_kind: str | None = None
    post_entry_grant: GrantedTriggeredAbilitySpec | None = None

    def __post_init__(self) -> None:
        native.TokenCopyRecipes.validate(self)

    @property
    def source_bound_cleanup(self) -> bool:
        return self.schema_version == NAMED_ADDITIVE_COPY_VERSION

    def to_dict(self) -> dict[str, Any]:
        return native.TokenCopyRecipes.to_dict(self)

    @property
    def attachment_type(self) -> str:
        return "artifact" if self.schema_version == ENCHANTED_ARTIFACT_COPY_VERSION else "creature"

    def attachment_reference(self) -> dict[str, Any]:
        return native.TokenCopyRecipes.attachment_reference(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TokenCopyRecipeSpec":
        return native.TokenCopyRecipes.from_dict(cls, value)


OPTIONAL_CONTROLLED_TOKEN_COPY_CAPABILITY = "token.copy.optional_controlled_set"
OPTIONAL_CONTROLLED_TOKEN_COPY_VERSION = 2


def optional_controlled_token_copy_effect(*, player="$controller"):
    return native.TokenCopyRecipes.optional_effect(player)


def validate_optional_controlled_token_copy(effect, *, actor="$controller"):
    return native.TokenCopyRecipes.optional_validate(effect, actor)


def optional_controlled_token_copy_runtime_dependencies(program):
    return native.TokenCopyRecipes.optional_dependencies(program)


TOKEN_COPY_BATCH_FIELD = "copy_batch"
TOKEN_COPY_BATCH_CAPABILITY = "token.creation.current_battlefield_copy_batch"
ANNOUNCED_OPPONENT_COPY_BATCH_CAPABILITY = "token.creation.announced_opponent_copy_batch"
ANNOUNCED_HASTY_COPY_BATCH_CAPABILITY = "token.creation.announced_hasty_copy_batch"
ANNOUNCED_PERMANENT_MULTICOPY_CAPABILITY = "token.creation.announced_permanent_multicopy"
TOKEN_COPY_BATCH_MECHANIC = "current-battlefield-token-copy-batch"
CHOSEN_ENTRY_TOKEN_COPY_CAPABILITY = "token.creation.current_entered_chosen_type_copy_batch"
CHOSEN_ENTRY_TOKEN_COPY_TEMPLATE = "create-chosen-entry-token-copy-batch-v1"
ENTERED_TOKEN_COPY_BATCH_CAPABILITY = "token.creation.current_entered_copy_batch"


class TokenCopyBatchKind(str, Enum):
    TARGET_PLAYER_CREATURES = "target_player_creatures"
    CONTROLLER_TOKENS = "controller_tokens"
    CONTROLLER_CREATURE_TOKENS = "controller_creature_tokens"
    OPPOSING_ENTERED_TOKENS_TAPPED = "opposing_entered_tokens_tapped"
    CONTROLLER_NONTOKEN_CREATURES = "controller_nontoken_creatures"
    CONTROLLER_ARTIFACT_CREATURES = "controller_artifact_creatures"
    ANNOUNCED_OPPONENT_CREATURES = "announced_opponent_creatures"
    ANNOUNCED_HASTY_COPIES = "announced_hasty_copies"
    OPPOSING_PERMANENT_PAIR = "opposing_permanent_pair"
    BOUNDED_OPPOSING_COPIES = "bounded_opposing_copies"
    ANNOUNCED_PERMANENT_MULTICOPIES = "announced_permanent_multicopies"
    CONTROLLER_ENTERED_CHOSEN_TOKENS = "controller_entered_chosen_tokens"
    CONTROLLER_ENTERED_TOKENS = "controller_entered_tokens"


@dataclass(frozen=True, slots=True)
class TokenCopyBatchSpec:
    """One current public or announced creature set for a single creator."""

    kind: TokenCopyBatchKind
    schema_version: int = 1

    def __post_init__(self) -> None:
        native.TokenCopyBatches.validate(self)

    @property
    def uses_announced_models(self) -> bool:
        return native.TokenCopyBatches.has_scope(self, "announced")

    @property
    def uses_chosen_entry_models(self) -> bool:
        return native.TokenCopyBatches.has_scope(self, "entered_chosen")

    @property
    def targets_player(self) -> bool:
        return native.TokenCopyBatches.has_scope(self, "target_player")

    @property
    def target_schema(self) -> dict[str, Any] | None:
        return native.TokenCopyBatches.target_schema(self)

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        return native.TokenCopyBatches.dependencies(self)

    @property
    def exception(self) -> TokenCopyExceptionSpec:
        return native.TokenCopyBatches.exception(self)

    def model_query(self, player: str, *, chosen_type: str | None = None):
        return native.TokenCopyBatches.model_query(self, player, chosen_type)

    def to_effect(self) -> dict[str, Any]:
        return native.TokenCopyBatches.to_effect(self)

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any], *, actor: str | None = None) -> "TokenCopyBatchSpec":
        return native.TokenCopyBatches.from_effect(cls, effect, actor)


def announced_permanent_copy_node_capabilities(effects, target_schema, mechanics):
    return native.TokenCopyBatches.announced_permanent_copy_node(effects, target_schema, mechanics)


def announced_permanent_copy_runtime_dependencies(program):
    marked = any(native.TokenCopyBatches.marks_permanent_multicopy(effect) for effect in program.effects)
    if not marked and ANNOUNCED_PERMANENT_MULTICOPY_CAPABILITY not in program.capability_dependencies:
        return ()
    required = announced_permanent_copy_node_capabilities(
        program.effects, program.target_schema, program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.event_condition is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("Announced permanent copies require the original resolving X spell")
    return required


def announced_permanent_copies_per_model(host, effect, item):
    return native.TokenCopyBatches.announced_permanent_copies(host, effect, item)


def uses_chosen_entry_token_copy(effect):
    return native.TokenCopyBatches.uses_chosen_entry_token_copy(effect)


def apply_copy_exception(characteristics: Mapping[str, Any], exception: TokenCopyExceptionSpec) -> dict[str, Any]:
    """Apply copiable exceptions before the existing token creation transaction."""
    return native.TokenCopyExceptions.apply_copy_exception(characteristics, exception)


def executable_copy_effects(effects: Sequence[Mapping[str, Any]]):
    """Keep the lazy Python iterator boundary while Rust picks executable children."""
    for effect in effects:
        eligible, children = native.TokenCopyRecipes.effect_visit(effect)
        if eligible:
            yield effect
        for branch in children:
            yield from executable_copy_effects(branch)


def copy_recipes(effects: Sequence[Mapping[str, Any]]) -> tuple[TokenCopyRecipeSpec, ...]:
    return native.TokenCopyRecipes.copy_recipes(effects)
