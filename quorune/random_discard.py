from __future__ import annotations

"""Private chooser plans and random subsets for canonical discard transitions."""

from dataclasses import dataclass, field
import re

from .errors import GameRuleError
from .replacement.immutable import FrozenMap
from .discard_effect_origin import DiscardEffectOrigin
from .whole_hand_discard import whole_hand_input_snapshot
from .rules.random_selection import sample_identity_rows


RANDOM_DISCARD_OPERATION = "discard_random_cards"
RANDOM_DISCARD_MECHANIC = "fixed-random-discard"
RANDOM_DISCARD_CAPABILITY = "zone.discard.fixed_random"


@dataclass(frozen=True, slots=True)
class RandomDiscardIntent:
    actor: str
    players: tuple[str, ...]
    count: int
    randomization_key: str
    reason: str
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    effect_origin: DiscardEffectOrigin | None = None
    announced_x: int | None = None

    def __post_init__(self):
        if any(type(value) is not str or not value for value in
               (self.actor, self.randomization_key, self.reason)):
            raise ValueError("Random discard requires actor, instruction identity and reason")
        if self.announced_x is not None:
            if (type(self.announced_x) is not int or type(self.count) is not int
                    or self.announced_x != self.count or self.count < 1 or len(self.players) != 1):
                raise ValueError("Announced random discard requires one player and a positive matching X")
        elif type(self.count) is not int or not 1 <= self.count <= 4:
            raise ValueError("Random discard count must be a fixed integer from one to four")
        if not isinstance(self.players, (list, tuple)) or any(
            type(player) is not str or not player for player in self.players
        ) or len(self.players) != len(set(self.players)):
            raise ValueError("Random discard players must be unique seats")
        if self.effect_origin is not None and (
            not isinstance(self.effect_origin, DiscardEffectOrigin) or self.effect_origin.controller != self.actor
        ):
            raise ValueError("Random discard requires its resolving controller")
        object.__setattr__(self, "players", tuple(self.players))
        from .semantic_runtime.zone_move_intent import _freeze_replacement_selections
        object.__setattr__(self, "replacement_selections", _freeze_replacement_selections(
            self.replacement_selections, family="Random discard"
        ))


def random_discard_effect_template(text: str):
    match = re.fullmatch(
        r"(?:(?P<subject>Target player|Target opponent|Each player|Each opponent|You) )?"
        r"discards? (?P<count>a|one|two|three|four|[1-4]) cards? at random\.?",
        text.strip(), re.I,
    )
    if match is None:
        return None
    subject = (match["subject"] or "You").casefold()
    count = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4}.get(match["count"].casefold())
    if count is None:
        count = int(match["count"])
    players = {"you": ["$controller"], "each player": "all", "each opponent": "opponents"}.get(subject, ["$target.0"])
    targeted = subject.startswith("target")
    schema = {"zones": ["player"], "categories": ["player"], "count": 1,
              "player_relation": "opponent" if subject == "target opponent" else "any"} if targeted else None
    return (
        "fixed-random-discard-v1",
        ({"op": RANDOM_DISCARD_OPERATION, "actor": "$controller", "players": players, "count": count},),
        schema, (RANDOM_DISCARD_MECHANIC, "cr-402-hand", *(("cr-115-targets",) if targeted else ())),
    )


