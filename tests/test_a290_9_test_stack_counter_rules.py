from __future__ import annotations
import copy
from pathlib import Path
import tempfile
import unittest
from common import ROOT, keep_all, make_session, load_fixture_decks
from quorune.carddb import CardDatabase
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


def focused_card_database(directory: str) -> CardDatabase:
    database = Path(directory) / "stack-counter-rules.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "targeted-counter-cards.json",
        ],
        database,
    )
    return CardDatabase(database)


class StackCounterRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 4):
        mishra = copy.deepcopy(self.mishra)
        zimone = copy.deepcopy(self.zimone)
        next(
            entry for entry in mishra.entries if entry.board == "mainboard"
        ).name = "Counterspell"
        next(
            entry for entry in zimone.entries if entry.board == "mainboard"
        ).name = "Unanswerable Test Spell"
        session = make_session(
            self.db,
            mishra,
            zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def card(engine, owner: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner and card.printed_name == name
        )

    def put_spell_on_stack(
        self,
        engine,
        seat: str,
        name: str,
        *,
        ref: str,
    ) -> StackItem:
        card = self.card(engine, seat, name)
        engine._remove_from_zone(card)
        card.zone = "stack"
        card.controller = seat
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        item = StackItem(
            stack_id=f"test-{ref}",
            ref=ref,
            kind="spell",
            controller=seat,
            label=name,
            card_object_id=card.object_id,
            default_destination=(
                "battlefield"
                if self.db.lookup(name).is_permanent_spell
                else "graveyard"
            ),
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        return item

    def test_spell_only_counter_excludes_both_ability_kinds(self):
        session = self.session(7012701)
        engine = session.engine
        source = self.card(engine, "A", "Counterspell")
        spell = self.put_spell_on_stack(engine, "B", "Birds of Paradise", ref="S-positive")
        for kind in ("activated_ability", "triggered_ability"):
            engine.state.stack.append(StackItem(
                stack_id=kind, ref="S-" + kind, kind=kind, controller="B",
                label=kind, visibility=list(engine.seats),
            ))
        engine.move_card(source.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool["U"] = 2
        engine.state.priority_player = "A"
        hints = engine._priority_action_hints("A")
        action = next(row for row in hints["actions"] if row.get("card") == source.ref)
        self.assertEqual([spell.ref], action["target_schema"]["legal_refs"])
        engine._issue_priority("A", hints)
        decision = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual([spell.ref], decision["ctx"]["counterable_spells"])
        for viewer in ("pilot:B", "spectator"):
            self.assertIsNone(session.packet(viewer, full=True)["decision"])
        before = authoritative_state_hash(session.state)
        for kind in ("activated_ability", "triggered_ability"):
            rejected = session.act("pilot:A", {
                "action_id": action["id"], "targets": ["S-" + kind],
                "pay": "manual", "payment": {"U": 2},
            })
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", {
            "action_id": action["id"], "targets": [spell.ref],
            "pay": "manual", "payment": {"U": 2},
        })
        self.assertTrue(accepted.ok, accepted.summary)
