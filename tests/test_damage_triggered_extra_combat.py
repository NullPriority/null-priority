"""Native evidence for one source combat-damage untap and additional combat."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler import source_combat_trigger_results
from quorune.deck import DeckDefinition, DeckEntry
from quorune.extra_combat_model import (
    EXTRA_COMBAT_CAPABILITY, EXTRA_COMBAT_FOLLOWUP_FIELD, EXTRA_COMBAT_PHASES_FIELD,
    ExtraCombatUntap, decode_extra_combat_effect, extra_combat_effect,
)
from quorune.model import GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


PORT = "Port Razer"
BLOOD = "Bloodthirster"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"
ORIGINALS = (PORT, BLOOD)


class DamageTriggeredExtraCombatTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "activation-restriction-material-cards.json": {
                "Unsummon", "Cloudshift", "Grizzly Bears", "Sol Ring", "Plains", "Island",
            },
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "scheduled-turn-skip-cards.json": {"Stonehorn Dignitary"},
            "self-loyalty-instant-permission-cards.json": {"The Wandering Emperor"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        pieces = [FIXTURES / "damage-triggered-extra-combat-cards.json"]
        for name, names in support.items():
            document = json.loads((FIXTURES / name).read_bytes())
            document["cards"] = [row for row in document["cards"] if row["name"] in names]
            assert names == {row["name"] for row in document["cards"]}, name
            ids = {row["oracle_id"] for row in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            piece = folder / name
            piece.write_text(json.dumps(document), encoding="utf-8")
            pieces.append(piece)
        path = folder / "damage-triggered-extra-combat.sqlite3"
        build_fixture_database(pieces, path)
        native_fixture.finish_native_database(cls, path, deck_name='Extra combat', land='Generic Bound Plains')

    def _original(self, name):
        card = self.db.lookup(name, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        return card, tuple(semantics.programs_for_oracle(card.oracle_id))

    def _ready_source(self, game, name):
        source = self.add(game.engine, name)
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        return source

    def _combat_damage_trigger(self, game, source, *, index=0):
        self.until(game, lambda g: self.trigger_count(g, source) == 1)
        self.assertEqual(("combat", "combat_damage", index),
                         (game.state.phase, game.state.step, game.state.combat.damage_step_index))
        return game.state.combat.damage_sequence_id

    def _next_attack(self, game, previous_combat):
        self.until(game, lambda g: g.state.pending_decision is not None
                   and g.state.pending_decision.kind == "combat.attackers"
                   and g.state.combat.damage_sequence_id != previous_combat)
        return game.state.combat.damage_sequence_id

    @staticmethod
    def _started_combats(game, turn_sequence):
        return [e for e in game.state.events if e.code == "step.begin"
                and e.step == "beginning_combat" and e.turn_sequence == turn_sequence]

    def test_exact_wire_and_empty_phase_record_keep_the_established_shape(self):
        for mode in ExtraCombatUntap:
            with self.subTest(mode=mode):
                descriptor = extra_combat_effect(mode)
                self.assertIs(mode, decode_extra_combat_effect(descriptor))
                for malformed in (
                    None,
                    dict(descriptor, **{EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": True}}),
                    dict(descriptor, op="tap"),
                    dict(descriptor, phase="main"),
                ):
                    with self.assertRaises(ValueError):
                        decode_extra_combat_effect(malformed)
                if mode is ExtraCombatUntap.SOURCE:
                    resolved = {**descriptor, EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 1, "source_card": None}}
                    self.assertIs(mode, decode_extra_combat_effect(resolved, resolved=True))
                    malformed = {**descriptor, EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 1, "source_card": "$target.0"}}
                    with self.assertRaises(ValueError):
                        decode_extra_combat_effect(malformed)
        game = self.session(4821900)
        raw = game.state.to_dict()
        self.assertNotIn(EXTRA_COMBAT_PHASES_FIELD, raw)
        restored = GameState.from_dict(raw)
        self.assertEqual(raw, restored.to_dict())
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored))
        for malformed in (0, -1, True, None, "2"):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                GameState.from_dict(dict(raw, **{EXTRA_COMBAT_PHASES_FIELD: malformed}))

    def test_complete_originals_keep_damage_untap_and_attack_history_siblings(self):
        for name, untap in ((PORT, ExtraCombatUntap.CONTROLLED_CREATURES), (BLOOD, ExtraCombatUntap.SOURCE)):
            with self.subTest(name=name):
                record, programs = self._original(name)
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = [p for p in programs if p.event == "damage.dealt.self"]
                self.assertIn(EXTRA_COMBAT_CAPABILITY, trigger.capability_dependencies)
                result, = trigger.effects
                self.assertEqual(extra_combat_effect(untap), dict(result))
                self.assertTrue(any(p.event != trigger.event and p.active_zone == "battlefield" for p in programs))
                missing = tuple(value for value in trigger.capability_dependencies if value != EXTRA_COMBAT_CAPABILITY)
                from dataclasses import replace
                from quorune.card_programs.binding import bind_semantic_program_runtime

                altered = replace(trigger, capability_dependencies=missing,
                                  capability_closure=self.registry.closure(missing, profile=PROFILE).to_dict())
                rejected = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(rejected["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + EXTRA_COMBAT_CAPABILITY, rejected["blockers"])

    def test_actual_port_razer_untaps_its_creatures_and_keeps_direct_player_history(self):
        game = self.session(4821910)
        source = self._ready_source(game, PORT)
        ally = self.add(game.engine, "Grizzly Bears")
        outsider = self.add(game.engine, "Grizzly Bears", seat="B", ref="extra-combat-other-bear")
        artifact = self.add(game.engine, "Sol Ring")
        walker = self.add(game.engine, "The Wandering Emperor", seat="B")
        private = self.add(game.engine, "Sol Ring", seat="D", zone="hand", ref="extra-combat-private-d")
        walker.counters["loyalty"] = 3
        for card in (ally, outsider, artifact):
            card.tapped = True
        scenario.prepare_checkpoint(self, game)
        turn = game.state.turn_sequence
        turn_id = game.state.current_turn.turn_id
        self.attack(game, [(source, "B")])
        first = self._combat_damage_trigger(game, source)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertEqual([False, False, True, True], [
            game.state.cards[card.object_id].tapped for card in (source, ally, outsider, artifact)])
        self.assertEqual(1, len(self._started_combats(game, turn)))
        game = self.replay(game, load=True)
        prior_starts = len(self._started_combats(game, turn))
        second = self._next_attack(game, first)
        self.assertNotEqual(first, second)
        self.assertEqual((turn_id, turn, "A"), (game.state.current_turn.turn_id, game.state.turn_sequence, game.state.active_player))
        self.assertEqual(0, game.state.extra_combat_phases)
        domains = game.engine._attack_declaration_problem("A").domains[source.ref]
        self.assertNotIn("B", domains)
        self.assertIn("C", domains)
        self.assertIn(walker.ref, domains)
        before = authoritative_state_hash(game.state)
        bad = {"action_id": "attack", "attackers": {source.ref: "B"}}
        self.assertFalse(game.act("pilot:A", bad).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.attack(game, [(source, walker.ref)])
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        hit, = (
            row for event in game.state.events if event.code == "combat.damage"
            for row in event.details["damage_events"]
            if row["source"] == source.ref and row["target"] == walker.ref
        )
        self.assertEqual((4, "permanent"), (hit["amount"], hit["target_kind"]))
        self.assertIn("planeswalker", hit["target_types"])
        self.assertEqual(0, game.state.extra_combat_phases)
        self.assertEqual(prior_starts + 1, len(self._started_combats(game, turn)))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_actual_bloodthirster_keeps_both_damage_grants_through_stun_and_one_combat_skip(self):
        game = self.session(4821920)
        source = self._ready_source(game, BLOOD)
        source.counters["stun"] = 1
        ally = self.add(game.engine, "Grizzly Bears")
        ally.tapped = True
        strobe = self.add(game.engine, "Assault Strobe", zone="hand")
        dignitary = self.add(game.engine, "Stonehorn Dignitary", seat="B")
        dignitary.tapped = True
        blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"R": 1})
        self.cast(game, "A", strobe, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertLessEqual({"flying", "trample", "double strike"}, set(game.engine._combat_keywords(source)))
        self.attack(game, [(source, "B")])
        combat_id = self._combat_damage_trigger(game, source, index=0)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertTrue(current.tapped)
        self.assertEqual(0, current.counters.get("stun", 0))
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertEqual(combat_id, self._combat_damage_trigger(game, source, index=1))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.extra_combat_phases)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertTrue(game.state.cards[ally.object_id].tapped)
        turn = game.state.turn_sequence
        self.assertEqual(2, game.state.to_dict()[EXTRA_COMBAT_PHASES_FIELD])
        self.assertEqual(1, len(self._started_combats(game, turn)))
        game = self.replay(game, load=True)
        prior_starts = len(self._started_combats(game, turn))
        self.cast(game, "B", blink, [dignitary.ref])
        self.target(game, "B", ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.extra_combat_phases)
        grant, = game.state.scheduled_turn_skips
        self.assertEqual(("A", "combat"), (grant.player, grant.spec.boundary.value))
        new_combat = self._next_attack(game, combat_id)
        self.assertNotEqual(combat_id, new_combat)
        self.assertEqual(0, game.state.extra_combat_phases)
        self.assertFalse(game.state.scheduled_turn_skips)
        self.assertNotIn(EXTRA_COMBAT_PHASES_FIELD, game.state.to_dict())
        self.attack(game, [])
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(turn, game.state.turn_sequence)
        self.assertEqual(prior_starts + 1, len(self._started_combats(game, turn)))
        self.replay(game, load=True)

    def test_actual_bloodthirster_still_adds_the_combat_after_its_source_leaves(self):
        game = self.session(4821930)
        source = self._ready_source(game, BLOOD)
        companion = self.add(game.engine, "Grizzly Bears")
        companion.acquired_control_turn_count = -1
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(source, "B")])
        before = self._combat_damage_trigger(game, source)
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(0, game.state.extra_combat_phases)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self._next_attack(game, before)
        self.assertEqual(0, game.state.extra_combat_phases)
        prior_life = game.state.players["C"].life
        self.attack(game, [(companion, "C")])
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(prior_life - 2, game.state.players["C"].life)
        self.replay(game, load=True)

    def test_omitting_the_exact_combat_result_restores_both_original_residuals(self):
        with patch.object(source_combat_trigger_results, "_extra_combat_after_source_damage_result", return_value=None):
            for name in ORIGINALS:
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual(["trigger_effect"], [row.kind for row in ir.material_residuals])
                report, _ = register_card(self.db, self.registry, name)
                self.assertFalse(report["strict_capability_ready"], report)
            control, _ = register_card(self.db, self.registry, "Sol Ring")
            self.assertTrue(control["strict_capability_ready"], control["blockers"])

    def test_genuine_combat_phase_authority_withdrawal_denies_both_complete_originals(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        registry_data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        document = deepcopy(registry_data)
        next(row for row in document["capabilities"] if row["id"] == EXTRA_COMBAT_CAPABILITY).update(
            status="blocked", blockers=["Scoped extra combat authority withdrawal"])
        registry = build_verified_capability_registry(document, declaration_source=declarations, discovered_test_ids=known)
        closure = registry.closure((EXTRA_COMBAT_CAPABILITY,), profile=PROFILE)
        self.assertIn(f"status:{EXTRA_COMBAT_CAPABILITY}:blocked", closure.blockers)
        self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
        for name in ORIGINALS:
            report, _ = register_card(self.db, registry, name)
            self.assertFalse(report["strict_capability_ready"], report)
        control, _ = register_card(self.db, registry, "Sol Ring")
        self.assertTrue(control["strict_capability_ready"], control["blockers"])


FULL_THROTTLE = "Full Throttle"
FULL_THROTTLE_TEXT = (
    "After this main phase, there are two additional combat phases.\n"
    "At the beginning of each combat this turn, untap all creatures that attacked this turn."
)


class MainPhaseCombatNativeTests(InheritedNativeFixture, unittest.TestCase):
    _started_combats = staticmethod(DamageTriggeredExtraCombatTests._started_combats)

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "activation-restriction-material-cards.json": {"Grizzly Bears", "Cloudshift"},
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Generic Bound Growth"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
            "ability-source-counter-cards.json": {"Vedalken Orrery"},
            "additional-beginning-originals-cards.json": {"Sphinx of the Second Sun"},
            "external-entry-tapped-cards.json": {"Thalia, Heretic Cathar"},
            "per-opponent-attacking-token-cards.json": {"Adeline, Resplendent Cathar"},
            "self-public-zone-cards.json": {"Mountain"},
        }
        parts = [FIXTURES / "damage-triggered-extra-combat-cards.json"]
        for name, names in support.items():
            document = json.loads((FIXTURES / name).read_bytes())
            document["cards"] = [row for row in document["cards"] if row["name"] in names]
            assert names == {row["name"] for row in document["cards"]}, name
            ids = {row["oracle_id"] for row in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            part = folder / name
            part.write_text(json.dumps(document), encoding="utf-8")
            parts.append(part)
        path = folder / "main-phase-combats.sqlite3"
        build_fixture_database(parts, path)
        native_fixture.finish_native_database(cls, path, deck_name='Main-phase combat', land='Generic Bound Plains')

    def spell(self, game, seat, *, flash=False, lands=False):
        source = self.add(game.engine, FULL_THROTTLE, seat=seat, zone="hand")
        self.assert_closed(game, source)
        if flash:
            orrery = self.add(game.engine, "Vedalken Orrery", seat=seat)
            self.assert_closed(game, orrery)
        if lands:
            for index in range(6):
                self.add(game.engine, "Mountain", seat=seat, ref=f"throttle-payment-{seat}-{index}")
        return source

    def test_seize_main_groups_and_beginning_phases_keep_lifo_and_the_original_successor(self):
        from quorune.rules.main_phase_combat_model import MainPhaseCombatSchedule

        game = self.session(4821947)
        source = self.add(game.engine, "Seize the Day", zone="hand")
        sphinx = self.add(game.engine, "Sphinx of the Second Sun")
        orrery = self.add(game.engine, "Vedalken Orrery")
        original_target = self.add(game.engine, "Grizzly Bears", ref="seize-early-target")
        other_creature = self.add(game.engine, "Grizzly Bears", ref="seize-untargeted")
        original_target.tapped = True
        other_creature.tapped = True
        original_target.acquired_control_turn_count = -1
        for card in (source, sphinx, orrery):
            self.assert_closed(game, card)
        for index in range(4):
            self.add(game.engine, "Mountain", ref=f"seize-sphinx-payment-{index}")
        scenario.prepare_checkpoint(self, game)
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.phase == "postcombat_main"
                   and bool(current.state.stack)
                   and current.state.stack[-1].source_object_id == sphinx.object_id
                   and current.state.priority_player == "A")
        self.cast(game, "A", source, [original_target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[original_target.object_id].tapped)
        self.assertTrue(game.state.cards[other_creature.object_id].tapped)
        self.assertEqual(MainPhaseCombatSchedule("postcombat_main", ("beginning", "combat", "postcombat_main")),
                         game.state.main_phase_combat_schedule)
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.phase == "beginning"
                   and current.state.step == "upkeep")
        self.assertEqual(turn, game.state.turn_sequence)
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "combat.attackers")
        self.assertEqual(turn, game.state.turn_sequence)
        self.attack(game, [])
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.until(game, lambda current: current.state.phase == "ending" and current.state.step == "end_step")
        self.assertEqual(turn, game.state.turn_sequence)
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.replay(game, load=True)

    def test_actual_seize_hand_and_flashback_insert_two_pairs_and_replay(self):
        from quorune.rules.main_phase_combat_model import MainPhaseCombatSchedule

        s=self.session(4821950)
        e=s.engine
        spell=self.add(e,"Seize the Day",zone="hand")
        helper=self.add(e,"Grizzly Bears")
        helper.acquired_control_turn_count=-1
        helper.tapped=True
        for idx in range(5):
            self.add(e,"Generic Bound Plains",ref=f"seize-cost-{idx}")
        for idx in range(2):
            self.add(e,"Mountain",ref=f"seize-red-{idx}")
        scenario.prepare_checkpoint(self, s, spell)
        active_turn=s.state.turn_sequence
        self.cast(s,"A",spell,[helper.ref])
        self.assertIsNone(self.resolve(s))
        self.assertFalse(s.state.cards[helper.object_id].tapped)
        self.assertEqual(MainPhaseCombatSchedule("precombat_main", ("combat", "postcombat_main")),
                         s.state.main_phase_combat_schedule)
        s=self.replay(s,load=True)
        self.until(s,lambda g:g.state.phase=="postcombat_main"
                   and g.state.pending_decision is not None
                   and g.state.pending_decision.kind=="priority"
                   and g.state.priority_player=="A")
        self.assertEqual(1,len(self._started_combats(s,active_turn)))
        rows=s.packet("pilot:A",full=True)["decision"]["ctx"]["legal"]["actions"]
        offer=next(row for row in rows if row.get("card")==spell.ref)
        alternative=next(row for row in offer["cost_options"] if "flashback" in row["id"])
        result=s.act("pilot:A",{"action_id":offer["id"],"cost_option":alternative["id"],"targets":[helper.ref],"pay":"auto"})
        self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s))
        self.assertEqual("exile",s.state.cards[spell.object_id].zone)
        retained = s.state.main_phase_combat_schedule
        s=self.replay(s,load=True)
        self.assertEqual(retained,s.state.main_phase_combat_schedule)
        for inserted in (True, False):
            self.until(s,lambda g:g.state.pending_decision is not None
                       and g.state.pending_decision.kind=="combat.attackers")
            self.assertEqual(active_turn,s.state.turn_sequence)
            self.assertEqual(inserted,s.state.main_phase_combat_schedule is not None)
            result = scenario.accepted_action(self, s.act, "pilot:A",{"action_id":"attack","attackers":{}})
            self.until(s,lambda g:g.state.phase=="postcombat_main")
        self.until(s,lambda g:g.state.phase=="ending" and g.state.step=="end_step")
        self.assertIsNone(s.state.main_phase_combat_schedule)
        self.replay(s,load=True)

    def untap_trigger(self, game, *, controller):
        self.until(game, lambda g: bool(g.state.stack and g.state.stack[-1].context.get("delayed_trigger_ref")))
        item = game.state.stack[-1]
        self.assertEqual(("combat", "beginning_combat"), (game.state.phase, game.state.step))
        self.assertEqual((controller, "triggered_ability", []), (item.controller, item.kind, item.targets))
        return item

    def finish_a_combat_without_attacking(self, game):
        self.attack(game, [])
        self.until(game, lambda g: g.state.step == "end_combat")

    def test_actual_opponent_main_adds_two_combats_and_untaps_declared_incarnations(self):
        from quorune.rules.main_phase_combat_model import MainPhaseCombatSchedule

        game = self.session(50081201)
        source = self.spell(game, "B", flash=True)
        adeline = self.add(game.engine, "Adeline, Resplendent Cathar", ref="throttle-token-maker")
        thalia = self.add(game.engine, "Thalia, Heretic Cathar", seat="B", ref="throttle-tapped-entry")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self.add(game.engine, "Generic Bound Plains")
        private = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="throttle-hidden-ref")
        staying = self.add(game.engine, "Grizzly Bears", ref="throttle-stays")
        returning = self.add(game.engine, "Grizzly Bears", ref="throttle-blinks")
        owned_by_caster = self.add(game.engine, "Grizzly Bears", seat="B", ref="throttle-caster-bear")
        staying.acquired_control_turn_count = returning.acquired_control_turn_count = -1
        owned_by_caster.tapped = True
        for card in (adeline, thalia, blink):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"C": 4, "R": 2})
        self.checkpoint(game)
        turn = game.state.turn_sequence
        turn_id = game.state.current_turn.turn_id
        self.cast_for(game, "B", source)
        self.assertEqual([], game.state.stack[-1].targets)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(MainPhaseCombatSchedule("precombat_main", ("combat", "combat")), game.state.main_phase_combat_schedule)
        self.assertEqual("B", game.state.delayed_triggers[-1].controller)
        game = self.replay(game, load=True)

        self.untap_trigger(game, controller="B")
        first = game.state.combat.damage_sequence_id
        self.assertEqual("A", game.state.active_player)
        self.resolve_top(game)
        self.attack(game, [(staying, "B"), (returning, "C")])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.step == "end_combat")
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(3, len(tokens))
        self.assertTrue(all(card.tapped for card in tokens))
        original_identity = game.state.cards[returning.object_id].logical_object_id
        self.cast_for(game, "A", blink, [returning.ref])
        self.assertIsNone(self.resolve(game))
        reentered = game.state.cards[returning.object_id]
        self.assertNotEqual(original_identity, reentered.logical_object_id)
        self.assertTrue(reentered.tapped)

        self.untap_trigger(game, controller="B")
        second = game.state.combat.damage_sequence_id
        self.assertTrue(game.state.cards[staying.object_id].tapped)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[staying.object_id].tapped)
        self.assertTrue(game.state.cards[returning.object_id].tapped)
        self.assertTrue(game.state.cards[owned_by_caster.object_id].tapped)
        self.assertTrue(all(game.state.cards[card.object_id].tapped for card in tokens))
        self.finish_a_combat_without_attacking(game)
        self.untap_trigger(game, controller="B")
        third = game.state.combat.damage_sequence_id
        self.assertEqual(3, len({first, second, third}))
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.assertEqual(("A", turn_id, turn), (game.state.active_player, game.state.current_turn.turn_id, game.state.turn_sequence))
        self.resolve_top(game)
        self.finish_a_combat_without_attacking(game)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(turn, game.state.turn_sequence)
        self.until(game, lambda g: g.state.turn_sequence > turn)
        self.assertFalse(game.state.delayed_triggers[-1].active)
        self.replay(game, load=True)

    def test_actual_outside_main_only_creates_the_future_trigger(self):
        game = self.session(50081202)
        source = self.spell(game, "B", flash=True, lands=True)
        blood = self.add(game.engine, BLOOD)
        bear = self.add(game.engine, "Grizzly Bears")
        blood.acquired_control_turn_count = bear.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, blood)
        turn = game.state.turn_sequence
        self.attack(game, [(blood, "C"), (bear, "D")])
        self.until(game, lambda g: self.trigger_count(g, blood) == 1)
        first_combat = game.state.combat.damage_sequence_id
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.extra_combat_phases)
        self.until(game, lambda g: g.state.step == "end_combat")
        self.cast_for(game, "B", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.assertEqual(1, len(self._started_combats(game, turn)))
        self.assertTrue(game.state.cards[bear.object_id].tapped)
        game = self.replay(game, load=True)
        self.untap_trigger(game, controller="B")
        self.assertNotEqual(first_combat, game.state.combat.damage_sequence_id)
        self.assertEqual(0, game.state.extra_combat_phases)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[bear.object_id].tapped)
        self.finish_a_combat_without_attacking(game)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(turn, game.state.turn_sequence)
        self.replay(game, load=True)

    def test_actual_postcombat_orders_current_boundary_phases_by_creation(self):
        for earlier_beginning in (False, True):
            with self.subTest(earlier_beginning=earlier_beginning):
                game = self.session(50081210 + earlier_beginning)
                source = self.spell(game, "A", flash=True, lands=True)
                sphinx = self.add(game.engine, "Sphinx of the Second Sun")
                scenario.prepare_checkpoint(self, game, sphinx)
                turn = game.state.turn_sequence
                self.until(game, lambda g: g.state.phase == "postcombat_main" and self.trigger_count(g, sphinx) == 1)
                if earlier_beginning:
                    self.resolve_top(game)
                self.cast_for(game, "A", source)
                self.resolve_top(game)
                if not earlier_beginning:
                    self.resolve_top(game)
                expected = ("combat", "combat", "beginning") if earlier_beginning else ("beginning", "combat", "combat")
                self.assertEqual(expected, game.state.main_phase_combat_schedule.pending)
                game = self.replay(game, load=True)
                first_schedule_event = len(game.state.events)
                for _ in range(2):
                    self.untap_trigger(game, controller="A")
                    self.resolve_top(game)
                    self.finish_a_combat_without_attacking(game)
                self.until(game, lambda g: g.state.step == "end_step")
                self.assertEqual(turn, game.state.turn_sequence)
                self.assertIsNone(game.state.main_phase_combat_schedule)
                self.assertIsNone(game.state.additional_beginning_phases)
                steps = [row.step for row in game.state.events[first_schedule_event:] if row.code == "step.begin"
                         and row.step in {"untap", "beginning_combat", "main", "end_step"}]
                self.assertEqual([*({"combat": "beginning_combat", "beginning": "untap"}[phase] for phase in expected),
                                  "end_step"], steps)
                self.replay(game, load=True)

    def test_exact_whole_spell_rejects_changed_scope_and_withdrawn_authority(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler import main_phase_combats
        from quorune.rules.main_phase_combat_model import (
            ATTACK_UNTAP_CAPABILITY, MAIN_COMBAT_CAPABILITY, SCHEDULE_FIELD, attack_untap_effect, main_phase_combat_effect,
        )
        from quorune.rules.main_phase_combats import main_phase_combat_node_capabilities, main_phase_combat_payload_dependencies
        from test_granted_skulk import record

        sample = record(FULL_THROTTLE_TEXT, "Sorcery")
        oracle = compile_oracle_card(sample, capability_registry=self.registry)
        self.assertEqual("exact", oracle.status, oracle.material_residuals)
        node, = oracle.faces[0].nodes
        self.assertEqual((0, len(FULL_THROTTLE_TEXT)), (node.span.start, node.span.end))
        self.assertEqual((main_phase_combat_effect(),), node.effects)
        for text in (
            FULL_THROTTLE_TEXT.replace("two additional", "three additional"),
            FULL_THROTTLE_TEXT.replace("this main phase", "this combat phase"),
            FULL_THROTTLE_TEXT.replace("all creatures that attacked", "creatures you control that attacked"),
            FULL_THROTTLE_TEXT.splitlines()[0],
        ):
            self.assertNotEqual("exact", compile_oracle_card(replace(sample, oracle_text=text), capability_registry=self.registry).status)
        with patch.object(main_phase_combats, "compile_main_phase_combat_face", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(sample, capability_registry=self.registry).status)
        for invalid in ({**main_phase_combat_effect(), "count": 2}, attack_untap_effect()):
            self.assertEqual((), main_phase_combat_node_capabilities((invalid,), None, None))
        other_combat_instructions = (
            {"op": "set_public_tap_state", "tapped": False, EXTRA_COMBAT_FOLLOWUP_FIELD:
                {"schema_version": 2, "exclude_source_card": "$source.zone_object"}},
            {"op": "set_public_tap_state", "tapped": False, EXTRA_COMBAT_FOLLOWUP_FIELD:
                {"schema_version": 3, "own_combat_only": True}},
        )
        for effect in other_combat_instructions:
            self.assertEqual((), main_phase_combat_payload_dependencies(effect))
            self.assertIsNone(main_phase_combat_node_capabilities((effect,), None, None))
        game = self.session(50081203)
        raw = game.state.to_dict()
        self.assertNotIn(SCHEDULE_FIELD, raw)
        for invalid in (True, {"main_phase": "combat", "pending": ["combat"], "active_phase": None},
                        {"main_phase": "precombat_main", "pending": ["beginning"], "active_phase": None}):
            with self.assertRaises(ValueError):
                GameState.from_dict({**raw, SCHEDULE_FIELD: invalid})
        source = self.spell(game, "A")
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        for missing in (MAIN_COMBAT_CAPABILITY, ATTACK_UNTAP_CAPABILITY):
            deps = tuple(cap for cap in program.capability_dependencies if cap != missing)
            mutant = replace(program, capability_dependencies=deps,
                             capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            bound = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(bound["strict"])
            self.assertIn(f"capability:undeclared_runtime_dependency:{missing}", bound["blockers"])



class SourceEntryMainCombatAndNextAttackTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = FIXTURES / "bound-effect-program-cards.json"
        document = read_card_fixture(original)
        base = next(row for row in document["cards"] if row["name"] == "Generic Bound Body")
        card = {**base, "oracle_id": "00000000-0000-4000-8000-000000012218", "name": "Signal the Harbor",
                "type_line": "Enchantment", "power": None, "toughness": None, "mana_cost": "{0}", "cmc": 0,
                "colors": ["U"], "color_identity": ["U"], "keywords": ["Flash"], "oracle_text": (
                    "Flash\nWhenever Signal the Harbor enters, if it’s your main phase, there is an additional combat phase after this phase, "
                    "followed by an additional main phase. When you next attack this turn, untap each creature you control."
                )}
        fixture = folder / "source-entry-main-combat-original.json"
        fixture.write_text(json.dumps({**document, "cards": [card], "rulings": []}), encoding="utf-8")
        path = folder / "source-entry-main-combat.sqlite3"
        build_fixture_database([original, fixture], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Harbor combat")

    def _entry_game(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        engine = game.engine
        source = self.add(engine, "Signal the Harbor", zone="hand")
        attackers = tuple(self.add(engine, "Grizzly Bears", ref=f"harbor-attacker-{number}") for number in (1, 2))
        idle = self.add(engine, "Generic Bound Body", ref="harbor-idle")
        opposing = self.add(engine, "Generic Bound Body", seat="B", ref="harbor-opposing")
        for attacker in attackers:
            attacker.acquired_control_turn_count = -1
        idle.tapped = opposing.tapped = True
        scenario.prepare_checkpoint(self, game, source, mana={"U": 1})
        return game, source, attackers, idle, opposing

    def test_entry_combat_and_once_only_next_declared_attack_survive_replay(self):
        from quorune.rules.main_phase_combat_model import ENTRY_NEXT_ATTACK_EVENT

        game, source, attackers, idle, opposing = self._entry_game(122181)
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.resolve_top(game)
        self.assertEqual(("combat", "postcombat_main"), game.state.main_phase_combat_schedule.pending)
        delayed, = [trigger for trigger in game.state.delayed_triggers if trigger.event_kind == ENTRY_NEXT_ATTACK_EVENT]
        self.assertEqual(("A", True, game.state.turn_sequence), (delayed.controller, delayed.once, delayed.expires_turn_sequence))
        self.assertTrue(delayed.active)
        self.assertTrue(game.state.cards[idle.object_id].tapped)
        game = self.replay(game, load=True)
        self.attack(game, [(attacker, "C") for attacker in attackers])
        results = [item for item in game.state.stack if item.context.get("delayed_trigger_ref") == delayed.ref]
        self.assertEqual(1, len(results))
        self.assertTrue(all(game.state.cards[card.object_id].tapped for card in (*attackers, idle, opposing)))
        self.resolve_top(game)
        self.assertTrue(all(not game.state.cards[card.object_id].tapped for card in (*attackers, idle)))
        self.assertTrue(game.state.cards[opposing.object_id].tapped)
        self.assertFalse(next(row for row in game.state.delayed_triggers if row.ref == delayed.ref).active)
        self.replay(game, load=True)

    def test_entry_combat_rejects_off_main_creation_and_failed_resolution_recheck(self):
        from quorune.rules.main_phase_combat_model import ENTRY_NEXT_ATTACK_EVENT

        game, source, *_ = self._entry_game(122182)
        self.until(game, lambda current: current.state.step == "beginning_combat"
                   and current.state.pending_decision is not None and current.state.pending_decision.kind == "priority")
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(0, self.trigger_count(game, source), "Outside own main cannot create an intervening entry occurrence")
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.assertFalse(any(row.event_kind == ENTRY_NEXT_ATTACK_EVENT for row in game.state.delayed_triggers))
        self.replay(game, load=True)

        game, source, *_ = self._entry_game(122183)
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        # Independently stage the narrow resolution boundary with an existing
        # occurrence. Freeze it before the next actual priority command.
        game.state.phase = "combat"
        game.state.step = "beginning_combat"
        self.checkpoint(game)
        self.resolve_top(game)
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.assertFalse(any(row.event_kind == ENTRY_NEXT_ATTACK_EVENT for row in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_entry_combat_condition_omission_mutation_is_killed(self):
        self.test_entry_combat_rejects_off_main_creation_and_failed_resolution_recheck()
        with patch("quorune.extra_combat_model.own_main_phase_for_combat", return_value=True):
            with self.assertRaisesRegex(AssertionError, "Outside own main cannot create"):
                self.test_entry_combat_rejects_off_main_creation_and_failed_resolution_recheck()



class AffectedPlayerDamageMultiplierNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = FIXTURES / "bound-effect-program-cards.json"
        stock = read_card_fixture(original)
        body = next(row for row in stock["cards"] if row["name"] == "Generic Bound Body")
        options = read_card_fixture(FIXTURES / "activated-self-transform-cards.json")
        transfer, = [row for row in options["cards"] if row["name"] == "Act of Treason"]
        cards = [transfer,
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012276", "name": "Wharf Pilot",
             "toughness": "2",
             "oracle_text": "When Wharf Pilot deals combat damage to a player, until your next turn, if a source would deal damage to that player or a permanent that player controls, it deals double that damage instead."},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012287", "name": "Granite Lookout",
             "power": "0", "toughness": "8", "oracle_text": ""},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012288", "name": "Pier Needle",
             "type_line": "Instant", "mana_cost": "{0}", "cmc": 0, "power": None, "toughness": None,
             "oracle_text": "Pier Needle deals 2 damage to any target."},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012289", "name": "Storm Basin",
             "type_line": "Land", "mana_cost": "", "cmc": 0, "power": None, "toughness": None,
             "oracle_text": "{T}: Add {R}.", "produced_mana": ["R"]},
        ]
        staged = folder / "affected-damage-original.json"
        staged.write_text(json.dumps({**stock, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "affected-damage.sqlite3"
        build_fixture_database([original, staged], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Original damage recipient scope")

    def _scope_game(self):
        game = self.session(122761)
        game.state.config.semantic_policy = "trusted_only"
        engine = game.engine
        pilot = self.add(engine, "Wharf Pilot")
        pilot.acquired_control_turn_count = -1
        borrowed = self.add(engine, "Granite Lookout", seat="C", ref="owned-C-controlled-B")
        transferred = self.add(engine, "Granite Lookout", seat="B", ref="owned-B-transferred-A")
        engine.change_control(borrowed.object_id, "B", reason="fixture")
        take = self.add(engine, "Act of Treason", zone="hand")
        for index in range(3):
            self.add(engine, "Storm Basin", ref=f"postcombat-payment-{index}")
        hit_borrowed = self.add(engine, "Pier Needle", seat="C", zone="hand", ref="needle-borrowed")
        hit_transferred = self.add(engine, "Pier Needle", seat="C", zone="hand", ref="needle-transferred")
        hit_player = self.add(engine, "Pier Needle", seat="C", zone="hand", ref="needle-player")
        remove_pilot = self.add(engine, "Pier Needle", seat="C", zone="hand", ref="remove-originating-pilot")
        for card in (pilot, take, hit_borrowed):
            self.assert_closed(game, card)
        for seat in "BCD":
            hand = game.state.players[seat].zones["hand"]
            while len(hand) > 6:
                engine.move_card(hand[0], "library", log=False, semantic_events=False)
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(pilot, "B")])
        self.until(game, lambda current: self.trigger_count(current, pilot) == 1)
        source, = [item for item in game.state.stack if item.source_object_id == pilot.object_id]
        self.assertEqual(["B"], [source.context["target"]])
        self.resolve_top(game)
        return game, pilot, borrowed, transferred, take, hit_borrowed, hit_transferred, hit_player, remove_pilot

    def test_affected_player_damage_follows_live_control_and_replays(self):
        game, pilot, borrowed, transferred, take, hit_borrowed, hit_transferred, hit_player, remove_pilot = self._scope_game()
        row, = [effect for effect in game.state.continuous_effects if getattr(effect, "recipient_player", None) == "B"]
        self.assertEqual(3, row.to_dict()["schema_version"])
        self.assertEqual("A", row.expires_on_next_turn_of)
        game = self.replay(game, load=True)
        self.cast_for(game, "C", remove_pilot, [pilot.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[pilot.object_id].zone)
        self.cast_for(game, "C", hit_borrowed, [borrowed.ref])
        self.resolve_top(game)
        self.assertEqual(("C", "B", 4), (game.state.cards[borrowed.object_id].owner,
            game.state.cards[borrowed.object_id].controller, game.state.cards[borrowed.object_id].marked_damage))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.cast_for(game, "A", take, [transferred.ref])
        self.resolve_top(game)
        self.assertEqual("A", game.state.cards[transferred.object_id].controller)
        self.cast_for(game, "C", hit_transferred, [transferred.ref])
        self.resolve_top(game)
        self.assertEqual(2, game.state.cards[transferred.object_id].marked_damage,
                         "A permanent controlled by another player must leave the affected scope")
        before = game.state.players["B"].life
        self.cast_for(game, "C", hit_player, ["B"])
        self.resolve_top(game)
        self.assertEqual(before - 4, game.state.players["B"].life)
        for seat in ("B", "C", "D", "A"):
            sequence = game.state.turn_sequence
            self.until(game, lambda current: current.state.turn_sequence > sequence)
            self.assertEqual(seat, game.state.active_player)
            active = any(getattr(effect, "recipient_player", None) == "B" for effect in game.state.continuous_effects)
            self.assertEqual(seat != "A", active)
        self.replay(game, load=True)

    def test_affected_player_wire_and_scope_mutation_are_closed(self):
        from dataclasses import replace
        from quorune.target_combat_damage_multiplier_model import ResolvedTargetCombatDamageMultiplier
        from quorune.semantic_runtime import target_combat_damage_multiplier as owner

        self.test_affected_player_damage_follows_live_control_and_replays()
        game, *_ = self._scope_game()
        row, = [effect for effect in game.state.continuous_effects if getattr(effect, "recipient_player", None) == "B"]
        value = row.to_dict()
        self.assertEqual(row, ResolvedTargetCombatDamageMultiplier.from_dict(value))
        for invalid in ({**value, "schema_version": True}, {**value, "target": "wrong"}, {**value, "recipient_player": "$target"}):
            with self.assertRaises(ValueError):
                ResolvedTargetCombatDamageMultiplier.from_dict(invalid)
        original = owner._received_player_multiplier

        def ignore_live_controller(effect):
            result = original(effect)
            return replace(result, conditions={key: condition for key, condition in result.conditions.items() if key != "target_controller"})

        with patch.object(owner, "_received_player_multiplier", side_effect=ignore_live_controller):
            with self.assertRaisesRegex(AssertionError, "A permanent controlled by another player must leave"):
                self.test_affected_player_damage_follows_live_control_and_replays()


if __name__ == "__main__":
    unittest.main()


MORAUG = "Moraug, Fury of Akoum"


class MoraugCompilerTests(unittest.TestCase):
    def test_strict_descriptor_records_both_sides_and_rejects_off_event(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.extra_combat_model import (
            MAIN_PHASE_EXTRA_COMBAT_CAPABILITY, MainPhaseCombatSchedule, MainPhaseInsertion,
            main_phase_extra_combat_condition,
        )
        from quorune.rules.effect_node_capabilities import main_phase_extra_combat_program_dependencies
        from quorune.semantic_runtime.quantified_anthems import (
            RECIPIENT_ATTACK_ANTHEM_CAPABILITY, recipient_attack_anthem_descriptor,
        )

        with TemporaryDirectory() as directory:
            path = Path(directory) / "moraug-source.sqlite3"
            build_fixture_database(FIXTURES / "damage-triggered-extra-combat-cards.json", path)
            with CardDatabase(path) as db:
                registry = load_default_capability_registry()
                card = db.lookup(MORAUG, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                report, semantics = register_card(db, registry, MORAUG)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                anthem, = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "characteristics.evaluate"]
                landfall, = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "land.enter"]
                self.assertEqual(recipient_attack_anthem_descriptor(), dict(anthem.handlers[0]))
                self.assertEqual(main_phase_extra_combat_condition(), landfall.event_condition)
                expected = extra_combat_effect(ExtraCombatUntap.GRANTED_COMBAT_CREATURES)
                self.assertEqual([expected], landfall.effects)
                for program, withheld in ((anthem, RECIPIENT_ATTACK_ANTHEM_CAPABILITY),
                                            (landfall, MAIN_PHASE_EXTRA_COMBAT_CAPABILITY)):
                    dependencies = [cap for cap in program.capability_dependencies if cap != withheld]
                    altered = replace(program, capability_dependencies=dependencies,
                                      capability_closure=registry.closure(dependencies, profile=PROFILE).to_dict())
                    result = bind_semantic_program_runtime(altered, capability_registry=registry, profile=PROFILE)
                    self.assertFalse(result["strict"], result)
                    self.assertIn("capability:undeclared_runtime_dependency:" + withheld, result["blockers"])
                for altered in (replace(landfall, event="permanent.enter"),
                                replace(landfall, event_condition=None),
                                replace(landfall, coverage=[entry for entry in landfall.coverage if entry != "intervening_condition"])):
                    self.assertRaises(ValueError, main_phase_extra_combat_program_dependencies, altered)
                    result = bind_semantic_program_runtime(altered, capability_registry=registry, profile=PROFILE)
                    self.assertFalse(result["strict"], result)
                for word in ("own combat phase", "upkeep"):
                    altered = replace(card, oracle_text=card.oracle_text.replace("your main phase", word))
                    result = compile_oracle_card(altered, capability_registry=registry, capability_profile=PROFILE)
                    self.assertNotEqual("exact", result.status)
        cooked = MainPhaseCombatSchedule("postcombat_main", 1, (
            MainPhaseInsertion("combat", "S8"), MainPhaseInsertion("beginning"), MainPhaseInsertion("combat", "S6"),
        ))
        self.assertEqual(cooked, MainPhaseCombatSchedule.from_dict(cooked.to_dict()))
        with self.assertRaises(ValueError):
            MainPhaseCombatSchedule.from_dict({**cooked.to_dict(), "schema_version": True})


class MoraugNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os

        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        database = directory / "moraug-native.sqlite3"
        pinned = os.environ.get("MORAUG_PINNED_DB")
        if not pinned:
            support = {
                "source-attack-alone-cards.json": {
                    "Act of Treason", "Forest", "Grizzly Bears", "Island", "Isamaru, Hound of Konda",
                    "Plains", "Unsummon", "Vedalken Orrery",
                },
                "activation-restriction-material-cards.json": {"Cloudshift"},
                "library-search-rules-cards.json": {"Evolving Wilds"},
                "scryfall-exact-lists.json": {"Mountain"},
                "additional-beginning-originals-cards.json": {"Sphinx of the Second Sun"},
                "ending-turn-effect-cards.json": {"Sundial of the Infinite"},
            }
            pieces = [FIXTURES / "damage-triggered-extra-combat-cards.json"]
            for filename, wanted in support.items():
                document = json.loads((FIXTURES / filename).read_bytes())
                document["cards"] = [row for row in document["cards"] if row["name"] in wanted]
                assert wanted == {row["name"] for row in document["cards"]}, filename
                identities = {row["oracle_id"] for row in document["cards"]}
                document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in identities]
                piece = directory / filename
                piece.write_text(json.dumps(document), encoding="utf-8")
                pieces.append(piece)
            build_fixture_database(pieces, database)
        cls.db = CardDatabase(pinned or database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Main-phase combat witness", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @staticmethod
    def _current(game, card):
        return game.state.cards[card.object_id]

    def _power(self, game, card):
        return game.engine._numeric_stat(card.object_id, "power")

    def _source(self, game, name=MORAUG, *, zone="battlefield", seat="A"):
        card = self.add(game.engine, name, zone=zone, seat=seat)
        self.assert_closed(game, card)
        return card

    def _accept(self, game, seat, payload):
        accepted = scenario.accepted_action(self, game.act, "pilot:" + seat, payload)

    def _activate(self, game, seat, card):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        ref = self._current(game, card).ref
        action, = (row["id"] for row in actions if row["id"].startswith(f"activate:{ref}:"))
        self._accept(game, seat, {"action_id": action, "pay": "auto"})

    def _play_land(self, game, land):
        self.priority(game, "A")
        self._accept(game, "A", {"action_id": "play-land:" + self._current(game, land).ref})

    def _find_land(self, game, wilds, basic):
        self._activate(game, "A", wilds)
        self.assertEqual("fetch_land", game.state.stack[-1].context["builtin"])
        self.assertIsNotNone(self.resolve(game))
        self._accept(game, "A", {"action_id": "choose", "search_card": self._current(game, basic).ref})
        self.assertEqual(("battlefield", "A"), (self._current(game, basic).zone, self._current(game, basic).controller))

    def _landfall(self, game, moraug):
        item, = [value for value in game.state.stack if value.source_object_id == moraug.object_id]
        self.assertEqual(("triggered_ability", "A"), (item.kind, item.controller))
        return item.ref

    def _delay(self, game, grant):
        from quorune.extra_combat_model import MAIN_PHASE_COMBAT_GRANT_FIELD

        delayed, = [entry for entry in game.state.delayed_triggers
                    if entry.condition.get(MAIN_PHASE_COMBAT_GRANT_FIELD) == grant]
        return delayed

    def _begin_granted(self, game, grant):
        delayed = self._delay(game, grant)
        self.until(game, lambda current: any(item.context.get("delayed_trigger_ref") == delayed.ref
                                             for item in current.state.stack))
        queue = game.state.main_phase_extra_combats
        self.assertEqual(("combat", "beginning_combat", grant),
                         (game.state.phase, game.state.step, queue.combat_grant))
        item, = [item for item in game.state.stack if item.context.get("delayed_trigger_ref") == delayed.ref]
        self.assertEqual("triggered_ability", item.kind)
        return game.state.combat.damage_sequence_id

    def _attackers(self, game, previous=None):
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "combat.attackers"
                   and (previous is None or current.state.combat.damage_sequence_id != previous))

    def test_actual_precombat_grants_precede_normal_combat_and_count_only_declarations(self):
        game = self.session(4822111)
        moraug = self._source(game)
        bear = self.add(game.engine, "Grizzly Bears", ref="declared-attack-bear")
        idle = self.add(game.engine, "Grizzly Bears", ref="late-copy-parent")
        wilds = self._source(game, "Evolving Wilds", zone="hand")
        forest = self.add(game.engine, "Forest", zone="library", ref="moraug-precombat-fetch")
        bear.tapped = True
        hidden = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="private-precombat-control")
        scenario.prepare_checkpoint(self, game)
        self._play_land(game, wilds)
        older = self._landfall(game, moraug)
        self.resolve_top(game)
        self._find_land(game, wilds, forest)
        newer = self._landfall(game, moraug)
        self.resolve_top(game)
        self.assertTrue(self._current(game, bear).tapped)
        queued = game.state.main_phase_extra_combats
        self.assertEqual(("precombat_main", [newer, older]),
                         (queued.after_phase, [entry.grant for entry in queued.pending]))
        game = self.replay(game, load=True)
        first = self._begin_granted(game, newer)
        self.assertTrue(self._current(game, bear).tapped)
        self.resolve_top(game)
        self.assertFalse(self._current(game, bear).tapped)
        self.attack(game, [(self._current(game, bear), "C")])
        self.assertEqual(3, self._power(game, bear))
        game = self.replay(game, load=True)
        late, = game.engine.create_token(
            "A", name="Creature put attacking", copy_of=self._current(game, idle).ref,
            tapped=True, attacking="B", reason="Committed creature entry after declared attackers",
        )
        entrant = next(card for card in game.state.cards.values() if card.ref == late)
        self.assertEqual((3, 2), (self._power(game, bear), self._power(game, entrant)))
        self.checkpoint(game)

        second = self._begin_granted(game, older)
        self.assertNotEqual(first, second)
        self.assertTrue(self._current(game, bear).tapped)
        self.resolve_top(game)
        self.attack(game, [(self._current(game, bear), "C")])
        self.assertEqual(4, self._power(game, bear))
        self._attackers(game, previous=second)
        self.assertIsNone(game.state.main_phase_extra_combats)
        self.assertTrue(self._current(game, bear).tapped)
        self.assertEqual(4, self._power(game, bear))
        self.assertFalse(any(item.context.get("delayed_trigger_ref") for item in game.state.stack))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_actual_postcombat_grants_survive_departure_and_interleave_legacy_combat(self):
        game = self.session(4822112)
        moraug = self._source(game)
        bloodthirster = self._source(game, BLOOD)
        bear = self.add(game.engine, "Grizzly Bears")
        self._source(game, "Sphinx of the Second Sun")
        wilds = self._source(game, "Evolving Wilds", zone="hand")
        forest = self.add(game.engine, "Forest", zone="library", ref="moraug-postcombat-fetch")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game)
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        postcombat_event, = [
            event.event_id for event in game.state.events
            if event.code == "step.begin" and event.phase == "postcombat_main"
               and event.turn_sequence == game.state.turn_sequence
        ]
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.additional_beginning_phases.pending)
        self._play_land(game, wilds)
        older = self._landfall(game, moraug)
        self.resolve_top(game)
        self._find_land(game, wilds, forest)
        newer = self._landfall(game, moraug)
        self.cast_for(game, "B", bounce, [self._current(game, moraug).ref])
        self.resolve_top(game)
        self.assertEqual("hand", self._current(game, moraug).zone)
        self.resolve_top(game)
        self.assertEqual(["combat", "combat", "beginning"],
                         [entry.kind for entry in game.state.main_phase_extra_combats.pending])
        game = self.replay(game, load=True)

        first = self._begin_granted(game, newer)
        self.resolve_top(game)
        self.attack(game, [(self._current(game, bloodthirster), "B"), (self._current(game, bear), "D")])
        self.until(game, lambda current: self.trigger_count(current, bloodthirster) == 1)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.extra_combat_phases)
        self._attackers(game, previous=first)
        self.assertIsNone(game.state.main_phase_extra_combats.combat_grant)
        self.assertTrue(self._current(game, bear).tapped)
        self.assertTrue(self._delay(game, older).active)
        self.assertEqual(0, game.state.extra_combat_phases)
        legacy = game.state.combat.damage_sequence_id
        self.attack(game, [])

        last = self._begin_granted(game, older)
        self.assertNotEqual(last, legacy)
        self.assertTrue(self._current(game, bear).tapped)
        self.resolve_top(game)
        self.assertFalse(self._current(game, bear).tapped)
        self.attack(game, [])
        self.until(game, lambda current: current.state.phase == "beginning"
                   and current.state.additional_beginning_phases is not None
                   and current.state.additional_beginning_phases.active)
        self.until(game, lambda current: current.state.phase == "ending")
        self.assertIsNone(game.state.main_phase_extra_combats)
        self.assertIsNone(game.state.additional_beginning_phases)
        self.assertFalse(any(event.code == "step.begin" and event.phase == "postcombat_main"
                             and event.event_id > postcombat_event for event in game.state.events))
        self.replay(game, load=True)

    def test_actual_attack_history_stays_with_incarnation_through_control_then_resets_on_blink(self):
        game = self.session(4822113)
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="previous-controller-attacker")
        self._source(game, "Vedalken Orrery")
        moraug = self._source(game, zone="hand")
        borrow = self.add(game.engine, "Act of Treason", zone="hand")
        blink = self._source(game, "Cloudshift", zone="hand")
        for index in range(9):
            self.add(game.engine, "Mountain", ref=f"moraug-mountain-{index}")
        self.add(game.engine, "Plains", ref="moraug-blink-plains")
        self.prepare(game, actor="B", active="B")
        initial_identity = bear.logical_object_id
        self.checkpoint(game)
        self._attackers(game)
        self._accept(game, "B", {"action_id": "attack", "attackers": {bear.ref: "C"}})
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.cast_for(game, "A", borrow, [self._current(game, bear).ref], reserve={"W": 1})
        self.resolve_top(game)
        self.assertEqual(("A", initial_identity), (self._current(game, bear).controller, self._current(game, bear).logical_object_id))
        self.assertEqual(2, self._power(game, bear))
        self.cast_for(game, "A", moraug, reserve={"W": 1})
        self.resolve_top(game)
        self.assertEqual(3, self._power(game, bear))
        self.assertEqual(1, game.state.players["A"].mana_pool["W"])
        self.cast_for(game, "A", blink, [self._current(game, bear).ref])
        self.resolve_top(game)
        self.assertEqual("A", self._current(game, bear).controller)
        self.assertNotEqual(initial_identity, self._current(game, bear).logical_object_id)
        self.assertEqual(2, self._power(game, bear))
        self.replay(game, load=True)

    def test_actual_end_turn_discards_waiting_main_grants_and_foreign_turn_lands_do_not_trigger(self):
        game = self.session(4822114)
        moraug = self._source(game)
        wilds = self._source(game, "Evolving Wilds")
        forest = self.add(game.engine, "Forest", zone="library", ref="foreign-turn-fetch")
        scenario.prepare_checkpoint(self, game, actor="A", active="B")
        self._find_land(game, wilds, forest)
        self.assertEqual(0, self.trigger_count(game, moraug))
        self.assertIsNone(game.state.main_phase_extra_combats)
        self.replay(game, load=True)

        game = self.session(4822115)
        moraug = self._source(game)
        wilds = self._source(game, "Evolving Wilds", zone="hand")
        stop = self._source(game, "Sundial of the Infinite")
        scenario.prepare_checkpoint(self, game, mana={"C": 1})
        self._play_land(game, wilds)
        grant = self._landfall(game, moraug)
        self.resolve_top(game)
        self.assertTrue(self._delay(game, grant).active)
        turn = game.state.turn_sequence
        self._activate(game, "A", stop)
        self.resolve_top(game)
        self.assertIsNone(game.state.main_phase_extra_combats)
        self.assertFalse(self._delay(game, grant).active)
        self.assertFalse(any(event.code == "step.begin" and event.step == "beginning_combat"
                             and event.turn_sequence == turn for event in game.state.events))
        self.replay(game, load=True)


class EquippedFirstCombatPhaseTests(InheritedNativeFixture, unittest.TestCase):
    GLOVE = 'Skiff Pilot Bracer'
    CREATURE = 'Sailcloth Scout'
    MOVE = 'Shift the Harness'
    RETREAT = 'Bring the Boat Home'
    EXTRA = 'Second Crossing'
    TEXT = ('Whenever equipped creature attacks, if it’s the first combat phase of the turn, untap it. '
            'After this phase, there is an additional combat phase.\nEquip {1}')

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index,name,kind,text):
            creature = kind.startswith('Creature')
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{994228+index:012d}',
                    'name':name,'type_line':kind,'oracle_text':text,'mana_cost':'{W}','cmc':1,
                    'colors':['W'],'color_identity':['W'],'power':'2' if creature else None,
                    'toughness':'4' if creature else None,'keywords':[]}

        cards = [row(0,cls.GLOVE,'Artifact — Equipment',cls.TEXT),row(1,cls.CREATURE,'Creature — Scout',''),
                 row(2,cls.MOVE,'Instant','Attach target Equipment to target creature.'),
                 row(3,cls.RETREAT,'Instant',"Return target creature to its owner's hand."),
                 row(4,cls.EXTRA,'Sorcery','Untap target creature. After this main phase, there is an additional combat phase '
                                          'followed by an additional main phase.')]
        fixture = folder/'original-equipped-first-combat.json'
        fixture.write_text(json.dumps({**base,'cards':[*base['cards'][:2],*cards],'rulings':[]}),encoding='utf-8')
        path = folder/'original-equipped-first-combat.sqlite3'
        build_fixture_database([fixture],path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Independent first actual combat Equipment',
                                  [DeckEntry(commander,1,'commander'),DeckEntry('Generic Bound Plains',30)],[commander])

    def test_sparse_combat_ordinal_round_trips_without_defaulting_legacy_to_first(self):
        from types import SimpleNamespace
        from quorune.turn_history_model import TurnHistory
        from quorune.turn_history import record_begun_combat_phase,reset_turn_history
        from quorune.extra_combat_model import first_combat_phase_holds

        legacy = TurnHistory(turn_sequence=4)
        raw = legacy.to_dict()
        self.assertNotIn('combat_phase_history_version',raw)
        self.assertNotIn('combat_phases_begun',raw)
        self.assertEqual(raw,TurnHistory.from_dict(raw).to_dict())
        state = SimpleNamespace(turn_sequence=4,phase='combat',turn_history=legacy)
        record_begun_combat_phase(state)
        self.assertFalse(first_combat_phase_holds(state))
        state.turn_history = TurnHistory(turn_sequence=4,combat_phase_history_version=1,combat_phases_begun=0)
        record_begun_combat_phase(state)
        self.assertTrue(first_combat_phase_holds(state))
        record_begun_combat_phase(state)
        self.assertFalse(first_combat_phase_holds(state))
        encoded = state.turn_history.to_dict()
        self.assertEqual(encoded,TurnHistory.from_dict(encoded).to_dict())
        self.assertEqual(0,reset_turn_history(state.turn_history,5).combat_phases_begun)
        for malformed in (raw|{'combat_phases_begun':0},raw|{'combat_phase_history_version':1},
                          encoded|{'combat_phases_begun':True},encoded|{'combat_phase_history_version':None}):
            with self.assertRaises(ValueError):
                TurnHistory.from_dict(malformed)

    def _compile_scope(self):
        from dataclasses import replace
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.extra_combat_model import EQUIPPED_FIRST_COMBAT_CAPABILITY,EQUIPPED_FIRST_COMBAT_VERSION

        record = self.db.lookup(self.GLOVE,fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':PROFILE}
        resolved = compile_oracle_card(record,**options)
        self.assertEqual('exact',resolved.status,resolved.material_residuals)
        node, = [node for node in resolved.faces[0].nodes if node.event=='creature.attacks']
        self.assertIn('intervening_condition',node.runtime_coverage)
        self.assertIn(EQUIPPED_FIRST_COMBAT_CAPABILITY,node.capability_dependencies)
        self.assertEqual(EQUIPPED_FIRST_COMBAT_VERSION,node.effects[0][EXTRA_COMBAT_FOLLOWUP_FIELD]['schema_version'])
        for other in (self.TEXT.replace('first combat phase','first attack'),
                      self.TEXT.replace('equipped creature','a creature you control'),
                      self.TEXT.replace('untap it','untap every creature you control')):
            with self.subTest(text=other):
                compiled = compile_oracle_card(replace(record,oracle_text=other),**options)
                self.assertFalse(any(EQUIPPED_FIRST_COMBAT_CAPABILITY in candidate.capability_dependencies
                                     for face in compiled.faces for candidate in face.nodes))
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        raw['capabilities'] = [entry for entry in raw['capabilities'] if entry['id'] != EQUIPPED_FIRST_COMBAT_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record,**(options|{'capability_registry':withheld}))
        self.assertNotEqual('exact',denied.status)

    def test_phase_result_is_a_closed_intervening_attack_trigger(self):
        self._compile_scope()

    def test_mutating_the_native_first_phase_match_is_killed(self):
        with patch('_quorune_rules_native.native_equipped_combat_phase_text',return_value=False):
            with self.assertRaises(AssertionError):
                self._compile_scope()

    def _case(self,case):
        from quorune.attachments import attach_objects

        game = self.session(934228)
        source = self.add(game.engine,self.GLOVE,seat='B' if case=='foreign' else 'A',ref='first-combat-bracer')
        attacker = self.add(game.engine,self.CREATURE,ref='first-combat-original-attacker')
        reserve = self.add(game.engine,self.CREATURE,ref='replacement-equipped-object')
        attacker.acquired_control_turn_count = -1
        move = self.add(game.engine,self.MOVE,zone='hand')
        away = self.add(game.engine,self.RETREAT,seat='B',zone='hand')
        extra = self.add(game.engine,self.EXTRA,zone='hand')
        for seat in ('A','B'):
            self.add(game.engine,'Generic Bound Plains',seat=seat,ref=f'first-combat-mana-{seat}')
        attach_objects(game.state.cards,source,attacker,source_timestamp=source.zone_timestamp,players=game.state.players)
        for card in (source,move,away,extra):
            self.assert_closed(game,card)
        scenario.prepare_checkpoint(self, game, mana={'W':1})
        if case == 'empty-first':
            self.cast(game,'A',extra,[attacker.ref])
            self.assertIsNone(self.resolve(game))
            self.attack(game,[])
            self.assertEqual(1,game.state.turn_history.combat_phases_begun)
        self.attack(game,[(attacker,'B')])
        self.assertEqual(2 if case=='empty-first' else 1,game.state.turn_history.combat_phases_begun)
        self.assertEqual(0 if case=='empty-first' else 1,self.trigger_count(game,source))
        self.assertTrue(game.state.cards[attacker.object_id].tapped)
        if case == 'moved':
            self.cast(game,'A',move,[source.ref,reserve.ref])
            self.resolve_top(game)
            self.assertEqual(reserve.object_id,game.state.cards[source.object_id].attached_to)
        elif case == 'departed':
            self.cast(game,'B',away,[attacker.ref])
            self.resolve_top(game)
            self.assertEqual('hand',game.state.cards[attacker.object_id].zone)
        prior = game.state.extra_combat_phases
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(prior if case=='empty-first' else prior+1,game.state.extra_combat_phases)
        if case != 'departed':
            self.assertIs(case=='empty-first',game.state.cards[attacker.object_id].tapped)
        self.assertFalse(game.state.cards[reserve.object_id].tapped)
        self.replay(game,load=True)

    def test_actual_empty_phase_consumes_first_combat_and_original_attacker_stays_bound(self):
        for case in ('empty-first','moved','departed','foreign'):
            with self.subTest(case=case):
                self._case(case)


_RESPONSE_RESURGENCE_RECORD = {
    "oracle_id": "ae93854b-c808-44cb-b0be-7d1035c597d7",
    "name": "Response // Resurgence",
    "mana_cost": "{R/W}{R/W} // {3}{R}{W}",
    "type_line": "Instant // Sorcery",
    "oracle_text": (
        "Response: Response deals 5 damage to target attacking or blocking creature.\n"
        "//\n"
        "Resurgence: Creatures you control gain first strike and vigilance until end of turn. "
        "After this main phase, there is an additional combat phase followed by an additional main phase."
    ),
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["R", "W"],
    "color_identity": ["R", "W"],
    "keywords": [],
    "produced_mana": [],
    "layout": "split",
    "released_at": "2024-01-12",
    "card_faces": [
        {
            "defense": None,
            "loyalty": None,
            "mana_cost": "{R/W}{R/W}",
            "name": "Response",
            "oracle_text": "Response deals 5 damage to target attacking or blocking creature.",
            "power": None,
            "toughness": None,
            "type_line": "Instant",
        },
        {
            "defense": None,
            "loyalty": None,
            "mana_cost": "{3}{R}{W}",
            "name": "Resurgence",
            "oracle_text": (
                "Creatures you control gain first strike and vigilance until end of turn. "
                "After this main phase, there is an additional combat phase followed by an additional main phase."
            ),
            "power": None,
            "toughness": None,
            "type_line": "Sorcery",
        },
    ],
    "legalities": {
        "alchemy": "not_legal",
        "brawl": "legal",
        "commander": "legal",
        "competitivebrawl": "legal",
        "duel": "legal",
        "future": "not_legal",
        "gladiator": "legal",
        "historic": "legal",
        "legacy": "legal",
        "modern": "legal",
        "oathbreaker": "legal",
        "oldschool": "not_legal",
        "pauper": "not_legal",
        "paupercommander": "not_legal",
        "penny": "legal",
        "pioneer": "legal",
        "predh": "not_legal",
        "premodern": "not_legal",
        "standard": "not_legal",
        "standardbrawl": "not_legal",
        "timeless": "legal",
        "tlr": "not_legal",
        "vintage": "legal",
    },
}

_RESURGENCE_TEXT = _RESPONSE_RESURGENCE_RECORD["card_faces"][1]["oracle_text"]


class ControlledKeywordsMainCombatTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "activation-restriction-material-cards.json": {"Grizzly Bears", "Plains"},
            "activation-paid-creature-subtype-cards.json": {"Isamaru, Hound of Konda"},
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
        }
        pieces = []
        resurgence_doc = {
            "schema_version": 1,
            "fixture_kind": "public_exact-list_card_data",
            "source": "Pinned Response // Resurgence split record",
            "cards": [_RESPONSE_RESURGENCE_RECORD],
            "rulings": [],
        }
        resurgence_path = folder / "response-resurgence-cards.json"
        resurgence_path.write_text(json.dumps(resurgence_doc), encoding="utf-8")
        pieces.append(resurgence_path)
        for name, names in support.items():
            document = json.loads((FIXTURES / name).read_bytes())
            document["cards"] = [row for row in document["cards"] if row["name"] in names]
            assert names == {row["name"] for row in document["cards"]}, name
            ids = {row["oracle_id"] for row in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            piece = folder / name
            piece.write_text(json.dumps(document), encoding="utf-8")
            pieces.append(piece)
        path = folder / "controlled-keywords-main-combat.sqlite3"
        build_fixture_database(pieces, path)
        native_fixture.finish_native_database(cls, path, deck_name="Resurgence", land="Generic Bound Plains")

    def _keywords(self, game, card):
        data = game.engine._effective_card_data(game.state.cards[card.object_id])
        return {value.casefold() for value in data.get("keywords", ())}

    def test_resurgence_compiler_and_model_keep_exact_keyword_and_phase_contract(self):
        from quorune.compiler.main_phase_combat_templates import main_phase_combat_template
        from quorune.extra_combat_model import (
            CONTROLLED_KEYWORDS_MAIN_PAIR_VERSION,
            EXTRA_COMBAT_MAIN_CAPABILITY,
            extra_combat_node_capabilities,
        )

        compiled = main_phase_combat_template(_RESURGENCE_TEXT)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual("controlled-keywords-main-combat-v1", template_id)
        self.assertIsNone(target_schema)
        effect, = effects
        self.assertEqual(CONTROLLED_KEYWORDS_MAIN_PAIR_VERSION, effect[EXTRA_COMBAT_FOLLOWUP_FIELD]["schema_version"])
        self.assertIs(ExtraCombatUntap.CONTROLLED_KEYWORDS_MAIN_PAIR, decode_extra_combat_effect(effect))
        required = extra_combat_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
        self.assertIn(EXTRA_COMBAT_MAIN_CAPABILITY, required)
        self.assertIn("continuous.resolution.fixed_characteristics_until_end_of_turn", required)
        self.assertIn("combat.damage.participation.strike_steps", required)
        self.assertIn("combat.attack.vigilance", required)
        for neighbor in (
            _RESURGENCE_TEXT.replace("first strike and vigilance", "haste and vigilance"),
            _RESURGENCE_TEXT.replace("After this main phase,", "Untap them. After this main phase,"),
            _RESURGENCE_TEXT.replace(" followed by an additional main phase", ""),
        ):
            self.assertIsNone(main_phase_combat_template(neighbor), neighbor)
        record = self.db.lookup("Response // Resurgence", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, _ = register_card(self.db, self.registry, "Response // Resurgence")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])

    def _cast_resurgence(self, game, spell):
        self.priority(game, "A")
        offers = [
            action for action in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if action.get("card") == spell.ref
        ]
        resurgence = next(action for action in offers if action.get("face") == "Resurgence")
        result = game.act("pilot:A", {"action_id": resurgence["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def test_resurgence_grants_keywords_without_untapping_and_schedules_main_phase_combat(self):
        game = self.session(934301)
        spell = self.add(game.engine, "Response // Resurgence", zone="hand")
        untapped = self.add(game.engine, "Grizzly Bears", ref="resurgence-untapped")
        tapped = self.add(game.engine, "Grizzly Bears", ref="resurgence-tapped")
        opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="resurgence-opponent")
        tapped.tapped = True
        self.assert_closed(game, spell)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 1, "W": 1})
        self.assertEqual(("precombat_main", "main"), (game.state.phase, game.state.step))
        self._cast_resurgence(game, spell)
        self.assertIsNone(self.resolve(game))
        for own in (untapped, tapped):
            keywords = self._keywords(game, own)
            self.assertIn("first strike", keywords)
            self.assertIn("vigilance", keywords)
        opponent_keywords = self._keywords(game, opponent)
        self.assertNotIn("first strike", opponent_keywords)
        self.assertNotIn("vigilance", opponent_keywords)
        self.assertTrue(game.state.cards[tapped.object_id].tapped)
        self.assertFalse(game.state.cards[untapped.object_id].tapped)
        schedule = game.state.main_phase_combat_schedule
        self.assertIsNotNone(schedule)
        self.assertEqual(("combat", "postcombat_main"), schedule.pending)
        game = self.replay(game, load=True)
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn)
        for own in (untapped, tapped):
            keywords = self._keywords(game, own)
            self.assertNotIn("first strike", keywords)
            self.assertNotIn("vigilance", keywords)

    def test_resurgence_outside_main_phase_grants_keywords_without_extra_phases(self):
        from engine_advance_support import set_phase_step

        game = self.session(934302)
        spell = self.add(game.engine, "Response // Resurgence", zone="hand")
        own = self.add(game.engine, "Grizzly Bears", ref="resurgence-nonmain-own")
        own.tapped = True
        self.assert_closed(game, spell)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 1, "W": 1})
        self._cast_resurgence(game, spell)
        set_phase_step(game.engine, "A", phase="combat", step="beginning_combat")
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        keywords = self._keywords(game, own)
        self.assertIn("first strike", keywords)
        self.assertIn("vigilance", keywords)
        self.assertTrue(game.state.cards[own.object_id].tapped)
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.replay(game, load=True)
