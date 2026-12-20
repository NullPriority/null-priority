from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Focused unit, fail-closed, and replay tests for Currency Converter (p1_res2 row 5)."""

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.currency_converter_linked import (
    EXILE_TEMPLATE,
    LINKED_DISCARD_EXILE_CAPABILITY,
    LINKED_EXILE_TOKEN_CAPABILITY,
    SPEND_TEMPLATE,
)
from scripts.build_test_database import build_fixture_database

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


def _extended_registry(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    t1 = next(row for row in raw["capabilities"] if row["id"] == "zone.exile.own_discard_occurrence")
    t2 = next(row for row in raw["capabilities"] if row["id"] == "zone.exile.linked_ability_pair")
    cc_ids = {LINKED_DISCARD_EXILE_CAPABILITY, LINKED_EXILE_TOKEN_CAPABILITY}
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in cc_ids]
    raw["capabilities"].append({
        **t1,
        "id": LINKED_DISCARD_EXILE_CAPABILITY,
        "dependencies": ["zone.exile.own_discard_occurrence", "zone.exile.linked_ability_pair"],
        "status": "trusted",
        "blockers": [],
    })
    raw["capabilities"].append({
        **t2,
        "id": LINKED_EXILE_TOKEN_CAPABILITY,
        "dependencies": ["zone.exile.linked_ability_pair", "token.creation.fixed_definition"],
        "status": "trusted",
        "blockers": [],
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class CurrencyConverterCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.extended = _extended_registry(cls.registry)
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.record = cls.db.lookup("Currency Converter", fuzzy=False)

    def test_currency_converter_default_registry_fails_closed(self) -> None:
        default_ir = compile_oracle_card(
            self.record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        cc_ids = {LINKED_DISCARD_EXILE_CAPABILITY, LINKED_EXILE_TOKEN_CAPABILITY}
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in cc_ids]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            self.record, capability_registry=stripped, capability_profile="commander_review",
        )
        self.assertEqual("partial", ir.status)
        n1, n2, n3 = ir.faces[0].nodes
        self.assertFalse(n1.exact)
        self.assertEqual(EXILE_TEMPLATE, n1.template_id)
        self.assertTrue(n2.exact)
        self.assertFalse(n3.exact)
        self.assertEqual(SPEND_TEMPLATE, n3.template_id)
        blockers = {b for r in ir.material_residuals for b in r.blockers}
        self.assertEqual(
            {
                f"capability:missing:{LINKED_DISCARD_EXILE_CAPABILITY}",
                f"capability:missing:{LINKED_EXILE_TOKEN_CAPABILITY}",
            },
            blockers,
        )

    def test_currency_converter_extended_registry_compiles_and_binds(self) -> None:
        ir = compile_oracle_card(
            self.record, capability_registry=self.extended, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db, self.record, capability_registry=self.extended, capability_profile="commander_review",
        )
        self.assertEqual(3, len(programs))
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.extended, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual([], bound["blockers"])
        self.assertIn(LINKED_DISCARD_EXILE_CAPABILITY, programs[0].capability_dependencies)
        self.assertIn(LINKED_EXILE_TOKEN_CAPABILITY, programs[2].capability_dependencies)

    def test_adjacent_token_wording_remains_unsupported(self) -> None:
        mut = replace(
            self.record,
            oracle_text=self.record.oracle_text.replace("2/2 black Rogue creature token", "3/3 black Zombie creature token"),
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(
                mut, capability_registry=self.extended, capability_profile="commander_review",
            ).status,
        )


class CurrencyConverterReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        database = Path(cls.temporary.name) / "p1-res2a-currency-converter.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/p1-res2a-cards.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.base_registry = load_default_capability_registry()
        cls.registry = _extended_registry(cls.base_registry)
        cls.deck = DeckDefinition(
            "Currency Converter Replay",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 20),
            ],
            ["Generic Bound Commander"],
        )

    def _activate(self, session, converter, *, ability_id: str):
        for _ in range(16):
            session.engine.pump()
            self.assertEqual("priority", session.state.pending_decision.kind)
            if session.state.priority_player == "A":
                break
            self.assertTrue(session.act(session.pending_principals()[0], {"action_id": "pass"}).ok)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(
            (
                a for a in actions
                if a.get("id") == f"activate:{converter.ref}:{ability_id}"
            ),
            None,
        )
        if action is None:
            action = next(
                (
                    a for a in actions
                    if converter.ref in str(a.get("id", "")) and ability_id in str(a.get("id", ""))
                ),
                None,
            )
        self.assertIsNotNone(action, actions)
        res = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

    def _advance_to_next_own_turn(self, session):
        start_turn = session.state.turn_sequence
        for _ in range(200):
            session.engine.pump()
            if (
                session.state.turn_sequence > start_turn
                and session.state.active_player == "A"
                and session.state.phase == "precombat_main"
                and not session.state.stack
            ):
                return
            decision = session.state.pending_decision
            if decision is None:
                continue
            principal = session.pending_principals()[0]
            if decision.kind == "priority":
                self.assertTrue(session.act(principal, {"action_id": "pass"}).ok)
            elif decision.kind == "cleanup.discard":
                actor = decision.actors[0]
                hand = session.state.players[actor].zones["hand"]
                excess = len(hand) - 7
                refs = [session.state.cards[oid].ref for oid in hand[:excess]]
                self.assertTrue(session.act(principal, {"action_id": "discard", "cards": refs}).ok)
            elif decision.kind == "semantic.choice":
                # Decline any optional discard-exile trigger fired by cleanup discard.
                self.assertTrue(session.act(principal, {"action_id": "choose", "choice": "decline"}).ok)
            else:
                self.fail(f"Unexpected decision while advancing turn: {decision.kind}")
        self.fail("Did not reach next own precombat_main")

    def test_discard_land_exiles_links_returns_for_treasure_and_replays(self) -> None:
        session = self.session(2026_1219_10)
        converter = self.add(session.engine, "Currency Converter", seat="A", ref="converter")
        land = self.add(session.engine, "Generic Bound Plains", seat="A", zone="hand", ref="discard-land")
        self.add(session.engine, "Grizzly Bear Fixture", seat="A", zone="library", ref="draw-top")
        self.assert_closed(session, converter)
        self.prepare(session, mana={"C": 2})
        self.checkpoint(session)

        # Activate {2}, {T}: Draw a card, then discard a card.
        self._activate(session, converter, ability_id="ab2")
        pending = self.resolve(session)
        self.assertEqual("choice.apnap", pending.kind)
        res = session.act("pilot:A", {"action_id": "choose", "cards": [land.ref]})
        self.assertTrue(res.ok, res.summary)
        # Resolve optional discard-exile trigger and ACCEPT it.
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        session = self.replay(session, load=True)
        res = session.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[land.object_id].zone)

        # Advance to next turn via real untap step (no synthetic untap mutation), then activate {T}: spend!
        self._advance_to_next_own_turn(session)
        self._activate(session, converter, ability_id="ab3")
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        res = session.act("pilot:A", {"action_id": "choose", "card": land.ref})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[land.object_id].zone)
        tokens = [c for c in session.state.cards.values() if c.zone == "battlefield" and c.is_token]
        self.assertEqual(1, len(tokens))
        self.assertEqual("Treasure Token", tokens[0].printed_name)
        self.replay(session)

    def test_discard_nonland_exiles_links_returns_for_rogue_and_replays(self) -> None:
        session = self.session(2026_1219_11)
        converter = self.add(session.engine, "Currency Converter", seat="A", ref="converter")
        bear = self.add(session.engine, "Grizzly Bear Fixture", seat="A", zone="hand", ref="discard-bear")
        self.add(session.engine, "Generic Bound Plains", seat="A", zone="library", ref="draw-top")
        self.assert_closed(session, converter)
        self.prepare(session, mana={"C": 2})
        self.checkpoint(session)

        self._activate(session, converter, ability_id="ab2")
        self.resolve(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "cards": [bear.ref]}).ok)
        self.resolve(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "choice": "apply"}).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[bear.object_id].zone)

        self._advance_to_next_own_turn(session)
        self._activate(session, converter, ability_id="ab3")
        self.resolve(session)
        session = self.replay(session, load=True)
        res = session.act("pilot:A", {"action_id": "choose", "card": bear.ref})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[bear.object_id].zone)
        tokens = [c for c in session.state.cards.values() if c.zone == "battlefield" and c.is_token]
        self.assertEqual(1, len(tokens))
        self.assertEqual("Rogue Token", tokens[0].printed_name)
        self.replay(session)

    def test_decline_optional_exile_and_empty_spend_noop(self) -> None:
        session = self.session(2026_1219_12)
        converter = self.add(session.engine, "Currency Converter", seat="A", ref="converter")
        bear = self.add(session.engine, "Grizzly Bear Fixture", seat="A", zone="hand", ref="discard-bear")
        self.add(session.engine, "Generic Bound Plains", seat="A", zone="library", ref="draw-top")
        self.assert_closed(session, converter)
        self.prepare(session, mana={"C": 2})
        self.checkpoint(session)

        self._activate(session, converter, ability_id="ab2")
        self.resolve(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "cards": [bear.ref]}).ok)
        self.resolve(session)
        # Decline optional exile -> stays in graveyard.
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "choice": "decline"}).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[bear.object_id].zone)

        self._advance_to_next_own_turn(session)
        self._activate(session, converter, ability_id="ab3")
        self.assertIsNone(self.resolve(session))
        tokens = [c for c in session.state.cards.values() if c.zone == "battlefield" and c.is_token]
        self.assertEqual([], tokens)
        self.replay(session)
