from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
KANG_ATTACK_CAPABILITY = 'trigger.attack.goaded_creatures_plus_one_counter'
KANG_ATTACK_CAPS = ('combat.goad.fixed_instruction', 'trigger.attack.goaded_creatures_plus_one_counter', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
KANG_ETB_CAPABILITY = 'trigger.etb.kang_goad_self_and_target_while_controlled'
KANG_ETB_CAPS = ('combat.goad.fixed_instruction', 'trigger.etb.kang_goad_self_and_target_while_controlled', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
KES_END_STEP_CAPABILITY = 'trigger.end_step.time_counter_draw_x_sacrifice_at_nine'
KES_END_STEP_CAPS = ('trigger.effect.fixed_event', 'trigger.end_step.time_counter_draw_x_sacrifice_at_nine', 'trigger.placement.apnap')
KOLOTH_STATIC_CAPABILITY = 'static.all_tribbles_plus_one_zero_and_goaded'
KOLOTH_STATIC_CAPS = ('combat.goad.fixed_instruction', 'continuous.characteristics.fixed_public_state', 'static.all_tribbles_plus_one_zero_and_goaded')
KOR_ATTACK_CAPABILITY = 'trigger.attack.optional_sacrifice_draw_klingon_warrior_pump'
KOR_ATTACK_CAPS = ('trigger.attack.optional_sacrifice_draw_klingon_warrior_pump', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_06 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    KANG_ATTACK_DEPS,
    KANG_ETB_DEPS,
    KANG_NAME,
    KES_END_STEP_DEPS,
    KES_NAME,
    KOLOTH_NAME,
    KOLOTH_STATIC_DEPS,
    KOR_ATTACK_DEPS,
    KOR_NAME,
    build_kang_etb_goad_bindings,
    evaluate_goad_attack_requirement,
    kang_goaded_attack_trigger_fires,
    koloth_tribble_static_bonus,
    resolve_kes_end_step,
    resolve_kor_attack_trigger,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (KANG_NAME, KANG_ETB_CAPABILITY, KANG_ETB_DEPS),
    (KANG_NAME, KANG_ATTACK_CAPABILITY, KANG_ATTACK_DEPS),
    (KES_NAME, KES_END_STEP_CAPABILITY, KES_END_STEP_DEPS),
    (KOLOTH_NAME, KOLOTH_STATIC_CAPABILITY, KOLOTH_STATIC_DEPS),
    (KOR_NAME, KOR_ATTACK_CAPABILITY, KOR_ATTACK_DEPS),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2", "701.15"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune/compiler/p2_wire_specs/sa_01_14.json",
                    "quorune.rules.p2_sa_06",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-06 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-06 clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_sa_06_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_06_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_06_preserves_exact_nodes_untouched"],
                "multiplayer_tests": ["test_p2_wire_sa_06_ruling_goad_multiplayer"],
                "privacy_tests": ["test_p2_wire_sa_06_all_cards_exact_with_caps"],
                "replay_tests": ["test_p2_wire_sa_06_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSa06CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_06_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-06-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS) - {KOLOTH_NAME, KANG_NAME})
        for already_exact in ALREADY_EXACT_CARDS:
            self.assertNotIn(already_exact, claimed)

    def test_p2_wire_sa_06_all_cards_exact_with_caps(self) -> None:
        expected_caps_by_node: dict[tuple[str, str], tuple[str, ...]] = {
            (KANG_NAME, "front:n1"): tuple(sorted((
                *KANG_ETB_CAPS, "combat.declaration.typed_components",
                "continuous.resolution.declaration_rule_while_source_controlled", "target.revalidate_resolution",
            ))),
            (KANG_NAME, "front:n2"): tuple(sorted((
                *KANG_ATTACK_CAPS, "counter.producer.fixed_effect",
                "counter.producer.fixed_event_trigger", "target.revalidate_resolution",
            ))),
            (KES_NAME, "front:n1"): KES_END_STEP_CAPS,
            (KOLOTH_NAME, "front:n2"): KOLOTH_STATIC_CAPS,
            (KOR_NAME, "front:n1"): KOR_ATTACK_CAPS,
        }
        for card_name in (*FAMILY_CARDS, *ALREADY_EXACT_CARDS):
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertTrue(prog.label)
                    self.assertTrue(prog.oracle_id)
                    self.assertTrue(prog.ability_id)
                    self.assertTrue(prog.active_zone)
                    self.assertTrue(prog.event)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        expected = expected_caps_by_node.get((card_name, node.node_id))
                        if expected is not None:
                            self.assertTrue(node.lowerable)
                            if card_name == KOLOTH_NAME:
                                expected = tuple(sorted(("static.all_tribbles_plus_one_zero_and_goaded",
                                                         "combat.goad.fixed_instruction",
                                                         "continuous.power_toughness.fixed_anthem",
                                                         "continuous.characteristics.fixed_public_state")))
                            if card_name == KOR_NAME:
                                from quorune.rules.tribal_sacrifice import ATTACK_DEPS
                                expected = ATTACK_DEPS
                            if card_name == KES_NAME:
                                from quorune.rules.source_time_reward import DEPS
                                expected = DEPS
                            self.assertEqual(node.capability_dependencies, expected)

    def test_p2_wire_sa_06_preserves_exact_nodes_untouched(self) -> None:
        koloth_rec = self.db.lookup(KOLOTH_NAME)
        koloth_ir = compile_oracle_card(
            koloth_rec,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        n1, n2 = koloth_ir.faces[0].nodes
        self.assertEqual(n1.template_id, "fixed-typed-effect-step-trigger-v1")
        self.assertTrue(n1.exact)
        self.assertTrue(n1.lowerable)
        self.assertEqual(n2.template_id, "continuous-subtype-goad-anthem-v1")
        self.assertTrue(n2.exact)
        self.assertTrue(n2.lowerable)

        for card_name, expected_count in (
            ("K'Vort-Class Raider", 4),
            ("Lieutenant Hikaru Sulu", 2),
        ):
            rec = self.db.lookup(card_name)
            progs = generated_programs(
                self.db,
                rec,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(len(progs), expected_count)

    def test_p2_wire_sa_06_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for res in ir_missing.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for res in ir_none.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)


from inherited_composition_fixture import InheritedNativeFixture


class AttackSacrificeSubtypeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attack sacrifice", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_one_declaration_sacrifice_draw_then_subtype_union_or_decline(self):
        from quorune.record import authoritative_state_hash

        # CR 508.3d, 118.12 and 611.2c. A two-subtype permanent gets the bonus once.
        for pay in (False, True):
            with self.subTest(pay=pay):
                game = self.session(50830601)
                source = self.add(game.engine, KOR_NAME)
                warrior = self.add(game.engine, "Goblin Piker")
                other = self.add(game.engine, "Grizzly Bears")
                price = self.add(game.engine, "Ornithopter")
                foreign = self.add(game.engine, "Coral Commando", seat="B")
                self.assert_closed(game, source)
                warrior.acquired_control_turn_count = other.acquired_control_turn_count = -1
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(warrior, "C"), (other, "D")])
                self.assertEqual(1, self.trigger_count(game, source))
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                hand = set(game.state.players["A"].zones["hand"])
                game = self.replay(game, load=True)
                for actor, ref in (("A", source.ref), ("A", foreign.ref), ("B", price.ref)):
                    before = authoritative_state_hash(game.state)
                    result = game.act("pilot:" + actor, {"action_id": "choose", "cards": [ref]})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {"action_id": "choose", "cards": [price.ref] if pay else []})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if pay else "battlefield", game.state.cards[price.object_id].zone)
                draws = set(game.state.players["A"].zones["hand"]) - hand
                self.assertEqual(int(pay), len(draws))
                for oid in draws:
                    for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                        self.assertNotIn(game.state.cards[oid].ref, json.dumps(game.packet(principal, full=True)))
                for card, base, affected in ((source, 4, True), (warrior, 2, True),
                                             (other, 2, False), (foreign, 3, False)):
                    self.assertEqual(base + (2 if affected and pay else 0),
                                     game.engine._numeric_stat(card.object_id, "power"))
                # The paid draw can leave eight cards at cleanup. Submit the required discard.
                from test_qualified_public_history import QualifiedPublicHistoryNativeTests
                QualifiedPublicHistoryNativeTests.until(
                    self, game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep",
                )
                self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
                self.replay(game)

    def test_no_other_creature_cannot_pay_and_withdrawn_price_fails_closed(self):
        game = self.session(50830602)
        source = self.add(game.engine, KOR_NAME)
        self.assert_shared_capability_required(source.oracle_id, "cost.sacrifice.another_fixed_resolution")
        source.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        hand = list(game.state.players["A"].zones["hand"])
        self.attack(game, [(source, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand, game.state.players["A"].zones["hand"])
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.replay(game)


class P2WireSa06RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_06_ruling_goad_multiplayer(self) -> None:
        # Goaded by one opponent in a 4-player game: must attack a non-goader opponent.
        req_single = evaluate_goad_attack_requirement(
            controller="p1",
            opponents=("p2", "p3", "p4"),
            goaded_by=("p2",),
            can_attack=True,
        )
        self.assertTrue(req_single.must_attack)
        self.assertEqual(req_single.preferred_opponents, ("p3", "p4"))
        self.assertFalse(req_single.any_opponent_choice)

        # Goaded by all opponents: must attack an opponent (not PW/battle), controller chooses.
        req_all = evaluate_goad_attack_requirement(
            controller="p1",
            opponents=("p2", "p3"),
            goaded_by=("p2", "p3"),
            can_attack=True,
            planeswalkers_and_battles=("pw-p2",),
        )
        self.assertTrue(req_all.must_attack)
        self.assertTrue(req_all.any_opponent_choice)
        self.assertEqual(req_all.preferred_opponents, ("p2", "p3"))

        # Attack cost required or cannot attack: goad does not force attack.
        req_cost = evaluate_goad_attack_requirement(
            controller="p1",
            opponents=("p2", "p3"),
            goaded_by=("p2",),
            can_attack=True,
            attack_cost_required=True,
        )
        self.assertFalse(req_cost.must_attack)

        req_cant = evaluate_goad_attack_requirement(
            controller="p1",
            opponents=("p2", "p3"),
            goaded_by=("p2",),
            can_attack=False,
        )
        self.assertFalse(req_cant.must_attack)

    def test_p2_wire_sa_06_ruling_kang_etb_and_attack_trigger(self) -> None:
        bindings = build_kang_etb_goad_bindings(
            source_ref="kang#1",
            controller="p1",
            target_creature_ref="opp-bear#1",
            target_controller="p2",
        )
        self.assertEqual(len(bindings), 2)
        self.assertTrue(bindings[0].is_active(source_on_battlefield=True, source_controller="p1"))
        self.assertFalse(bindings[0].is_active(source_on_battlefield=True, source_controller="p2"))
        self.assertFalse(bindings[1].is_active(source_on_battlefield=False, source_controller="p1"))

        with self.assertRaises(ValueError):
            build_kang_etb_goad_bindings(
                source_ref="kang#1",
                controller="p1",
                target_creature_ref="own-bear#1",
                target_controller="p1",
            )

        self.assertTrue(kang_goaded_attack_trigger_fires((False, True, True)))
        self.assertFalse(kang_goaded_attack_trigger_fires((False, False)))

    def test_p2_wire_sa_06_ruling_kes_end_step_and_lki(self) -> None:
        # Normal resolution: add 1 counter, draw updated count, sacrifice only at >= 9.
        r8 = resolve_kes_end_step(on_battlefield=True, current_time_counters=7)
        self.assertEqual(r8.new_time_counters, 8)
        self.assertEqual(r8.cards_drawn, 8)
        self.assertFalse(r8.sacrificed)
        self.assertFalse(r8.used_lki)

        r9 = resolve_kes_end_step(on_battlefield=True, current_time_counters=8)
        self.assertEqual(r9.new_time_counters, 9)
        self.assertEqual(r9.cards_drawn, 9)
        self.assertTrue(r9.sacrificed)

        # Ruling 2026-10-07: Kes left battlefield while trigger on stack -> use LKI, no sac.
        rlki = resolve_kes_end_step(
            on_battlefield=False,
            current_time_counters=0,
            last_known_time_counters=5,
        )
        self.assertEqual(rlki.cards_drawn, 5)
        self.assertFalse(rlki.sacrificed)
        self.assertTrue(rlki.used_lki)

    def test_p2_wire_sa_06_ruling_koloth_and_kor(self) -> None:
        # Koloth: Tribbles get +1/+0 and goaded; non-Tribbles get nothing.
        tribble = koloth_tribble_static_bonus(subtypes=("Tribble",), koloth_controller="p1")
        self.assertEqual((tribble.power_bonus, tribble.toughness_bonus), (1, 0))
        self.assertEqual(tribble.goaded_by, "p1")
        non_tribble = koloth_tribble_static_bonus(subtypes=("Warrior",), koloth_controller="p1")
        self.assertEqual((non_tribble.power_bonus, non_tribble.toughness_bonus), (0, 0))
        self.assertIsNone(non_tribble.goaded_by)

        # Kor: declining sacrifice draws 0 and pumps nothing.
        declined = resolve_kor_attack_trigger(
            source_ref="kor#1",
            sacrifice_ref=None,
            controlled_creatures={"kor#1": ("Klingon", "Warrior")},
        )
        self.assertEqual(declined.cards_drawn, 0)
        self.assertEqual(declined.pumped_refs, ())

        # Cannot sacrifice Kor himself.
        with self.assertRaises(ValueError):
            resolve_kor_attack_trigger(
                source_ref="kor#1",
                sacrifice_ref="kor#1",
                controlled_creatures={"kor#1": ("Klingon", "Warrior")},
            )

        # Sacrificing another creature draws 1 and pumps Klingons/Warriors +2/+2 once.
        pumped = resolve_kor_attack_trigger(
            source_ref="kor#1",
            sacrifice_ref="token#1",
            controlled_creatures={
                "kor#1": ("Klingon", "Warrior", "Officer"),
                "token#1": ("Soldier",),
                "ally#1": ("Human", "Warrior"),
                "bystander#1": ("Human", "Pilot"),
            },
        )
        self.assertEqual(pumped.cards_drawn, 1)
        self.assertEqual(pumped.pumped_refs, ("ally#1", "kor#1"))
        self.assertEqual((pumped.power_bonus, pumped.toughness_bonus), (2, 2))


from inherited_composition_fixture import InheritedNativeFixture as _KangFixture


class ControlledGoadTests(_KangFixture, unittest.TestCase):
    import test_qualified_public_history as _history
    until = _history.QualifiedPublicHistoryNativeTests.until

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        leader = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Paired goad", [DeckEntry(leader, 1, "commander"),
                                  DeckEntry("Plains", 30)], [leader])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_paired_goad_lifetime_and_single_counter_for_two_attackers(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.record import authoritative_state_hash
        from quorune.semantic_runtime.combat_metadata import active_goading_players
        row, = semantic_preflight(self.db, DeckDefinition(KANG_NAME, [DeckEntry(KANG_NAME, 1, "commander")],
                                                       [KANG_NAME]))["cards"]
        self.assertEqual(("fully_playable", "trusted", True),
                         (row["status"], row["trust_level"], row["source_hash_match"]))
        game = self.session(701150301)
        engine = game.engine
        source = self.add(engine, KANG_NAME, zone="hand", ref="captain")
        first = self.add(engine, "Grizzly Bears", seat="B", ref="first")
        other = self.add(engine, "Memnite", seat="B", ref="second")
        mass = self.add(engine, "Disrupt Decorum", zone="hand", ref="goad-others")
        hidden = self.add(engine, "Lightning Bolt", seat="C", zone="hand", ref="unseen")
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 8})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [source.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [first.ref])
        self.assertIsNone(self.resolve(game))
        def goaders(card):
            return active_goading_players(engine, game.state.cards[card.object_id])
        self.assertEqual([("A",), ("A",), ()], [goaders(c) for c in (source, first, other)])
        self.cast(game, "A", mass)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A",), goaders(other))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("spectator", full=True)))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "attack", "attackers": {
            first.ref: "A", other.ref: "D"}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", {"action_id": "attack", "attackers": {first.ref: "C", other.ref: "D"}})
        self.assertTrue(result.ok, result.summary)
        self.target(game, "A", [source.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[source.object_id].counters.get("+1/+1"))
        self.replay(game, load=True)
        engine.move_card(source.object_id, "graveyard", reason="Controlled source departed")
        self.assertFalse(goaders(first))
        self.assertEqual(("A",), goaders(other))

    def test_control_change_ends_both_designations_permanently(self):
        from quorune.semantic_runtime.combat_metadata import active_goading_players
        game = self.session(701150302)
        engine = game.engine
        captain = self.add(engine, KANG_NAME, zone="hand", ref="captain")
        target = self.add(engine, "Grizzly Bears", seat="B", ref="bear")
        steal = self.add(engine, "Act of Treason", zone="hand", seat="B", ref="theft")
        for i in range(3):
            self.add(engine, "Mountain", seat="B", ref="mana-" + str(i))
        self.prepare(game, mana={"R": 4})
        self.checkpoint(game)
        self.cast(game, "A", captain)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.target(game, "A", [target.ref])
        self.assertIsNone(self.resolve(game))
        def designations():
            return [active_goading_players(engine, game.state.cards[c.object_id]) for c in (captain, target)]
        self.assertEqual([("A",), ("A",)], designations())
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.cast(game, "B", steal, [captain.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[captain.object_id].controller)
        self.assertEqual([(), ()], designations())
        self.until(game, lambda s: s.state.active_player == "C")
        self.assertEqual("A", game.state.cards[captain.object_id].controller)
        self.assertEqual([(), ()], designations())
        self.replay(game)


if __name__ == "__main__":
    unittest.main()
