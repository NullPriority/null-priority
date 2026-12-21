from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b39 handlers to p2_wire_specs/sb_2.json.
OONA_CAPABILITY = 'activation.x_hybrid.choose_color_exile_top_faerie_tokens'
OONA_CAPS = ('activation.mana_cost.announced_x', 'activation.x_hybrid.choose_color_exile_top_faerie_tokens', 'token.creation.fixed_definition', 'zone.change.destination_replacement')
OROS_CAPABILITY = 'trigger.combat_damage.optional_pay_nonwhite_creature_sweep'
OROS_CAPS = ('trigger.combat_damage.optional_pay_nonwhite_creature_sweep', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
PARAPET_THRASHER_CAPABILITY = 'trigger.combat_damage.dragon_modal_once_per_turn_three_modes'
PARAPET_THRASHER_CAPS = ('permanent.destroy.effect', 'trigger.combat_damage.dragon_modal_once_per_turn_three_modes', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.change.destination_replacement')
PARTING_THOUGHTS_CAPABILITY = 'spell.destroy_creature.draw_and_lose_life_per_counter'
PARTING_THOUGHTS_CAPS = ('library.draw.current_turn_settlement', 'life.change.effect', 'permanent.destroy.effect', 'spell.destroy_creature.draw_and_lose_life_per_counter')
PRAETORS_COUNSEL_CAPABILITY = 'spell.return_all_graveyard.exile_self_no_max_hand_size'
PRAETORS_COUNSEL_CAPS = ('hand.cleanup.no_maximum_for_game', 'spell.return_all_graveyard.exile_self_no_max_hand_size', 'zone.change.destination_replacement', 'zone.return.own_graveyard_choice')
PREDATORS_HOUR_CAPABILITY = 'spell.grant_menace_and_face_down_impulse_any_color_eot'
PREDATORS_HOUR_CAPS = ('combat.block.menace', 'spell.grant_menace_and_face_down_impulse_any_color_eot', 'trigger.placement.apnap', 'zone.change.destination_replacement')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b39 import (
    FAMILY_CARDS,
    HandSizeModifier,
    ParapetThrasherTurnState,
    apply_predators_hour_grant,
    can_play_predators_hour_exiled_card,
    compute_effective_max_hand_size,
    oros_trigger_fires,
    parapet_thrasher_trigger_batches,
    parting_thoughts_counter_count,
    predators_hour_public_view,
    resolve_oona_ability,
    resolve_oros_trigger,
    resolve_parapet_thrasher_trigger,
    resolve_parting_thoughts,
    resolve_patron_nezumi_triggers,
    resolve_praetors_counsel,
    resolve_predators_hour_combat_damage,
    validate_oona_activation,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Oona, Queen of the Fae",
        OONA_CAPABILITY,
        tuple(c for c in OONA_CAPS if c != OONA_CAPABILITY),
    ),
    (
        "Oros, the Avenger",
        OROS_CAPABILITY,
        tuple(c for c in OROS_CAPS if c != OROS_CAPABILITY),
    ),
    (
        "Parapet Thrasher",
        PARAPET_THRASHER_CAPABILITY,
        tuple(c for c in PARAPET_THRASHER_CAPS if c != PARAPET_THRASHER_CAPABILITY),
    ),
    (
        "Parting Thoughts",
        PARTING_THOUGHTS_CAPABILITY,
        tuple(c for c in PARTING_THOUGHTS_CAPS if c != PARTING_THOUGHTS_CAPABILITY),
    ),
    (
        "Praetor's Counsel",
        PRAETORS_COUNSEL_CAPABILITY,
        tuple(c for c in PRAETORS_COUNSEL_CAPS if c != PRAETORS_COUNSEL_CAPABILITY),
    ),
    (
        "Predators' Hour",
        PREDATORS_HOUR_CAPABILITY,
        tuple(c for c in PREDATORS_HOUR_CAPS if c != PREDATORS_HOUR_CAPABILITY),
    ),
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
                "official_rules": ["603.2", "608.2"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b39",
                    "quorune.rules.p2_b39",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b39 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b39 clause"],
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
                "positive_tests": ["test_p2_wire_b39_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b39_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_b39_preserves_exact_nodes_and_marks_wired_non_lowerable"],
                "multiplayer_tests": ["test_p2_wire_b39_ruling_parapet_thrasher_three_modes_and_timing"],
                "privacy_tests": ["test_p2_wire_b39_ruling_predators_hour_privacy_and_timing"],
                "replay_tests": ["test_p2_wire_b39_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b39.",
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
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class DragonCombatModesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Combat modes", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_parapet_thrasher_production_preflight(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        row, = semantic_preflight(self.db, DeckDefinition("Dragons", [DeckEntry("Parapet Thrasher")], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])

    def test_parapet_thrasher_uses_only_opposing_damage_occurrences(self):
        from types import SimpleNamespace
        from quorune.rules.controlled_subtype_damage_batch import COMBAT_EVENT, _current_grouped_damage_contexts

        game = self.session(70302051)
        self.add(game.engine, "Parapet Thrasher")
        game.state.config.format_name = "two_headed_giant"
        game.state.config.giant_teams = dict(zip("ABCD", "xxyy"))
        hits = [SimpleNamespace(
            target=seat, combat=True, was_dealt=True, target_kind="player", source_zone="battlefield",
            source_controller="A", source_subtypes=("dragon",), dealt_amount=3,
        ) for seat in "BCD"]
        contexts = _current_grouped_damage_contexts(
            game.engine, SimpleNamespace(events=hits, event_batch_id="combat"), game.engine.semantics, COMBAT_EVENT,
        )
        self.assertEqual({"B": False, "C": True, "D": True},
                         {row["target"]: row["target_is_opponent"] for row in contexts})

    def test_parapet_thrasher_double_strike_removes_fourth_trigger(self):
        game = self.session(70302052)
        source = self.add(game.engine, "Parapet Thrasher")
        artifacts, attackers = {}, []
        for seat in "BCD":
            artifacts[seat] = self.add(game.engine, "Sol Ring", seat=seat, ref="ring-" + seat)
            dragon = self.add(game.engine, "Shivan Dragon", ref="dragon-" + seat)
            dragon.acquired_control_turn_count = -1
            if seat == "B":
                dragon.temporary_keywords.append("Double strike")
            attackers.append((dragon, seat))
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, attackers)
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        # First strike produces one trigger. Regular damage produces three more.
        result = game.act("pilot:A", {"action_id": "choose", "modes": ["mode_3"], "targets": []})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        for mode in ("mode_1", "mode_2"):
            ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
            self.assertNotIn("mode_3", ctx["target_schema"]["legal_modes"])
            trigger = next(item for item in game.state.stack if item.ref == ctx["stack"])
            targets = [artifacts[trigger.context["target"]].ref] if mode == "mode_1" else []
            result = game.act("pilot:A", {"action_id": "choose", "modes": [mode], "targets": targets})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, self.trigger_count(game, source))
        removed, = (event for event in game.state.events if event.code == "stack.trigger.removed")
        self.assertIn("no_unused_modes", removed.details.values())
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_parapet_thrasher_three_opponents_grouped_hits_and_public_modes(self):
        from quorune.record import authoritative_state_hash

        game = self.session(70302050)
        source = self.add(game.engine, "Parapet Thrasher")
        self.assert_closed(game, source)
        artifacts = {seat: self.add(game.engine, "Sol Ring", seat=seat, ref="ring-" + seat) for seat in "ABCD"}
        private = self.add(game.engine, "Island", seat="C", zone="hand", ref="private-island")
        attackers = []
        for index, seat in enumerate("BBCD"):
            card = self.add(game.engine, "Shivan Dragon", ref=f"dragon-{index}")
            card.acquired_control_turn_count = -1
            attackers.append((card, seat))
        self.prepare(game)
        self.checkpoint(game)
        exile_id = game.state.players["A"].zones["library"][-1]
        self.attack(game, attackers)
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        chosen = {}
        for index, mode in enumerate(("mode_1", "mode_2", "mode_3")):
            packet = game.packet("pilot:A", full=True)
            self.assertNotIn(private.ref, json.dumps(packet))
            ctx = packet["decision"]["ctx"]
            item = next(row for row in game.state.stack if row.ref == ctx["stack"])
            opponent = item.context["target"]
            self.assertNotIn(opponent, chosen.values())
            self.assertEqual(10 if opponent == "B" else 5, item.context["amount"])
            self.assertEqual(["mode_1", "mode_2", "mode_3"][index:], ctx["target_schema"]["legal_modes"])
            targets = [artifacts[opponent].ref] if mode == "mode_1" else []
            command = {"action_id": "choose", "modes": [mode], "targets": targets}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:B", command).ok)
            self.assertFalse(game.act("pilot:A", {**command, "modes": ["mode_1"], "targets": [artifacts["A"].ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            result = game.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            chosen[mode] = opponent
        self.assertEqual(3, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        for seat in "BCD":
            self.assertEqual("graveyard" if seat == chosen["mode_1"] else "battlefield",
                             game.state.cards[artifacts[seat].object_id].zone)
            self.assertEqual(40 - (10 if seat == "B" else 5) - (0 if seat == chosen["mode_2"] else 4),
                             game.state.players[seat].life)
        land = game.state.cards[exile_id]
        self.assertEqual("exile", land.zone)
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "play-land:" + land.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": "play-land:" + land.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("battlefield", game.state.cards[exile_id].zone)
        self.replay(game, load=True)


class P2WireB39CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b39_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b39"
            for name in handler.face_names
        }
        self.assertEqual(
            claimed,
            {
                "Oona, Queen of the Fae",
                "Oros, the Avenger",
                "Parapet Thrasher",
                "Parting Thoughts",
                "Praetor's Counsel",
                "Predators' Hour",
            },
        )

    def test_p2_wire_b39_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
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
                    self.assertTrue(prog.oracle_id)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_b39_preserves_exact_nodes_and_marks_wired_non_lowerable(self) -> None:
        patron_ir = compile_oracle_card(
            self.db.lookup("Patron of the Nezumi"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(patron_ir.status, "exact")
        self.assertEqual(patron_ir.faces[0].nodes[0].template_id, "creature-subtype-offering-v1")
        self.assertTrue(patron_ir.faces[0].nodes[0].lowerable)
        self.assertEqual(patron_ir.faces[0].nodes[1].template_id, "fixed-typed-effect-public-zone-trigger-v1")
        self.assertTrue(patron_ir.faces[0].nodes[1].lowerable)

        for card_name in ("Oona, Queen of the Fae", "Oros, the Avenger", "Parapet Thrasher"):
            with self.subTest(card=card_name):
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                flying_node = ir.faces[0].nodes[0]
                self.assertEqual(flying_node.template_id, "printed-keyword-list-v1")
                self.assertTrue(flying_node.exact)
                self.assertTrue(flying_node.lowerable)

        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name):
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                wired_nodes = [n for n in ir.faces[0].nodes if cap_id in n.capability_dependencies]
                self.assertTrue(wired_nodes)
                for node in wired_nodes:
                    self.assertTrue(node.exact)
                    self.assertEqual(cap_id == PARAPET_THRASHER_CAPABILITY, node.lowerable)

    def test_p2_wire_b39_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            record = self.db.lookup(card_name)
            with self.subTest(card=card_name, mode="without_cap"):
                reg_without = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_without,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                all_blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", all_blockers)

            with self.subTest(card=card_name, mode="none_registry"):
                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                self.assertTrue(ir_none.material_residuals)
                none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireB39RulingsTests(unittest.TestCase):
    def test_p2_wire_b39_ruling_oona_resolution_color_and_controller(self) -> None:
        ok, err = validate_oona_activation("p1", "p2", ("p1", "p2", "p3"), 3)
        self.assertTrue(ok)
        self.assertIsNone(err)
        ok_res, status, result = resolve_oona_ability(
            "oona-1",
            "p1",
            "p2",
            3,
            (
                {"id": "c1", "colors": ("U", "B")},
                {"id": "c2", "colors": ("R",)},
                {"id": "c3", "colors": ("B",)},
            ),
            "B",
        )
        self.assertTrue(ok_res)
        self.assertEqual(status, "resolved")
        self.assertEqual(result["matching_count"], 2)
        self.assertTrue(all(tok["controller"] == "p1" for tok in result["tokens_created"]))

    def test_p2_wire_b39_ruling_oros_nonwhite_sweep(self) -> None:
        self.assertTrue(oros_trigger_fires({"is_combat_damage": True, "target_type": "player", "amount": 6}))
        result = resolve_oros_trigger(
            "oros-1",
            "p1",
            (
                {"id": "oros", "colors": ("R", "W", "B")},
                {"id": "goblin", "colors": ("R",)},
                {"id": "knight", "colors": ("W",)},
            ),
            paid_cost=True,
        )
        self.assertEqual(result["status"], "resolved")
        self.assertEqual([e["target_id"] for e in result["damage_events"]], ["goblin"])

    def test_p2_wire_b39_ruling_parapet_thrasher_three_modes_and_timing(self) -> None:
        batches = parapet_thrasher_trigger_batches(
            (
                {"is_combat_damage": True, "amount": 4, "source_controller": "p1", "source_subtypes": ("Dragon",), "target_player": "p2"},
                {"is_combat_damage": True, "amount": 3, "source_controller": "p1", "source_subtypes": ("Dragon",), "target_player": "p2"},
                {"is_combat_damage": True, "amount": 5, "source_controller": "p1", "source_subtypes": ("Dragon",), "target_player": "p3"},
            ),
            "p1",
            ("p1", "p2", "p3", "p4"),
        )
        self.assertEqual(batches, ("p2", "p3"))
        state = ParapetThrasherTurnState(source_ref="pt-1", controller="p1", turn_number=4)
        state, status1, _ = resolve_parapet_thrasher_trigger(
            state,
            damaged_opponent="p2",
            seats=("p1", "p2", "p3", "p4"),
            chosen_mode="destroy_artifact",
            target_artifact={"id": "a1", "is_artifact": True, "controller": "p2"},
        )
        self.assertEqual(status1, "resolved")
        state, status2, dmg = resolve_parapet_thrasher_trigger(
            state,
            damaged_opponent="p2",
            seats=("p1", "p2", "p3", "p4"),
            chosen_mode="damage_other_opponents",
        )
        self.assertEqual(status2, "resolved")
        self.assertEqual([e["target_player"] for e in dmg["damage_events"]], ["p3", "p4"])
        state, status3, imp = resolve_parapet_thrasher_trigger(
            state,
            damaged_opponent="p2",
            seats=("p1", "p2", "p3", "p4"),
            chosen_mode="impulse_exile",
            controller_library=({"id": "top-1"},),
        )
        self.assertEqual(status3, "resolved")
        self.assertTrue(imp["play_grant"]["respects_timing_rules"])
        self.assertTrue(imp["play_grant"]["pays_all_costs"])
        _, status4, fourth = resolve_parapet_thrasher_trigger(
            state,
            damaged_opponent="p2",
            seats=("p1", "p2", "p3", "p4"),
            chosen_mode="impulse_exile",
        )
        self.assertEqual(status4, "no_modes_available")
        self.assertTrue(fourth["removed_from_stack"])

    def test_p2_wire_b39_ruling_parting_thoughts_sba_counter_cancel(self) -> None:
        self.assertEqual(parting_thoughts_counter_count({"counters": {"+1/+1": 3, "-1/-1": 2, "shield": 1}}), 2)
        ok, status, res = resolve_parting_thoughts(
            "pt-spell",
            "p1",
            {"id": "c1", "is_creature": True, "controller": "p2", "counters": {"+1/+1": 2, "-1/-1": 2}},
        )
        self.assertTrue(ok)
        self.assertEqual(status, "resolved")
        self.assertEqual(res["draw_cards"], 0)
        self.assertEqual(res["lose_life"], 0)

    def test_p2_wire_b39_ruling_patron_simultaneous_death_batch(self) -> None:
        res = resolve_patron_nezumi_triggers(
            "p1",
            (
                {"id": "patron", "from_zone": "battlefield", "to_zone": "graveyard", "is_permanent": True, "owner": "p1"},
                {"id": "bear", "from_zone": "battlefield", "to_zone": "graveyard", "is_permanent": True, "owner": "p2"},
                {"id": "elf", "from_zone": "battlefield", "to_zone": "graveyard", "is_permanent": True, "owner": "p3"},
            ),
            source_id="patron",
        )
        self.assertTrue(res["patron_died_in_batch"])
        self.assertEqual(res["trigger_count"], 2)
        self.assertEqual(res["life_loss_by_opponent"], {"p2": 1, "p3": 1})

    def test_p2_wire_b39_ruling_praetors_counsel_timestamp_order(self) -> None:
        counsel = resolve_praetors_counsel("pc-1", "p1", ({"id": "g1"},), ({"id": "h1"},), timestamp=2)
        self.assertTrue(counsel["exiled_self"])
        null_profusion_before = HandSizeModifier("np-1", "set", 2, timestamp=1)
        delta_after = HandSizeModifier("d-1", "delta", -1, timestamp=3)
        self.assertIsNone(compute_effective_max_hand_size((null_profusion_before, counsel["hand_size_modifier"], delta_after)))
        null_profusion_after = HandSizeModifier("np-2", "set", 2, timestamp=4)
        self.assertEqual(compute_effective_max_hand_size((counsel["hand_size_modifier"], null_profusion_after)), 2)

    def test_p2_wire_b39_ruling_predators_hour_privacy_and_timing(self) -> None:
        grant = apply_predators_hour_grant("ph-1", "p1", ({"id": "c1", "controller": "p1"},), turn_number=3)
        exiled, _ = resolve_predators_hour_combat_damage(grant, "c1", "p2", ({"id": "land-1"},))
        assert exiled is not None
        opp_view = predators_hour_public_view(exiled, "p2", {"name": "Mountain"})
        self.assertIsNone(opp_view["card_id"])
        self.assertFalse(opp_view["visible_to_viewer"])
        ctrl_view = predators_hour_public_view(exiled, "p1", {"name": "Mountain"})
        self.assertEqual(ctrl_view["card_id"], "land-1")
        self.assertTrue(ctrl_view["visible_to_viewer"])
        ok, err = can_play_predators_hour_exiled_card(
            exiled, "p1", is_land=True, is_active_player=True, is_main_phase=True, stack_empty=True, land_plays_remaining=0
        )
        self.assertFalse(ok)
        self.assertEqual(err, "no_land_plays_remaining")


if __name__ == "__main__":
    unittest.main()
