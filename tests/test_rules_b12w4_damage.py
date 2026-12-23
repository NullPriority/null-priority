"""Live CR 120.4a, 120.7, 120.9, and 701.49d conformance witnesses (Rules B12-w4)."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from damage_replacement_support import DamageReplacementPipelineBase
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.damage import (
    DamageError,
    ExcessRoute,
    commit_prepared_damage_batch,
    damage_proposal,
    prepare_damage_batch,
    recipient_snapshot,
    resolve_damage_batch,
)
from quorune.damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    GainLifePreventionAftermath,
    PreventionMode,
)
from quorune.damage_prevention_creation import DamageSourceReferences
from quorune.damage_results import damage_dealt_by_sources
from quorune.deck import DeckDefinition, DeckEntry
from quorune.dungeon_catalog import DungeonId, VentureMode
from quorune.dungeon_progress import (
    DungeonJourney,
    DungeonRoomRef,
    DungeonVisit,
    accept_venture,
    prepare_venture,
)
from quorune.model import DelayedTrigger, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.controlled_subtype_damage_batch import (
    controlled_subtype_combat_occurrences,
)
from scripts.build_test_database import build_fixture_database


class RulesB12W4DamageTests(DamageReplacementPipelineBase):
    """Focused CR 120.4a, 120.7, and 120.9 tests using the canonical damage pipeline."""

    def _spawn_permanent(
        self,
        engine,
        seat: str,
        name: str,
        *,
        type_line: str = "Token Creature — Test",
        power: int = 2,
        toughness: int = 4,
        keywords: tuple[str, ...] = (),
        loyalty: int | None = None,
        defense: int | None = None,
        battle_protector: str | None = None,
    ):
        characteristics = {
            "type_line": type_line,
            "power": str(power),
            "toughness": str(toughness),
            "keywords": list(keywords),
        }
        if loyalty is not None:
            characteristics["loyalty"] = str(loyalty)
        if defense is not None:
            characteristics["defense"] = str(defense)
        creation = {
            "name": name,
            "characteristics": characteristics,
            "battle_protector": battle_protector,
        }
        try:
            ref = engine.create_token(seat, **creation)[0]
        except Exception:
            # Battle/planeswalker fixtures can raise ReplacementChoiceRequired for
            # the two intrinsic entry-counter instructions.
            from quorune.replacement_effects import ReplacementChoiceRequired

            try:
                engine.create_token(seat, **creation)
                raise
            except ReplacementChoiceRequired as pending:
                ref = engine.create_token(
                    seat,
                    **creation,
                    replacement_selections=(pending.pending.choice.options[0],),
                )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    # ------------------------------------------------------------------
    # CR 120.4a — Excess damage redirection & greatest-excess threshold
    # ------------------------------------------------------------------

    def test_b12w4_120_4a_creature_marked_and_simultaneous_excess_routes_before_prevention(self):
        engine = self.session(12040101, players=4).engine
        source_a = self._spawn_permanent(engine, "A", "Source A")
        source_c = self._spawn_permanent(engine, "C", "Source C")
        target = self._spawn_permanent(engine, "B", "Tough Target", toughness=5)
        target.marked_damage = 2

        # Target needs 3 more damage for lethal (5 - 2 = 3).
        # Source A deals 4 (routed to D) and Source C deals 1 simultaneously (unrouted).
        # Combined total = 5 -> excess = 2; Source A keeps 2, routes 2 to D.
        hit_a = self.proposal(engine, source=source_a, target=target.ref, amount=4, event_id="ex:a")
        hit_c = self.proposal(engine, source=source_c, target=target.ref, amount=1, event_id="ex:c")
        # Prevention on target must NOT reduce the excess routed under CR 120.4a.
        engine.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="shield:pre-prevention",
                source_id="fixture:shield",
                controller="B",
                subject=DamageSubject(
                    ref=target.ref,
                    kind="permanent",
                    controller=target.controller,
                    object_id=target.object_id,
                    logical_object_id=target.logical_object_id,
                    owner=target.owner,
                ),
                mode=PreventionMode.AMOUNT,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=engine.state.turn_sequence,
                remaining=1,
            )
        )
        route = ExcessRoute("ex:a", recipient_snapshot(engine, "D", actor="A"))
        from quorune.replacement_effects import ReplacementChoiceRequired

        selections: list[object] = []
        for _ in range(4):
            try:
                result = resolve_damage_batch(
                    engine, (hit_a, hit_c), excess_route=route, replacement_selections=tuple(selections)
                )
                break
            except ReplacementChoiceRequired as required:
                opt = required.pending.choice.options[0]
                if required.pending.prevention_allocations:
                    alloc = {eid: (1 if eid == "ex:a" else 0) for eid, _amt, _unprev in required.pending.prevention_allocations[0].events}
                    selections.append({"effect_id": opt, "allocation": alloc})
                else:
                    selections.append(opt)
        else:
            self.fail("Exceeded expected replacement choice steps")

        self.assertEqual(38, engine.state.players["D"].life)
        # Target took 2 (from A) + 1 (from C) minus 1 prevented = 2 more marked (total 4).
        self.assertEqual(4, target.marked_damage)
        self.assertEqual(1, sum(e.prevented_amount for e in result.events))

    def test_b12w4_120_4a_planeswalker_battle_and_multitype_use_greatest_excess(self):
        # 1) Planeswalker excess above loyalty with simultaneous peer damage.
        engine = self.session(12040102, players=4).engine
        src_a = self._spawn_permanent(engine, "A", "PW Source A")
        src_c = self._spawn_permanent(engine, "C", "PW Source C")
        pw = self._spawn_permanent(
            engine, "B", "Test Planeswalker",
            type_line="Token Planeswalker — Test", loyalty=3,
        )
        route_pw = ExcessRoute("pw:a", recipient_snapshot(engine, "D", actor="A"))
        resolve_damage_batch(
            engine,
            (
                self.proposal(engine, source=src_a, target=pw.ref, amount=4, event_id="pw:a"),
                self.proposal(engine, source=src_c, target=pw.ref, amount=1, event_id="pw:c"),
            ),
            excess_route=route_pw,
        )
        # Total = 5, loyalty = 3 -> excess = 2; PW retains 3 (0 loyalty left), D loses 2.
        self.assertEqual(0, pw.counters.get("loyalty", 0))
        self.assertEqual(38, engine.state.players["D"].life)

        # 2) Battle excess above defense with simultaneous peer damage.
        engine_b = self.session(12040103, players=4).engine
        src_b1 = self._spawn_permanent(engine_b, "A", "Battle Source A")
        src_b2 = self._spawn_permanent(engine_b, "C", "Battle Source C")
        battle = self._spawn_permanent(
            engine_b, "B", "Test Battle",
            type_line="Token Battle — Siege", defense=2, battle_protector="C",
        )
        route_b = ExcessRoute("bt:a", recipient_snapshot(engine_b, "D", actor="A"))
        resolve_damage_batch(
            engine_b,
            (
                self.proposal(engine_b, source=src_b1, target=battle.ref, amount=4, event_id="bt:a"),
                self.proposal(engine_b, source=src_b2, target=battle.ref, amount=1, event_id="bt:c"),
            ),
            excess_route=route_b,
        )
        # Total = 5, defense = 2 -> excess = 3; battle retains 2 (0 defense left), D loses 3.
        self.assertEqual(0, battle.counters.get("defense", 0))
        self.assertEqual(37, engine_b.state.players["D"].life)

        # 3) Multi-typed permanent (Creature + Planeswalker + Battle): greatest excess wins.
        engine_m = self.session(12040104, players=4).engine
        src_m = self._spawn_permanent(engine_m, "A", "Multi Source")
        multi = self._spawn_permanent(
            engine_m, "B", "Tri-Typed Target",
            type_line="Token Creature Planeswalker Battle — Siege",
            toughness=6, loyalty=4, defense=2, battle_protector="C",
        )
        # 5 damage: creature excess = 0 (5-6), PW excess = 1 (5-4), battle excess = 3 (5-2).
        # Greatest is 3 -> multi retains 2 damage/removals, D loses 3 life.
        route_m = ExcessRoute("mt:a", recipient_snapshot(engine_m, "D", actor="A"))
        resolve_damage_batch(
            engine_m,
            (self.proposal(engine_m, source=src_m, target=multi.ref, amount=5, event_id="mt:a"),),
            excess_route=route_m,
        )
        self.assertEqual(2, multi.marked_damage)
        self.assertEqual(2, multi.counters.get("loyalty", 0))
        self.assertEqual(0, multi.counters.get("defense", 0))
        self.assertEqual(37, engine_m.state.players["D"].life)

    def test_b12w4_120_4a_deathtouch_excess_and_lethal_retention_invariant(self):
        engine = self.session(12040105, players=4).engine
        dt_source = self._spawn_permanent(engine, "A", "Deathtouch Source", keywords=("Deathtouch",))
        plain_source = self._spawn_permanent(engine, "C", "Plain Source")
        target = self._spawn_permanent(engine, "B", "Big Target", toughness=4)
        target.marked_damage = 2

        # 1 deathtouch (routed) + 1 plain (unrouted) into 4/4 with 2 marked:
        # Normal excess = 0, deathtouch excess = 1. Dropping the deathtouch point is illegal.
        bad_route = ExcessRoute("dt:1", recipient_snapshot(engine, "D", actor="A"))
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(DamageError, "deathtouch"):
            prepare_damage_batch(
                engine,
                (
                    self.proposal(engine, source=dt_source, target=target.ref, amount=1, event_id="dt:1"),
                    self.proposal(engine, source=plain_source, target=target.ref, amount=1, event_id="pl:1"),
                ),
                excess_route=bad_route,
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # 3 deathtouch (routed) into 4/4 with 0 marked -> retains 1 deathtouch, routes 2 to D.
        target.marked_damage = 0
        good_route = ExcessRoute("dt:3", recipient_snapshot(engine, "D", actor="A"))
        resolve_damage_batch(
            engine,
            (self.proposal(engine, source=dt_source, target=target.ref, amount=3, event_id="dt:3"),),
            excess_route=good_route,
        )
        self.assertEqual(1, target.marked_damage)
        self.assertTrue(target.deathtouch_damage)
        self.assertEqual(38, engine.state.players["D"].life)

    def test_b12w4_120_4a_rejects_invalid_routes_divisions_and_nondamageable(self):
        engine = self.session(12040106, players=4).engine
        src = self._spawn_permanent(engine, "A", "Source")
        target = self._spawn_permanent(engine, "B", "Target", toughness=2)
        hit = self.proposal(engine, source=src, target=target.ref, amount=5, event_id="inv:1")
        combat_hit = damage_proposal(
            engine, proposal_id="inv:c", actor="A", source_ref=src.ref,
            target=target.ref, amount=5, combat=True, reason="combat",
        )
        artifact = self._spawn_permanent(engine, "B", "Plain Relic", type_line="Token Artifact")
        before = authoritative_state_hash(engine.state)
        # Combat proposals are not CR 120.4a effect-routed excess.
        with self.assertRaises(DamageError):
            prepare_damage_batch(
                engine, (combat_hit,),
                excess_route=ExcessRoute("inv:c", recipient_snapshot(engine, "D", actor="A")),
            )
        # Self-routing to the same recipient is rejected.
        with self.assertRaises(DamageError):
            prepare_damage_batch(
                engine, (hit,),
                excess_route=ExcessRoute("inv:1", recipient_snapshot(engine, target.ref, actor="A")),
            )
        # Duplicate route to same destination for same proposal is rejected.
        dest = recipient_snapshot(engine, "D", actor="A")
        with self.assertRaises(DamageError):
            prepare_damage_batch(
                engine, (hit,),
                excess_route=(ExcessRoute("inv:1", dest), ExcessRoute("inv:1", dest)),
            )
        # Incomplete excess division (excess is 3, only 2 routed) is rejected.
        with self.assertRaisesRegex(DamageError, "Incomplete excess"):
            prepare_damage_batch(
                engine, (hit,),
                excess_route=(
                    ExcessRoute("inv:1", recipient_snapshot(engine, "C", actor="A"), spill_id="s1", spill_amount=1),
                    ExcessRoute("inv:1", recipient_snapshot(engine, "D", actor="A"), spill_id="s2", spill_amount=1),
                ),
            )
        # Non-damageable permanent is rejected.
        with self.assertRaises(DamageError):
            recipient_snapshot(engine, artifact.ref, actor="A")
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_b12w4_120_4a_four_player_simultaneous_divided_excess(self):
        engine = self.session(12040107, players=4).engine
        src_a = self._spawn_permanent(engine, "A", "Source A")
        src_c = self._spawn_permanent(engine, "C", "Source C")
        target = self._spawn_permanent(engine, "B", "Shared Target", toughness=3)
        # Total = 4 + 3 = 7, toughness = 3 -> excess = 4.
        # Division: src_a spills 2 to D, src_c spills 2 to A.
        hits = (
            self.proposal(engine, source=src_a, target=target.ref, amount=4, event_id="mp:a"),
            self.proposal(engine, source=src_c, target=target.ref, amount=3, event_id="mp:c"),
        )
        routes = (
            ExcessRoute("mp:a", recipient_snapshot(engine, "D", actor="A"), spill_id="sp:a", spill_amount=2),
            ExcessRoute("mp:c", recipient_snapshot(engine, "A", actor="C"), spill_id="sp:c", spill_amount=2),
        )
        resolve_damage_batch(engine, hits, excess_route=routes)
        self.assertEqual(3, target.marked_damage)
        self.assertEqual(38, engine.state.players["D"].life)
        self.assertEqual(38, engine.state.players["A"].life)
        self.assertEqual(40, engine.state.players["B"].life)
        self.assertEqual(40, engine.state.players["C"].life)

    # ------------------------------------------------------------------
    # CR 120.7 — Legal source-selection universe & hidden-info projection
    # ------------------------------------------------------------------

    def test_b12w4_120_7_source_universe_covers_permanent_stack_command_delayed_and_prevention_refs(self):
        engine = self.session(12070101, players=4).engine
        perm = self._spawn_permanent(engine, "A", "Permanent Source")
        cmd = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="cmd-faceup")
        engine.move_card(cmd.object_id, "command", log=False)
        cmd.face_down = False

        spell_card = self.add_permanent(engine, seat="B", name="White Knight", ref="stack-spell-card")
        engine._remove_from_zone(spell_card)
        engine._reset_zone_change(spell_card, "stack")
        spell_card.zone = "stack"
        spell_item = StackItem(
            stack_id="s-1207", ref="S-1207", kind="spell", controller="B",
            label=spell_card.printed_name, card_object_id=spell_card.object_id,
        )
        engine.state.stack.append(spell_item)

        delayed_card = self.add_permanent(engine, seat="C", name="Daunting Defender", ref="delayed-departed")
        engine.move_card(delayed_card.object_id, "graveyard", log=False)
        engine.state.delayed_triggers.append(
            DelayedTrigger(
                trigger_id="dt-1207",
                ref="DT-1207",
                controller="C",
                label="Delayed trigger referencing departed source",
                source_object_id=delayed_card.object_id,
                event_kind="turn.end",
                condition={},
                stack_template={},
                active=True,
                referred_object_ids=[delayed_card.object_id],
            )
        )

        prev_card = self.add_permanent(engine, seat="D", name="Goblin Engineer", ref="prev-departed")
        engine.move_card(prev_card.object_id, "exile", log=False)
        engine.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="shield:1207",
                source_id="fixture:shield",
                controller="D",
                subject=DamageSubject(
                    ref=prev_card.ref,
                    kind="permanent",
                    controller=prev_card.controller,
                    object_id=prev_card.object_id,
                    logical_object_id=prev_card.logical_object_id,
                    owner=prev_card.owner,
                ),
                mode=PreventionMode.AMOUNT,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=engine.state.turn_sequence,
                remaining=2,
            )
        )

        # Unreferenced graveyard card is NOT a legal CR 120.7 source.
        unref = self.add_permanent(engine, seat="B", name="Furnace of Rath", ref="unref-grave")
        engine.move_card(unref.object_id, "graveyard", log=False)

        refs = DamageSourceReferences.collect(engine.state)
        self.assertTrue(refs.permits(perm, perm.ref))
        self.assertTrue(refs.permits(cmd, cmd.ref))
        self.assertTrue(refs.permits(spell_card, spell_item.ref))
        self.assertTrue(refs.permits(delayed_card, delayed_card.ref))
        self.assertTrue(refs.permits(prev_card, prev_card.ref))
        self.assertFalse(refs.permits(unref, unref.ref))

        # A non-damageable permanent (plain artifact) is still a legal CR 120.7 source choice.
        relic = self._spawn_permanent(engine, "A", "Non-Damageable Relic", type_line="Token Artifact")
        self.assertTrue(refs.permits(relic, relic.ref))

    def test_b12w4_120_7_source_universe_rejects_hidden_face_down_phased_and_stale_refs(self):
        engine = self.session(12070102, players=4).engine
        private_hand = self.add_permanent(engine, seat="D", name="White Knight", ref="hidden-hand-1207")
        engine.move_card(private_hand.object_id, "hand", log=False)
        private_hand.known_to = ["D"]
        private_hand.revealed_to = []

        phased = self._spawn_permanent(engine, "A", "Phased Source")
        phased.phased_out = True

        face_down_exile = self.add_permanent(engine, seat="B", name="Daunting Defender", ref="fd-exile-1207")
        engine.move_card(face_down_exile.object_id, "exile", log=False)
        face_down_exile.face_down = True

        stale_card = self.add_permanent(engine, seat="C", name="Goblin Engineer", ref="stale-prev-1207")
        engine.move_card(stale_card.object_id, "graveyard", log=False)
        old_logical = stale_card.logical_object_id
        # Simulate leaving and re-entering as a new incarnation.
        stale_card.zone_change_counter += 1
        engine.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="shield:stale-1207",
                source_id="fixture:shield",
                controller="C",
                subject=DamageSubject(
                    ref=stale_card.ref,
                    kind="permanent",
                    controller=stale_card.controller,
                    object_id=stale_card.object_id,
                    logical_object_id=old_logical,
                    owner=stale_card.owner,
                ),
                mode=PreventionMode.AMOUNT,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=engine.state.turn_sequence,
                remaining=1,
            )
        )

        refs = DamageSourceReferences.collect(engine.state)
        self.assertFalse(refs.permits(private_hand, private_hand.ref))
        self.assertFalse(refs.permits(phased, phased.ref))
        self.assertFalse(refs.permits(face_down_exile, face_down_exile.ref))
        self.assertFalse(refs.permits(stale_card, stale_card.ref))

    # ------------------------------------------------------------------
    # CR 120.9 — Source-specific "damage dealt" isolation & subset queries
    # ------------------------------------------------------------------

    def test_b12w4_120_9_simultaneous_sources_isolate_source_damage_dealt_and_subsets(self):
        engine = self.session(12090101, players=4).engine
        s1 = self._spawn_permanent(engine, "A", "Source One")
        s2 = self._spawn_permanent(engine, "C", "Source Two")
        s3 = self._spawn_permanent(engine, "A", "Source Three")
        # Prevent 1 damage to D so s1's partial prevention reduces ONLY s1's total.
        engine.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="shield:1209-d",
                source_id="fixture:shield",
                controller="D",
                subject=DamageSubject(ref="D", kind="player", controller="D"),
                mode=PreventionMode.AMOUNT,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=engine.state.turn_sequence,
                remaining=1,
            )
        )
        proposals = (
            self.proposal(engine, source=s1, target="B", amount=2, event_id="s1:b"),
            self.proposal(engine, source=s1, target="D", amount=3, event_id="s1:d"),
            self.proposal(engine, source=s2, target="B", amount=5, event_id="s2:b"),
            self.proposal(engine, source=s3, target="B", amount=1, event_id="s3:b"),
        )
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as spy:
            result = resolve_damage_batch(engine, proposals)

        dealt = [call.args[1] for call in spy.call_args_list if call.args[0] == "damage.dealt"]
        by_source_total = {
            row["source_logical_object_id"]: row["source_damage_dealt"]
            for row in dealt
        }
        # s1 dealt 2 to B + (3 - 1 prevented) to D = 4 (excludes s2's 5 and s3's 1).
        self.assertEqual(4, by_source_total[s1.logical_object_id])
        self.assertEqual(5, by_source_total[s2.logical_object_id])
        self.assertEqual(1, by_source_total[s3.logical_object_id])
        # Subset queries sum strictly the specified source incarnations.
        self.assertEqual(
            5,
            damage_dealt_by_sources(
                result.events,
                source_logical_object_ids=(s1.logical_object_id, s3.logical_object_id),
            ),
        )
        self.assertEqual(
            0,
            damage_dealt_by_sources(
                result.events,
                source_logical_object_ids=("nonexistent@1",),
            ),
        )

    def test_b12w4_120_9_controlled_subtype_combat_occurrences_isolate_matching_sources(self):
        engine = self.session(12090102, players=4).engine
        elf = self._spawn_permanent(
            engine, "A", "Elf Attacker", type_line="Token Creature — Elf",
        )
        goblin = self._spawn_permanent(
            engine, "A", "Goblin Attacker", type_line="Token Creature — Goblin",
        )
        elf_two = self._spawn_permanent(
            engine, "A", "Second Elf", type_line="Token Creature — Elf",
        )
        proposals = (
            damage_proposal(
                engine, proposal_id="c:1", actor="A", source_ref=elf.ref,
                target="B", amount=2, combat=True, reason="combat",
            ),
            damage_proposal(
                engine, proposal_id="c:2", actor="A", source_ref=goblin.ref,
                target="B", amount=4, combat=True, reason="combat",
            ),
            damage_proposal(
                engine, proposal_id="c:3", actor="A", source_ref=elf_two.ref,
                target="B", amount=3, combat=True, reason="combat",
            ),
        )
        result = resolve_damage_batch(engine, proposals)
        elf_events = controlled_subtype_combat_occurrences(
            result.events,
            event_id=result.event_batch_id,
            active_seats=frozenset(engine.active_seats),
            wanted_subtypes=frozenset({"elf"}),
        )
        # Only Elf combat damage (2 + 3 = 5) is counted; Goblin's 4 is excluded.
        self.assertEqual(1, len(elf_events))
        self.assertEqual(5, elf_events[0]["amount"])


class RulesB12W4TriggerAndDungeonTests(InheritedNativeFixture, unittest.TestCase):
    """Live replay witnesses for CR 120.9 trigger resolution and CR 701.49d."""

    @classmethod
    def setUpClass(cls):
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        base = read_card_fixture(original)
        body = next(row for row in base["cards"] if row["name"] == "Generic Bound Body")
        cards = [
            {
                **body,
                "oracle_id": "00000000-0000-4000-8000-000000012901",
                "name": "Quillside Broker",
                "oracle_text": "Whenever a source you control deals noncombat damage to an opponent, draw that many cards.",
            },
            {
                **body,
                "oracle_id": "00000000-0000-4000-8000-000000012902",
                "name": "Venture Probe",
                "type_line": "Instant",
                "power": None,
                "toughness": None,
                "oracle_text": "Venture into Undercity.",
            },
        ]
        fixture = folder / "b12w4-extra.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "b12w4.sqlite3"
        build_fixture_database([original, fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B12-w4 witness",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_b12w4_120_9_simultaneous_noncombat_trigger_resolution_and_replay(self):
        game = self.session(12090201)
        game.state.config.semantic_policy = "trusted_only"
        observer = self.add(game.engine, "Quillside Broker")
        own_one = self.add(game.engine, "Generic Bound Body", ref="src-own-1")
        own_two = self.add(game.engine, "Generic Bound Body", ref="src-own-2")
        foreign = self.add(game.engine, "Generic Bound Body", seat="C", ref="src-foreign")
        scenario.prepare_checkpoint(self, game, observer)

        # Prevent 1 damage to B so own_one's 3 becomes 2 dealt.
        game.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="shield:1209-b",
                source_id="fixture:shield",
                controller="B",
                subject=DamageSubject(ref="B", kind="player", controller="B"),
                mode=PreventionMode.AMOUNT,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=game.state.turn_sequence,
                remaining=1,
            )
        )
        proposals = (
            damage_proposal(
                game.engine, proposal_id="nb:1", actor="A", source_ref=own_one.ref,
                target="B", amount=3, combat=False, reason="simultaneous test",
            ),
            damage_proposal(
                game.engine, proposal_id="nb:2", actor="C", source_ref=foreign.ref,
                target="B", amount=4, combat=False, reason="foreign simultaneous",
            ),
            damage_proposal(
                game.engine, proposal_id="nb:3", actor="A", source_ref=own_two.ref,
                target="D", amount=1, combat=False, reason="second own source",
            ),
        )
        # Prevent 1 damage to B by choosing own_one (nb:1) when CR 616 offers the choice.
        from quorune.replacement_effects import ReplacementChoiceRequired

        selections: list[object] = []
        for _ in range(4):
            try:
                resolve_damage_batch(
                    game.engine, proposals, replacement_selections=tuple(selections)
                )
                break
            except ReplacementChoiceRequired as required:
                opt = required.pending.choice.options[0]
                if required.pending.prevention_allocations:
                    alloc = {eid: (1 if eid == "nb:1" else 0) for eid, _amt, _unprev in required.pending.prevention_allocations[0].events}
                    selections.append({"effect_id": opt, "allocation": alloc})
                else:
                    selections.append(opt)
        else:
            self.fail("Exceeded expected replacement choice steps")
        # B took 2 (own_one) + 4 (foreign) = 6; D took 1 (own_two).
        self.assertEqual(34, game.state.players["B"].life)
        self.assertEqual(39, game.state.players["D"].life)

        # Only A's two sources trigger Quillside Broker; foreign's 4 does NOT trigger or add.
        from quorune.trigger_processing import begin_pending_trigger_batch

        game.state.pending_decision = None
        begin_pending_trigger_batch(game.engine)
        self.checkpoint(game)
        if game.state.pending_decision is not None and game.state.pending_decision.kind == "trigger.order":
            packet = game.packet("pilot:A", full=True)["decision"]
            trigger_ids = [row["id"] for row in packet["ctx"]["triggers"]]
            ordered = game.act("pilot:A", {"action_id": "order", "triggers": trigger_ids})
            self.assertTrue(ordered.ok, ordered.summary)
        triggers = [
            item for item in game.state.stack if item.source_object_id == observer.object_id
        ]
        self.assertEqual(2, len(triggers))
        amounts = sorted(item.context["amount"] for item in triggers)
        self.assertEqual([1, 2], amounts)

        # Resolve both triggers; A draws exactly 1 + 2 = 3 cards (never counting foreign's 4).
        hand_before = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand_before + 3, len(game.state.players["A"].zones["hand"]))
        # Verify replay consistency on the saved session.
        self.replay(game, load=True)

    def test_b12w4_701_49d_undercity_entry_mid_dungeon_advance_and_bottommost_retirement(self):
        # 1) No active dungeon + venture into Undercity -> ONLY Undercity topmost room.
        fresh_offer, retired = prepare_venture("A", DungeonJourney(), VentureMode.UNDERCITY)
        self.assertIsNone(retired)
        self.assertEqual((DungeonRoomRef(DungeonId.UNDERCITY, 0),), fresh_offer.destinations)
        with self.assertRaisesRegex(ValueError, "not offered"):
            accept_venture("A", DungeonJourney(), fresh_offer, DungeonRoomRef(DungeonId.LOST_MINE, 0))

        # 2) Already in a non-bottommost room of Lost Mine + venture into Undercity ->
        # follows CR 701.49b (advances Lost Mine, does NOT switch to Undercity).
        mid_journey = DungeonJourney(DungeonVisit(DungeonRoomRef(DungeonId.LOST_MINE, 0), 1))
        mid_offer, mid_retired = prepare_venture("A", mid_journey, VentureMode.UNDERCITY)
        self.assertIsNone(mid_retired)
        self.assertEqual(
            (DungeonRoomRef(DungeonId.LOST_MINE, 1), DungeonRoomRef(DungeonId.LOST_MINE, 2)),
            mid_offer.destinations,
        )
        with self.assertRaisesRegex(ValueError, "not offered"):
            accept_venture("A", mid_journey, mid_offer, DungeonRoomRef(DungeonId.UNDERCITY, 0))

        # 3) Bottommost room of Lost Mine + venture into Undercity ->
        # retires/completes Lost Mine (CR 701.49c) and then offers Undercity:0 (CR 701.49d).
        bottom_journey = DungeonJourney(DungeonVisit(DungeonRoomRef(DungeonId.LOST_MINE, 6), 1))
        end_offer, end_retired = prepare_venture("A", bottom_journey, VentureMode.UNDERCITY)
        self.assertEqual(DungeonVisit(DungeonRoomRef(DungeonId.LOST_MINE, 6), 1), end_retired)
        self.assertEqual(1, end_offer.journey.completed)
        self.assertEqual((DungeonRoomRef(DungeonId.UNDERCITY, 0),), end_offer.destinations)
        entered = accept_venture("A", end_offer.journey, end_offer, DungeonRoomRef(DungeonId.UNDERCITY, 0))
        self.assertEqual(DungeonVisit(DungeonRoomRef(DungeonId.UNDERCITY, 0), 2), entered.active)

    def test_b12w4_701_49d_unknown_dungeon_quality_fails_closed(self):
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        valid = self.db.lookup("Venture Probe", fuzzy=False)
        self.assertEqual("exact", compile_oracle_card(valid, **options).status)
        for bad_text in (
            "Venture into any dungeon.",
            "Venture into the Tomb.",
            "Venture into a random dungeon.",
        ):
            with self.subTest(text=bad_text):
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(replace(valid, oracle_text=bad_text), **options).status,
                )


if __name__ == "__main__":
    unittest.main()
