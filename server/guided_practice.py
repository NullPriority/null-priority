"""Seeded, legal practice decks and guided choices through the first block."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from quorune import CommandEnvelope, CommandReceipt, GameService
from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.deck import DeckDefinition, DeckEntry
from quorune.turn_priority_model import PriorityWindowHolds


DUEL = "meridian-duel-v1"
TABLE = "meridian-table-v1"
COURSES = {DUEL: "duel", TABLE: "table"}
SEED = 720

# The order belongs to this lesson version. A normal engine shuffle deals
# the opening hand. There is no edit to the library or the game record.
_TIMBER = (
    "Llanowar Elves", "Elvish Mystic", "Fyndhorn Elves", "Arbor Elf", "Sakura-Tribe Elder",
    "Rampant Growth", "Cultivate", "Kodama's Reach", "Explosive Vegetation", "Wood Elves",
    "Farhaven Elf", "Druid of the Cowl", "Elvish Visionary", "Wall of Blossoms", "Garruk's Packleader",
    "Garruk's Uprising", "Beast Whisperer", "Harmonize", "Return of the Wildspeaker",
    "Shamanic Revelation", "Hunter's Insight", "Llanowar Visionary", "Rabid Bite", "Bite Down",
    "Prey Upon", "Naturalize", "Return to Nature", "Broken Wings", "Beast Within", "Reclamation Sage",
    "Giant Growth", "Titanic Growth", "Snakeskin Veil", "Overrun", "Colossal Dreadmaw",
    "Rumbling Baloth", "Vorstclaw", "Craw Wurm", "Gigantosaurus", "Leatherback Baloth", "Baloth Gorger",
    "Pelakka Wurm", "Terastodon", "Blanchwood Armor", "Garruk's Companion", "Silverback Shaman",
    "Nessian Courser", "Centaur Courser", "Thorn Elemental", "Bristling Boar", "Llanowar Tribe",
    "Ghalta, Primal Hunger", "Rampaging Baloths", "Greater Sandwurm", "Colossal Majesty",
    "Runeclaw Bear", "Sedge Scorpion", "Duskdale Wurm", "Giant Spider",
)


def student_deck() -> DeckDefinition:
    leader = "Goreclaw, Terror of Qal Sisma"
    return DeckDefinition("Tall Timber", [
        DeckEntry(leader, 1, "commander"), DeckEntry("Forest", 99 - len(_TIMBER)),
        *(DeckEntry(name, 1) for name in _TIMBER),
    ], [leader])


def opponent_decks(recipe: str) -> tuple[DeckDefinition, ...]:
    if recipe not in COURSES:
        raise ValueError("Unknown lesson")
    seats = [("Krenko, Mob Boss", "Mountain", "Goblin Piker")]
    if recipe == TABLE:
        seats += [("Ayara, First of Locthwain", "Swamp", "Walking Corpse"),
                  ("Talrand, Sky Summoner", "Island", "Coral Merfolk")]
    return tuple(_opponent(seat, *cards) for seat, cards in zip("BCD", seats))


def _opponent(seat: str, commander: str, land: str, creature: str) -> DeckDefinition:
    import random

    # One simple creature and no complex triggers. Put it in the ordered
    # deck at an index that will be in this seat's seeded opening seven.
    order = list(range(99))
    random.Random(f"{SEED}|{seat}|initial").shuffle(order)
    split = order[-1]
    entries = [DeckEntry(commander, 1, "commander")]
    if split:
        entries.append(DeckEntry(land, split))
    entries.append(DeckEntry(creature, 1))
    if split < 98:
        entries.append(DeckEntry(land, 98 - split))
    return DeckDefinition(f"Practice {seat}", entries, [commander])


def _public_piece(state: Any, db: CardDatabase, seat: str, role: str, zone: str = "battlefield") -> Any:
    """Match the seeded lesson's roles by characteristics, including after a reconnect."""
    for card in state.cards.values():
        if (card.zone != zone or card.owner != seat or card.is_token
                or (zone == "battlefield" and card.controller != seat)):
            continue
        if role == "commander":
            if card.is_commander:
                return card
            continue
        record = db.by_oracle_id(card.oracle_id)
        types, _, supertypes = type_parts(record.type_line)
        if role == "land":
            if "land" in types and "basic" in supertypes:
                return card
        elif "creature" in types and record.mana_cost == _ROLE_COST[role]:
            return card
    return None


