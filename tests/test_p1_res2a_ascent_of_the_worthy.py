from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Focused unit, fail-closed, and replay tests for Ascent of the Worthy (p1_res2 row 10)."""

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.damage_modifier_state import DamageModifierDuration
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.ascent_of_the_worthy import (
    CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY,
    REANIMATE_FLYING_ANGEL_WARRIOR_CAPABILITY,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


def _extended_registry(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    t1 = next(row for row in raw["capabilities"] if row["id"] == "damage.redirection.controller_scope_until_cleanup")
    t2 = next(row for row in raw["capabilities"] if row["id"] == "zone.reanimate.fixed_target")
    aw_ids = {CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY, REANIMATE_FLYING_ANGEL_WARRIOR_CAPABILITY}
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in aw_ids]
    raw["capabilities"].append({
        **t1,
        "id": CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY,
        "dependencies": ["damage.redirection.controller_scope_until_cleanup"],
        "status": "trusted",
        "blockers": [],
    })
    raw["capabilities"].append({
        **t2,
        "id": REANIMATE_FLYING_ANGEL_WARRIOR_CAPABILITY,
        "dependencies": ["zone.reanimate.fixed_target", "counter.producer.effect_entry"],
        "status": "trusted",
        "blockers": [],
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class AscentOfTheWorthyCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.extended = _extended_registry(cls.registry)
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.record = cls.db.lookup("Ascent of the Worthy", fuzzy=False)

    def test_ascent_default_registry_fails_closed(self) -> None:
        default_ir = compile_oracle_card(
            self.record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        aw_ids = {CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY, REANIMATE_FLYING_ANGEL_WARRIOR_CAPABILITY}
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in aw_ids]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            self.record, capability_registry=stripped, capability_profile="commander_review",
        )
        self.assertEqual("partial", ir.status)
        self.assertEqual(3, len(ir.faces[0].nodes))
        self.assertTrue(all(not n.exact for n in ir.faces[0].nodes))
        blockers = {b for r in ir.material_residuals for b in r.blockers}
        self.assertEqual(
            {
                f"capability:missing:{CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY}",
                f"capability:missing:{REANIMATE_FLYING_ANGEL_WARRIOR_CAPABILITY}",
            },
            blockers,
        )

    def test_extended_registry_compiles_and_binds_all_three_chapters(self) -> None:
        ir = compile_oracle_card(
            self.record, capability_registry=self.extended, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        from quorune.semantics import SemanticRegistry

        cp = compile_best_available_card_program(
            self.db,
            self.record,
            semantic_registry=SemanticRegistry(include_builtin_packs=False),
            capability_registry=self.extended,
            capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(cp, capability_registry=self.extended, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding)
        self.assertEqual("capability_closed", binding["trust_basis"])

    def test_adjacent_chapter_wordings_remain_unsupported(self) -> None:
        for old, new in (
            ("Angel Warrior in addition", "Angel Knight in addition"),
            ("with a flying counter on it", "with a vigilance counter on it"),
            ("Until your next turn, all damage", "Until end of turn, all damage"),
        ):
            with self.subTest(new=new):
                mut = replace(self.record, oracle_text=self.record.oracle_text.replace(old, new))
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        mut, capability_registry=self.extended, capability_profile="commander_review",
                    ).status,
                )


class AscentOfTheWorthyReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        database = Path(cls.temporary.name) / "p1-res2a-ascent.sqlite3"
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
            "Ascent Replay",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 20),
            ],
            ["Generic Bound Commander"],
        )

    def _cast_saga(self, session, saga):
        self.prepare(session, mana={"C": 1, "W": 1, "B": 1})
        self.checkpoint(session)
        self.cast(session, "A", saga)
        # Resolve spell -> Saga enters with lore 1 -> chapter I triggers.
        self.assertIsNone(self.resolve_top(session))

    def _advance_to_next_own_turn(self, session, *, decline_if_needed=False):
        start_turn = session.state.turn_sequence
        for _ in range(200):
            session.engine.pump()
            if (
                session.state.turn_sequence > start_turn
                and session.state.active_player == "A"
                and session.state.phase == "precombat_main"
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
                refs = [session.state.cards[oid].ref for oid in hand[: len(hand) - 7]]
                self.assertTrue(session.act(principal, {"action_id": "discard", "cards": refs}).ok)
            elif decision.kind == "combat.attackers":
                self.assertTrue(session.act(principal, {"action_id": "attack", "attackers": {}}).ok)
            elif decision.kind == "target.choice":
                legal = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
                self.assertTrue(session.act(principal, {"action_id": "choose", "targets": [legal[0]]}).ok)
            elif decline_if_needed and decision.kind == "semantic.choice":
                self.assertTrue(session.act(principal, {"action_id": "choose", "card": None}).ok)
            else:
                self.fail(f"Unexpected decision while advancing turn: {decision.kind}")
        self.fail("Did not reach next own precombat_main")

    def test_chapter_one_redirects_controlled_creature_damage_survives_control_change_and_expires(self) -> None:
        session = self.session(2026_1219_20)
        saga = self.add(session.engine, "Ascent of the Worthy", seat="A", zone="hand", ref="ascent")
        chosen = self.add(session.engine, "Peak Elemental Fixture", seat="A", ref="chosen-sponge")
        other = self.add(session.engine, "Grizzly Bear Fixture", seat="A", ref="other-bear")
        dealer = self.add(session.engine, "Hill Giant Fixture", seat="B", ref="opp-giant")
        self.assert_closed(session, saga)
        self._cast_saga(session, saga)

        # Chapter I resolves -> choose `chosen` creature.
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        session = self.replay(session, load=True)
        res = session.act("pilot:A", {"action_id": "choose", "card": chosen.ref})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, len(session.state.damage_redirections))
        self.assertEqual(
            DamageModifierDuration.UNTIL_CONTROLLER_NEXT_TURN,
            session.state.damage_redirections[0].duration,
        )
        # Verify genuine Game Record v3 replay right after the chapter I resolution command.
        self.replay(session)

        # Deal 2 damage to `other` (creature A controls) -> redirected to `chosen`!
        resolve_damage_batch(
            session.engine,
            [damage_proposal(
                session.engine,
                proposal_id="dp-1",
                actor="B",
                source_ref=dealer.ref,
                target=other.ref,
                amount=2,
                combat=False,
                reason="test",
            )],
        )
        self.assertEqual(0, session.state.cards[other.object_id].marked_damage)
        self.assertEqual(2, session.state.cards[chosen.object_id].marked_damage)

        # Player damage is NOT redirected (creatures only!).
        life_before = session.state.players["A"].life
        resolve_damage_batch(
            session.engine,
            [damage_proposal(
                session.engine,
                proposal_id="dp-2",
                actor="B",
                source_ref=dealer.ref,
                target="A",
                amount=1,
                combat=False,
                reason="test-player",
            )],
        )
        self.assertEqual(life_before - 1, session.state.players["A"].life)
        self.assertEqual(2, session.state.cards[chosen.object_id].marked_damage)

        # 2021-02-05 ruling: even if B gains control of `chosen`, damage to A's creatures STILL redirects to it.
        session.state.players["A"].zones["battlefield"].remove(chosen.object_id)
        session.state.players["B"].zones["battlefield"].append(chosen.object_id)
        session.state.cards[chosen.object_id].controller = "B"
        resolve_damage_batch(
            session.engine,
            [damage_proposal(
                session.engine,
                proposal_id="dp-3",
                actor="B",
                source_ref=dealer.ref,
                target=other.ref,
                amount=1,
                combat=False,
                reason="test-stolen",
            )],
        )
        self.assertEqual(0, session.state.cards[other.object_id].marked_damage)
        self.assertEqual(3, session.state.cards[chosen.object_id].marked_damage)

        # Advance to A's next turn -> Chapter I redirection expires at start of A's turn!
        self._advance_to_next_own_turn(session)
        self.assertEqual([], [
            r for r in session.state.damage_redirections
            if r.created_turn_sequence == 1
        ])

    def test_chapter_three_reanimates_with_flying_counter_and_angel_warrior_subtypes(self) -> None:
        session = self.session(2026_1219_21)
        saga = self.add(session.engine, "Ascent of the Worthy", seat="A", ref="ascent")
        dead_bear = self.add(session.engine, "Grizzly Bear Fixture", seat="A", zone="graveyard", ref="dead-bear")
        self.assert_closed(session, saga)
        saga_card = session.state.cards[saga.object_id]
        saga_card.counters["lore"] = 2
        self.prepare(session)
        self.checkpoint(session)

        # Advance to A's next precombat main -> lore counter 3 added -> Chapter III targets `dead_bear`!
        self._advance_to_next_own_turn(session)
        pending = self.resolve(session)
        self.assertEqual("semantic.target", pending.kind)
        session = self.replay(session, load=True)
        res = session.act("pilot:A", {"action_id": "choose", "targets": [dead_bear.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(session))
        returned = session.state.cards[dead_bear.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertEqual("A", returned.controller)
        self.assertEqual(1, returned.counters.get("flying", 0))
        eff_data = session.engine._effective_card_data(returned)
        types, subtypes, _ = session.engine._type_parts(str(eff_data.get("type_line") or ""))
        self.assertIn("creature", types)
        self.assertIn("angel", subtypes)
        self.assertIn("warrior", subtypes)
        self.assertIn("bear", subtypes)
        self.replay(session)
