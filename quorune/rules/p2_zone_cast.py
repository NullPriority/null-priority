"""Shared-mechanic owners for P2 zone-cast family cards (`p2-zone-cast`).

Covers the four `casting.lifecycle.fixed_public|fixed_zone_cast` cards:
- **Flamerush Rider** (`Dash {2}{R}{R}` + attack copy-token trigger, exile at end of combat)
- **Phthisis** (`Suspend 5—{1}{B}` + destroy target creature, controller loses P+T life)
- **Transpose** (`Rebound` + draw/discard/lose 1 + hand-cast-only 0/1 Wizard token)
- **Ultimate Magic: Meteor** (`Foretell {5}{R}` + 7 dmg each creature + exile-cast artifact/land destroy)

Reuses the existing canonical lifecycle owners rather than duplicating them:
- ``quorune.cast_lifecycles`` (`FixedCastLifecycleSpec`, `compile_fixed_cast_lifecycle`,
  `complete_fixed_cast_lifecycle_resolution`, `current_foretell`,
  `fixed_cast_lifecycle_stack_fields`, `fixed_cast_lifecycle_stack_replacement`,
  `was_foretold`)
- ``quorune.created_token_cleanup_model`` (`CreatedTokenCleanupSpec`)
- ``quorune.suspend`` (`SUSPEND_CAST_SEMANTIC_KEY`, `SUSPEND_EXILE_CAST_PRODUCER`,
  `SUSPEND_UPKEEP_SEMANTIC_KEY`)
- ``quorune.rules.staged_cast_lifecycles`` (`STAGED_CAST_ACTION`, `reveal_foretold_cards`)
- ``quorune.rules.casting.lifecycle_costs`` (`foretold_stack_context`)

Note on locked files (not modified here):
- Both ``casting.lifecycle.fixed_public`` and ``casting.lifecycle.fixed_zone_cast`` are already
  ``status: "trusted"`` in ``quorune/rules/capability-registry.json``.
- ``compile_oracle_card`` currently leaves each card's lifecycle node as a
  ``dependency_contract`` residual solely because each card's non-lifecycle oracle ability
  is not yet lowered by ``oracle_ir.py`` (complete-card admission gate).
- ``Ultimate Magic: Meteor`` additionally triggers a colon-splitting bug in ``oracle_ir.py``
  where the card's own name prefix ``"Ultimate Magic"`` is misparsed as an activated-ability
  cost.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FIXED_CAST_LIFECYCLE_HANDLER_CAPABILITIES,
    FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
    FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
    FixedCastLifecycleError,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    REBOUND_CAST_SEMANTIC_KEY,
    REBOUND_EXILE_CAST_PRODUCER,
    SUSPEND_HASTE_CONTEXT_FIELD,
    compile_fixed_cast_lifecycle,
    complete_fixed_cast_lifecycle_resolution,
    current_foretell,
    fixed_cast_lifecycle_stack_fields,
    fixed_cast_lifecycle_stack_replacement,
    was_foretold,
)
from ..created_token_cleanup_model import CreatedTokenCleanupSpec
from ..rules.casting.lifecycle_costs import foretold_stack_context
from ..rules.staged_cast_lifecycles import (
    STAGED_CAST_ACTION,
    reveal_foretold_cards,
)
from ..suspend import (
    SUSPEND_CAST_SEMANTIC_KEY,
    SUSPEND_EXILE_CAST_PRODUCER,
    SUSPEND_UPKEEP_SEMANTIC_KEY,
)
from ..util import stable_json


P2_ZONE_CAST_FAMILY = "p2-zone-cast"
P2_ZONE_CAST_CAPABILITIES = FIXED_CAST_LIFECYCLE_HANDLER_CAPABILITIES

# Canonical card names in this family.
FLAMERUSH_RIDER_NAME = "Flamerush Rider"
PHTHISIS_NAME = "Phthisis"
TRANSPOSE_NAME = "Transpose"
ULTIMATE_MAGIC_METEOR_NAME = "Ultimate Magic: Meteor"

# Exact oracle-text lifecycle declarations from candidate287 catalog.
FLAMERUSH_RIDER_DASH_LINE = (
    "Dash {2}{R}{R} (You may cast this spell for its dash cost. If you do, "
    "it gains haste, and it's returned from the battlefield to its owner's "
    "hand at the beginning of the next end step.)"
)
PHTHISIS_SUSPEND_LINE = (
    "Suspend 5—{1}{B} (Rather than cast this card from your hand, you may pay "
    "{1}{B} and exile it with five time counters on it. At the beginning of "
    "your upkeep, remove a time counter. When the last is removed, you may "
    "cast it without paying its mana cost.)"
)
TRANSPOSE_REBOUND_LINE = (
    "Rebound (If you cast this spell from your hand, exile it as it resolves. "
    "At the beginning of your next upkeep, you may cast this card from exile "
    "without paying its mana cost.)"
)
ULTIMATE_MAGIC_METEOR_FORETELL_LINE = (
    "Foretell {5}{R} (During your turn, you may pay {2} and exile this card "
    "from your hand face down. Cast it on a later turn for its foretell cost.)"
)

# Known locked-file parser defect recorded for follow-up in oracle_ir.py.
ORACLE_IR_DEFECT_NOTES: dict[str, str] = {
    ULTIMATE_MAGIC_METEOR_NAME: (
        "oracle_ir.py splits the spell text on ':' inside the card name "
        "'Ultimate Magic: Meteor', misclassifying the sorcery effect as an "
        "activated ability with cost 'Ultimate Magic'."
    ),
}

# Exact Wizard token specification produced by Transpose when cast from hand.
TRANSPOSE_WIZARD_TOKEN_SPEC: dict[str, Any] = {
    "name": "Wizard",
    "type_line": "Creature — Wizard",
    "colors": ("B",),
    "power": 0,
    "toughness": 1,
    "abilities": (
        "Whenever you cast a noncreature spell, this token deals 1 damage to each opponent.",
    ),
}

# Closed end-of-combat exile cleanup spec reused from created_token_cleanup_model.
FLAMERUSH_TOKEN_CLEANUP = CreatedTokenCleanupSpec(action="exile", timing="end_of_combat")

# Closed non-permanent spell-type exclusion set for Transpose's Wizard trigger.
_NONCREATURE_EXCLUDED_TYPES = frozenset({"creature"})
_ARTIFACT_OR_LAND_TYPES = frozenset({"artifact", "land"})
_PERMANENT_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


class P2ZoneCastError(ValueError):
    """Fail-closed validation error for P2 zone-cast family helpers."""


def _require_nonempty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise P2ZoneCastError(f"{label} must be a non-empty string")
    return value


def _require_int(value: Any, label: str) -> int:
    if type(value) is not int:
        raise P2ZoneCastError(f"{label} must be an integer")
    return value


def _normalize_types(type_line: str) -> frozenset[str]:
    if type(type_line) is not str:
        return frozenset()
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


# ---------------------------------------------------------------------------
# Family catalog & canonical lifecycle compilation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class P2ZoneCastCardEntry:
    """Descriptor binding a family card name to its canonical lifecycle spec."""

    name: str
    oracle_id: str
    lifecycle_kind: FixedCastLifecycleKind
    material_line: str
    oracle_line: str
    line_index: int
    capabilities: tuple[str, ...] = P2_ZONE_CAST_CAPABILITIES
    oracle_ir_defect: str | None = None

    def compile_lifecycle(self) -> FixedCastLifecycleSpec:
        spec = compile_fixed_cast_lifecycle(
            material_line=self.material_line,
            oracle_line=self.oracle_line,
            line_index=self.line_index,
        )
        if spec is None:
            raise P2ZoneCastError(
                f"{self.name}: failed to compile {self.lifecycle_kind.value} lifecycle"
            )
        if spec.kind is not self.lifecycle_kind:
            raise P2ZoneCastError(
                f"{self.name}: expected {self.lifecycle_kind.value}, got {spec.kind.value}"
            )
        return spec

    def to_dict(self) -> dict[str, Any]:
        spec = self.compile_lifecycle()
        data: dict[str, Any] = {
            "name": self.name,
            "oracle_id": self.oracle_id,
            "lifecycle_kind": self.lifecycle_kind.value,
            "lifecycle_fingerprint": spec.fingerprint,
            "lifecycle": spec.to_dict(),
            "capabilities": list(self.capabilities),
        }
        if self.oracle_ir_defect is not None:
            data["oracle_ir_defect"] = self.oracle_ir_defect
        return data


P2_ZONE_CAST_CARDS: tuple[P2ZoneCastCardEntry, ...] = (
    P2ZoneCastCardEntry(
        name=FLAMERUSH_RIDER_NAME,
        oracle_id="f797a325-ec2a-4142-b0ff-90cac1356da9",
        lifecycle_kind=FixedCastLifecycleKind.DASH,
        material_line="Dash {2}{R}{R}",
        oracle_line=FLAMERUSH_RIDER_DASH_LINE,
        line_index=1,
    ),
    P2ZoneCastCardEntry(
        name=PHTHISIS_NAME,
        oracle_id="530f088d-bfa1-4410-b1aa-ade8abdb2b7a",
        lifecycle_kind=FixedCastLifecycleKind.SUSPEND,
        material_line="Suspend 5—{1}{B}",
        oracle_line=PHTHISIS_SUSPEND_LINE,
        line_index=1,
    ),
    P2ZoneCastCardEntry(
        name=TRANSPOSE_NAME,
        oracle_id="77d5f298-06b4-49d1-9b33-f1f176665ba2",
        lifecycle_kind=FixedCastLifecycleKind.REBOUND,
        material_line="Rebound",
        oracle_line=TRANSPOSE_REBOUND_LINE,
        line_index=1,
    ),
    P2ZoneCastCardEntry(
        name=ULTIMATE_MAGIC_METEOR_NAME,
        oracle_id="31cc5d9d-9384-4a9b-ba7f-6a4edbcb7a35",
        lifecycle_kind=FixedCastLifecycleKind.FORETELL,
        material_line="Foretell {5}{R}",
        oracle_line=ULTIMATE_MAGIC_METEOR_FORETELL_LINE,
        line_index=1,
        oracle_ir_defect=ORACLE_IR_DEFECT_NOTES[ULTIMATE_MAGIC_METEOR_NAME],
    ),
)

_ENTRIES_BY_NAME: dict[str, P2ZoneCastCardEntry] = {
    entry.name: entry for entry in P2_ZONE_CAST_CARDS
}


def get_zone_cast_entry(card_name: str) -> P2ZoneCastCardEntry:
    """Return the canonical family entry for a card name, or fail closed."""
    if card_name not in _ENTRIES_BY_NAME:
        raise P2ZoneCastError(f"Unknown {P2_ZONE_CAST_FAMILY} card: {card_name!r}")
    return _ENTRIES_BY_NAME[card_name]


def compile_zone_cast_lifecycle(card_name: str) -> FixedCastLifecycleSpec:
    """Compile a family card's keyword lifecycle through ``cast_lifecycles``."""
    return get_zone_cast_entry(card_name).compile_lifecycle()


