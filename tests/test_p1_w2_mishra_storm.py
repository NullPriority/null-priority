"""Live CommanderSession tests for P1-9: Mishra, Claimed by Gix and Redoubled Stormsinger."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.meld_model import MeldPairSpec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.mishra_claimed_by_gix import (
    CAPABILITY as MISHRA_CAP,
    CHOICE_OPERATION as MISHRA_CHOICE_OP,
    MELD_PAIR as MISHRA_PAIR,
    PARTNER_NAME as DRAGON_ENGINE,
    RESULT_NAME as LOST_MISHRA,
    SOURCE_NAME as MISHRA,
    count_attacking_creatures,
    eligible_meld_partners,
    legal_attack_recipients,
)
from quorune.rules.redoubled_stormsinger import (
    CAPABILITY as STORMSINGER_CAP,
    CHOICE_OPERATION as STORMSINGER_CHOICE_OP,
    SOURCE_NAME as STORMSINGER,
    eligible_creature_tokens_entered_this_turn,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.zone_transitions import ZoneTransitionOwner


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(__file__).resolve().parent.parent / "scratch" / "P1_9_capabilities.json"


def _extended_registry() -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing = {row["id"] for row in raw["capabilities"]}
    for entry in frag["capabilities"]:
        if entry["id"] not in existing:
            raw["capabilities"].append(entry)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "p1_9_caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


class P19MishraAndStormsingerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not PINNED_DB.exists():
            raise unittest.SkipTest(f"Pinned card database not found: {PINNED_DB}")
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.db = cls.pinned_db
        cls.default_registry = load_default_capability_registry()
        cls.registry = _extended_registry()
        cls.choice_registry = default_semantic_choice_registry()
        cls.deck = DeckDefinition(
            "P1-9 Mishra and Stormsinger",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Mountain", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _register(self, engine, *card_names: str) -> None:
        engine.card_db = self.pinned_db
        records = []
        for name in card_names:
            record = self.pinned_db.lookup(name, fuzzy=False)
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            self.assertEqual("exact", ir.status, f"{name}: {ir.material_residuals}")
            records.append(record)
        register_generated_programs(
            self.pinned_db,
            engine.semantics,
            records,
            capability_registry=self.registry,
            capability_profile="commander_review",
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )

    def _live_game(self, seed: int, *card_names: str, players: int = 4):
        game = self.session(seed)
        if players == 2:
            for seat in ("C", "D"):
                game.state.players[seat].in_game = False
        game.state.config.semantic_policy = "trusted_only"
        game.engine.card_db = self.pinned_db
        self._register(game.engine, *card_names)
        return game

    def _place_permanent(
        self,
        engine,
        name: str,
        *,
        seat: str = "A",
        owner: str | None = None,
        zone: str = "battlefield",
        ref: str | None = None,
        entered_turn: int | None = None,
    ):
        card = self.add(engine, name, seat=seat, zone=zone, ref=ref)
        if owner is not None:
            card.owner = owner
        if entered_turn is not None:
            card.entered_battlefield_turn_sequence = entered_turn
        return card

    def _declare_attackers(self, game, seat: str, mapping: dict[str, str]):
        self.until(
            game,
            lambda s: s.state.pending_decision is not None
            and s.state.pending_decision.kind == "combat.attackers"
            and s.state.active_player == seat,
        )
        self.checkpoint(game)
        result = game.act(f"pilot:{seat}", {"action_id": "attack", "attackers": mapping})
        self.assertTrue(result.ok, result.summary)

    def _drain_stack(self, game):
        steps = 0
        while game.state.stack and steps < 20:
            steps += 1
            pending = self.resolve(game)
            if pending is not None:
                return pending
        return None

    # ------------------------------------------------------------------
    # Compiler & Capability Gate Contracts
    # ------------------------------------------------------------------

    def test_p19_mishra_and_stormsinger_compile_exact_and_fail_closed(self):
        self.assertIn(MISHRA_CHOICE_OP, self.choice_registry.operations)
        self.assertIn(STORMSINGER_CHOICE_OP, self.choice_registry.operations)

        mishra = self.pinned_db.lookup(MISHRA, fuzzy=False)
        # Fail closed when capability is absent from default registry.
        m_default = compile_oracle_card(
            mishra, capability_registry=self.default_registry, capability_profile="commander_review",
        )
        self.assertNotEqual("exact", m_default.status)
        self.assertTrue(any(any(MISHRA_CAP in b for b in r.blockers) for r in m_default.material_residuals))

        # Exact with extended P1-9 registry.
        m_ir = compile_oracle_card(
            mishra, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", m_ir.status, m_ir.material_residuals)
        m_node = m_ir.faces[0].nodes[0]
        self.assertEqual("creature.attacks", m_node.event)
        self.assertIn("one_or_more_event_batch", m_node.runtime_coverage)
        self.assertEqual(MISHRA_PAIR.to_dict(), m_node.effects[0]["meld_pair"])

        # Grammar tampering fails closed.
        for old, new in (
            ("both own and control", "control"),
            ("attacking creatures", "creatures you control"),
            (DRAGON_ENGINE, "Grizzly Bears"),
            (LOST_MISHRA, "Brisela, Voice of Nightmares"),
        ):
            with self.subTest(card=MISHRA, old=old):
                tampered = replace(mishra, oracle_text=mishra.oracle_text.replace(old, new))
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        tampered, capability_registry=self.registry, capability_profile="commander_review",
                    ).status,
                )

        # Redoubled Stormsinger.
        storm = self.pinned_db.lookup(STORMSINGER, fuzzy=False)
        s_default = compile_oracle_card(
            storm, capability_registry=self.default_registry, capability_profile="commander_review",
        )
        self.assertEqual("partial", s_default.status)
        self.assertTrue(s_default.faces[0].nodes[0].exact)  # First strike stays exact.
        self.assertTrue(any(any(STORMSINGER_CAP in b for b in r.blockers) for r in s_default.material_residuals))

        s_ir = compile_oracle_card(
            storm, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", s_ir.status, s_ir.material_residuals)
        self.assertEqual(2, len(s_ir.faces[0].nodes))
        self.assertTrue(s_ir.faces[0].nodes[0].exact)
        self.assertEqual("creature.attacks", s_ir.faces[0].nodes[1].event)

        for old, new in (
            ("entered this turn", "you control"),
            ("creature token", "creature"),
            ("sacrifice those tokens", "exile those tokens"),
        ):
            with self.subTest(card=STORMSINGER, old=old):
                tampered = replace(storm, oracle_text=storm.oracle_text.replace(old, new))
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        tampered, capability_registry=self.registry, capability_profile="commander_review",
                    ).status,
                )

    # ------------------------------------------------------------------
    # Mishra, Claimed by Gix (#10) — Live CommanderSession Tests
    # ------------------------------------------------------------------

    def test_p19_mishra_triggers_once_and_drains_even_without_attacking_himself(self):
        game = self._live_game(20261901, MISHRA)
        mishra = self._place_permanent(game.engine, MISHRA, seat="A", ref="MISHRA_1")
        bear1 = self._place_permanent(game.engine, "Grizzly Bears", seat="A", ref="BEAR_1")
        bear2 = self._place_permanent(game.engine, "Grizzly Bears", seat="A", ref="BEAR_2")
        for c in (mishra, bear1, bear2):
            c.entered_battlefield_turn_sequence = 0

        life_before = {seat: game.state.players[seat].life for seat in game.engine.active_seats}
        self.checkpoint(game)
        # Only the two bears attack; Mishra does NOT attack!
        self._declare_attackers(game, "A", {bear1.ref: "B", bear2.ref: "C"})
        # Must trigger EXACTLY ONCE per declaration batch (CR 508.3d).
        self.assertEqual(1, len(game.state.stack))
        pending = self._drain_stack(game)
        self.assertIsNone(pending)
        # Each opponent loses 2 life; A gains 2 life (NOT 6!).
        self.assertEqual(life_before["A"] + 2, game.state.players["A"].life)
        for opp in ("B", "C", "D"):
            self.assertEqual(life_before[opp] - 2, game.state.players[opp].life)
        self.assertEqual("battlefield", game.state.cards[mishra.object_id].zone)
        self.assertIsNone(game.state.cards[mishra.object_id].permanent_composition)
        self.replay(game, load=True)

    def test_p19_mishra_drain_uses_resolution_attacker_count(self):
        game = self._live_game(20261902, MISHRA)
        mishra = self._place_permanent(game.engine, MISHRA, seat="A", ref="MISHRA_2")
        bear1 = self._place_permanent(game.engine, "Grizzly Bears", seat="A", ref="BEAR_R1")
        bear2 = self._place_permanent(game.engine, "Grizzly Bears", seat="A", ref="BEAR_R2")
        for c in (mishra, bear1, bear2):
            c.entered_battlefield_turn_sequence = 0

        life_before = {seat: game.state.players[seat].life for seat in game.engine.active_seats}
        self._declare_attackers(game, "A", {mishra.ref: "B", bear1.ref: "B", bear2.ref: "C"})
        self.assertEqual(1, len(game.state.stack))
        # Kill bear2 before resolution; X must be 2, not 3 (CR 608.2h).
        ZoneTransitionOwner(game.engine).move_card(bear2.object_id, "graveyard", reason="killed before resolve")
        self.assertEqual(2, count_attacking_creatures(game.engine))
        self.checkpoint(game)
        pending = self._drain_stack(game)
        self.assertIsNone(pending)
        self.assertEqual(life_before["A"] + 2, game.state.players["A"].life)
        for opp in ("B", "C", "D"):
            self.assertEqual(life_before[opp] - 2, game.state.players[opp].life)

    def test_p19_mishra_exiles_and_melds_tapped_and_attacking_chosen_opponent(self):
        game = self._live_game(20261903, MISHRA)
        mishra = self._place_permanent(game.engine, MISHRA, seat="A", ref="MISHRA_M1")
        engine_card = self._place_permanent(game.engine, DRAGON_ENGINE, seat="A", ref="PDE_M1")
        for c in (mishra, engine_card):
            c.entered_battlefield_turn_sequence = 0

        life_before = {seat: game.state.players[seat].life for seat in game.engine.active_seats}
        self.checkpoint(game)
        self._declare_attackers(game, "A", {mishra.ref: "B", engine_card.ref: "B"})
        self.assertEqual(1, len(game.state.stack))
        pending = self._drain_stack(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        # Drain already happened before meld recipient choice (2 attacking creatures).
        self.assertEqual(life_before["A"] + 2, game.state.players["A"].life)
        for opp in ("B", "C", "D"):
            self.assertEqual(life_before[opp] - 2, game.state.players[opp].life)

        # Wrong actor and illegal recipient are rejected without mutating state.
        before_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "attacking": "C"}).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "attacking": "A"}).ok)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Replay at the choice point and choose seat C!
        game = self.replay(game, load=True)
        accepted = game.act("pilot:A", {"action_id": "choose", "attacking": "C"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self._drain_stack(game))

        combined = game.state.cards[mishra.object_id]
        self.assertEqual("battlefield", combined.zone)
        self.assertNotIn(engine_card.object_id, game.state.cards)
        self.assertIsNotNone(combined.permanent_composition)
        self.assertIsNotNone(combined.permanent_composition.melded_face)
        self.assertTrue(combined.tapped)
        self.assertEqual("C", combined.attacking)
        data = game.engine._effective_card_data(combined)
        self.assertEqual(LOST_MISHRA, data["name"])
        self.assertEqual(("9", "9", 7), (str(data["power"]), str(data["toughness"]), int(data["mana_value"])))
        self.replay(game, load=True)

    def test_p19_mishra_rejects_stolen_nonattacking_and_token_dragon_engines(self):
        # 1. Dragon Engine not attacking.
        game1 = self._live_game(20261904, MISHRA)
        m1 = self._place_permanent(game1.engine, MISHRA, seat="A", ref="M_NA")
        d1 = self._place_permanent(game1.engine, DRAGON_ENGINE, seat="A", ref="D_NA")
        m1.entered_battlefield_turn_sequence = d1.entered_battlefield_turn_sequence = 0
        self.checkpoint(game1)
        self._declare_attackers(game1, "A", {m1.ref: "B"})
        self.assertIsNone(self._drain_stack(game1))
        self.assertIsNone(game1.state.cards[m1.object_id].permanent_composition)
        self.assertEqual("battlefield", game1.state.cards[d1.object_id].zone)

        # 2. Dragon Engine controlled by A, owned by B (stolen).
        game2 = self._live_game(20261905, MISHRA)
        m2 = self._place_permanent(game2.engine, MISHRA, seat="A", ref="M_ST")
        d2 = self._place_permanent(game2.engine, DRAGON_ENGINE, seat="A", owner="B", ref="D_ST")
        m2.entered_battlefield_turn_sequence = d2.entered_battlefield_turn_sequence = 0
        self.checkpoint(game2)
        self._declare_attackers(game2, "A", {m2.ref: "B", d2.ref: "B"})
        self.assertIsNone(self._drain_stack(game2))
        self.assertIsNone(game2.state.cards[m2.object_id].permanent_composition)
        self.assertEqual("battlefield", game2.state.cards[d2.object_id].zone)

        # 3. Token copy of Dragon Engine.
        game3 = self._live_game(20261906, MISHRA)
        m3 = self._place_permanent(game3.engine, MISHRA, seat="A", ref="M_TK")
        orig = self._place_permanent(game3.engine, DRAGON_ENGINE, seat="B", ref="D_ORIG")
        tok_ref, = game3.engine.create_token("A", name="", copy_of=orig.ref)
        tok = next(c for c in game3.state.cards.values() if c.ref == tok_ref)
        m3.entered_battlefield_turn_sequence = tok.entered_battlefield_turn_sequence = 0
        tok.acquired_control_turn_count = 0
        tok.acquired_control_timestamp = 0
        self.checkpoint(game3)
        self._declare_attackers(game3, "A", {m3.ref: "B", tok.ref: "B"})
        self.assertIsNone(self._drain_stack(game3))
        self.assertIsNone(game3.state.cards[m3.object_id].permanent_composition)
        self.assertEqual("battlefield", game3.state.cards[tok.object_id].zone)

    def test_p19_mishra_multiple_attacking_dragon_engines_requires_partner_choice(self):
        game = self._live_game(20261907, MISHRA)
        mishra = self._place_permanent(game.engine, MISHRA, seat="A", ref="M_MULTI")
        d1 = self._place_permanent(game.engine, DRAGON_ENGINE, seat="A", ref="PDE_1")
        d2 = self._place_permanent(game.engine, DRAGON_ENGINE, seat="A", ref="PDE_2")
        for c in (mishra, d1, d2):
            c.entered_battlefield_turn_sequence = 0
        self.checkpoint(game)
        self._declare_attackers(game, "A", {mishra.ref: "B", d1.ref: "B", d2.ref: "C"})
        pending = self._drain_stack(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        # Choose second Dragon Engine.
        res1 = game.act("pilot:A", {"action_id": "choose", "partner": d2.ref})
        self.assertTrue(res1.ok, res1.summary)
        # Now choose defending recipient D.
        pending2 = self._drain_stack(game)
        self.assertIsNotNone(pending2)
        res2 = game.act("pilot:A", {"action_id": "choose", "attacking": "D"})
        self.assertTrue(res2.ok, res2.summary)
        self.assertIsNone(self._drain_stack(game))
        # d2 melded into Mishra; d1 remains on battlefield!
        self.assertNotIn(d2.object_id, game.state.cards)
        self.assertEqual("battlefield", game.state.cards[d1.object_id].zone)
        combined = game.state.cards[mishra.object_id]
        self.assertEqual(LOST_MISHRA, game.engine._effective_card_data(combined)["name"])
        self.assertTrue(combined.tapped)
        self.assertEqual("D", combined.attacking)

    def test_p19_mishra_single_opponent_auto_melds_without_extra_choice(self):
        game = self._live_game(20261908, MISHRA, players=2)
        mishra = self._place_permanent(game.engine, MISHRA, seat="A", ref="M_1V1")
        engine_card = self._place_permanent(game.engine, DRAGON_ENGINE, seat="A", ref="PDE_1V1")
        mishra.entered_battlefield_turn_sequence = engine_card.entered_battlefield_turn_sequence = 0
        self.checkpoint(game)
        self._declare_attackers(game, "A", {mishra.ref: "B", engine_card.ref: "B"})
        self.assertIsNone(self._drain_stack(game))
        combined = game.state.cards[mishra.object_id]
        self.assertEqual(LOST_MISHRA, game.engine._effective_card_data(combined)["name"])
        self.assertTrue(combined.tapped)
        self.assertEqual("B", combined.attacking)
        self.replay(game, load=True)

    # ------------------------------------------------------------------
    # Redoubled Stormsinger (#28) — Live CommanderSession Tests
    # ------------------------------------------------------------------

    def test_p19_stormsinger_copies_only_this_turns_controlled_creature_tokens_and_sacrifices_batch(self):
        game = self._live_game(20261909, STORMSINGER)
        storm = self._place_permanent(game.engine, STORMSINGER, seat="A", ref="STORM_1")
        storm.entered_battlefield_turn_sequence = 0
        turn = game.state.turn_sequence

        # Eligible: 2 distinct creature tokens controlled by A that entered THIS turn.
        s_ref, = game.engine.create_token(
            "A", name="Soldier", quantity=1,
            characteristics={"type_line": "Token Creature — Soldier", "power": "1", "toughness": "1", "colors": ["W"]},
        )
        a_ref, = game.engine.create_token(
            "A", name="Angel", quantity=1,
            characteristics={"type_line": "Token Creature — Angel", "power": "4", "toughness": "4", "colors": ["W"], "keywords": ["Flying"]},
        )
        soldier = next(c for c in game.state.cards.values() if c.ref == s_ref)
        angel = next(c for c in game.state.cards.values() if c.ref == a_ref)
        # Put a +1/+1 counter on Soldier; copy must NOT inherit counters (CR 707.2).
        soldier.counters["+1/+1"] = 2

        # Excluded: creature token entered on a PRIOR turn.
        old_ref, = game.engine.create_token(
            "A", name="Old Goblin", quantity=1,
            characteristics={"type_line": "Token Creature — Goblin", "power": "1", "toughness": "1", "colors": ["R"]},
        )
        old_tok = next(c for c in game.state.cards.values() if c.ref == old_ref)
        old_tok.entered_battlefield_turn_sequence = turn - 1

        # Excluded: noncreature token (Treasure) entered this turn.
        treas_ref, = game.engine.create_token(
            "A", name="Treasure", quantity=1,
            characteristics={"type_line": "Token Artifact — Treasure", "colors": []},
        )
        # Excluded: opponent's creature token entered this turn.
        opp_ref, = game.engine.create_token(
            "B", name="Beast", quantity=1,
            characteristics={"type_line": "Token Creature — Beast", "power": "3", "toughness": "3", "colors": ["G"]},
        )
        # Excluded: nontoken creature entered this turn.
        nt_bear = self._place_permanent(game.engine, "Grizzly Bears", seat="A", ref="NT_BEAR", entered_turn=turn)

        eligible = eligible_creature_tokens_entered_this_turn(game.engine, "A")
        self.assertEqual([soldier.object_id, angel.object_id], [c.object_id for c in eligible])

        self.checkpoint(game)
        self._declare_attackers(game, "A", {storm.ref: "B"})
        pending = self._drain_stack(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))

        # Wrong actor / illegal destination rejected.
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "attacking": {"stormsinger:0": "C", "stormsinger:1": "D"}}).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "attacking": {"stormsinger:0": "A", "stormsinger:1": "D"}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Assign Soldier copy to C and Angel copy to D!
        game = self.replay(game, load=True)
        res = game.act("pilot:A", {"action_id": "choose", "attacking": {"stormsinger:0": "C", "stormsinger:1": "D"}})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self._drain_stack(game))

        known_ids = {soldier.object_id, angel.object_id, old_tok.object_id}
        created_tokens = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
            and c.object_id not in known_ids
            and "creature" in game.engine._type_parts(str(game.engine._effective_card_data(c).get("type_line") or ""))[0]
        ]
        self.assertEqual(2, len(created_tokens))
        by_name = {game.engine._effective_card_data(c)["name"]: c for c in created_tokens}
        s_copy, a_copy = by_name["Soldier"], by_name["Angel"]
        self.assertTrue(s_copy.tapped)
        self.assertTrue(a_copy.tapped)
        self.assertEqual("C", s_copy.attacking)
        self.assertEqual("D", a_copy.attacking)
        self.assertEqual(0, s_copy.counters.get("+1/+1", 0))
        self.assertEqual("4", str(game.engine._effective_card_data(a_copy)["power"]))
        # Exactly ONE delayed trigger scheduled for the batch!
        delayed = [t for t in game.state.delayed_triggers if "Redoubled Stormsinger" in t.label]
        self.assertEqual(1, len(delayed))

        # Advance to end step: EXACT created batch is sacrificed, originals/old/Treasure/nontoken survive!
        self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
        self.assertIsNone(self._drain_stack(game))
        self.assertNotEqual("battlefield", game.state.cards[s_copy.object_id].zone)
        self.assertNotEqual("battlefield", game.state.cards[a_copy.object_id].zone)
        for survivor in (soldier, angel, old_tok, nt_bear):
            self.assertEqual("battlefield", game.state.cards[survivor.object_id].zone)
        self.assertEqual("battlefield", next(c for c in game.state.cards.values() if c.ref == treas_ref).zone)
        self.assertEqual("battlefield", next(c for c in game.state.cards.values() if c.ref == opp_ref).zone)
        self.replay(game, load=True)

    def test_p19_stormsinger_skips_dead_and_stolen_batch_members_at_end_step(self):
        game = self._live_game(20261910, STORMSINGER, players=2)
        storm = self._place_permanent(game.engine, STORMSINGER, seat="A", ref="STORM_2")
        storm.entered_battlefield_turn_sequence = 0
        for name in ("Token One", "Token Two", "Token Three"):
            game.engine.create_token(
                "A", name=name, quantity=1,
                characteristics={"type_line": "Token Creature — Elf", "power": "1", "toughness": "1", "colors": ["G"]},
            )
        orig_ids = {c.object_id for c in game.state.cards.values() if c.is_token}
        self.checkpoint(game)
        # 1v1 auto-assigns all 3 copies to attack B without pausing!
        self._declare_attackers(game, "A", {storm.ref: "B"})
        self.assertIsNone(self._drain_stack(game))
        created = sorted(
            (c for c in game.state.cards.values() if c.is_token and c.object_id not in orig_ids),
            key=lambda c: game.engine._effective_card_data(c)["name"],
        )
        self.assertEqual(3, len(created))
        self.assertTrue(all(c.tapped and c.attacking == "B" for c in created))
        # Kill copy 0, give control of copy 1 to B (CR 701.17a: A cannot sacrifice it!), leave copy 2.
        ZoneTransitionOwner(game.engine).move_card(created[0].object_id, "graveyard", reason="combat death")
        game.engine.change_control(created[1].object_id, "B")
        self.checkpoint(game)
        self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
        self.assertIsNone(self._drain_stack(game))
        self.assertNotEqual("battlefield", game.state.cards[created[2].object_id].zone)  # sacrificed!
        self.assertEqual("battlefield", game.state.cards[created[1].object_id].zone)  # stolen, NOT sacrificed!
        self.assertEqual("B", game.state.cards[created[1].object_id].controller)
        self.replay(game, load=True)

    def test_p19_stormsinger_zero_tokens_creates_nothing_and_no_delayed_trigger(self):
        game = self._live_game(20261911, STORMSINGER, players=2)
        storm = self._place_permanent(game.engine, STORMSINGER, seat="A", ref="STORM_ZERO")
        storm.entered_battlefield_turn_sequence = 0
        old_ref, = game.engine.create_token(
            "A", name="Old Elf", quantity=1,
            characteristics={"type_line": "Token Creature — Elf", "power": "1", "toughness": "1", "colors": ["G"]},
        )
        next(c for c in game.state.cards.values() if c.ref == old_ref).entered_battlefield_turn_sequence = 0
        before_tokens = sum(1 for c in game.state.cards.values() if c.is_token)
        self.checkpoint(game)
        self._declare_attackers(game, "A", {storm.ref: "B"})
        self.assertIsNone(self._drain_stack(game))
        self.assertEqual(before_tokens, sum(1 for c in game.state.cards.values() if c.is_token))
        self.assertEqual([], [t for t in game.state.delayed_triggers if "Redoubled Stormsinger" in t.label])

    def test_p19_stormsinger_doubling_season_doubles_copies_and_sacrifices_full_batch(self):
        game = self._live_game(20261912, STORMSINGER, players=2)
        storm = self._place_permanent(game.engine, STORMSINGER, seat="A", ref="STORM_DS")
        storm.entered_battlefield_turn_sequence = 0
        self._place_permanent(game.engine, "Doubling Season", seat="A", ref="DS_1", entered_turn=0)
        orig_refs = game.engine.create_token(
            "A", name="Saproling", quantity=1,
            characteristics={"type_line": "Token Creature — Saproling", "power": "1", "toughness": "1", "colors": ["G"]},
        )
        self.assertEqual(2, len(orig_refs))
        orig_ids = {c.object_id for c in game.state.cards.values() if c.is_token}
        # Note: Doubling Season doubled the initial creation too (2 original Saprolings)!
        self.assertEqual(2, len(orig_ids))
        self.checkpoint(game)
        self._declare_attackers(game, "A", {storm.ref: "B"})
        self.assertIsNone(self._drain_stack(game))
        # 2 original * 2 (Doubling Season) = 4 created tapped-and-attacking copies!
        created = [c for c in game.state.cards.values() if c.is_token and c.object_id not in orig_ids]
        self.assertEqual(4, len(created))
        self.assertTrue(all(c.tapped and c.attacking == "B" for c in created))
        # At end step, ALL 4 created copies are sacrificed; the 2 originals remain!
        self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
        self.assertIsNone(self._drain_stack(game))
        remaining = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(orig_ids, {c.object_id for c in remaining})
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
