"""Tests for ``sa-13`` Commander precon batch wiring and rulings."""

from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
CAPABILITY_SCRAPSHOOTER = 'trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment'
CAPABILITY_SERRA_AVENGER = 'casting.prohibition.own_first_three_turns'
CAPABILITY_TANGLEWEAVE_ARMOR = 'quantity_expression.owned_commander_mana_value'
CAPABILITY_UNDEAD_BUTLER = 'trigger.dies.optional_exile_self_reflexive_return_creature'
CAPABILITY_WOJEK_INVESTIGATOR = 'trigger.upkeep.investigate_per_opponent_larger_hand'
SCRAPSHOOTER_DEPS = ('trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment', 'casting.additional_cost.gift_card_spell', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap', 'permanent.destroy.effect', 'target.revalidate_resolution', 'target.permanent.characteristic_predicate')
SERRA_AVENGER_DEPS = (CAPABILITY_SERRA_AVENGER, 'casting.restriction.self_fixed_public_condition', 'continuous.characteristics.fixed_public_state')
TANGLEWEAVE_ARMOR_DEPS = ('continuous.attached.fixed_characteristics', CAPABILITY_TANGLEWEAVE_ARMOR)
UNDEAD_BUTLER_DEPS = ('trigger.dies.optional_exile_self_reflexive_return_creature', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
WOJEK_INVESTIGATOR_DEPS = ('condition.player.opponent_greater_metric', 'keyword_action.investigate.fixed', 'token.creation.fixed_definition', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', CAPABILITY_WOJEK_INVESTIGATOR)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_13 import (
    CLUE_TOKEN_SPEC,
    CommanderSnapshot,
    GraveyardCardSnapshot,
    ScrapshooterTargetCandidate,
    greatest_commander_mana_value,
    resolve_scrapshooter_etb,
    resolve_undead_butler_dies,
    resolve_wojek_investigator_upkeep,
    sa_13_state_digest,
    scrapshooter_legal_targets,
    scrapshooter_trigger_should_fire,
    serra_avenger_cast_allowed,
    tangleweave_armor_bonus,
    undead_butler_reflexive_targets,
    wojek_investigator_clue_count,
)
from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from native_database_fixture import native_database_teardown

PROFILE = "commander_duel"
PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_TEST_CARDS_DB",
        resolve_pinned_card_db(),
    )
)


def _registry_raw(base: CapabilityRegistry) -> dict[str, object]:
    reg_path = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
    return read_capability_registry_document(reg_path)


