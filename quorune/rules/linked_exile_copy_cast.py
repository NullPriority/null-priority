from __future__ import annotations

"""Own copy creation and the individual cast of a copy of an already-exiled link."""

from dataclasses import dataclass
from typing import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_ability_exile_model import LinkedAbilityExile
from ..linked_exile_return_model import ExiledObjectIdentity


LINKED_EXILE_CAST_PRODUCER = "linked-exile-copy"
LINKED_EXILE_COPY_AUTHORITY = "resolving_linked_exile_copy_v1"
_COPIES_COMMITTED = "linked_exile_copies_committed_v1"
_ABILITY_KINDS = frozenset({
    "activated_ability", "activated_ability_copy", "triggered_ability", "triggered_ability_copy",
})


@dataclass(frozen=True, slots=True)
class LinkedCopyResolution:
    source: ContinuousObjectIdentity
    pair: str
    actor: str
    parent_ref: str
    parent_stack_id: str
    parent_program: str

    def __post_init__(self) -> None:
        if not isinstance(self.source, ContinuousObjectIdentity) or any(
            type(value) is not str or not value or value != value.strip()
            for value in (self.pair, self.actor, self.parent_ref, self.parent_stack_id, self.parent_program)
        ):
            raise ValueError("Linked copy resolution requires the exact source and ability")

    def to_dict(self) -> dict:
        return {
            "source": self.source.to_dict(), "pair": self.pair, "actor": self.actor,
            "parent_ref": self.parent_ref, "parent_stack_id": self.parent_stack_id,
            "parent_program": self.parent_program,
        }

    @classmethod
    def from_dict(cls, raw: Mapping) -> LinkedCopyResolution:
        if not isinstance(raw, Mapping) or set(raw) != {
            "source", "pair", "actor", "parent_ref", "parent_stack_id", "parent_program",
        }:
            raise ValueError("Linked copy resolution changed its closed fields")
        return cls(ContinuousObjectIdentity.from_dict(raw["source"]), raw["pair"], raw["actor"],
                   raw["parent_ref"], raw["parent_stack_id"], raw["parent_program"])


@dataclass(frozen=True, slots=True)
class LinkedCopyReceipt:
    resolution: LinkedCopyResolution
    original: LinkedAbilityExile
    copy: ExiledObjectIdentity

    def __post_init__(self) -> None:
        if (
            not isinstance(self.resolution, LinkedCopyResolution)
            or not isinstance(self.original, LinkedAbilityExile)
            or not isinstance(self.copy, ExiledObjectIdentity)
            or (self.original.source, self.original.ability_pair) != (self.resolution.source, self.resolution.pair)
            or self.original.exiled.object_id == self.copy.object_id
        ):
            raise ValueError("Linked copy receipt must retain distinct original and copy identities")

    def to_dict(self) -> dict:
        return {"schema_version": 1, "resolution": self.resolution.to_dict(),
                "original": self.original.to_dict(), "copy": self.copy.to_dict()}

    @classmethod
    def from_dict(cls, raw: Mapping) -> LinkedCopyReceipt:
        if (
            not isinstance(raw, Mapping) or set(raw) != {"schema_version", "resolution", "original", "copy"}
            or type(raw["schema_version"]) is not int or raw["schema_version"] != 1
        ):
            raise ValueError("Unsupported linked copy receipt")
        return cls(LinkedCopyResolution.from_dict(raw["resolution"]), LinkedAbilityExile.from_dict(raw["original"]),
                   ExiledObjectIdentity.from_dict(raw["copy"]))


def _resolution(host, item, pair: str) -> LinkedCopyResolution:
    resolving = next((current for current in reversed(host.state.stack)
                      if current.context.get("currently_resolving") is True), None)
    if (
        item is None or resolving is not item
        or item.kind not in _ABILITY_KINDS or item.controller not in host.active_seats
    ):
        raise GameRuleError("A linked copy requires its original resolving ability")
    try:
        return LinkedCopyResolution(
            ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id")),
            pair, item.controller, item.ref, item.stack_id, item.semantic_key,
        )
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def _current_public_links(host, resolution: LinkedCopyResolution) -> tuple[LinkedAbilityExile, ...]:
    from ..linked_ability_exile_state import current_linked_ability_exile

    return tuple(
        LinkedAbilityExile(resolution.source, resolution.pair, identity)
        for identity in current_linked_ability_exile(host, source=resolution.source, ability_pair=resolution.pair)
        if host.state.cards[identity.object_id].is_card_object and not host.state.cards[identity.object_id].face_down
    )