def build_p2_zone_cast_manifest() -> dict[str, Any]:
    """Build a deterministic JSON-serializable manifest for the family."""
    return {
        "family": P2_ZONE_CAST_FAMILY,
        "schema_version": 1,
        "capabilities": list(P2_ZONE_CAST_CAPABILITIES),
        "reused_owners": [
            "quorune.cast_lifecycles",
            "quorune.created_token_cleanup_model",
            "quorune.suspend",
            "quorune.rules.staged_cast_lifecycles",
            "quorune.rules.casting.lifecycle_costs",
        ],
        "cards": [entry.to_dict() for entry in P2_ZONE_CAST_CARDS],
        "digest": manifest_digest(),
    }


def manifest_digest() -> str:
    """Stable SHA-256 digest of the canonical family lifecycle definitions."""
    payload = [entry.to_dict() for entry in P2_ZONE_CAST_CARDS]
    return hashlib.sha256(stable_json(payload).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 1. Flamerush Rider — Dash + attack copy-token trigger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FlamerushCopyTokenSpec:
    """Immutable copiable-values snapshot for a Flamerush Rider attack token.

    Per Scryfall rulings (2014-11-24) and CR 707.2 / 508.4:
    - Copies only copiable values (never counters, Auras/Equipment, non-copy
      P/T/type/color changes, or Dash haste / delayed-return effects).
    - Enters tapped and attacking **only** if the copied object is a creature
      as it enters the battlefield.
    - Defending opponent or planeswalker may differ from Flamerush Rider's.
    - Does not trigger "whenever a creature attacks" abilities.
    - Exiles every token created by this resolution batch at end of combat
      (copies later made of the token are *not* exiled).
    """

    source_ref: str
    source_logical_object_id: str
    target_ref: str
    target_logical_object_id: str
    copiable_name: str
    copiable_type_line: str
    copiable_colors: tuple[str, ...]
    copiable_power: str | None
    copiable_toughness: str | None
    copiable_oracle_text: str
    defending_target: str | None
    enters_as_creature: bool
    tapped: bool
    attacking: bool
    triggers_attack_declared: bool = False
    cleanup: CreatedTokenCleanupSpec = FLAMERUSH_TOKEN_CLEANUP
    copied_dash_effects: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise P2ZoneCastError("FlamerushCopyTokenSpec requires schema_version=1")
        _require_nonempty_str(self.source_ref, "source_ref")
        _require_nonempty_str(self.source_logical_object_id, "source_logical_object_id")
        _require_nonempty_str(self.target_ref, "target_ref")
        _require_nonempty_str(self.target_logical_object_id, "target_logical_object_id")
        if self.source_logical_object_id == self.target_logical_object_id:
            raise P2ZoneCastError(
                "Flamerush Rider must target another attacking creature, not itself"
            )
        if self.triggers_attack_declared is not False:
            raise P2ZoneCastError(
                "Tokens entering tapped and attacking never fire attack-declared triggers (CR 508.4)"
            )
        if self.copied_dash_effects is not False:
            raise P2ZoneCastError(
                "Copies never inherit Dash haste or delayed return (ruling 2014-11-24)"
            )
        if self.attacking and not self.enters_as_creature:
            raise P2ZoneCastError(
                "A noncreature copy cannot enter attacking (ruling 2014-11-24)"
            )
        if self.cleanup != FLAMERUSH_TOKEN_CLEANUP:
            raise P2ZoneCastError(
                "Flamerush Rider token cleanup must be exile at end_of_combat"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "source_logical_object_id": self.source_logical_object_id,
            "target_ref": self.target_ref,
            "target_logical_object_id": self.target_logical_object_id,
            "copiable_name": self.copiable_name,
            "copiable_type_line": self.copiable_type_line,
            "copiable_colors": list(self.copiable_colors),
            "copiable_power": self.copiable_power,
            "copiable_toughness": self.copiable_toughness,
            "copiable_oracle_text": self.copiable_oracle_text,
            "defending_target": self.defending_target,
            "enters_as_creature": self.enters_as_creature,
            "tapped": self.tapped,
            "attacking": self.attacking,
            "triggers_attack_declared": self.triggers_attack_declared,
            "cleanup": self.cleanup.to_dict(),
            "copied_dash_effects": self.copied_dash_effects,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FlamerushCopyTokenSpec:
        if not isinstance(raw, Mapping):
            raise P2ZoneCastError("FlamerushCopyTokenSpec payload must be a mapping")
        return cls(
            source_ref=raw["source_ref"],
            source_logical_object_id=raw["source_logical_object_id"],
            target_ref=raw["target_ref"],
            target_logical_object_id=raw["target_logical_object_id"],
            copiable_name=raw["copiable_name"],
            copiable_type_line=raw["copiable_type_line"],
            copiable_colors=tuple(raw["copiable_colors"]),
            copiable_power=raw.get("copiable_power"),
            copiable_toughness=raw.get("copiable_toughness"),
            copiable_oracle_text=raw["copiable_oracle_text"],
            defending_target=raw.get("defending_target"),
            enters_as_creature=bool(raw["enters_as_creature"]),
            tapped=bool(raw["tapped"]),
            attacking=bool(raw["attacking"]),
            triggers_attack_declared=bool(raw.get("triggers_attack_declared", False)),
            cleanup=CreatedTokenCleanupSpec.from_dict(raw["cleanup"]),
            copied_dash_effects=bool(raw.get("copied_dash_effects", False)),
            schema_version=raw.get("schema_version", 1),
        )


def plan_flamerush_attack_copy(
    *,
    source_ref: str,
    source_logical_object_id: str,
    target_ref: str,
    target_logical_object_id: str,
    target_zone: str,
    target_is_attacking: bool,
    copiable_name: str,
    copiable_type_line: str,
    copiable_colors: Sequence[str],
    copiable_power: str | None,
    copiable_toughness: str | None,
    copiable_oracle_text: str,
    defending_target: str | None = None,
    legal_defending_targets: Iterable[str] | None = None,
) -> FlamerushCopyTokenSpec:
    """Validate and build the Flamerush Rider copy-token plan.

    Explicitly ignores any non-copiable state (counters, Auras, Equipment,
    non-copy animation, Dash haste/return) because only ``copiable_*`` values
    are accepted here.
    """
    if source_logical_object_id == target_logical_object_id:
        raise P2ZoneCastError(
            "Flamerush Rider cannot target itself for its attack trigger"
        )
    if target_zone != "battlefield":
        raise P2ZoneCastError(
            f"Target must be on the battlefield, got {target_zone!r}"
        )
    if not target_is_attacking:
        raise P2ZoneCastError("Target must be an attacking creature")
    enters_as_creature = "creature" in _normalize_types(copiable_type_line)
    if enters_as_creature:
        if defending_target is None or not str(defending_target).strip():
            raise P2ZoneCastError(
                "Must choose a defending opponent or planeswalker for the attacking token"
            )
        if legal_defending_targets is not None and defending_target not in set(
            legal_defending_targets
        ):
            raise P2ZoneCastError(
                f"Defending target {defending_target!r} is not a legal opponent or planeswalker"
            )
        attacking = True
        chosen_defender = defending_target
    else:
        attacking = False
        chosen_defender = None

    return FlamerushCopyTokenSpec(
        source_ref=source_ref,
        source_logical_object_id=source_logical_object_id,
        target_ref=target_ref,
        target_logical_object_id=target_logical_object_id,
        copiable_name=_require_nonempty_str(copiable_name, "copiable_name"),
        copiable_type_line=_require_nonempty_str(copiable_type_line, "copiable_type_line"),
        copiable_colors=tuple(str(c) for c in copiable_colors),
        copiable_power=copiable_power,
        copiable_toughness=copiable_toughness,
        copiable_oracle_text=copiable_oracle_text,
        defending_target=chosen_defender,
        enters_as_creature=enters_as_creature,
        tapped=True,
        attacking=attacking,
    )


def flamerush_tokens_to_exile_at_end_of_combat(
    created_batch_ids: Sequence[str],
    *,
    battlefield_object_ids: Iterable[str],
    external_copy_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return the exact token object IDs exiled by Flamerush's end-of-combat cleanup.

    Includes all tokens created in the resolution batch (e.g. Doubling Season
    multiplied tokens) that remain on the battlefield, and excludes copies made
    later by unrelated effects (ruling 2014-11-24).
    """
    on_field = set(battlefield_object_ids)
    excluded = set(external_copy_ids)
    seen: set[str] = set()
    result: list[str] = []
    for oid in created_batch_ids:
        if oid in seen or oid in excluded or oid not in on_field:
            continue
        seen.add(oid)
        result.append(oid)
    return tuple(result)


# ---------------------------------------------------------------------------
# 2. Phthisis — Suspend 5—{1}{B} + destroy & (power + toughness) life loss
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PhthisisResolutionResult:
    """Deterministic result of resolving Phthisis against one target creature."""

    fizzled: bool
    target_ref: str
    target_controller: str | None
    destroyed: bool
    power: int | None
    toughness: int | None
    life_loss: int
    reason: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise P2ZoneCastError("PhthisisResolutionResult requires schema_version=1")
        if type(self.life_loss) is not int or self.life_loss < 0:
            raise P2ZoneCastError("Phthisis life_loss must be a non-negative integer")
        if self.fizzled and (self.destroyed or self.life_loss != 0):
            raise P2ZoneCastError("A fizzled Phthisis destroys nothing and causes no life loss")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "fizzled": self.fizzled,
            "target_ref": self.target_ref,
            "target_controller": self.target_controller,
            "destroyed": self.destroyed,
            "power": self.power,
            "toughness": self.toughness,
            "life_loss": self.life_loss,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> PhthisisResolutionResult:
        if not isinstance(raw, Mapping):
            raise P2ZoneCastError("PhthisisResolutionResult payload must be a mapping")
        return cls(
            fizzled=bool(raw["fizzled"]),
            target_ref=raw["target_ref"],
            target_controller=raw.get("target_controller"),
            destroyed=bool(raw["destroyed"]),
            power=raw.get("power"),
            toughness=raw.get("toughness"),
            life_loss=raw["life_loss"],
            reason=raw["reason"],
            schema_version=raw.get("schema_version", 1),
        )


def compute_phthisis_life_loss(power: int, toughness: int) -> int:
    """CR 107.1b / ruling 2021-03-19: add power + toughness, clamped at 0.

    Negative power still adds (e.g. -1/3 -> 2 life lost; -4/3 -> 0, no life gain).
    """
    p = _require_int(power, "power")
    t = _require_int(toughness, "toughness")
    total = p + t
    return total if total > 0 else 0


def resolve_phthisis(
    *,
    target_ref: str,
    target_legal: bool,
    target_controller: str | None,
    power: int | None,
    toughness: int | None,
    indestructible: bool = False,
    regenerated: bool = False,
) -> PhthisisResolutionResult:
    """Resolve Phthisis faithfully per its Scryfall rulings (2021-03-19).

    - Illegal target at resolution -> fizzles (no destruction, no life loss).
    - Legal target with indestructible/regeneration -> not destroyed, but its
      controller *still* loses ``max(0, power + toughness)`` life.
    - Negative sum -> 0 life lost (never gains life).
    """
    _require_nonempty_str(target_ref, "target_ref")
    if not target_legal:
        return PhthisisResolutionResult(
            fizzled=True,
            target_ref=target_ref,
            target_controller=None,
            destroyed=False,
            power=None,
            toughness=None,
            life_loss=0,
            reason="illegal_target",
        )
    controller = _require_nonempty_str(target_controller, "target_controller")
    p = _require_int(power, "power")
    t = _require_int(toughness, "toughness")
    destroyed = not (indestructible or regenerated)
    loss = compute_phthisis_life_loss(p, t)
    reason = (
        "destroyed"
        if destroyed
        else ("indestructible" if indestructible else "regenerated")
    )
    return PhthisisResolutionResult(
        fizzled=False,
        target_ref=target_ref,
        target_controller=controller,
        destroyed=destroyed,
        power=p,
        toughness=t,
        life_loss=loss,
        reason=reason,
    )


def phthisis_suspend_spec() -> FixedCastLifecycleSpec:
    """Return Phthisis's canonical Suspend 5—{1}{B} lifecycle spec."""
    return compile_zone_cast_lifecycle(PHTHISIS_NAME)


# ---------------------------------------------------------------------------
# 3. Transpose — Rebound + hand-cast-only 0/1 black Wizard token
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TransposeResolutionResult:
    """Deterministic result of resolving Transpose."""

    controller: str
    cast_origin: str
    is_spell_copy: bool
    draw_count: int
    discard_count: int
    life_loss: int
    creates_wizard_token: bool
    wizard_token_spec: dict[str, Any] | None
    rebound_eligible: bool
    destination_after_resolution: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise P2ZoneCastError("TransposeResolutionResult requires schema_version=1")
        _require_nonempty_str(self.controller, "controller")
        _require_nonempty_str(self.cast_origin, "cast_origin")
        if self.is_spell_copy and self.rebound_eligible:
            raise P2ZoneCastError("A spell copy is never eligible for Rebound")
        if self.destination_after_resolution not in {"exile", "graveyard", "cease_to_exist"}:
            raise P2ZoneCastError(
                f"Unexpected Transpose destination: {self.destination_after_resolution!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "controller": self.controller,
            "cast_origin": self.cast_origin,
            "is_spell_copy": self.is_spell_copy,
            "draw_count": self.draw_count,
            "discard_count": self.discard_count,
            "life_loss": self.life_loss,
            "creates_wizard_token": self.creates_wizard_token,
            "wizard_token_spec": (
                dict(self.wizard_token_spec)
                if self.wizard_token_spec is not None
                else None
            ),
            "rebound_eligible": self.rebound_eligible,
            "destination_after_resolution": self.destination_after_resolution,
        }


def resolve_transpose(
    *,
    controller: str,
    cast_origin: str,
    is_spell_copy: bool = False,
    countered: bool = False,
) -> TransposeResolutionResult:
    """Resolve Transpose per oracle text and Rebound rulings (2025-06-06).

    - Always draws 1, discards 1, loses 1 life (unless countered).
    - Creates the 0/1 black Wizard token **only** when cast from hand (not from
      exile via Rebound, not from graveyard/library, and not a stack copy).
    - Rebound self-replacement exiles the card **only** when a non-copy spell
      cast from hand actually resolves (countered spells go to graveyard and do
      not schedule a rebound cast).
    """
    _require_nonempty_str(controller, "controller")
    origin = _require_nonempty_str(cast_origin, "cast_origin").strip().casefold()
    if countered:
        return TransposeResolutionResult(
            controller=controller,
            cast_origin=origin,
            is_spell_copy=is_spell_copy,
            draw_count=0,
            discard_count=0,
            life_loss=0,
            creates_wizard_token=False,
            wizard_token_spec=None,
            rebound_eligible=False,
            destination_after_resolution="cease_to_exist" if is_spell_copy else "graveyard",
        )
    cast_from_hand = (not is_spell_copy) and origin == "hand"
    if is_spell_copy:
        destination = "cease_to_exist"
    elif cast_from_hand:
        destination = "exile"
    else:
        destination = "graveyard"
    return TransposeResolutionResult(
        controller=controller,
        cast_origin=origin,
        is_spell_copy=is_spell_copy,
        draw_count=1,
        discard_count=1,
        life_loss=1,
        creates_wizard_token=cast_from_hand,
        wizard_token_spec=dict(TRANSPOSE_WIZARD_TOKEN_SPEC) if cast_from_hand else None,
        rebound_eligible=cast_from_hand,
        destination_after_resolution=destination,
    )


def transpose_wizard_trigger_damage(
    *,
    token_controller: str,
    caster: str,
    spell_type_line: str,
    seats_in_order: Sequence[str],
    in_game_seats: Iterable[str],
) -> tuple[tuple[str, int], ...]:
    """Compute per-opponent damage from Transpose's 0/1 black Wizard token.

    Trigger: "Whenever you cast a noncreature spell, this token deals 1 damage
    to each opponent."
    - Does not fire for creature spells or opponents' spells.
    - In multiplayer, deals 1 damage to each *in-game opponent* in seat order.
    """
    _require_nonempty_str(token_controller, "token_controller")
    _require_nonempty_str(caster, "caster")
    if caster != token_controller:
        return ()
    types = _normalize_types(spell_type_line)
    if types & _NONCREATURE_EXCLUDED_TYPES:
        return ()
    active = set(in_game_seats)
    return tuple(
        (seat, 1)
        for seat in seats_in_order
        if seat != token_controller and seat in active
    )


# ---------------------------------------------------------------------------
# 4. Ultimate Magic: Meteor — Foretell {5}{R} + 7 dmg + exile-cast destroy
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MeteorResolutionResult:
    """Deterministic result of resolving Ultimate Magic: Meteor."""

    controller: str
    cast_origin: str
    is_spell_copy: bool
    damage_to_each_creature: int
    exile_bonus_active: bool
    chosen_destroy_targets: tuple[tuple[str, str], ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise P2ZoneCastError("MeteorResolutionResult requires schema_version=1")
        _require_nonempty_str(self.controller, "controller")
        _require_nonempty_str(self.cast_origin, "cast_origin")
        if self.damage_to_each_creature != 7:
            raise P2ZoneCastError("Ultimate Magic: Meteor always deals 7 damage")
        if not self.exile_bonus_active and self.chosen_destroy_targets:
            raise P2ZoneCastError(
                "Exile-cast destroy bonus cannot apply when not cast from exile"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "controller": self.controller,
            "cast_origin": self.cast_origin,
            "is_spell_copy": self.is_spell_copy,
            "damage_to_each_creature": self.damage_to_each_creature,
            "exile_bonus_active": self.exile_bonus_active,
            "chosen_destroy_targets": [
                {"opponent": opp, "object_ref": ref}
                for opp, ref in self.chosen_destroy_targets
            ],
        }


def is_artifact_or_land(type_line: str) -> bool:
    """Return True iff a permanent's type line includes artifact or land."""
    return bool(_normalize_types(type_line) & _ARTIFACT_OR_LAND_TYPES)


def resolve_ultimate_magic_meteor(
    *,
    controller: str,
    cast_origin: str,
    opponents_in_order: Sequence[str],
    in_game_seats: Iterable[str],
    permanents: Sequence[Mapping[str, Any]],
    choices_by_opponent: Mapping[str, str] | None = None,
    is_spell_copy: bool = False,
) -> MeteorResolutionResult:
    """Resolve Ultimate Magic: Meteor cleanly across 2-player and multiplayer games.

    - Always deals 7 damage to each creature.
    - Only when **cast from exile** (non-copy, ``origin == "exile"``): for each
      in-game opponent in order, chooses one artifact or land that player
      controls and destroys all chosen permanents.
    - Opponents with no legal artifact or land are skipped cleanly.
    - Invalid choices (wrong controller, non-artifact/non-land, missing object,
      controller's own permanent, or choice for a skipped/unknown opponent)
      fail closed with ``P2ZoneCastError``.
    """
    _require_nonempty_str(controller, "controller")
    origin = _require_nonempty_str(cast_origin, "cast_origin").strip().casefold()
    active = set(in_game_seats)
    exile_bonus = (not is_spell_copy) and origin == "exile"

    if not exile_bonus:
        if choices_by_opponent:
            raise P2ZoneCastError(
                "Cannot submit Meteor destroy choices when spell was not cast from exile"
            )
        return MeteorResolutionResult(
            controller=controller,
            cast_origin=origin,
            is_spell_copy=is_spell_copy,
            damage_to_each_creature=7,
            exile_bonus_active=False,
            chosen_destroy_targets=(),
        )

    provided = dict(choices_by_opponent or {})
    legal_opponents = [
        opp for opp in opponents_in_order if opp != controller and opp in active
    ]
    legal_by_opp: dict[str, set[str]] = {}
    for opp in legal_opponents:
        refs = {
            str(perm["ref"])
            for perm in permanents
            if perm.get("zone", "battlefield") == "battlefield"
            and perm.get("controller") == opp
            and is_artifact_or_land(str(perm.get("type_line") or ""))
        }
        legal_by_opp[opp] = refs

    unknown_opps = set(provided) - set(legal_opponents)
    if unknown_opps:
        raise P2ZoneCastError(
            f"Unexpected opponent(s) in Meteor destroy choices: {sorted(unknown_opps)}"
        )

    chosen: list[tuple[str, str]] = []
    for opp in legal_opponents:
        legal_refs = legal_by_opp[opp]
        if not legal_refs:
            if opp in provided:
                raise P2ZoneCastError(
                    f"Opponent {opp!r} has no legal artifact or land to destroy"
                )
            continue
        if opp not in provided:
            raise P2ZoneCastError(
                f"Must choose an artifact or land controlled by opponent {opp!r}"
            )
        picked = provided[opp]
        if picked not in legal_refs:
            raise P2ZoneCastError(
                f"Choice {picked!r} is not a legal artifact or land controlled by {opp!r}"
            )
        chosen.append((opp, picked))

    return MeteorResolutionResult(
        controller=controller,
        cast_origin=origin,
        is_spell_copy=is_spell_copy,
        damage_to_each_creature=7,
        exile_bonus_active=True,
        chosen_destroy_targets=tuple(chosen),
    )


def project_foretold_card_for_viewer(
    card: Any,
    *,
    viewer: str,
) -> dict[str, Any]:
    """Viewer-scoped privacy projection for a foretold exiled card (CR 702.143b/406.3a).

    Owner sees the card's identity and foretell status; every other viewer
    (opponents and spectators) sees only an opaque face-down exiled card with
    no name, oracle_id, mana_cost, or type_line leaked.
    """
    _require_nonempty_str(viewer, "viewer")
    designation = current_foretell(card)
    if designation is None:
        raise P2ZoneCastError("Card does not have a current Foretell designation")
    if viewer == card.owner:
        return {
            "ref": card.ref,
            "zone": card.zone,
            "owner": card.owner,
            "face_down": True,
            "foretold": True,
            "hidden": False,
            "name": card.printed_name,
            "oracle_id": card.oracle_id,
        }
    return {
        "ref": card.ref,
        "zone": card.zone,
        "owner": card.owner,
        "face_down": True,
        "foretold": True,
        "hidden": True,
    }


__all__ = [
    # Family metadata & manifest
    "P2_ZONE_CAST_FAMILY",
    "P2_ZONE_CAST_CAPABILITIES",
    "P2_ZONE_CAST_CARDS",
    "P2ZoneCastCardEntry",
    "P2ZoneCastError",
    "ORACLE_IR_DEFECT_NOTES",
    "build_p2_zone_cast_manifest",
    "compile_zone_cast_lifecycle",
    "get_zone_cast_entry",
    "manifest_digest",
    # Re-exported canonical lifecycle owners
    "FIXED_CAST_LIFECYCLE_CAPABILITY_ID",
    "FIXED_CAST_LIFECYCLE_CONTEXT_FIELD",
    "FIXED_CAST_LIFECYCLE_STACK_ANNOTATION",
    "FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID",
    "FixedCastLifecycleError",
    "FixedCastLifecycleKind",
    "FixedCastLifecycleSpec",
    "REBOUND_CAST_SEMANTIC_KEY",
    "REBOUND_EXILE_CAST_PRODUCER",
    "STAGED_CAST_ACTION",
    "SUSPEND_CAST_SEMANTIC_KEY",
    "SUSPEND_EXILE_CAST_PRODUCER",
    "SUSPEND_HASTE_CONTEXT_FIELD",
    "SUSPEND_UPKEEP_SEMANTIC_KEY",
    "complete_fixed_cast_lifecycle_resolution",
    "current_foretell",
    "fixed_cast_lifecycle_stack_fields",
    "fixed_cast_lifecycle_stack_replacement",
    "foretold_stack_context",
    "reveal_foretold_cards",
    "was_foretold",
    # Flamerush Rider
    "FLAMERUSH_RIDER_NAME",
    "FLAMERUSH_RIDER_DASH_LINE",
    "FLAMERUSH_TOKEN_CLEANUP",
    "FlamerushCopyTokenSpec",
    "plan_flamerush_attack_copy",
    "flamerush_tokens_to_exile_at_end_of_combat",
    # Phthisis
    "PHTHISIS_NAME",
    "PHTHISIS_SUSPEND_LINE",
    "PhthisisResolutionResult",
    "compute_phthisis_life_loss",
    "phthisis_suspend_spec",
    "resolve_phthisis",
    # Transpose
    "TRANSPOSE_NAME",
    "TRANSPOSE_REBOUND_LINE",
    "TRANSPOSE_WIZARD_TOKEN_SPEC",
    "TransposeResolutionResult",
    "resolve_transpose",
    "transpose_wizard_trigger_damage",
    # Ultimate Magic: Meteor
    "ULTIMATE_MAGIC_METEOR_NAME",
    "ULTIMATE_MAGIC_METEOR_FORETELL_LINE",
    "MeteorResolutionResult",
    "is_artifact_or_land",
    "project_foretold_card_for_viewer",
    "resolve_ultimate_magic_meteor",
]