def lesson_priority_holds(state: Any) -> PriorityWindowHolds | None:
    """Use normal fast priority, preserving only windows that teach a decision."""
    turns = state.players["A"].turns_begun
    if turns == 0 or (turns == 1 and state.active_player == "A" and state.phase == "beginning"):
        # The final keep can advance directly into the first upkeep.
        steps = ("upkeep", "draw", "precombat_main")
    elif turns <= 3 and state.active_player == "A":
        # Casting must still yield a real opportunity to respond or resolve.
        steps = ("precombat_main", "postcombat_main")
    elif turns == 3 and state.active_player == "B" and state.step == "declare_blockers":
        # Show the outcome before damage is removed in cleanup.
        return PriorityWindowHolds((), False, seat_steps=(("B", ("combat_damage",)),))
    else:
        return None
    return PriorityWindowHolds((), False, seat_steps=(("A", steps),))


def lesson_step(state: Any, kind: str, *, card_db: CardDatabase) -> str:
    """Derive each milestone from the current engine state, including after a reconnect."""
    if kind == "mulligan.declare":
        return "keep"
    turn = state.players["A"].turns_begun
    if turn > 3 or (turn == 3 and state.active_player not in ("A", "B")):
        return "complete"
    if turn == 3 and state.active_player == "B" and (
        state.phase in {"postcombat_main", "ending"} or state.step in {"combat_damage", "end_combat"}
    ):
        return "complete"
    if kind == "combat.attackers" and turn in (2, 3):
        return "attack"
    if kind == "combat.blockers" and state.active_player == "B" and turn == 3:
        return "block"
    if kind != "priority":
        return "complete"
    if state.stack:
        top = state.stack[-1]
        return "resolve" if top.controller == "A" and top.kind == "spell" else "pass"
    if state.active_player != "A":
        return "pass"
    if state.phase == "postcombat_main":
        return "pass" if turn == 1 else "end"
    if state.phase != "precombat_main" or turn not in (1, 2, 3):
        return "pass"
    if state.players["A"].land_plays_remaining > 0:
        return "land" if _public_piece(state, card_db, "A", "land", "hand") else "complete"
    desired = _CAST_STEP[turn]
    if _public_piece(state, card_db, "A", desired):
        return "end" if turn == 1 else "combat"
    if turn == 1 and not state.players["A"].mana_pool.get("G"):
        return "tap"
    if not _public_piece(state, card_db, "A", desired, "command" if turn == 3 else "hand"):
        return "complete"
    return _CAST_STEP[turn]


_ROLE_COST = {"elves": "{G}", "bear": "{1}{G}", "attacker": "{1}{R}"}
_CAST_STEP = {1: "elves", 2: "bear", 3: "commander"}


def _allowed(state: Any, step: str, offer: Mapping[str, Any], card_db: CardDatabase) -> bool:
    action = offer.get("action")
    if action == "concede" or step == "complete":
        return True
    if step in _CAST_STEP.values():
        turn = state.players["A"].turns_begun
        card = _public_piece(state, card_db, "A", _CAST_STEP[turn], "command" if step == "commander" else "hand")
        return action == "cast" and card is not None and card.ref == offer.get("card")
    if step == "land":
        return action == "play_land"
    if step == "tap":
        return action == "activate" and offer.get("mana_ability") is True
    return action == (step if step in ("attack", "block", "keep") else "pass")


def lesson_action_allowed(state: Any, kind: str, offer: Mapping[str, Any], *, card_db: CardDatabase) -> bool:
    step = lesson_step(state, kind, card_db=card_db)
    if _allowed(state, step, offer, card_db):
        return True
    # Older saved lessons could make different choices after turn one.
    # Never reject a normal offer if the required play no longer exists.
    if kind == "priority" and state.pending_decision:
        context = state.pending_decision.payload_by_actor.get("A", {})
        available = (context.get("legal") or {}).get("actions") or context.get("legal_actions")
        if available:
            return not any(o for o in available if o.get("action") != "concede" and _allowed(state, step, o, card_db))
    return False


