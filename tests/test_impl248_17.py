"""November CR 310.9a, 310.11, 310.12a and 704.5x-y."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.entry_counters import (
    EntryCounterError,
    battle_protector_plan,
    prospective_battle_entry_protector,
)
from quorune.errors import GameRuleError
from quorune.selection.public_choice import PublicChoiceOwnerMixin
from quorune.record import authoritative_state_hash


class BattleProtectorTests(unittest.TestCase):
    def prospective(self, line, chosen=None, seats=("A", "B", "C", "D")):
        return prospective_battle_entry_protector(
            destination="battlefield",
            entry_characteristics={"type_line": line},
            controller="A",
            supplied_protector=chosen,
            active_seats=seats,
            error_type=EntryCounterError,
        )

    def test_subtypes_require_corresponding_card_types(self):
        for line in ("Battle", "Battle Creature — Elf", "Artifact Battle — Equipment"):
            with self.subTest(line=line):
                self.assertEqual("A", self.prospective(line))
        for line in ("Battle — Elf", "Battle — Siege Unknown", "Battle Creature — Siege Unknown"):
            with self.subTest(line=line), self.assertRaises(EntryCounterError):
                self.prospective(line, "B")
        self.assertIsNone(self.prospective("Creature — Elf"))

    def test_prospective_siege_checks_all_opponents_at_commit(self):
        line = "Battle Creature — Elf Siege"
        for chosen in ("B", "C", "D"):
            self.assertEqual(chosen, self.prospective(line, chosen))
        for chosen in ("A", "B", None):
            with self.subTest(chosen=chosen), self.assertRaises(EntryCounterError):
                self.prospective(line, chosen, ("A", "C", "D"))
        with self.assertRaises(EntryCounterError):
            self.prospective(line, "B", ("B", "C", "D"))

    def test_attack_waits_for_absence_only(self):
        def repair(protector, attacked, live=("A", "C", "D"), siege=True):
            return battle_protector_plan(
                card_types=("Battle", "Creature"),
                subtypes=("Elf", "Siege") if siege else ("Elf",),
                controller="A",
                protector=protector,
                active_seats=live,
                entry=False,
                attacked=attacked,
            )

        for missing in (None, "B"):
            for siege in (False, True):
                self.assertEqual("skip", repair(missing, True, siege=siege).action)
            self.assertEqual("automatic", repair(missing, False, siege=False).action)
            self.assertEqual("choose", repair(missing, False).action)
            self.assertEqual("graveyard", repair(missing, False, ("A",)).action)
        for attacked in (False, True):
            self.assertEqual("automatic", repair("C", attacked, siege=False).action)
            invalid = repair("A", attacked)
            self.assertEqual(("choose", ("C", "D")), (invalid.action, invalid.candidates))
            self.assertEqual("skip", repair("C", attacked).action)
            self.assertEqual("graveyard", repair("A", attacked, ("A",)).action)

    def test_stale_repair_rolls_back_without_spending_controller_choice(self):
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, mishra, zimone, seed=7057, prepared_rules_by_players={})
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        ref = engine.create_token(
            "A", name="Repair Test", battle_protector="B",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
        )[0]
        engine.state.players["B"].in_game = False
        self.assertTrue(engine._stabilize())
        decision = engine.state.pending_decision
        self.assertEqual("state.battle_protector", decision.kind)
        self.assertEqual(["A"], list(decision.actors))
        self.assertEqual(["C", "D"], decision.payload_by_actor["A"]["protectors"])
        token = next(
            cap.token for cap in engine.state.capabilities.values()
            if cap.decision_id == decision.decision_id
            and cap.principal == "pilot:A" and not cap.consumed
        )

        def choose():
            return engine.try_submit(
                token=token, principal="pilot:A", action="choose", payload={"protector": "C"}
            )

        # Candidate C remains legal individually but the offer is stale after D leaves.
        engine.state.players["D"].in_game = False
        before = authoritative_state_hash(engine.state)
        self.assertFalse(choose().ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.players["D"].in_game = True
        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_effective_type_parts", return_value=(
            {"battle", "creature"}, {"elf"}, set()
        )):
            self.assertFalse(choose().ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = choose()
        self.assertTrue(result.ok, result.summary)
        battle = next(card for card in engine.state.cards.values() if card.ref == ref)
        self.assertEqual("C", battle.battle_protector)

    def test_entry_rechecks_proposed_type_and_live_seats_before_assignment(self):
        battle = SimpleNamespace(
            zone="stack", controller="A", battle_protector=None, is_spell_copy=False,
            ref="card:1", logical_object_id="instance", object_id="card", phased_out=False,
        )
        item = SimpleNamespace(ref="spell", kind="spell", controller="A", default_destination="battlefield", card_object_id="card")

        class Host(PublicChoiceOwnerMixin):
            active_seats = ("A", "B", "C", "D")
            state = SimpleNamespace(cards={"card": battle}, stack=[item], revision=1)
            terms = {"elf"}

            def _effective_type_parts(self, card):
                return {"battle", "creature"}, self.terms, set()

            def _issue_battle_protector_choice(self, *, kind, **kwargs):
                self.offer = self._battle_choice_continuation(**kwargs)

            def _decode_public_choice(self, *args, **kwargs):
                return self.offer

            def _legacy_battle_choice(self, *args, **kwargs):
                return None

        host = Host()
        self.assertFalse(host._begin_battle_entry_protector_choice(item))
        self.assertEqual("A", battle.battle_protector)
        battle.battle_protector = None
        host.terms = {"elf", "siege"}
        self.assertTrue(host._begin_battle_entry_protector_choice(item))
        self.assertEqual("A", host.offer.actor)
        self.assertEqual(("B", "C", "D"), tuple(host.offer.payload["candidates"]))
        decision = SimpleNamespace(actors=["A"], responses={"A": {"protector": "A"}})
        with self.assertRaisesRegex(GameRuleError, "legal Battle protectors"):
            host._complete_battle_entry_protector_choice(decision)
        decision.responses["A"]["protector"] = "C"
        host.active_seats = ("A", "B", "D")
        with self.assertRaisesRegex(GameRuleError, "candidates changed"):
            host._complete_battle_entry_protector_choice(decision)
        host.active_seats = ("A", "B", "C", "D")
        host.terms = {"elf"}
        with self.assertRaisesRegex(GameRuleError, "candidates changed"):
            host._complete_battle_entry_protector_choice(decision)
        self.assertIsNone(battle.battle_protector)
        self.assertEqual("stack", battle.zone)
