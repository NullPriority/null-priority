"""Combat sides are independent of which players control attacking creatures."""
from __future__ import annotations

from dataclasses import dataclass

from ..combat_relationship_state import current_attacker, eligible_combat_role
from ..errors import GameRuleError
from ..team import TeamLedger


def _empty_damage_after_departure(state, active, seats):
    """CR 800.4j and 508.8 keep the departed player's turn and damage steps."""
    combat = getattr(state, "combat", None)
    players = getattr(state, "players", {})
    order = getattr(state, "turn_order", ())
    return (
        (getattr(state, "phase", None), getattr(state, "step", None)) == ("combat", "combat_damage")
        and getattr(combat, "damage_step_initialized", False) is True
        and getattr(combat, "had_attacking_creature", False) is True
        # CR 506.4 leaves historical blocker rows when the attacker leaves combat.
        and getattr(combat, "attackers", None) == {}
        and type(active) is str and active.strip() and active in order and active in players
        and getattr(players[active], "in_game", None) is False
        and active in getattr(state, "eliminated_players", ())
        and not getattr(state, "game_over", False)
        and len(seats) >= 2 and len(players) == len(order) and set(order) == set(players)
        and seats == tuple(seat for seat in order if getattr(players[seat], "in_game", None) is True)
    )


@dataclass(frozen=True, slots=True)
class TeamCombat:
    attacking: tuple[str, ...]
    defending: tuple[str, ...]
    shared: bool

    @staticmethod
    def turn_members(state, seat: str) -> tuple[str, ...]:
        """Keep the turn anchor stable even if the team straddles seat zero."""
        try:
            ledger = TeamLedger.read(state)
            if not ledger.pairs and ledger.archenemy is None:
                return (seat,)
            if seat not in state.players:
                raise GameRuleError("Unknown turn participant")
            live = tuple(other for other in state.turn_order if state.players[other].in_game)
            return ledger.your_team(seat, live)
        except ValueError as exc:
            raise GameRuleError("Invalid turn team assignment") from exc

    @classmethod
    def read(cls, host, *, opening=False) -> TeamCombat:
        state = host.state
        active = state.active_player
        seats = tuple(host.active_seats)
        try:
            ledger = TeamLedger.read(state)
        except ValueError as exc:
            raise GameRuleError("Invalid combat team assignment") from exc
        # CR 904.2 assigns shared turns even without a shared life pool.
        shared = bool(ledger.pairs or ledger.archenemy is not None)
        if active not in seats:
            if (not opening and not shared and not ledger.alliances
                    and _empty_damage_after_departure(state, active, seats)):
                return cls((), (), False)
            raise GameRuleError("Combat requires a live active player")
        if shared and (len(set(seats)) != len(seats) or not set(seats).issubset(state.players)):
            raise GameRuleError("Invalid live combat sides")
        attacking = ledger.your_team(active, seats) if shared else (active,)
        defending = tuple(s for s in seats if ledger.are_opponents(active, s))
        if ledger.pairs and (len(attacking) != 2 or len(defending) != 2
                       or set(seats) != set(state.players)):
            raise GameRuleError("Incomplete Two-Headed Giant combat sides")
        if shared and not defending:
            raise GameRuleError("Invalid live combat sides")
        spec = getattr(getattr(state, "config", None), "multiplayer", None)
        if spec is not None:
            from .variant_spec import Attack
            if spec.attack in (Attack.LEFT, Attack.RIGHT):
                allowed = spec.turn_start(seats).attack_seats(active)
                combat = getattr(state, "combat", None)
                if (not opening and getattr(state, "phase", None) == "combat"
                        and getattr(combat, "damage_sequence_id", None)):
                    # Losing the chosen defender doesn't select a new neighbor.
                    allowed = tuple(s for s in allowed if s in combat.defending_players)
                defending = tuple(seat for seat in defending if seat in allowed)
        return cls(attacking, defending, shared)

    def reachable_defenders(self, host, controller):
        """Entry and reselection use the attacker's turn range, not declaration costs."""
        from .influence_snapshot import influence_snapshot

        if controller not in self.attacking:
            return ()
        ring = influence_snapshot(host.state)
        return self.defending if ring is None else ring.participants(controller, self.defending)

    def block_groups(self, state):
        """Group defenders by the current chooser in defending seat order."""
        from .opponent_block_control import chooser
        groups = {}
        for seat in self.defending:
            actor = chooser(state, seat)
            if actor != seat and actor not in self.attacking:
                raise GameRuleError("Invalid team blocker chooser")
            groups.setdefault(actor, []).append(seat)
        return groups

    def blocking_delegate(self, state):
        groups = self.block_groups(state)
        if tuple(groups) == self.defending:
            return None
        if len(groups) != 1:
            raise GameRuleError("Delegated team blocking requires a joint chooser")
        return next(iter(groups))

    def block_frame(self, groups):
        frame = {"combat_sides": self.snapshot()}
        if tuple(groups) != self.defending:
            if len(groups) == 1:
                frame["team_delegate"] = next(iter(groups))
            else:
                frame["team_block_groups"] = groups
        return frame

    def block_offers(self, host, attackers, bands, blockers, legal_blocks,
                     minimum_blockers, problem, costs):
        groups = self.block_groups(host.state)
        identities = self._block_identities(host, blockers)
        offers = {}
        for actor, members in groups.items():
            own = {ref for ref, (seat, _) in identities.items() if seat in members}
            offer = offers[actor] = {
                "attackers": attackers,
                **({"bands": bands} if bands else {}),
                "blockers": [ref for ref in blockers if ref in own],
                "legal_blocks": {ref: options for ref, options in legal_blocks.items() if ref in own},
                "minimum_blockers": minimum_blockers,
                "declaration_constraints": problem.projection(),
                "declaration_costs": [cost.to_dict() for cost in costs if cost.payer == actor],
                "restart_team_declaration": len(groups) > 1,
            }
            if actor in members:
                offer["payment"] = {"default": "auto", "manual_fields": ["mana", "payment"],
                                    "spend_context": "combat_declaration"}
            else:
                offer["defenders"] = list(members)
        return offers, {**self.block_frame(groups), "team_block_identities": identities}

    def _block_identities(self, host, blockers):
        """Seal controller and incarnation even when both seats share a chooser."""
        identities = {}
        wanted = set(blockers)
        for seat, card in self.controllers(host, self.defending):
            if card.ref not in wanted:
                continue
            if card.ref in identities or not card.logical_object_id:
                raise GameRuleError("Invalid team blocker identity")
            identities[card.ref] = [seat, card.logical_object_id]
        if identities.keys() != wanted:
            raise GameRuleError("Missing team blocker")
        return identities

    def block_responses(self, host, decision):
        groups = self.block_groups(host.state)
        frame = self.block_frame(groups)
        if (tuple(decision.actors) != tuple(groups) or set(decision.responses) != set(groups)
                or any(decision.continuation.get(key) != frame.get(key)
                       for key in ("team_delegate", "team_block_groups"))):
            raise GameRuleError("Defending side changed")
        identities = decision.continuation.get("team_block_identities")
        if not isinstance(identities, dict) or identities != self._block_identities(host, identities):
            raise GameRuleError("Team blocker identity changed")
        responses, delegated = {}, set()
        for actor, members in groups.items():
            response = decision.responses[actor]
            if actor in members:
                responses[actor] = response
            else:
                delegated.update(members)
                responses.update(self.split_blocks(host, response, members, identities=identities))
        return responses, delegated

    def split_blocks(self, host, response, members=None, *, identities=None):
        members = self.defending if members is None else members
        from collections.abc import Mapping
        raw = response.get("blocks", {})
        if not isinstance(raw, Mapping) or set(response) - {
            "blocks", "action", "action_id", "choice_schema"
        }:
            raise GameRuleError("Joint chooser may only assign blockers")
        owners = ({card.ref: seat for seat, card in self.controllers(host, members)}
                  if identities is None else
                  {ref: seat for ref, (seat, _) in identities.items() if seat in members})
        result = {seat: {"blocks": {}} for seat in members}
        for ref, targets in raw.items():
            if ref not in owners:
                raise GameRuleError("Expected a defending team blocker")
            result[owners[ref]]["blocks"][ref] = targets
        return result

    def validate_declaration(self, decision):
        """Bind both sides even when only one member made a choice."""
        frame = getattr(decision, "continuation", {}) or {}
        if "combat_sides" in frame:
            if self.restore(frame["combat_sides"], GameRuleError) != self:
                raise GameRuleError("Combat sides changed during declaration")
        elif self.shared:
            raise GameRuleError("Missing shared combat sides")

    def valid_shared(self, active):
        return self.valid_groups() and active in self.attacking

    def valid_groups(self):
        if (self.shared is not True or type(self.attacking) is not tuple
                or type(self.defending) is not tuple):
            return False
        seats = self.attacking + self.defending
        sizes = len(self.attacking), len(self.defending)
        return ((sizes == (2, 2) or min(sizes) == 1)
                and all(type(s) is str and s.strip() for s in seats)
                and len(seats) == len(set(seats)))

    def damage_order(self, actors):
        """CR 805.10f. Retain APNAP order inside each side."""
        actors = tuple(actors)
        if (not self.valid_groups() or len(set(actors)) != len(actors)
                or not set(actors) <= set(self.attacking + self.defending)):
            raise GameRuleError("Invalid shared combat damage participants")
        return tuple(actor for side in (self.attacking, self.defending)
                     for actor in actors if actor in side)

    def snapshot(self):
        return {"attacking": list(self.attacking), "defending": list(self.defending)}

    @classmethod
    def restore(cls, raw, error):
        from collections.abc import Mapping
        if (not isinstance(raw, Mapping) or set(raw) != {"attacking", "defending"}
                or any(type(group) not in (tuple, list) for group in raw.values())):
            raise error("Invalid combat side snapshot")
        sides = cls(tuple(raw["attacking"]), tuple(raw["defending"]), True)
        if not sides.valid_groups():
            raise error("Invalid combat side snapshot")
        return sides

    def controllers(self, host, seats):
        """Enumerate battlefield domains in seat order for the combined solver."""
        for seat in seats:
            for oid in host.state.players[seat].zones["battlefield"]:
                card = host.state.cards[oid]
                if card.controller == seat:
                    yield seat, card

    def costs(self, host, seats, domains, derive):
        if not self.shared:
            return derive(seats[0], domains)
        costs, gaps = [], []
        for seat in seats:
            own = {card.ref: domains[card.ref] for _, card in self.controllers(host, (seat,))
                   if card.ref in domains}
            current, missing = derive(seat, own)
            costs.extend(current)
            gaps.extend(missing)
        return tuple(costs), tuple(gaps)

    def validate_recipients(self, recipients, error):
        """One opposing defender per live target across a simultaneous team action.

        Detached edges keep their historical role even if the same permanent
        later acquires a different protector or becomes a new object.
        """
        live = {}
        for target, kind, defender, logical, legal in recipients:
            if (defender not in self.defending
                    or kind == "player" and target != defender
                    or kind != "player" and target in self.attacking + self.defending):
                raise error("Expected opposing team recipient")
            if legal:
                identity = (kind, defender, logical)
                if live.setdefault(target, identity) != identity:
                    raise error("Conflicting team attack recipient")

    def defense(self, defender: str) -> tuple[str, ...]:
        if defender not in self.defending:
            raise GameRuleError("Expected a defending player")
        return self.defending if self.shared else (defender,)

    def blockable_attackers(self, host, defender: str) -> frozenset[str]:
        """Resolve the defending side once per declaration.

        The protected player on a battle can differ from its controller.
        Resolve it via the same per-attacker relationship as combat triggers.
        """
        defense = self.defense(defender)
        return frozenset(oid for oid in host.state.combat.attackers
                         if self.can_block_attack(host, oid, defense))

    def can_block_attack(self, host, oid, defense, *, entering=False):
        """Entry additionally requires a live attacked recipient (509.4a)."""
        card = host.state.cards.get(oid)
        if (not current_attacker(host.state.combat, card) or card.object_id != oid
                or card.controller not in self.attacking):
            return False
        target = card.attacking
        recipient = host._defending_player_for_attacker(oid, target)
        return (recipient in defense and (target not in host.state.players or target == recipient)
                and eligible_combat_role(host, card)
                and (not entering or host._combat_damage_target_exists(target, attacker_id=oid)))
