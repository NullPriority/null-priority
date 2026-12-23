"""End-to-end engine tests for Master Warcraft (#130) attacker and blocker overrides."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import unittest

from common import keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.record import authoritative_state_hash
from quorune.rules.master_warcraft import (
    RULES_KEY as MW_RULES_KEY,
    attack_override_chooser,
    effective_block_chooser,
)
from quorune.rules.opponent_block_control import RULES as OPPONENT_BLOCK_RULES_KEY
from quorune.semantic_choices.master_warcraft import resolve_master_warcraft
from native_database_fixture import native_database_teardown


class MasterWarcraftE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_combat_session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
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
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        engine.state.active_player = "A"
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def create_creature(
        engine,
        seat: str,
        name: str,
        *,
        power: str = "2",
        toughness: str = "2",
        keywords: tuple[str, ...] = ("Haste",),
        oracle_text: str = "",
        tapped: bool = False,
    ):
        characteristics = {
            "type_line": "Token Creature — Soldier",
            "oracle_text": oracle_text,
            "ability_fragments": compiled_declaration_fragments(name, oracle_text),
            "power": power,
            "toughness": toughness,
        }
        ref = engine.create_token(
            seat,
            name=name,
            tapped=tapped,
            characteristics=characteristics,
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_mw_e2e_attacker_override_two_stage_and_defender_assignment(self) -> None:
        session = self.make_combat_session(202612191, players=4)
        engine = session.engine
        c1 = self.create_creature(engine, "A", "Knight Alpha")
        c2 = self.create_creature(engine, "A", "Knight Beta")

        # B casts and resolves Master Warcraft before attackers are declared.
        resolve_master_warcraft(engine, actor="B", source_object_id="mw-1")
        self.assertEqual(attack_override_chooser(engine.state, "A"), "B")
        self.assertEqual(effective_block_chooser(engine.state, "C"), "B")

        engine._issue_attackers()
        pending = engine.state.pending_decision
        self.assertIsNotNone(pending)
        self.assertEqual(pending.kind, "combat.attackers")
        self.assertEqual(pending.actors, ["B"])
        self.assertEqual(pending.continuation.get("delegated_attacker_seat"), "A")

        offer = pending.payload_by_actor["B"]
        self.assertEqual(offer["kind"], "combat.attackers.override")
        self.assertEqual(offer["chooser"], "B")
        self.assertEqual(offer["attacking_seat"], "A")
        self.assertFalse(offer["chooser_picks_defenders"])
        self.assertEqual(set(offer["candidates"]), {c1.ref, c2.ref})

        # Stage 1: B chooses only c1 to attack (no defender assignment).
        res1 = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": "attack", "attackers": [c1.ref]})

        # Stage 2: A assigns defenders for c1 (B cannot choose defenders for A).
        pending2 = engine.state.pending_decision
        self.assertIsNotNone(pending2)
        self.assertEqual(pending2.kind, "combat.attackers")
        self.assertEqual(pending2.actors, ["A"])
        self.assertEqual(pending2.continuation.get("override_attackers_seat"), "A")
        self.assertEqual(pending2.continuation.get("override_attackers_refs"), [c1.ref])

        offer2 = pending2.payload_by_actor["A"]
        self.assertEqual([row["id"] for row in offer2["candidates"]], [c1.ref])
        self.assertEqual(set(offer2["defenders"]), {"B", "C", "D"})

        # A chooses to send c1 at C instead of B.
        res2 = session.act("pilot:A", {"action_id": "attack", "attackers": {c1.ref: "C"}})
        self.assertTrue(res2.ok, res2.summary)
        self.assertTrue(engine.state.combat.attackers_declared)
        self.assertEqual(engine.state.combat.attackers, {c1.object_id: "C"})
        self.assertTrue(engine.state.cards[c1.object_id].tapped)
        self.assertFalse(engine.state.cards[c2.object_id].tapped)
        self.assertEqual(engine.state.priority_player, "A")

    def test_mw_e2e_attacker_override_empty_selection_finishes_attack(self) -> None:
        session = self.make_combat_session(202612192, players=3)
        engine = session.engine
        c1 = self.create_creature(engine, "A", "Scout")

        resolve_master_warcraft(engine, actor="B", source_object_id="mw-empty")
        engine._issue_attackers()

        res = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": "attack", "attackers": []})
        self.assertTrue(engine.state.combat.attackers_declared)
        self.assertEqual(engine.state.combat.attackers, {})
        self.assertFalse(engine.state.cards[c1.object_id].tapped)
        self.assertEqual(engine.state.priority_player, "A")

    def test_mw_e2e_attacker_override_attacking_player_pays_attack_cost(self) -> None:
        session = self.make_combat_session(202612193, players=3)
        engine = session.engine
        c1 = self.create_creature(engine, "A", "Taxed Attacker")
        self.create_creature(
            engine,
            "B",
            "Taxing Sentinel",
            oracle_text="Creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you.",
        )
        # Give A (NOT B) {2} in pool to pay the attack tax.
        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 2}
        engine.state.players["B"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 2}

        resolve_master_warcraft(engine, actor="B", source_object_id="mw-tax")
        engine._issue_attackers()

        res1 = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": "attack", "attackers": [c1.ref]})

        offer2 = engine.state.pending_decision.payload_by_actor["A"]
        self.assertTrue(offer2["declaration_costs"])

        res2 = session.act("pilot:A", {"action_id": "attack", "attackers": {c1.ref: "B"}})
        self.assertTrue(res2.ok, res2.summary)
        self.assertEqual(engine.state.combat.attackers, {c1.object_id: "B"})
        # Attacking player A paid {2}; chooser B's pool is untouched.
        self.assertEqual(engine.state.players["A"].mana_pool["C"], 0)
        self.assertEqual(engine.state.players["B"].mana_pool["C"], 2)

    def test_mw_e2e_attacker_override_rejections_and_rollback(self) -> None:
        session = self.make_combat_session(202612194, players=3)
        engine = session.engine
        c_req = self.create_creature(
            engine,
            "A",
            "Mandatory Marauder",
            oracle_text="This creature attacks each combat if able.",
        )
        c_opt = self.create_creature(engine, "A", "Optional Soldier")
        c_tap = self.create_creature(engine, "A", "Tapped Guard", tapped=True)

        resolve_master_warcraft(engine, actor="B", source_object_id="mw-reject")
        engine._issue_attackers()
        before_hash = authoritative_state_hash(engine.state)

        # Wrong actor (attacking player A cannot submit Stage 1).
        self.assertFalse(
            session.act("pilot:A", {"action_id": "attack", "attackers": [c_req.ref]}).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

        # Chooser tries to assign defenders via mapping.
        self.assertFalse(
            session.act("pilot:B", {"action_id": "attack", "attackers": {c_req.ref: "C"}}).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

        # Chooser tries to assign defenders via list of dicts.
        self.assertFalse(
            session.act(
                "pilot:B",
                {"action_id": "attack", "attackers": [{"id": c_req.ref, "defender": "C"}]},
            ).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

        # Chooser tries to pass top-level defender.
        self.assertFalse(
            session.act(
                "pilot:B",
                {"action_id": "attack", "attackers": [c_req.ref], "defender": "C"},
            ).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

        # Chooser omits required attacker.
        self.assertFalse(
            session.act("pilot:B", {"action_id": "attack", "attackers": [c_opt.ref]}).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

        # Chooser picks tapped/illegal creature.
        self.assertFalse(
            session.act(
                "pilot:B",
                {"action_id": "attack", "attackers": [c_req.ref, c_tap.ref]},
            ).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

        # Chooser passes duplicate creature ref.
        self.assertFalse(
            session.act(
                "pilot:B",
                {"action_id": "attack", "attackers": [c_req.ref, c_req.ref]},
            ).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

        # Valid Stage 1 submission advances to Stage 2.
        self.assertTrue(
            session.act("pilot:B", {"action_id": "attack", "attackers": [c_req.ref]}).ok
        )
        stage2_hash = authoritative_state_hash(engine.state)

        # Stage 2: A tries to add extra unselected creature c_opt.
        self.assertFalse(
            session.act(
                "pilot:A",
                {"action_id": "attack", "attackers": {c_req.ref: "C", c_opt.ref: "C"}},
            ).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), stage2_hash)

        # Stage 2: A tries to drop chosen creature c_req.
        self.assertFalse(
            session.act("pilot:A", {"action_id": "attack", "attackers": {}}).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), stage2_hash)

        # Stage 2: B cannot submit defenders for A.
        self.assertFalse(
            session.act("pilot:B", {"action_id": "attack", "attackers": {c_req.ref: "C"}}).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), stage2_hash)

    def test_mw_e2e_attacker_override_stale_chooser_rejected(self) -> None:
        session = self.make_combat_session(202612195, players=3)
        engine = session.engine
        c1 = self.create_creature(engine, "A", "Vanguard")

        resolve_master_warcraft(engine, actor="B", source_object_id="mw-old")
        engine._issue_attackers()

        # C later resolves a second Master Warcraft, superseding B.
        resolve_master_warcraft(engine, actor="C", source_object_id="mw-new")
        before_hash = authoritative_state_hash(engine.state)
        self.assertFalse(
            session.act("pilot:B", {"action_id": "attack", "attackers": [c1.ref]}).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

    def test_mw_e2e_blocker_override_controls_blocks_and_timestamp_order(self) -> None:
        session = self.make_combat_session(202612196, players=3)
        engine = session.engine
        a1 = self.create_creature(engine, "A", "Attacker One")
        a2 = self.create_creature(engine, "A", "Attacker Two")
        b1 = self.create_creature(engine, "C", "Blocker One")
        b2 = self.create_creature(engine, "C", "Blocker Two")

        # Declare A attacking C directly (no override yet).
        engine._issue_attackers()
        self.assertTrue(
            session.act(
                "pilot:A",
                {"action_id": "attack", "attackers": {a1.ref: "C", a2.ref: "C"}},
            ).ok
        )

        # Earlier opponent_block_control by A; later Master Warcraft by B wins.
        engine.state.players["C"].stats[OPPONENT_BLOCK_RULES_KEY] = [
            {
                "schema_version": 1,
                "turn_sequence": engine.state.turn_sequence,
                "chooser": "A",
                "timestamp": engine._next_zone_timestamp(),
            }
        ]
        resolve_master_warcraft(engine, actor="B", source_object_id="mw-block")
        self.assertEqual(effective_block_chooser(engine.state, "C"), "B")

        # Clearing the separate opponent_block_control rule proves Master Warcraft
        # itself grants control over which creatures block without adding any forced block.
        engine.state.players["C"].stats[OPPONENT_BLOCK_RULES_KEY] = []
        self.assertEqual(effective_block_chooser(engine.state, "C"), "B")

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.step = "declare_blockers"
        engine._begin_blocker_decisions()
        pending = engine.state.pending_decision
        self.assertIsNotNone(pending)
        self.assertEqual(pending.kind, "combat.blockers")
        self.assertEqual(pending.actors, ["B"])
        self.assertEqual(pending.continuation.get("delegated_blocker_defender"), "C")
        self.assertEqual(pending.payload_by_actor["B"]["defender"], "C")

        # Defender C cannot submit blockers while B overrides.
        before_hash = authoritative_state_hash(engine.state)
        self.assertFalse(
            session.act("pilot:C", {"action_id": "block", "blocks": {b1.ref: [a1.ref]}}).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

        # B assigns only b1 to block a2, leaving b2 unblocking (no forced-block from MW).
        res = session.act("pilot:B", {"action_id": "block", "blocks": {b1.ref: [a2.ref]}})
        self.assertTrue(res.ok, res.summary)
        self.assertTrue(engine.state.combat.blockers_declared)
        self.assertEqual(engine.state.combat.blockers, {a2.object_id: [b1.object_id]})
        self.assertNotIn(b2.object_id, engine.state.combat.blockers.get(a1.object_id, ()))
        self.assertNotIn(b2.object_id, engine.state.combat.blockers.get(a2.object_id, ()))

    def test_mw_e2e_blocker_override_stale_chooser_rejected(self) -> None:
        session = self.make_combat_session(202612197, players=3)
        engine = session.engine
        a1 = self.create_creature(engine, "A", "Raider")
        b1 = self.create_creature(engine, "C", "Defender")

        engine._issue_attackers()
        self.assertTrue(
            session.act("pilot:A", {"action_id": "attack", "attackers": {a1.ref: "C"}}).ok
        )
        resolve_master_warcraft(engine, actor="B", source_object_id="mw-block-stale")
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.step = "declare_blockers"
        engine._begin_blocker_decisions()
        self.assertEqual(engine.state.pending_decision.actors, ["B"])

        # Clear B's override (simulating chooser change before completion).
        engine.state.players["C"].stats[MW_RULES_KEY] = []
        before_hash = authoritative_state_hash(engine.state)
        self.assertFalse(
            session.act("pilot:B", {"action_id": "block", "blocks": {b1.ref: [a1.ref]}}).ok
        )
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)

    def test_mw_e2e_unaffected_combat_without_master_warcraft(self) -> None:
        session = self.make_combat_session(202612198, players=2)
        engine = session.engine
        a1 = self.create_creature(engine, "A", "Bear")
        b1 = self.create_creature(engine, "B", "Wolf")

        engine._issue_attackers()
        pending_atk = engine.state.pending_decision
        self.assertEqual(pending_atk.actors, ["A"])
        self.assertFalse(pending_atk.continuation)
        self.assertNotIn("kind", pending_atk.payload_by_actor["A"])

        self.assertTrue(
            session.act("pilot:A", {"action_id": "attack", "attackers": {a1.ref: "B"}}).ok
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.step = "declare_blockers"
        engine._begin_blocker_decisions()
        pending_blk = engine.state.pending_decision
        self.assertEqual(pending_blk.actors, ["B"])
        self.assertFalse(pending_blk.continuation)
        self.assertNotIn("defender", pending_blk.payload_by_actor["B"])

        self.assertTrue(
            session.act("pilot:B", {"action_id": "block", "blocks": {b1.ref: [a1.ref]}}).ok
        )
        self.assertEqual(engine.state.combat.attackers, {a1.object_id: "B"})
        self.assertEqual(engine.state.combat.blockers, {a1.object_id: [b1.object_id]})


from inherited_composition_fixture import InheritedNativeFixture


class CombatControlSpellTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Declaration control", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_both_instructions_and_timing_have_separate_source_evidence(self):
        from dataclasses import replace
        from quorune.rules.master_warcraft import DEPENDENCIES, runtime_dependencies
        from quorune.preflight import semantic_preflight
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.semantics import SemanticRegistry

        registry = SemanticRegistry()
        card = self.db.lookup("Master Warcraft", fuzzy=False)
        report = semantic_preflight(self.db, DeckDefinition("Control", [DeckEntry(card.name)], []),
                                    registry=registry, collect_source_diagnostics=True)
        row, = report["cards"]
        self.assertEqual(("fully_playable", []), (row["status"], row["unresolved"]))
        restriction, = registry.programs_for_oracle(card.oracle_id, event="cast.restriction")
        spell, = registry.programs_for_oracle(card.oracle_id, event="resolve")
        spans = [restriction.provenance["source_span"], *spell.provenance["source_spans"]]
        self.assertEqual(card.oracle_text.splitlines(), [card.oracle_text[s["start"]:s["end"]] for s in spans])
        self.assertEqual(DEPENDENCIES, runtime_dependencies(spell))
        for invalid in (spell.effects[:1], list(reversed(spell.effects)),
                        [{**spell.effects[0], "schema_version": True}, spell.effects[1]]):
            with self.assertRaises(ValueError):
                runtime_dependencies(replace(spell, effects=invalid))

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_paid_off_turn_spell_delegates_both_declarations_then_expires(self):
        from common import advance_fixture_turn
        import json

        game = self.session(12211301)
        attacker = self.add(game.engine, "Grizzly Bears")
        attacker.acquired_control_turn_count = -1
        blocker = self.add(game.engine, "Hill Giant", seat="C")
        spell = self.add(game.engine, "Master Warcraft", seat="B", zone="hand")
        second = self.add(game.engine, "Master Warcraft", seat="B", zone="hand", ref="unused-control")
        self.assert_closed(game, spell)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"C": 2, "R": 2})
        for index in range(4):
            self.add(game.engine, "Plains", seat="B", ref=f"control-land-{index}")
        self.checkpoint(game)
        self.priority(game, "B")
        offer = self.action(game, "B", spell)
        price = next(row for row in offer["cost_options"] if row["requirements"].get("R") == 2)
        late_price = next(row for row in offer["cost_options"] if row["requirements"].get("W") == 2)
        result = game.act("pilot:B", {"action_id": offer["id"], "cost_option": price["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("A", attack_override_chooser(game.state, "A"))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual("B", attack_override_chooser(game.state, "A"))
        self.assertEqual("B", effective_block_chooser(game.state, "C"))
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
        self.assertEqual(["B"], game.state.pending_decision.actors)
        self.assertNotIn(second.ref, json.dumps(game.packet("pilot:C", full=True)))
        select = {"action_id": "attack", "attackers": [attacker.ref]}
        self.reject(game, "A", select)
        self.reject(game, "B", {"action_id": "attack", "attackers": [attacker.ref, attacker.ref]})
        result = scenario.accepted_action(self, game.act, "pilot:B", select)
        self.assertEqual(["A"], game.state.pending_decision.actors)
        assign = {"action_id": "attack", "attackers": {attacker.ref: "C"}}
        self.reject(game, "B", assign)
        result = scenario.accepted_action(self, game.act, "pilot:A", assign)
        self.assertEqual({attacker.object_id: "C"}, game.state.combat.attackers)
        self.priority(game, "B")
        self.assertFalse(any(row.get("card") == second.ref for row in game.engine._priority_action_hints("B")["actions"]))
        self.reject(game, "B", {"action_id": "cast:" + second.ref, "cost_option": late_price["id"], "pay": "auto"})
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        game = self.replay(game, load=True)
        self.assertEqual(["B"], game.state.pending_decision.actors)
        blocks = {"action_id": "block", "blocks": {blocker.ref: [attacker.ref]}}
        self.reject(game, "C", blocks)
        result = scenario.accepted_action(self, game.act, "pilot:B", blocks)
        self.assertEqual({attacker.object_id: [blocker.object_id]}, game.state.combat.blockers)
        game = self.replay(game, load=True)
        advance_fixture_turn(game.engine)
        self.assertEqual("A", attack_override_chooser(game.state, "A"))
        self.assertEqual("C", effective_block_chooser(game.state, "C"))


if __name__ == "__main__":
    unittest.main()