def random_discard_node_capabilities(*, effects, target_schema, mechanic_ids, **kwargs):
    del kwargs
    if RANDOM_DISCARD_MECHANIC not in mechanic_ids or len(effects) != 1:
        return ()
    effect = effects[0]
    if (set(effect) != {"op", "actor", "players", "count"}
            or effect["op"] != RANDOM_DISCARD_OPERATION or effect["actor"] != "$controller"
            or type(effect["count"]) is not int or not 1 <= effect["count"] <= 4):
        return ()
    dependencies = {RANDOM_DISCARD_CAPABILITY}
    if effect["players"] == ["$context.defending_player"]:
        if (target_schema is not None or effect["count"] != 1
                or "trigger-event-normalized-public-action" not in mechanic_ids):
            return ()
        return (RANDOM_DISCARD_CAPABILITY, "trigger.event.normalized_public_action", "trigger.placement.apnap")
    if effect["players"] == ["$context.target"]:
        if "trigger-event-normalized-damage" not in mechanic_ids:
            return ()
        dependencies.update({"trigger.event.normalized_damage", "trigger.placement.apnap"})
    if effect["players"] == ["$target.0"]:
        if target_schema not in (
            {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "any"},
            {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"},
        ):
            return ()
        dependencies.add("target.revalidate_resolution")
    elif target_schema is not None or effect["players"] not in (
        "all", "opponents", ["$controller"], ["$context.target"],
    ):
        return ()
    return tuple(sorted(dependencies))


def damage_player_random_discard_result(binding, body: str):
    """Keep the recorded capability component callable for older trust pins."""
    from .compiler.affected_player_discard_templates import damage_player_discard_result

    result = damage_player_discard_result(binding, body)
    if result is not None and result[0][0] == "fixed-damage-player-random-discard-v1":
        return result
    return None


def blocked_defender_discard_recipient_has_left(host, raw_effect, effect):
    """Stop an untargeted random discard when its original defender has left."""
    players = effect.get("players")
    if (raw_effect.get("players") != ["$context.defending_player"]
            or not isinstance(players, (list, tuple)) or len(players) != 1):
        return False
    recipient = players[0]
    return (isinstance(recipient, str) and recipient in host.state.players
            and not host.state.players[recipient].in_game)


def random_discard_input_snapshot(host, effect, *, actor):
    if effect.get("op") != RANDOM_DISCARD_OPERATION:
        return None
    return whole_hand_input_snapshot(host, {
        "op": "discard_whole_hands", "actor": effect.get("actor"), "players": effect.get("players"),
    }, actor=actor)


@dataclass(frozen=True, slots=True)
class DiscardChoicePlan:
    """Trusted, server-only selection for a single hand under CR 701.9b.

    Only project options_for to clients. An explicit chooser does not imply
    permission to inspect a hand. The resolving owner supplies a separately
    authorized set of legal refs, never taken from the response.
    """

    actor: str
    affected: str
    chooser: str | None
    count: int
    instruction: str
    _members: tuple[tuple[str, str, str], ...] = field(repr=False)
    _options: tuple[str, ...] = field(repr=False)

    @classmethod
    def for_choice(cls, host, *, actor, affected, count, instruction, chooser=None,
                   authorized_refs=None):
        if chooser is None:
            chooser = affected
        if (any(type(value) is not str or not value for value in
                (actor, affected, instruction, chooser))
                or chooser not in host.active_seats or type(count) is not int or count < 1):
            raise GameRuleError("Invalid discard choice scope")
        if chooser != affected and authorized_refs is None:
            raise GameRuleError("Another chooser requires explicit discard options")
        hand = whole_hand_input_snapshot(host, {
            "op": "discard_whole_hands", "actor": actor, "players": [affected],
        }, actor=actor)["hands"][0]
        return cls._from_hand(hand, actor, chooser, count, instruction, authorized_refs)

    @classmethod
    def _from_hand(cls, hand, actor, chooser, count, instruction, authorized_refs=None):
        members = tuple((row["object_id"], row["logical_object_id"], row["ref"])
                        for row in hand["members"])
        refs = tuple(row[2] for row in members)
        if authorized_refs is not None:
            if (not isinstance(authorized_refs, (list, tuple))
                    or any(type(ref) is not str or ref not in refs for ref in authorized_refs)
                    or len(set(authorized_refs)) != len(authorized_refs)):
                raise GameRuleError("Invalid discard options")
            refs = tuple(authorized_refs)
        return cls(actor, hand["seat"], chooser, count, instruction, members, refs)

    def options_for(self, viewer):
        if self.chooser is None or viewer != self.chooser:
            return ()
        return self._options

    def resolve_choice(self, host, *, responder, instruction, refs, commit_batch):
        """Validate the retained plan before passing any refs to the movement owner."""
        self.validate_answer(responder=responder, instruction=instruction, refs=refs)
        current = self.for_choice(
            host, actor=self.actor, affected=self.affected, count=self.count,
            instruction=self.instruction, chooser=self.chooser, authorized_refs=self._options,
        )
        if current != self:
            raise GameRuleError("Discard hand changed before resolution")
        return commit_batch(tuple(refs)) if refs else ()

    def validate_answer(self, *, responder, instruction, refs):
        if (self.chooser is None or responder != self.chooser or instruction != self.instruction
                or not isinstance(refs, (tuple, list))
                or len(refs) != min(self.count, len(self._options))
                or any(type(ref) is not str or ref not in self._options for ref in refs)
                or len(set(refs)) != len(refs)):
            raise GameRuleError("Invalid discard response")

    @classmethod
    def for_affected_rows(cls, rows, *, affected, count, instruction):
        """Semantic queries already expose only the resolving player's hand."""
        members = []
        for row in rows:
            if row.owner != affected:
                raise GameRuleError("Invalid discard owner")
            members.append({"object_id": row.object_id, "logical_object_id": row.logical_object_id,
                            "ref": row.ref})
        refs = tuple(member["ref"] for member in members)
        return cls._from_hand({"seat": affected, "members": members},
                              affected, affected, count, instruction, refs)

    def _sample(self, seed, exclude_object_ids):
        if self.chooser is not None:
            raise GameRuleError("A chosen discard cannot be sampled")
        rows = ({"object_id": oid, "ref": ref} for oid, _, ref in self._members
                if oid not in exclude_object_ids)
        return tuple(row["ref"] for row in sample_identity_rows(
            rows, self.count, seed=seed, instruction_key=self.instruction,
            namespace="random-discard", seat=self.affected,
        ))


def resolve_random_discard(host, intent: RandomDiscardIntent, *, commit_batch, exclude_object_ids=()):
    if (not isinstance(exclude_object_ids,tuple) or any(type(oid) is not str or not oid for oid in exclude_object_ids)
            or len(set(exclude_object_ids))!=len(exclude_object_ids)):
        raise ValueError('Random discard exclusions require distinct object identities')
    snapshot = random_discard_input_snapshot(host, {
        "op": RANDOM_DISCARD_OPERATION, "actor": intent.actor, "players": intent.players,
    }, actor=intent.actor)
    selected = []
    for hand in snapshot["hands"]:
        plan = DiscardChoicePlan._from_hand(
            hand, intent.actor, None, intent.count, intent.randomization_key,
        )
        selected.extend(plan._sample(host.state.config.seed, exclude_object_ids))
    return commit_batch(tuple(selected)) if selected else ()