def _registry_without(base: CapabilityRegistry, cap_id: str) -> CapabilityRegistry:
    raw = _registry_raw(base)
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [c for c in caps if c.get("id") != cap_id]
        entries = raw["capabilities"]
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep != cap_id]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir: object) -> set[str]:
    return {
        blocker
        for residual in ir.material_residuals  # type: ignore[attr-defined]
        for blocker in residual.blockers
    }


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    conn = sqlite3.connect(PINNED_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY id",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


class AngelTimingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Angels", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 99),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_own_turn_count_restriction_survives_flash_and_allows_opponent_turns(self):
        for active, count, flash, allowed in (
            ("A", 1, False, False), ("A", 2, False, False), ("A", 3, True, False),
            ("A", 4, False, True), ("B", 1, True, True), ("B", 1, False, False),
        ):
            with self.subTest(active=active, count=count, flash=flash):
                game = self.session(122140 + count)
                game.state.config.semantic_policy = "trusted_only"
                avenger = self.add(game.engine, "Serra Avenger", zone="hand", ref="avenger")
                self.assert_closed(game, avenger)
                if flash:
                    self.add(game.engine, "Vedalken Orrery", ref="orrery")
                game.state.players["A"].turns_begun = count
                scenario.prepare_checkpoint(self, game, actor="A", active=active, mana={"W": 2})
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                command = {"action_id": "cast:avenger", "pay": "auto"}
                self.assertEqual(allowed, any(r["id"] == command["action_id"] for r in actions))
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", command)
                self.assertEqual(allowed, result.ok, result.summary)
                if not allowed:
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    continue
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[avenger.object_id].zone)
                self.assertTrue({"flying", "vigilance"} <= game.engine._combat_keywords(avenger))
                self.replay(game)

    def test_both_angels_attack_with_vigilance_and_evade_a_ground_blocker(self):
        game = self.session(122155)
        avenger = self.add(game.engine, "Serra Avenger", ref="avenger")
        investigator = self.add(game.engine, "Wojek Investigator", ref="investigator")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="ground")
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(avenger, "B"), (investigator, "B")])
        for angel in (avenger, investigator):
            self.assertFalse(angel.tapped)
            self.assertIn("flying", game.engine._combat_keywords(angel))
        self.until(game, lambda s: s.state.step == "combat_damage")
        self.assertEqual(35, game.state.players["B"].life)
        self.replay(game)

    def test_first_turn_descriptor_rejects_wrong_versions_and_extra_fields(self):
        from quorune.cast_timing import AfterFirstThreeOwnTurns
        window = AfterFirstThreeOwnTurns()
        for change in ({"schema_version": True}, {"maximum": 4}, {"kind": "controller_combat_window"}):
            with self.assertRaises(ValueError):
                window.from_dict({**window.to_dict(), **change})

    def test_investigator_counts_only_strictly_larger_hands_at_resolution(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                game = self.session(122150 + remove)
                game.state.config.semantic_policy = "trusted_only"
                angel = self.add(game.engine, "Wojek Investigator", ref="angel")
                self.assert_closed(game, angel)
                self.assertTrue({"flying", "vigilance"} <= game.engine._combat_keywords(angel))
                for seat, count in (("A", 5), ("D", 4)):
                    player = game.state.players[seat]
                    while len(player.zones["hand"]) > count:
                        game.engine.move_card(player.zones["hand"][-1], "library", reason="fixture opening hand")
                self.add(game.engine, "Plains", seat="B", zone="hand", ref="secret-b")
                self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="removal")
                self.add(game.engine, "Island", seat="C", ref="blue")
                self.add(game.engine, "Plains", ref="payment-one")
                self.add(game.engine, "Plains", ref="payment-two")
                scenario.prepare_checkpoint(self, game)
                # Each other player takes a real turn. No opponent upkeep triggers this ability.
                for _ in range(9):
                    self.until(game, lambda s: s.state.step == "upkeep" or
                               s.state.pending_decision.kind == "cleanup.discard")
                    if game.state.step == "upkeep":
                        if game.state.active_player == "A":
                            break
                        self.assertFalse(game.state.stack)
                        self.until(game, lambda s: s.state.step != "upkeep")
                    else:
                        actor, = game.pending_principals()
                        context = game.packet(actor, full=True)["decision"]["ctx"]
                        cards = [c["id"] for c in context["hand"] if c["id"] not in ("removal", "secret-b")]
                        result = game.act(actor, {"action_id": "discard", "cards": cards[:context["count"]]})
                        self.assertTrue(result.ok, result.summary)
                self.assertEqual(("A", "upkeep"), (game.state.active_player, game.state.step))
                self.assertEqual(1, len(game.state.stack))
                if remove:
                    self.priority(game, "C")
                    legal = game.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
                    mana = next(x for x in legal if x.get("source") == "blue" and x.get("mana_ability"))
                    self.assertTrue(game.act("pilot:C", {"action_id": mana["id"], "mana_output": {"U": 1}}).ok)
                    result = game.act("pilot:C", {"action_id": "cast:removal", "targets": ["angel"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                clues = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
                self.assertEqual(1 if remove else 2, len(clues))
                for clue in clues:
                    self.assertEqual("A", clue.controller)
                    self.assertIn("Clue", game.engine._effective_card_data(clue)["type_line"])
                self.assertNotIn("secret-b", json.dumps(game.packet("pilot:A", full=True)))
                self.priority(game, "A")
                for ref in ("payment-one", "payment-two"):
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    land = next(r for r in actions if r.get("source") == ref and r.get("mana_ability"))
                    paid = game.act("pilot:A", {"action_id": land["id"], "mana_output": {"W": 1}})
                    self.assertTrue(paid.ok, paid.summary)
                clue = clues[0]
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(r for r in actions if r["id"].startswith("activate:" + clue.ref + ":"))
                command = {"action_id": action["id"], "pay": "auto"}
                top = game.state.players["A"].zones["library"][-1]
                paid = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertNotIn(clue.object_id, game.state.players["A"].zones["battlefield"])
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertIsNone(self.resolve(game))
                self.assertIn(top, game.state.players["A"].zones["hand"])
                for seat in "BCD":
                    self.assertNotIn(game.state.cards[top].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.replay(game)


class P2WireSa13Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        base = load_default_capability_registry()
        cls.base_registry = base
        cls.reg_with_caps = base

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _assert_card_exact_and_fail_closed(
        self,
        *,
        name: str,
        cap_id: str,
        deps: tuple[str, ...],
        expected_node_count: int,
        kept_exact_indices: tuple[tuple[int, str], ...],
        wired_indices: tuple[int, ...],
        expected_program_count: int,
    ) -> None:
        rec = self.db.lookup(name, fuzzy=False)
        self.assertIsNotNone(rec, name)

        ir = compile_oracle_card(
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, f"{name} residuals={ir.material_residuals!r}")
        self.assertEqual((), ir.material_residuals)
        self.assertTrue(ir.faces[0].exact)
        self.assertEqual(expected_node_count, len(ir.faces[0].nodes))

        for idx, template_id in kept_exact_indices:
            self.assertTrue(ir.faces[0].nodes[idx].exact)
            self.assertEqual(template_id, ir.faces[0].nodes[idx].template_id)

        for idx in wired_indices:
            node = ir.faces[0].nodes[idx]
            self.assertTrue(node.exact)
            self.assertEqual(name in {"Serra Avenger", "Wojek Investigator", "Scrapshooter", "Tangleweave Armor"}, node.lowerable)
            self.assertEqual(tuple(sorted(deps)), node.capability_dependencies)
            self.assertEqual(PROFILE, node.capability_profile)
            self.assertTrue(node.capability_closure)

        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual(expected_program_count, len(programs))
        if name == "Tangleweave Armor":
            catalog, = (p for p in programs if p.ability_id == "ability:catalog:front:ab3")
            equip, = catalog.handlers
            self.assertEqual("activation.catalog.pinned.v1", equip["handler_id"])
            self.assertEqual("builtin:equip", equip["ability"]["builtin_semantic_key"])
            self.assertEqual("Equip {4}", equip["ability"]["oracle_line"])
        for prog in programs:
            self.assertEqual(rec.oracle_id, prog.oracle_id)
            self.assertTrue(prog.key)

        reg_without = _registry_without(self.base_registry, cap_id)
        ir_stripped = compile_oracle_card(
            rec,
            capability_registry=reg_without,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_stripped.status)
        self.assertTrue(ir_stripped.material_residuals)
        self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_stripped))

        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_none.status)
        self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_sa_13_scrapshooter_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Scrapshooter",
            cap_id=CAPABILITY_SCRAPSHOOTER,
            deps=SCRAPSHOOTER_DEPS,
            expected_node_count=3,
            kept_exact_indices=(
                (0, "gift-permanent-etb-conditional-v1"),
                (1, "printed-keyword-list-v1"),
            ),
            wired_indices=(2,),
            expected_program_count=3,
        )

    def test_p2_wire_sa_13_serra_avenger_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Serra Avenger",
            cap_id=CAPABILITY_SERRA_AVENGER,
            deps=SERRA_AVENGER_DEPS,
            expected_node_count=2,
            kept_exact_indices=((1, "printed-keyword-list-v1"),),
            wired_indices=(0,),
            expected_program_count=2,
        )

    def test_p2_wire_sa_13_tangleweave_armor_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Tangleweave Armor",
            cap_id=CAPABILITY_TANGLEWEAVE_ARMOR,
            deps=TANGLEWEAVE_ARMOR_DEPS,
            expected_node_count=3,
            kept_exact_indices=(
                (0, "create-attached-equipment-token-v2"),
                (2, "printed-keyword-list-v1"),
            ),
            wired_indices=(1,),
            expected_program_count=4,
        )

    def test_p2_wire_sa_13_the_elder_dragon_war_already_exact(self) -> None:
        rec = self.db.lookup("The Elder Dragon War", fuzzy=False)
        self.assertIsNotNone(rec)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status)
        self.assertEqual((), ir.material_residuals)
        self.assertEqual(4, len(ir.faces[0].nodes))
        self.assertEqual("read-ahead-saga-entry-choice-v1", ir.faces[0].nodes[0].template_id)

    def test_p2_wire_sa_13_undead_butler_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Undead Butler",
            cap_id=CAPABILITY_UNDEAD_BUTLER,
            deps=UNDEAD_BUTLER_DEPS,
            expected_node_count=2,
            kept_exact_indices=((0, "mill-fixed-controller-v1"),),
            wired_indices=(1,),
            expected_program_count=1,
        )

    def test_p2_wire_sa_13_wojek_investigator_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Wojek Investigator",
            cap_id=CAPABILITY_WOJEK_INVESTIGATOR,
            deps=WOJEK_INVESTIGATOR_DEPS,
            expected_node_count=2,
            kept_exact_indices=((0, "printed-keyword-list-v1"),),
            wired_indices=(1,),
            expected_program_count=2,
        )

    def test_p2_wire_sa_13_scrapshooter_rulings(self) -> None:
        rec = self.db.lookup("Scrapshooter", fuzzy=False)
        self.assertEqual(8, len(_fetch_rulings(rec.oracle_id)))
        perms = (
            ScrapshooterTargetCandidate("own-art", "p1", ("Artifact",)),
            ScrapshooterTargetCandidate("opp-art", "p2", ("Artifact",)),
            ScrapshooterTargetCandidate("opp-enc", "p2", ("Enchantment",)),
            ScrapshooterTargetCandidate("opp-cre", "p2", ("Creature",)),
            ScrapshooterTargetCandidate("opp-ind", "p2", ("Artifact",), indestructible=True),
        )
        self.assertFalse(scrapshooter_trigger_should_fire(gift_promised=False))
        self.assertFalse(scrapshooter_trigger_should_fire(gift_promised=True, is_copy_of_permanent=True))
        self.assertEqual(
            ("opp-art", "opp-enc", "opp-ind"),
            scrapshooter_legal_targets(controller="p1", permanents=perms),
        )
        self.assertEqual(
            {"fired": True, "destroyed": "opp-art", "reason": "destroyed"},
            resolve_scrapshooter_etb(controller="p1", gift_promised=True, target_id="opp-art", permanents=perms),
        )
        self.assertEqual(
            {"fired": True, "destroyed": None, "reason": "indestructible"},
            resolve_scrapshooter_etb(controller="p1", gift_promised=True, target_id="opp-ind", permanents=perms),
        )
        self.assertEqual(
            {"fired": False, "destroyed": None, "reason": "gift_not_promised"},
            resolve_scrapshooter_etb(controller="p1", gift_promised=False, target_id="opp-art", permanents=perms),
        )

    def test_p2_wire_sa_13_serra_avenger_rulings(self) -> None:
        rec = self.db.lookup("Serra Avenger", fuzzy=False)
        self.assertEqual(3, len(_fetch_rulings(rec.oracle_id)))
        for turn in (1, 2, 3):
            self.assertFalse(
                serra_avenger_cast_allowed(
                    caster="p1",
                    active_player="p1",
                    turns_taken_by_caster=turn,
                    has_flash_or_instant_speed=True,
                )
            )
        # Turn 4 (including via extra turn) is allowed.
        self.assertTrue(
            serra_avenger_cast_allowed(caster="p1", active_player="p1", turns_taken_by_caster=4)
        )
        # Another player's 1st/2nd/3rd turn is allowed if instant-speed permission exists.
        self.assertTrue(
            serra_avenger_cast_allowed(
                caster="p1",
                active_player="p2",
                turns_taken_by_caster=1,
                has_flash_or_instant_speed=True,
            )
        )
        self.assertFalse(
            serra_avenger_cast_allowed(
                caster="p1",
                active_player="p2",
                turns_taken_by_caster=1,
                has_flash_or_instant_speed=False,
            )
        )

    def test_p2_wire_sa_13_tangleweave_armor_rulings(self) -> None:
        rec = self.db.lookup("Tangleweave Armor", fuzzy=False)
        self.assertEqual(5, len(_fetch_rulings(rec.oracle_id)))
        commanders = (
            CommanderSnapshot("c1", "p1", "command", 3),
            CommanderSnapshot("c2", "p1", "graveyard", 6),
            CommanderSnapshot("opp", "p2", "battlefield", 10),
        )
        self.assertEqual(6, greatest_commander_mana_value(controller="p1", commanders=commanders))
        self.assertEqual((6, 6), tangleweave_armor_bonus(controller="p1", commanders=commanders))
        self.assertEqual((0, 0), tangleweave_armor_bonus(controller="p3", commanders=commanders))

    def test_p2_wire_sa_13_undead_butler_reflexive_rulings(self) -> None:
        gy = (
            GraveyardCardSnapshot("self", "p1", ("Creature", "Zombie")),
            GraveyardCardSnapshot("ally", "p1", ("Creature", "Skeleton")),
            GraveyardCardSnapshot("spell", "p1", ("Sorcery",)),
            GraveyardCardSnapshot("opp", "p2", ("Creature",)),
        )
        self.assertEqual(
            (),
            undead_butler_reflexive_targets(
                controller="p1", self_object_id="self", self_was_exiled=False, graveyard=gy
            ),
        )
        self.assertEqual(
            ("ally",),
            undead_butler_reflexive_targets(
                controller="p1", self_object_id="self", self_was_exiled=True, graveyard=gy
            ),
        )
        self.assertEqual(
            {"exiled_self": True, "reflexive_triggered": True, "returned_to_hand": "ally"},
            resolve_undead_butler_dies(
                controller="p1",
                self_object_id="self",
                self_in_graveyard=True,
                choose_to_exile=True,
                target_creature_id="ally",
                graveyard=gy,
            ),
        )
        self.assertEqual(
            {"exiled_self": True, "reflexive_triggered": True, "returned_to_hand": None},
            resolve_undead_butler_dies(
                controller="p1",
                self_object_id="self",
                self_in_graveyard=True,
                choose_to_exile=True,
                target_creature_id="self",
                graveyard=gy,
            ),
        )
        self.assertEqual(
            {"exiled_self": False, "reflexive_triggered": False, "returned_to_hand": None},
            resolve_undead_butler_dies(
                controller="p1",
                self_object_id="self",
                self_in_graveyard=True,
                choose_to_exile=False,
                target_creature_id="ally",
                graveyard=gy,
            ),
        )

    def test_p2_wire_sa_13_wojek_investigator_rulings(self) -> None:
        rec = self.db.lookup("Wojek Investigator", fuzzy=False)
        self.assertEqual(5, len(_fetch_rulings(rec.oracle_id)))
        self.assertEqual(
            2,
            wojek_investigator_clue_count(
                controller="p1",
                hand_sizes={"p1": 3, "p2": 3, "p3": 4, "p4": 7},
            ),
        )
        res = resolve_wojek_investigator_upkeep(
            controller="p1",
            hand_sizes={"p1": 3, "p2": 2, "p3": 5, "p4": 4},
        )
        self.assertEqual(2, res["clue_count"])
        self.assertEqual((CLUE_TOKEN_SPEC, CLUE_TOKEN_SPEC), res["tokens_created"])
        self.assertEqual(64, len(sa_13_state_digest(res)))


if __name__ == "__main__":
    unittest.main()