def capture_linked_copy_choice(host, item, *, pair: str) -> tuple[LinkedCopyResolution, tuple[LinkedAbilityExile, ...]]:
    """Read the exact current links for an admitted ability's optional copy choice."""
    resolution = _resolution(host, item, pair)
    return resolution, _current_public_links(host, resolution)


def commit_linked_copies(host, item, resolution: LinkedCopyResolution, originals, *, accepted: bool):
    """Commit original card copies only after the authorizing choice was accepted."""
    from ..zone_object_state import mark_resolving_linked_exile_copy

    if not isinstance(resolution, LinkedCopyResolution) or type(accepted) is not bool:
        raise GameRuleError("Linked copies require a captured choice and explicit consent")
    if _resolution(host, item, resolution.pair) != resolution:
        raise GameRuleError("The linked copy choice lost its resolving parent")
    if _COPIES_COMMITTED in item.context:
        raise GameRuleError("This resolving ability already created its linked copies")
    if not isinstance(originals, tuple) or originals != _current_public_links(host, resolution):
        raise GameRuleError("The original linked exile set changed before copying")
    if not accepted or not originals:
        return ()
    copies = []
    with host.transaction():
        for original in originals:
            copy = host.create_card_copy(resolution.actor, original.exiled.ref, zone="exile")
            receipt = LinkedCopyReceipt(
                resolution, original, ExiledObjectIdentity(copy.object_id, copy.ref, copy.logical_object_id),
            )
            mark_resolving_linked_exile_copy(copy, receipt)
            copies.append(copy)
        item.context[_COPIES_COMMITTED] = resolution.to_dict()
    return tuple(copies)


def require_linked_copy_cast(host, item, copy, *, actor: str) -> LinkedCopyReceipt:
    """Authorize just the stamped copy, for the same actor and resolving stack object."""
    try:
        receipt = LinkedCopyReceipt.from_dict(copy.annotations.get(LINKED_EXILE_COPY_AUTHORITY))
    except (TypeError, ValueError) as exc:
        raise GameRuleError("The exiled copy has no linked cast authority") from exc
    if (
        not copy.is_card_copy or copy.face_down or copy.owner != actor or receipt.resolution.actor != actor
        or not receipt.copy.matches_exiled_card(copy)
        or _resolution(host, item, receipt.resolution.pair) != receipt.resolution
        or item.context.get(_COPIES_COMMITTED) != receipt.resolution.to_dict()
    ):
        raise GameRuleError("The linked copy lost its original resolution or incarnation")
    return receipt


def begin_linked_copy_cast_offer(host, item, copy) -> bool:
    """Open one existing resolving cast form if the approved copy can be cast."""
    require_linked_copy_cast(host, item, copy, actor=item.controller)
    if not host._one_shot_exile_cast_options(
        actor=item.controller, card=copy, maximum_mana_value=None, instant_or_sorcery_only=True,
    ):
        return False
    host._begin_one_shot_exile_cast_choice(
        item=item, card=copy, cleanup_cards=(), maximum_mana_value=None, producer=LINKED_EXILE_CAST_PRODUCER,
    )
    return True

def require_linked_copy_program(host, item, pair):
    """A cast-set choice comes only from the admitted original linked ability."""
    from .linked_hand_copy_cast import COPY_CHOICE, COPY_REQUIREMENTS, effect_pair, linked_hand_copy_requirements

    if item is None or item.kind not in {"activated_ability", "activated_ability_copy"}:
        raise GameRuleError("A linked resolving copy set requires its paid battlefield activation")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("The linked copies lost their current trusted activation")
    try:
        if (linked_hand_copy_requirements(program) != COPY_REQUIREMENTS
                or not set(COPY_REQUIREMENTS) <= set(program.capability_dependencies)
                or effect_pair(program.effects[0], COPY_CHOICE) != pair):
            raise ValueError("The linked copy program changed its original paired instruction")
    except (TypeError, KeyError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return program

@dataclass(frozen=True, slots=True)
class CommitLinkedCopySet:
    resolution: LinkedCopyResolution
    originals: tuple[LinkedAbilityExile, ...]

    def __post_init__(self):
        if (not isinstance(self.resolution, LinkedCopyResolution)
                or not isinstance(self.originals, tuple) or not self.originals
                or any(not isinstance(link, LinkedAbilityExile) for link in self.originals)):
            raise ValueError("Linked copy preparation requires its captured resolution and originals")


def execute_linked_copy_set(host, intent):
    resolution = intent.resolution
    item = next((row for row in host.state.stack if row.ref == resolution.parent_ref), None)
    require_linked_copy_program(host, item, resolution.pair)
    copies = commit_linked_copies(host, item, resolution, intent.originals, accepted=True)
    return tuple(card.ref for card in copies)