def lesson_assignment(state: Any, step: str, context: Mapping[str, Any], *, card_db: CardDatabase) -> dict[str, str] | None:
    """Require only a pair explicitly offered by the engine for this declaration."""
    if step == "attack":
        source = _public_piece(state, card_db, "A", _CAST_STEP[state.players["A"].turns_begun - 1])
        target = "B"
    elif step == "block":
        source = _public_piece(state, card_db, "A", _CAST_STEP[3])
        attacker = _public_piece(state, card_db, "B", "attacker")
        target = attacker.ref if attacker else None
    else:
        return None
    domains = (context.get("declaration_constraints") or {}).get("domains", {})
    if source and not source.tapped and target and target in domains.get(source.ref, ()):
        return {source.ref: target}
    return None


def guided_decision(state: Any, decision: Mapping[str, Any], *, card_db: CardDatabase) -> dict[str, Any]:
    """Constrain a student's copy without mutating the engine's decision."""
    actions = decision["legal_actions"]
    if not any(o["action"] != "concede" for o in actions):
        return dict(decision)
    step = lesson_step(state, decision["kind"], card_db=card_db)
    ctx = dict(decision["ctx"])
    offers = [o for o in actions if _allowed(state, step, o, card_db)]
    if step in ("attack", "block"):
        pair = lesson_assignment(state, step, ctx, card_db=card_db)
        form = (offers[0].get("form") or {}) if len(offers) == 1 else {}
        fields = form.get("fields", [])
        field = fields[0] if len(fields) == 1 else {}
        rows = []
        for row in field.get("rows", []):
            if not pair or row.get("value") not in pair:
                continue
            options = [item for item in row["options"] if item.get("value") == pair[row["value"]]]
            if options:
                rows.append({**row, "options": options})
        if rows:
            field = {**field, "rows": rows, "allow_none": False}
            offers = [{**offers[0], "form": {**form, "fields": [field]}}]
            if step == "attack":
                ctx["allows_empty_attack"] = False
        else:
            step = "complete"
    if not any(o["action"] != "concede" for o in offers):
        step = "complete"
    if step == "complete":
        offers = actions
    allowed = {o["action"] for o in offers}
    return {**decision, "ctx": {**ctx, "lesson_step": step}, "legal_actions": offers,
            "allow": [a for a in decision["allow"] if a in allowed]}


class GuidedPracticeService(GameService):
    """Narrow a guided seat at both observation and command boundaries."""

    lesson: str | None = None

    def observe(self, principal: str, **kwargs: Any) -> dict[str, Any]:
        packet = super().observe(principal, **kwargs)
        decision = packet.get("decision")
        if not self.lesson or principal != "pilot:A" or not decision or decision.get("actor") != "A":
            return packet
        return {**packet, "decision": guided_decision(self.session.state, decision, card_db=self.session.card_db)}

    def _command_availability_error(self, envelope: CommandEnvelope, principal: str) -> CommandReceipt | None:
        error = super()._command_availability_error(envelope, principal)
        if error or not self.lesson or principal != "pilot:A" or envelope.action_id not in ("attack", "block"):
            return error
        state = self.session.state
        current = state.pending_decision
        if (not current or current.decision_id != envelope.decision_id
                or state.revision != envelope.expected_view_revision):
            return None
        step = lesson_step(state, current.kind, card_db=self.session.card_db)
        pair = lesson_assignment(state, step, current.payload_by_actor.get("A", {}), card_db=self.session.card_db)
        if pair and envelope.choices.get("attackers" if step == "attack" else "blocks") != pair:
            return self._receipt(envelope, ok=False, code="invalid_choices",
                                 summary="Confirm the highlighted assignment to continue this lesson.")
        return None

    def _selected_action(self, principal: str, action_id: str) -> tuple[Mapping[str, Any] | None, str | None]:
        selected, kind = super()._selected_action(principal, action_id)
        if (self.lesson and principal == "pilot:A" and selected and kind
                and not lesson_action_allowed(self.session.state, kind, selected, card_db=self.session.card_db)):
            return None, kind
        return selected, kind

    def command(
        self,
        envelope: CommandEnvelope,
        *,
        principal: str,
        commit_idempotency: bool = True,
        priority_window_holds: Mapping[str, PriorityWindowHolds] | None = None,
    ) -> CommandReceipt:
        if self.lesson and self.session.state.config.auto_pass_empty_priority:
            hold = lesson_priority_holds(self.session.state)
            if hold is not None:
                priority_window_holds = {**(priority_window_holds or {}), "A": hold}
        return super().command(
            envelope,
            principal=principal,
            commit_idempotency=commit_idempotency,
            priority_window_holds=priority_window_holds,
        )
