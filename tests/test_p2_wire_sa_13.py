"""Tests for ``sa-13`` Commander precon batch wiring and rulings."""

from __future__ import annotations
from capability_registry_support import registry_without_caps
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from wire_assertion_support import (
    assert_fail_closed_without_capability,
    lookup_and_assert_exact_face,
)
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
CAPABILITY_SCRAPSHOOTER = 'trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment'
CAPABILITY_SERRA_AVENGER = 'casting.prohibition.own_first_three_turns'
CAPABILITY_TANGLEWEAVE_ARMOR = 'quantity_expression.owned_commander_mana_value'
CAPABILITY_UNDEAD_BUTLER = 'trigger.dies.optional_exile_self_reflexive_return_creature'
CAPABILITY_WOJEK_INVESTIGATOR = 'trigger.upkeep.investigate_per_opponent_larger_hand'
SCRAPSHOOTER_DEPS = ('trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment', 'casting.additional_cost.gift_card_spell', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap', 'permanent.destroy.effect', 'target.revalidate_resolution', 'target.permanent.characteristic_predicate')
SERRA_AVENGER_DEPS = (CAPABILITY_SERRA_AVENGER, 'casting.restriction.self_fixed_public_condition', 'continuous.characteristics.fixed_public_state')
TANGLEWEAVE_ARMOR_DEPS = ('continuous.attached.fixed_characteristics', CAPABILITY_TANGLEWEAVE_ARMOR)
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
from session_fixture_support import fetch_rulings, all_blockers as _all_blockers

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
    return registry_without_caps(base, cap_id)


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    return fetch_rulings(PINNED_DB, oracle_id)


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
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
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
        rec, ir = lookup_and_assert_exact_face(
            self,
            rec,
            self.reg_with_caps,
            compile_fn=compile_oracle_card,
            profile=PROFILE,
        )
        self.assertEqual(expected_node_count, len(ir.faces[0].nodes))

        for idx, template_id in kept_exact_indices:
            self.assertTrue(ir.faces[0].nodes[idx].exact)
            self.assertEqual(template_id, ir.faces[0].nodes[idx].template_id)

        for idx in wired_indices:
            node = ir.faces[0].nodes[idx]
            self.assertTrue(node.exact)
            self.assertEqual(name in {"Serra Avenger", "Wojek Investigator", "Scrapshooter", "Tangleweave Armor", "Undead Butler"}, node.lowerable)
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

        assert_fail_closed_without_capability(
            self,
            rec,
            self.base_registry,
            cap_id,
            registry_without_fn=_registry_without,
            all_blockers_fn=_all_blockers,
            compile_fn=compile_oracle_card,
            profile=PROFILE,
        )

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
        from quorune.rules.self_death_exile_reflexive import RETURN_DEPENDENCIES

        self._assert_card_exact_and_fail_closed(
            name="Undead Butler",
            cap_id=CAPABILITY_UNDEAD_BUTLER,
            deps=RETURN_DEPENDENCIES,
            expected_node_count=2,
            kept_exact_indices=((0, "mill-fixed-controller-v1"),),
            wired_indices=(1,),
            expected_program_count=2,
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


class SelfExileReturnTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Undead Butler"
    OID = "426fa8e8-b0f9-4b6c-b22b-04ec2073187a"
    REVIEW = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Death and return", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, *, hand=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Undead Butler", zone="hand" if hand else "battlefield", ref="butler")
        kill = self.add(game.engine, "Murder", zone="hand")
        self.assertEqual(self.OID, source.oracle_id)
        return game, source, kill

    def _kill(self, game, source, kill, controller="A"):
        identity = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "A", kill, [source.ref])
        self.resolve_top(game)
        arrived = game.state.cards[source.object_id]
        self.assertEqual("graveyard", arrived.zone)
        self.assertNotEqual(identity, arrived.logical_object_id)
        parent, = (item for item in game.state.stack if item.source_object_id == source.object_id)
        self.assertEqual(("triggered_ability", controller, "creature.dies"),
                         (parent.kind, parent.controller, parent.context["event"]))
        self.assertEqual(identity, parent.context["card_object_identity"])
        self.assertEqual(identity, parent.context["source_logical_object_id"])
        self.assertEqual(arrived.zone_change_counter, parent.context["card_zone_change_counter"])
        self.assertFalse(parent.targets)
        self.assertEqual("priority", game.state.pending_decision.kind)
        return parent

    def _offer(self, game, actor="A"):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:" + actor], game.pending_principals())
        ctx = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]
        self.assertEqual("offer_optional_effect", ctx["operation"])
        self.assertEqual({"apply", "decline"}, set(ctx["legal_actions"][0]["choice_schema"]["legal_values"]))
        self.assertNotIn("target_schema", ctx)

    def _answer(self, game, choice="apply", actor="A"):
        return scenario.accepted_action(self, game.act, "pilot:" + actor,
                                        {"action_id": "choose", "choice": choice})

    def _child(self, game, source, parent, target, actor="A"):
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual(["pilot:" + actor], game.pending_principals())
        self.target(game, actor, [target.ref])
        child, = game.state.stack
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual((actor, "trigger.reflexive", parent.ref, source.object_id, [target.ref]),
                         (child.controller, child.context["event"], child.context["reflexive_parent"],
                          child.source_object_id, list(child.targets)))
        self.assertNotEqual(parent.ref, child.ref)
        self.assertEqual(game.state.cards[source.object_id].logical_object_id,
                         child.context["source_logical_object_id"])
        return child

    def _reject(self, game, seat, **values):
        def views():
            # Each full projection must start at the same event and packet cursor.
            packets = {}
            for who in ("pilot:A", "pilot:B", "spectator"):
                key = "butler-rejection:" + who
                game.drop_projection_cursor(key)
                packets[who] = game.packet(who, full=True, cursor_key=key)
            return packets

        before = views()
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, {"action_id": "choose", **values})
        self.assertEqual(before, views())

    def _registered(self):
        from test_controller_creature_keyword_absence import register_card
        binding, registry = register_card(self.db, self.registry, self.NAME)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual("capability_closed", binding["trust_basis"])
        programs = registry.programs_for_oracle(self.OID)
        self.assertEqual(2, len(programs))
        return {p.event: p for p in programs}

    def test_selfexilereturn_complete_original(self):
        from quorune.rules import self_death_exile_reflexive as owner
        record = self.db.lookup(self.NAME, fuzzy=False)
        self.assertEqual((self.OID, "{1}{B}", "Creature — Zombie"), (record.oracle_id, record.mana_cost, record.type_line))
        self.assertFalse(self.db.rulings(record))
        self.assertEqual(
            "When this creature enters, mill three cards. (Put the top three cards of your library into your graveyard.)\n"
            "When this creature dies, you may exile it. When you do, return target creature card from your graveyard to your hand.",
            record.oracle_text,
        )
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=self.REVIEW)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        mill, death = ir.faces[0].nodes
        self.assertTrue(all(n.exact and n.lowerable for n in (mill, death)))
        self.assertEqual(("mill-fixed-controller-v1", owner.RETURN_TEMPLATE), (mill.template_id, death.template_id))
        programs = self._registered()
        self.assertEqual({"permanent.enter.self", "creature.dies.self"}, set(programs))
        self.assertEqual({"trigger:front:n1", "trigger:front:n2"}, {p.ability_id for p in programs.values()})
        for program in programs.values():
            self.assertFalse(program.requires_arbiter)
            self.assertIsNone(program.target_schema)
        self.assertEqual("mill", programs["permanent.enter.self"].effects[0]["op"])
        parent = programs[owner.EVENT]
        self.assertEqual([owner.instruction(owner.RETURN_VERSION)], parent.effects)
        child = parent.effects[0]["effects"][0]["reflexive_program"]
        self.assertEqual([{"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"}], child["effects"])
        self.assertEqual({"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
                          "types_any": ["creature"], "count": 1}, child["target_schema"])
        self.assertEqual(set(owner.RETURN_DEPENDENCIES), set(parent.capability_dependencies))

    def test_selfexilereturn_closed_contract(self):
        from copy import deepcopy
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules import self_death_exile_reflexive as owner
        from test_controller_creature_keyword_absence import register_card

        parent = self._registered()[owner.EVENT]
        record = self.db.lookup(self.NAME, fuzzy=False)

        def bind(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile=self.REVIEW)

        for capability in owner.RETURN_DEPENDENCIES:
            with self.subTest(withdraw=capability):
                retained = [d for d in parent.capability_dependencies if d != capability]
                altered = replace(parent, capability_dependencies=retained,
                                  capability_closure=self.registry.closure(retained, profile=self.REVIEW).to_dict())
                result = bind(altered)
                self.assertFalse(result["strict"], result)
                self.assertIn("capability:undeclared_runtime_dependency:" + capability, result["blockers"])
                # Withdraw authority without leaving dangling aggregate members.
                self.assert_shared_capability_required(self.OID, capability)
        for key, value in (("event", "creature.dies"), ("active_zone", "graveyard"),
                           ("cost_schema", {"mana": "{1}"}), ("target_schema", {"count": 1})):
            with self.subTest(parent=key):
                self.assertFalse(bind(replace(parent, **{key: value}))["strict"])
        for mutation in ("other child", "price", "bool version", "foreign", "optional", "two", "noncreature",
                         "another zone", "return operation", "earlier target", "second effect"):
            with self.subTest(mutation=mutation):
                instructions = deepcopy(parent.effects)
                paid = instructions[0]["effects"][0]
                child = paid["reflexive_program"]
                schema = child["target_schema"]
                if mutation == "other child":
                    instructions = [owner.instruction()]
                elif mutation == "price":
                    instructions[0]["player"] = "$opponent"
                elif mutation == "bool version":
                    paid["schema_version"] = True
                elif mutation == "foreign":
                    schema["owner_relation"] = "opponent"
                elif mutation == "optional":
                    schema.update(min=0, max=1)
                    del schema["count"]
                elif mutation == "two":
                    schema["count"] = 2
                elif mutation == "noncreature":
                    schema["types_any"] = ["land"]
                elif mutation == "another zone":
                    schema["zones"] = ["battlefield"]
                elif mutation == "return operation":
                    child["effects"][0]["op"] = "exile"
                elif mutation == "earlier target":
                    paid["card"] = "$target.0"
                else:
                    instructions.append({"op": "draw", "player": "$controller", "count": 1, "private": True})
                self.assertFalse(bind(replace(parent, effects=instructions))["strict"])
        self.assertTrue(bind(parent)["strict"])
        with patch("quorune.compiler.typed_observer_nodes.self_death_exile_reflexive_node", return_value=None) as removed:
            missing = compile_oracle_card(record, capability_registry=self.registry, capability_profile=self.REVIEW)
            self.assertTrue(removed.called)
            self.assertNotEqual("exact", missing.status)
            self.assertTrue(missing.faces[0].nodes[0].lowerable)
        report, _ = register_card(self.db, self.registry, self.NAME)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])

    def test_selfexilereturn_entry_mill(self):
        for size in (0, 2, 4):
            with self.subTest(available=size):
                game, source, _ = self._scene(700410 + size, hand=True)
                player = game.state.players["A"]
                for oid in list(player.zones["library"]):
                    game.engine.move_card(oid, "exile", reason="Prepared short library")
                cards = [self.add(game.engine, "Forest", zone="library", ref=f"mill-{i}") for i in range(size)]
                before = tuple(player.zones["graveyard"])
                scenario.prepare_checkpoint(self, game, source, mana={"B": 1, "C": 1})
                self.cast_for(game, "A", source)
                spell, = game.state.stack
                self.assertFalse(spell.targets)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.resolve_top(game)
                trigger, = game.state.stack
                self.assertEqual((source.object_id, "permanent.enter"), (trigger.source_object_id, trigger.context["event"]))
                self.assertEqual("trigger:front:n1", game.engine.semantics.get(trigger.semantic_key).ability_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                zones = game.state.players["A"].zones
                self.assertEqual([c.object_id for c in cards[:-3]], zones["library"])
                self.assertEqual((*before, *(c.object_id for c in reversed(cards[-3:]))), tuple(zones["graveyard"]))
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_selfexilereturn_dies_once(self):
        for i, (name, mana, zone) in enumerate((
            ("Murder", {"C": 1, "B": 2}, "graveyard"),
            ("Swords to Plowshares", {"W": 1}, "exile"),
            ("Unsummon", {"U": 1}, "hand"),
        )):
            with self.subTest(destination=zone):
                game, source, kill = self._scene(700420 + i)
                other = self.add(game.engine, "Grizzly Bears")
                spell = kill if name == "Murder" else self.add(game.engine, name, zone="hand")
                scenario.prepare_checkpoint(self, game, source, spell, mana=mana)
                victim = other if name == "Murder" else source
                self.cast_for(game, "A", spell, [victim.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(zone, game.state.cards[victim.object_id].zone)
                self.assertEqual("battlefield" if victim is other else zone, game.state.cards[source.object_id].zone)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

        # The active player's self-death trigger is below the nonactive player's trigger.
        game, source, kill = self._scene(700423)
        watcher = self.add(game.engine, "Syr Konrad, the Grim", seat="B")
        scenario.prepare_checkpoint(self, game, source, watcher, mana={"C": 1, "B": 2})
        parent = self._kill(game, source, kill)
        self.assertEqual([source.object_id, watcher.object_id], [item.source_object_id for item in game.state.stack])
        self.assertEqual(["A", "B"], [item.controller for item in game.state.stack])
        self.resolve_top(game)
        self.assertEqual([parent.ref], [item.ref for item in game.state.stack])
        self._offer(game)
        self._answer(game, "decline")
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_selfexilereturn_decline_or_commit(self):
        for index, branch in enumerate(("decline", "no target", "counter parent")):
            with self.subTest(case=branch):
                game, source, kill = self._scene(700430 + index)
                if branch == "counter parent":
                    counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
                    game.state.players["B"].mana_pool["U"] = 1
                scenario.prepare_checkpoint(self, game, source, kill, mana={"C": 1, "B": 2})
                parent = self._kill(game, source, kill)
                if branch == "counter parent":
                    self.cast_for(game, "B", counter, [parent.ref])
                else:
                    self._offer(game)
                    self._answer(game, "decline" if branch == "decline" else "apply")
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.stack)
                self.assertFalse(game.state.pending_trigger_batches)
                self.assertEqual("exile" if branch == "no target" else "graveyard",
                                 game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def _remove_and_restore(self, game, card, exile, restore):
        previous = game.state.cards[card.object_id].logical_object_id
        self.cast_for(game, "B", exile, [card.ref])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[card.object_id].zone)
        self.cast_for(game, "B", restore, [card.ref])
        self.resolve_top(game)
        live = game.state.cards[card.object_id]
        self.assertEqual("graveyard", live.zone)
        self.assertNotEqual(previous, live.logical_object_id)

    def _responses(self, game):
        game.state.players["B"].mana_pool.update({"B": 1, "W": 1})
        return (self.add(game.engine, "Cremate", seat="B", zone="hand"),
                self.add(game.engine, "Pull from Eternity", seat="B", zone="hand"))

    def test_selfexilereturn_stale_or_redirected(self):
        from unittest.mock import patch
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        game, source, kill = self._scene(700440)
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        responses = self._responses(game)
        scenario.prepare_checkpoint(self, game, source, *responses, mana={"C": 1, "B": 2})
        self._kill(game, source, kill)
        self._remove_and_restore(game, source, *responses)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)

        game, source, kill = self._scene(700441)
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "B": 2})
        self._kill(game, source, kill)
        self._offer(game)
        arrival = game.state.cards[source.object_id].logical_object_id
        original = zone_replacements.collect_zone_change_replacement_effects
        redirect = ReplacementEffect(
            effect_id="fixture:replace-graveyard-exile", source_id="fixture:replace-graveyard-exile",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "graveyard"}, "destination": {"eq": "exile"},
                        "logical_object_id": {"eq": arrival}},
            operations=(SetField("destination", "hand"),),
        )

        def changed_destination(host, **kwargs):
            return (*original(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", changed_destination):
            self._answer(game)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("hand", game.state.cards[source.object_id].zone)
            self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
            self.assertFalse(game.state.stack)
            self.assertFalse(game.state.pending_trigger_batches)
            self.replay(game, load=True)

    def test_selfexilereturn_after_exile(self):
        game, source, kill = self._scene(700450)
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, source, counter, mana={"C": 1, "B": 2})
        parent = self._kill(game, source, kill)
        self._offer(game)
        self._answer(game)
        child = self._child(game, source, parent, target)
        self.cast_for(game, "B", counter, [child.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)

    def test_selfexilereturn_legal_target(self):
        game, source, kill = self._scene(700460, hand=True)
        chosen = self.add(game.engine, "Grizzly Bears", zone="library")
        others = [self.add(game.engine, "Forest", zone="library", ref=f"entry-land-{i}") for i in range(2)]
        foreign = self.add(game.engine, "Giant Spider", zone="graveyard", seat="B")
        scenario.prepare_checkpoint(self, game, source, kill, mana={"C": 2, "B": 3})
        self.cast_for(game, "A", source, reserve={"C": 1, "B": 2})
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in (chosen, *others)))
        parent = self._kill(game, source, kill)
        self._offer(game)
        self._answer(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        for invalid in ([], [foreign.ref], [others[0].ref], [kill.ref], [source.ref], [chosen.ref, chosen.ref]):
            self._reject(game, "A", targets=invalid)
        self._child(game, source, parent, chosen)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[chosen.object_id].zone)
        self.replay(game, load=True)

        # The owner is A. The ability, including its new target, is B's.
        game, source, kill = self._scene(700461)
        control = self.add(game.engine, "Control Magic", seat="B", zone="hand")
        theirs = self.add(game.engine, "Giant Spider", seat="B", zone="graveyard")
        ours = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        game.state.players["A"].mana_pool.update({"C": 1, "B": 2})
        scenario.prepare_checkpoint(self, game, source, control, actor="B", active="B", mana={"C": 2, "U": 2})
        self.cast_for(game, "B", control, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        parent = self._kill(game, source, kill, "B")
        self._offer(game, "B")
        self._reject(game, "A", choice="apply")
        self._answer(game, actor="B")
        self._reject(game, "B", targets=[ours.ref])
        self._child(game, source, parent, theirs, "B")
        self.assertIsNone(self.resolve(game))
        self.assertIn(theirs.object_id, game.state.players["B"].zones["hand"])
        self.assertIn(source.object_id, game.state.players["A"].zones["exile"])
        self.assertEqual("graveyard", game.state.cards[ours.object_id].zone)
        self.replay(game, load=True)

    def test_selfexilereturn_return_or_fizzle(self):
        for stale in (False, True):
            with self.subTest(stale=stale):
                game, source, kill = self._scene(700470 + int(stale))
                target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                hidden = self.add(game.engine, "Forest", zone="hand", ref="private-return-control")
                responses = self._responses(game) if stale else ()
                scenario.prepare_checkpoint(self, game, source, *responses, mana={"C": 1, "B": 2})
                parent = self._kill(game, source, kill)
                self._offer(game)
                self._answer(game)
                self._child(game, source, parent, target)
                if stale:
                    self._remove_and_restore(game, target, *responses)
                self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                self.assertEqual("graveyard" if stale else "hand", game.state.cards[target.object_id].zone)
                self.assertEqual("exile", game.state.cards[source.object_id].zone)
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = game.packet(principal, full=True)
                    self.assertNotIn(hidden.ref, json.dumps(packet))
                    self.assertNotIn("hand", packet["state"]["players"]["A"])
                    if not stale and principal != "spectator":
                        self.assertIn(target.ref, [r["id"] for r in packet["state"]["players"]["A"]["known_hand"]])

    def test_selfexilereturn_actions_replay(self):
        from unittest.mock import patch
        from quorune.rules import reflexive_triggers
        from quorune.rules.variant_spec import Variant, VariantSpec

        game, source, kill = self._scene(700480)
        order = tuple(game.state.turn_order)
        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order, teams=("blue", "blue", "red", "red"))
        game.state.config.multiplayer = spec
        game.state.influence_snapshot = spec.turn_start(order).influence
        own = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        ally = self.add(game.engine, "Giant Spider", seat="B", zone="graveyard")
        scenario.prepare_checkpoint(self, game, source, kill, mana={"C": 1, "B": 2})
        parent = self._kill(game, source, kill)
        self._offer(game)
        game = self.replay(game, load=True)
        self._reject(game, "B", choice="apply")
        self._reject(game, "A", choice="exile")
        self._reject(game, "A", choice="apply", targets=[own.ref])
        self._reject(game, "A", choice="apply", reflexive_program={"effects": []})

        failed = self.replay(game, load=True)
        with patch.object(reflexive_triggers, "_place_reflexive_trigger", return_value=None) as omit:
            self._answer(failed)
            self.assertEqual(1, omit.call_count)
            self.assertIsNone(self.resolve(failed))
        self.assertEqual("exile", failed.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", failed.state.cards[own.object_id].zone)

        self._answer(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self._reject(game, "A", choice="apply")
        self._reject(game, "A", targets=[ally.ref])
        self._reject(game, "B", targets=[own.ref])
        game = self.replay(game, load=True)
        self._child(game, source, parent, own)
        self._reject(game, "A", targets=[own.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual("hand", game.state.cards[own.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[ally.object_id].zone)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
