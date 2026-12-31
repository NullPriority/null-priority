from __future__ import annotations

import json
from pathlib import Path
import unittest

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from quorune.semantic_runtime.combat_metadata import active_goading_players
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap, build_wired_capability_registry
PUPPET_MASTER_CAPABILITY = 'trigger.combat_damage_opponent.one_or_more_goaded_create_treasure'
RESCUE_PEPPER_POTTS_CAPABILITY = 'trigger.etb.bounce_up_to_one_other_artifact_or_creature_counter_if_artifact'
RESCUE_PEPPER_POTTS_CAPS: tuple[str, ...] = ('trigger.etb.bounce_up_to_one_other_artifact_or_creature_counter_if_artifact', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SCARLET_WITCH_CAPABILITY = 'trigger.combat_damage_player.exile_top_two_face_down_cast_hero_or_noncreature_free'
SCARLET_WITCH_CAPS: tuple[str, ...] = ('trigger.combat_damage_player.exile_top_two_face_down_cast_hero_or_noncreature_free', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.exile.linked_library_face_down')
SHANG_CHI_DRAW_COUNTER_CAPABILITY = 'trigger.draw.put_plus1_counter_on_self'
SHANG_CHI_DRAW_COUNTER_CAPS: tuple[str, ...] = ('trigger.draw.put_plus1_counter_on_self', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SHANG_CHI_TENTH_COUNTER_CAPABILITY = 'trigger.tenth_plus1_counter.draw_five_gain_five'
SHANG_CHI_TENTH_COUNTER_CAPS: tuple[str, ...] = ('trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.tenth_plus1_counter.draw_five_gain_five')
SHE_HULK_BLOCKED_CAPABILITY = 'trigger.hero_becomes_blocked.plus1_counters_per_blocker'
SHE_HULK_BLOCKED_CAPS: tuple[str, ...] = ('combat.damage.assignment.trample', 'trigger.event.normalized_public_action', 'trigger.hero_becomes_blocked.plus1_counters_per_blocker', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_27 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    resolve_puppet_master_goaded_damage_trigger,
    resolve_rescue_etb_trigger,
    resolve_scarlet_witch_combat_damage_trigger,
    resolve_shang_chi_draw_trigger,
    resolve_shang_chi_tenth_counter_trigger,
    resolve_she_hulk_blocked_trigger,
)
from p2_wire_compiler_assertions import assert_wire_card_exact
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_p2_wire_fail_closed_without_caps, assert_p2_wire_handlers_discovered

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_27_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Rescue, Pepper Potts",
        RESCUE_PEPPER_POTTS_CAPABILITY,
        tuple(c for c in RESCUE_PEPPER_POTTS_CAPS if c != RESCUE_PEPPER_POTTS_CAPABILITY),
    ),
    (
        "Scarlet Witch, Chaotic Avenger",
        SCARLET_WITCH_CAPABILITY,
        tuple(c for c in SCARLET_WITCH_CAPS if c != SCARLET_WITCH_CAPABILITY),
    ),
    (
        "Shang-Chi and the Ten Rings",
        SHANG_CHI_DRAW_COUNTER_CAPABILITY,
        tuple(c for c in SHANG_CHI_DRAW_COUNTER_CAPS if c != SHANG_CHI_DRAW_COUNTER_CAPABILITY),
    ),
    (
        "Shang-Chi and the Ten Rings",
        SHANG_CHI_TENTH_COUNTER_CAPABILITY,
        tuple(c for c in SHANG_CHI_TENTH_COUNTER_CAPS if c != SHANG_CHI_TENTH_COUNTER_CAPABILITY),
    ),
    (
        "She-Hulk, Wallbreaker",
        SHE_HULK_BLOCKED_CAPABILITY,
        tuple(c for c in SHE_HULK_BLOCKED_CAPS if c != SHE_HULK_BLOCKED_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        official_rules=['603.2', '608.2c'],
        implementation_components=['quorune.compiler.p2_wire_sa_27', 'quorune.rules.p2_sa_27'],
        summary_template='Dedicated sa-27 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-27 clause'],
        positive_tests=['test_p2_wire_sa_27_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_27_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_27_preserves_exact_nodes_and_cards'],
        multiplayer_tests=['test_p2_wire_sa_27_ruling_puppet_master_goaded_damage'],
        privacy_tests=['test_p2_wire_sa_27_ruling_scarlet_witch_face_down_exile'],
        replay_tests=['test_p2_wire_sa_27_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_27.',
    )


class P2WireSA27CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_27_handlers_discovered(self) -> None:
        migrated = (
            "Puppet Master, String Puller", "Shang-Chi and the Ten Rings",
            "Scarlet Witch, Chaotic Avenger",
            "Rescue, Pepper Potts",
        )
        assert_p2_wire_handlers_discovered(
            self, "p2_wire_sa_27", tuple(name for name in FAMILY_CARDS if name not in migrated),
            (*ALREADY_EXACT_CARDS, *migrated), discover_fn=discover_p2_face_handlers,
        )

    def test_p2_wire_sa_27_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

    def test_p2_wire_sa_27_preserves_exact_nodes_and_cards(self) -> None:
        default_reg = load_default_capability_registry()
        recurring_ir = compile_oracle_card(
            self.db.lookup("Recurring Insight"),
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(recurring_ir.status, "exact")
        self.assertEqual(recurring_ir.material_residuals, ())

        puppet_ir = compile_oracle_card(
            self.db.lookup("Puppet Master, String Puller"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            puppet_ir.faces[0].nodes[0].template_id,
            "fixed-typed-effect-public-attack-trigger-v1",
        )
        self.assertTrue(puppet_ir.faces[0].nodes[0].lowerable)
        self.assertEqual("goaded-combat-damage-per-opponent-treasure-v1", puppet_ir.faces[0].nodes[1].template_id)
        self.assertTrue(puppet_ir.faces[0].nodes[1].lowerable)

        rescue_ir = compile_oracle_card(
            self.db.lookup("Rescue, Pepper Potts"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            rescue_ir.faces[0].nodes[0].template_id,
            "printed-flash-cast-permission-v1",
        )
        self.assertEqual(
            rescue_ir.faces[0].nodes[1].template_id,
            "printed-keyword-list-v1",
        )

        she_hulk_ir = compile_oracle_card(
            self.db.lookup("She-Hulk, Wallbreaker"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            she_hulk_ir.faces[0].nodes[1].template_id,
            "continuous-fixed-query-keyword-grant-v2",
        )
        self.assertTrue(she_hulk_ir.faces[0].nodes[1].lowerable)

    def test_controller_draw_counter_and_ordinal_reward(self) -> None:
        record = self.db.lookup("Shang-Chi and the Ten Rings")
        registry = load_default_capability_registry()
        options = dict(capability_registry=registry, capability_profile="commander_review")
        ir = compile_oracle_card(record, **options)
        self.assertEqual(ir.material_residuals, ())
        keyword, placement, reward = ir.faces[0].nodes
        self.assertTrue(all(node.exact and node.lowerable for node in (keyword, placement, reward)))
        self.assertIn(SHANG_CHI_DRAW_COUNTER_CAPABILITY, placement.capability_dependencies)
        self.assertIn(SHANG_CHI_TENTH_COUNTER_CAPABILITY, reward.capability_dependencies)
        programs = generated_programs(self.db, record, **options)
        draw, = [p for p in programs if p.event == "card.drawn"]
        crossing, = [p for p in programs if p.event == "counter.committed_transition.v1"]
        self.assertEqual(tuple(draw.effects), (
            {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
             "amount": 1, "source": "$source"},
        ))
        self.assertEqual(tuple(crossing.effects), (
            {"op": "draw", "player": "$controller", "count": 5, "private": True},
            {"op": "life", "player": "$controller", "delta": 5},
        ))
        self.assertIs(crossing.effects[0]["private"], True)
        self.assertEqual(
            tuple((row["field"], row["op"], row["value"]) for row in crossing.event_condition["all"]),
            (("card", "eq", "$source.ref"), ("card_object_identity", "eq", "$source.logical_object_id"),
             ("counter", "eq", "+1/+1"), ("before", "lt", 10), ("after", "gte", 10)),
        )

    def test_other_artifact_or_creature_return_with_counter(self) -> None:
        record = self.db.lookup("Rescue, Pepper Potts")
        options = dict(capability_registry=load_default_capability_registry(), capability_profile="commander_review")
        ir = compile_oracle_card(record, **options)
        self.assertEqual(ir.material_residuals, ())
        flash, flying, trigger = ir.faces[0].nodes
        self.assertTrue(all(node.exact and node.lowerable for node in (flash, flying, trigger)))
        self.assertIn(RESCUE_PEPPER_POTTS_CAPABILITY, trigger.capability_dependencies)
        program, = [p for p in generated_programs(self.db, record, **options) if p.event == "permanent.enter"]
        self.assertEqual(tuple(program.effects), (
            {"op": "bounce", "card": "$target.0", "return_artifact_counter_version": 1},
        ))
        self.assertIs(type(program.effects[0]["return_artifact_counter_version"]), int)
        self.assertEqual(tuple(program.target_schema["types_any"]), ("artifact", "creature"))
        self.assertEqual(program.target_schema["up_to"], 1)
        self.assertEqual(program.target_schema["controller_relation"], "you")
        self.assertIs(program.target_schema["source_exclusion"], True)
        self.assertEqual(program.event_condition, {"field": "card", "op": "eq", "value": "$source.ref"})

    def test_p2_wire_sa_27_fail_closed_without_caps_or_none(self) -> None:
        assert_p2_wire_fail_closed_without_caps(
            self,
            [(spec[0], self.db.lookup(spec[0]), spec[1]) for spec in _WIRED_CAP_SPECS]
            + [("Puppet Master, String Puller", self.db.lookup("Puppet Master, String Puller"),
                PUPPET_MASTER_CAPABILITY)],
            _DEFAULT_REGISTRY_PATH,
            compile_fn=compile_oracle_card, registry_without_cap_fn=registry_without_cap,
        )

    def test_p2_wire_sa_27_fragment_metadata(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-27")
        self.assertEqual(fragment["status"], "ready-to-wire")
        self.assertEqual(len(fragment["capabilities"]), 6)
        for entry in fragment["capabilities"]:
            self.assertEqual(entry["status"], "ready-to-wire")
            self.assertEqual(entry["blockers"], [])
            self.assertTrue(entry["official_rules"])
            self.assertTrue(entry["tests"])


class P2WireSA27RulesTests(unittest.TestCase):
    def test_p2_wire_sa_27_ruling_puppet_master_goaded_damage(self) -> None:
        res = resolve_puppet_master_goaded_damage_trigger(
            controller="p1",
            legal_opponents=("p2", "p3"),
            damage_events=(
                {"is_combat": True, "is_goaded": True, "amount": 2, "recipient": "p2"},
                {"is_combat": True, "is_goaded": True, "amount": 3, "recipient": "p2"},
                {"is_combat": True, "is_goaded": True, "amount": 1, "recipient": "p3"},
                {"is_combat": False, "is_goaded": True, "amount": 4, "recipient": "p3"},
                {"is_combat": True, "is_goaded": False, "amount": 5, "recipient": "p2"},
                {"is_combat": True, "is_goaded": True, "amount": 2, "recipient": "p1"},
            ),
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.treasure_count, 2)
        self.assertEqual(res.damaged_opponents, ("p2", "p3"))

        empty = resolve_puppet_master_goaded_damage_trigger(
            controller="p1",
            legal_opponents=("p2",),
            damage_events=(
                {"is_combat": True, "is_goaded": False, "amount": 4, "recipient": "p2"},
            ),
        )
        self.assertFalse(empty.triggered)
        self.assertEqual(empty.treasure_count, 0)

    def test_p2_wire_sa_27_ruling_rescue_etb_bounce(self) -> None:
        declined = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target=None,
        )
        self.assertFalse(declined.returned)
        self.assertEqual(declined.counters_added, 0)

        bounced_artifact = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target={"ref": "sol-ring", "controller": "p1", "type_line": "Artifact"},
        )
        self.assertTrue(bounced_artifact.returned)
        self.assertEqual(bounced_artifact.counters_added, 1)

        bounced_creature = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target={"ref": "bear-1", "controller": "p1", "type_line": "Creature — Bear"},
        )
        self.assertTrue(bounced_creature.returned)
        self.assertEqual(bounced_creature.counters_added, 0)

        bounced_artifact_creature = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target={"ref": "myr-1", "controller": "p1", "type_line": "Artifact Creature — Myr"},
        )
        self.assertEqual(bounced_artifact_creature.counters_added, 1)

        illegal = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target={"ref": "sol-ring", "controller": "p1", "type_line": "Artifact"},
            target_still_legal=False,
        )
        self.assertFalse(illegal.returned)
        self.assertEqual(illegal.counters_added, 0)

        with self.assertRaises(ValueError):
            resolve_rescue_etb_trigger(
                controller="p1",
                source_ref="rescue-1",
                target={"ref": "rescue-1", "controller": "p1", "type_line": "Artifact Creature — Human Hero"},
            )

    def test_p2_wire_sa_27_ruling_scarlet_witch_face_down_exile(self) -> None:
        res = resolve_scarlet_witch_combat_damage_trigger(
            library_top=(
                {"ref": "c1", "type_line": "Creature — Human Hero"},
                {"ref": "c2", "type_line": "Creature — Bear"},
            ),
            previously_exiled=(
                {"ref": "old-spell", "type_line": "Sorcery", "face_down": True},
            ),
            cast_ref="c1",
        )
        self.assertEqual(len(res.newly_exiled), 2)
        self.assertTrue(all(card["face_down"] for card in res.newly_exiled))
        self.assertTrue(res.free_cast)
        self.assertEqual(res.cast_card["ref"], "c1")
        self.assertEqual(len(res.linked_exile_pool), 2)

        with self.assertRaises(ValueError):
            resolve_scarlet_witch_combat_damage_trigger(
                library_top=({"ref": "bear", "type_line": "Creature — Bear"},),
                cast_ref="bear",
            )

    def test_p2_wire_sa_27_ruling_shang_chi_counters(self) -> None:
        d9 = resolve_shang_chi_draw_trigger(current_counters=8, cards_drawn=1)
        self.assertEqual(d9.new_counters, 9)
        self.assertFalse(d9.reached_tenth)

        d10 = resolve_shang_chi_draw_trigger(current_counters=9, cards_drawn=1)
        self.assertEqual(d10.new_counters, 10)
        self.assertTrue(d10.reached_tenth)

        t_hit = resolve_shang_chi_tenth_counter_trigger(previous_counters=9, new_counters=10)
        self.assertTrue(t_hit.triggered)
        self.assertEqual((t_hit.cards_drawn, t_hit.life_gained), (5, 5))

        t_skip = resolve_shang_chi_tenth_counter_trigger(previous_counters=9, new_counters=11)
        self.assertTrue(t_skip.triggered)

        t_miss = resolve_shang_chi_tenth_counter_trigger(previous_counters=10, new_counters=11)
        self.assertFalse(t_miss.triggered)
        self.assertEqual((t_miss.cards_drawn, t_miss.life_gained), (0, 0))

    def test_p2_wire_sa_27_ruling_she_hulk_hero_blocked(self) -> None:
        res = resolve_she_hulk_blocked_trigger(
            controller="p1",
            attacking_creature={"controller": "p1", "type_line": "Creature — Gamma Hero"},
            blocker_count=3,
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.counters_added, 3)

        non_hero = resolve_she_hulk_blocked_trigger(
            controller="p1",
            attacking_creature={"controller": "p1", "type_line": "Creature — Bear"},
            blocker_count=2,
        )
        self.assertFalse(non_hero.triggered)
        self.assertEqual(non_hero.counters_added, 0)

        unblocked = resolve_she_hulk_blocked_trigger(
            controller="p1",
            attacking_creature={"controller": "p1", "type_line": "Creature — Gamma Hero"},
            blocker_count=0,
        )
        self.assertFalse(unblocked.triggered)


class GoadedDamageTreasureTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Puppet Master, String Puller"
    source_id = "376c6257-4a1a-42d4-8931-72068f38727f"

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Goaded combat", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _act(self, game, seat, **command):
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def _advance(self, game, stop):
        for _ in range(8):
            self.until(game, lambda g: stop(g) or g.state.pending_decision.kind == "cleanup.discard")
            if stop(game):
                return
            principal, = game.pending_principals()
            ctx = game.packet(principal, full=True)["decision"]["ctx"]
            refs = [c["id"] for c in ctx["hand"][:ctx["count"]]]
            scenario.accepted_action(self, game.act, principal, {"action_id": "discard", "cards": refs})
        self.fail("Expected combat window")

    def _declare(self, game, seat, pairs):
        self._advance(game, lambda g: g.state.active_player == seat
                      and g.state.pending_decision.kind == "combat.attackers")
        self._act(game, seat, action_id="attack", attackers={c.ref: dst for c, dst in pairs})

    def _attacker(self, game, name, seat, ref):
        body = self.add(game.engine, name, seat=seat, ref=ref)
        body.acquired_control_turn_count = -1
        return body

    def _teams(self, game):
        from quorune.rules.variant_spec import Variant, VariantSpec

        order = tuple(game.state.turn_order)
        self.assertEqual(("A", "B", "C", "D"), order)
        spec = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, order,
                                   teams=("blue", "red", "blue", "red"), radius=None)
        roster = spec.turn_start(order)
        self.assertEqual({"B", "D"}, set(roster.opponents("A")))
        self.assertEqual({"A", "C"}, set(roster.opponents("B")))
        game.state.config.multiplayer = spec
        game.state.influence_snapshot = roster.influence

    def _tokens(self, game, seat="A", subtype="Treasure"):
        return [card for card in game.state.cards.values() if card.is_token and card.controller == seat
                and card.zone == "battlefield" and subtype in game.engine._effective_card_data(card)["type_line"]]

    def _observed(self, game, source):
        return [item for item in game.state.stack if item.source_object_id == source.object_id
                and item.kind == "triggered_ability" and item.context.get("event") == "damage.dealt"]

    def _damage_window(self, game):
        self.until(game, lambda s: s.state.phase == "postcombat_main"
                   or (s.state.pending_decision.kind == "priority" and any(
                       i.context.get("event") == "damage.dealt" for i in s.state.stack)))

    def _combat(self, seed, *, count=1, dealer="Grizzly Bears", mode="ordinary"):
        game = self.session(seed)
        if mode == "team":
            self._teams(game)
        engine = game.engine
        source = self.add(engine, self.source_name, zone="hand")
        spell = self.add(engine, "Disrupt Decorum", zone="hand")
        dealers = [self._attacker(game, dealer, "B", f"dealer-{i}") for i in range(count)]
        if mode == "throne":
            throne = self.add(engine, "Roaming Throne")
            throne.annotations.update(chosen_creature_type="human", chosen_creature_type_adds_subtype=True)
        if mode == "extra":
            self.add(engine, "Relentless Assault", seat="B", zone="hand", ref="extra-combat")
            for i in range(4):
                self.add(engine, "Mountain", seat="B", ref=f"assault-{i}")
        if mode == "double":
            self.add(engine, "Parallel Lives")
        if mode == "rani":
            self.add(engine, "The Rani", seat="D")
        if mode == "redirect":
            walker = self.add(engine, "Elspeth, Sun's Champion", seat="C", ref="redirect-walker")
            walker.annotations["loyalty_initialized"] = True
            walker.counters["loyalty"] = 4
        response = {"redirect": ("Gideon's Sacrifice", "Plains"), "prevent": ("Fog", "Forest"),
                    "counter": ("Stifle", "Island"), "bounce": ("Unsummon", "Island")}
        answer = None
        if mode in response:
            name, land = response[mode]
            answer = self.add(engine, name, seat="C", zone="hand")
            self.add(engine, land, seat="C", ref="answer-land")
        self.add(engine, "Mountain", seat="D", zone="hand", ref="private-test-mountain")
        scenario.prepare_checkpoint(self, game, source, spell, mana={"C": 4, "R": 3})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self._advance(game, lambda g: g.state.active_player == "B"
                      and g.state.pending_decision.kind == "combat.attackers")
        for body in dealers:
            self.assertEqual(("A",), active_goading_players(game.engine, game.state.cards[body.object_id]))
        return game, source, dealers, answer

    def test_goadtreasure_complete(self):
        from quorune.rules.goad_capability_shapes import (
            GOADED_DAMAGE_DEPENDENCIES, GOADED_DAMAGE_TEMPLATE, goaded_damage_treasure_dependencies,
        )

        game = self.session(12781001)
        source = self.add(game.engine, self.source_name, zone="hand")
        self.assertEqual(self.source_id, source.oracle_id)
        self.assert_closed(game, source)
        card = self.db.by_oracle_id(self.source_id)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        first, second = ir.faces[0].nodes
        self.assertEqual("fixed-typed-effect-public-attack-trigger-v1", first.template_id)
        self.assertEqual(GOADED_DAMAGE_TEMPLATE, second.template_id)
        self.assertTrue(first.lowerable and second.lowerable)
        attack, hit = sorted(game.engine.semantics.programs_for_oracle(self.source_id), key=lambda p: p.event)
        self.assertEqual(("creature.attacks", "damage.dealt"), (attack.event, hit.event))
        self.assertEqual("opposing_controller", attack.target_schema["controller_relation"])
        self.assertEqual(first.target_schema, attack.target_schema)
        self.assertEqual(["goad", "grant_declaration_restriction_until_end_of_turn"],
                         [effect["op"] for effect in attack.effects])
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in (attack, hit)))
        self.assertEqual(GOADED_DAMAGE_DEPENDENCIES, goaded_damage_treasure_dependencies(hit))
        self.assertIsNone(hit.target_schema)
        self.assertIn("one_or_more_event_batch", hit.coverage)
        self.assertEqual("Treasure Token", hit.effects[0]["name"])
        self.assertEqual(1, hit.effects[0]["quantity"])

    def _attack_game(self, *, team=False, vigilance=False, take_control=None):
        game = self.session(12781002 + int(team))
        if team:
            self._teams(game)
        source = self.add(game.engine, self.source_name, zone="hand")
        first = self._attacker(game, "Grizzly Bears", "A", "first")
        second = self._attacker(game, "Grizzly Bears", "A", "second")
        body = self._attacker(game, "Serra Angel" if vigilance else "Grizzly Bears", "B", "victim")
        self._attacker(game, "Grizzly Bears", "B", "spare")
        self._attacker(game, "Grizzly Bears", "C", "ally")
        self.add(game.engine, "Plains", seat="B", ref="response-land")
        blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        if take_control is not None:
            self.add(game.engine, "Vedalken Orrery", seat=take_control)
            steal = self.add(game.engine, "Confiscate", seat=take_control, zone="hand", ref="new-controller")
            self.assert_closed(game, steal)
            for number in range(6):
                self.add(game.engine, "Island", seat=take_control, ref=f"control-mana-{number}")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2, "R": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(first, "B"), (second, "D")])
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
        return game, source, first, body, blink

    def test_goadtreasure_attack_batch(self):
        game, source, first, body, blink = self._attack_game(team=True)
        for target_set_index, illegal in enumerate(([], [first.ref], ["ally"], ["response-land"], [body.ref, "spare"])):
            with self.subTest(target_set_index=target_set_index):
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": "choose", "targets": illegal})
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual(["A"], list(game.state.pending_decision.actors))
        self.target(game, "A", [body.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        prior = body.logical_object_id
        self.cast(game, "B", blink, [body.ref])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
        self.assertNotEqual(prior, game.state.cards[body.object_id].logical_object_id)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[body.object_id].goaded_by)
        self.assertFalse(game.state.cards["fixture:spare"].goaded_by)
        self.replay(game, load=True)

        # Same creature and incarnation, but a different controller at resolution.
        for seat in ("C", "D"):
            with self.subTest(new_controller=seat):
                game, source, _, body, _ = self._attack_game(team=True, take_control=seat)
                self.target(game, "A", [body.ref])
                self.assertEqual(1, self.trigger_count(game, source))
                original = body.logical_object_id
                self.cast_for(game, seat, game.state.cards["fixture:new-controller"], [body.ref])
                self.resolve_top(game)
                current = game.state.cards[body.object_id]
                self.assertEqual((original, seat), (current.logical_object_id, current.controller))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(("A",) if seat == "D" else (),
                                 active_goading_players(game.engine, game.state.cards[body.object_id]))
                self.assertFalse(game.state.cards["fixture:spare"].goaded_by)
                self.replay(game, load=True)

    def test_goadtreasure_timing(self):
        game, source, first, body, _ = self._attack_game(vigilance=True)
        self.target(game, "A", [body.ref])
        self.assertFalse(active_goading_players(game.engine, body))
        self.resolve_top(game)
        self.assertEqual(("A",), active_goading_players(game.engine, game.state.cards[body.object_id]))
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers"
                   and "pilot:B" in g.pending_principals())
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": "block", "blocks": {body.ref: first.ref}})
        self._act(game, "B", action_id="block", blocks={})
        self._advance(game, lambda g: g.state.active_player == "B"
                      and g.state.pending_decision.kind == "combat.attackers")
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": "attack", "attackers": {body.ref: "A"}})
        self._act(game, "B", action_id="attack", attackers={body.ref: "C"})
        self._damage_window(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        ally = game.state.cards["fixture:ally"]
        self._declare(game, "C", [(ally, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        self._act(game, "B", action_id="block", blocks={body.ref: ally.ref})
        self.assertEqual(("A",), active_goading_players(game.engine, game.state.cards[body.object_id]))
        self._advance(game, lambda g: g.state.active_player == "A")
        self.assertFalse(active_goading_players(game.engine, game.state.cards[body.object_id]))
        self.replay(game, load=True)

    def test_goadtreasure_dealer(self):
        # A supplies the attachment, B deals damage, C is damaged and D observes.
        for remove in ("before", "after", "self"):
            with self.subTest(remove=remove):
                game = self.session(12781010 + int(remove == "after"))
                source = self.add(game.engine, self.source_name, seat="D")
                body = self._attacker(game, "Grizzly Bears", "B", "foreign-dealer")
                other = self._attacker(game, "Grizzly Bears", "B", "ordinary-dealer")
                aura = self.add(game.engine, "Shiny Impetus", zone="hand")
                remove_aura = self.add(game.engine, "Disenchant", seat="C", zone="hand")
                self.add(game.engine, "Plains", seat="C")
                self.add(game.engine, "Wastes", seat="C")
                scenario.prepare_checkpoint(self, game, source, aura, mana={"C": 2, "R": 1})
                self.cast(game, "A", aura, [body.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(("A",), active_goading_players(game.engine, game.state.cards[body.object_id]))
                self._declare(game, "B", [(body, "D" if remove == "self" else "C"), (other, "A")])
                if remove == "self":
                    self._damage_window(game)
                    self.assertLess(game.state.players["D"].life, 40)
                    self.assertFalse(self._observed(game, source))
                    self.replay(game, load=True)
                    continue
                if remove == "after":
                    self._damage_window(game)
                    self.assertEqual(1, self.trigger_count(game, source))
                self.cast(game, "C", remove_aura, [aura.ref])
                self.resolve_top(game)
                self.assertFalse(active_goading_players(game.engine, game.state.cards[body.object_id]))
                if remove == "before":
                    self._damage_window(game)
                self.assertEqual(int(remove == "after"), self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(int(remove == "after"), len(self._tokens(game, "D")))
                self.replay(game, load=True)

    def test_goadtreasure_recipient(self):
        for n, mode in enumerate(("team", "prevent", "redirect")):
            with self.subTest(mode=mode):
                game, source, bodies, answer = self._combat(12781020 + n, mode=mode)
                self._declare(game, "B", [(bodies[0], "C")])
                if answer is not None:
                    self.cast(game, "C", answer)
                    if mode == "redirect":
                        self.assertIsNotNone(self.resolve(game))
                        self._act(game, "C", action_id="choose", objects=["redirect-walker"])
                    self.assertIsNone(self.resolve(game))
                self._damage_window(game)
                self.assertEqual(38 if mode == "team" else 40, game.state.players["C"].life)
                if mode == "redirect":
                    self.assertEqual(2, game.state.cards["fixture:redirect-walker"].counters["loyalty"])
                self.assertFalse(self._observed(game, source))
                self.assertFalse(self._tokens(game))
                self.replay(game, load=True)
        game = self.session(12781024)
        source = self.add(game.engine, self.source_name, seat="D")
        body = self._attacker(game, "Prodigal Pyromancer", "B", "pinger")
        spell = self.add(game.engine, "Disrupt Decorum", zone="hand")
        scenario.prepare_checkpoint(self, game, source, spell, mana={"C": 2, "R": 2})
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        ping, = [x for x in actions if x["id"].startswith(f"activate:{body.ref}:")]
        self._act(game, "B", action_id=ping["id"], pay="auto", targets=["C"])
        self.resolve_top(game)
        self.assertEqual(39, game.state.players["C"].life)
        self.assertFalse(self._observed(game, source))
        self.assertFalse(self._tokens(game, "D"))
        self.replay(game, load=True)

    def test_goadtreasure_grouping(self):
        for n, (mode, recipients, expected) in enumerate((
                ("ordinary", "CC", 1), ("counter", "CD", 2), ("throne", "CC", 2))):
            with self.subTest(mode=mode):
                game, source, bodies, answer = self._combat(12781030 + n, count=2, mode=mode)
                self._declare(game, "B", list(zip(bodies, recipients)))
                self._damage_window(game)
                items = self._observed(game, source)
                self.assertEqual(expected, len(items))
                self.assertEqual(set(recipients), {i.context["player"] for i in items})
                self.assertEqual(1, len({i.context["event_id"] for i in items}))
                self.assertEqual(len(set(recipients)), len({i.context["one_or_more_aggregation_id"] for i in items}))
                self.assertFalse(self._tokens(game))
                if mode == "counter":
                    self.cast(game, "C", answer, [items[-1].ref])
                    self.resolve_top(game)
                    self.assertEqual([items[0].ref], [i.ref for i in game.state.stack])
                    expected -= 1
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, len(self._tokens(game)))
                self.replay(game, load=True)
        game, source, bodies, _ = self._combat(12781033, dealer="Fencing Ace")
        self._declare(game, "B", [(bodies[0], "C")])
        batches = set()
        for count in (1, 2):
            self._damage_window(game)
            hit, = self._observed(game, source)
            batches.add(hit.context["event_id"])
            self.resolve_top(game)
            self.assertEqual(count, len(self._tokens(game)))
        self.assertEqual(2, len(batches))
        self.replay(game, load=True)
        game, source, bodies, _ = self._combat(12781034, mode="extra")
        self._declare(game, "B", [(bodies[0], "C")])
        self._damage_window(game)
        first, = self._observed(game, source)
        self.resolve_top(game)
        self.until(game, lambda g: g.state.phase == "postcombat_main"
                   and g.state.pending_decision.kind == "priority")
        self.cast(game, "B", game.state.cards["fixture:extra-combat"])
        self.assertIsNone(self.resolve(game))
        self._declare(game, "B", [(bodies[0], "C")])
        self._damage_window(game)
        second, = self._observed(game, source)
        self.assertNotEqual(first.context["event_id"], second.context["event_id"])
        self.resolve_top(game)
        self.assertEqual(2, len(self._tokens(game)))
        self.replay(game, load=True)

    def test_goadtreasure_treasure(self):
        for i, mode in enumerate(("ordinary", "double")):
            with self.subTest(mode=mode):
                game, source, bodies, _ = self._combat(12781040 + i, mode=mode)
                self._declare(game, "B", [(bodies[0], "C")])
                self._damage_window(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertFalse(self._tokens(game))
                self.resolve_top(game)
                tokens = self._tokens(game)
                self.assertEqual(i + 1, len(tokens))
                self.assertTrue(all(t.owner == "A" and not t.tapped for t in tokens))
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                ability, = [a for a in actions if a["id"].startswith("activate:" + tokens[0].ref + ":")]
                self.assertTrue(ability["mana_ability"])
                self._act(game, "A", action_id=ability["id"], pay="auto", mana_output={"G": 1})
                self.assertEqual(1, game.state.players["A"].mana_pool["G"])
                self.assertEqual(i, len(self._tokens(game)))
                self.replay(game, load=True)

    def test_goadtreasure_rani(self):
        game, source, bodies, _ = self._combat(12781050, count=2, mode="rani")
        self._declare(game, "B", [(body, "C") for body in bodies])
        self._damage_window(game)
        # B is active. D's separate investigations precede A's aggregate on the stack.
        self.assertEqual(["D", "D", "A"], [i.controller for i in game.state.stack])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertTrue(all(i.context["goaded_creature_hit_opponent"] is True for i in game.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self._tokens(game)))
        self.assertEqual(2, len(self._tokens(game, "D", "Clue")))
        self.replay(game, load=True)

    def test_goadtreasure_replay(self):
        game, source, bodies, bounce = self._combat(12781060, mode="bounce")
        game = self.replay(game, load=True)
        command = {"action_id": "attack", "attackers": {bodies[0].ref: "C"}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        self._act(game, "B", **command)
        self._damage_window(game)
        item, = self._observed(game, source)
        self.assertEqual(("A", "C", []), (item.controller, item.context["player"], list(item.targets)))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        self.cast(game, "C", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertEqual([item.ref], [i.ref for i in game.state.stack])
        self.resolve_top(game)
        self.assertEqual(1, len(self._tokens(game)))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn("private-test-mountain", json.dumps(game.packet(viewer, full=True)))
        self.assertIn("private-test-mountain", json.dumps(game.packet("pilot:D", full=True)))
        self.replay(game, load=True)

    def test_goadtreasure_closure(self):
        import copy
        from dataclasses import replace
        from unittest.mock import patch

        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.goad_capability_shapes import GOADED_DAMAGE_DEPENDENCIES
        from quorune.semantics import SemanticRegistry
        from scripts.update_capability_evidence import discover_tests

        profile = "commander_review"
        card = self.db.by_oracle_id(self.source_id)
        template = "goaded-combat-damage-per-opponent-treasure-v1"
        for old, new in (("one or more goaded", "one or more attacking"),
                         ("combat damage", "damage"), ("your opponents", "the players"),
                         ("a Treasure token", "two Treasure tokens")):
            with self.subTest(change=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=profile)
                self.assertNotIn(template, [n.template_id for n in ir.faces[0].nodes])

        game, source, bodies, _ = self._combat(12781077)
        attack, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                   if p.event == "creature.attacks"]
        for attack_index, delta in enumerate(({"target_schema": {**attack.target_schema, "controller_relation": "opponent"}},
                      {"target_schema": {**attack.target_schema, "count": True}},
                      {"coverage": [c for c in attack.coverage if c != "opposing_controller_goad_block"]},
                      {"effects": list(reversed(attack.effects))})):
            with self.subTest(attack_index=attack_index):
                invalid = bind_semantic_program_runtime(replace(attack, **delta),
                                                        capability_registry=self.registry, profile=profile)
                self.assertFalse(invalid["strict"], invalid["blockers"])
        hit, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                if p.event == "damage.dealt"]
        for hit_index, changes in enumerate(({"event": "creature.attacks"},
                        {"coverage": [v for v in hit.coverage if v != "one_or_more_event_batch"]},
                        {"event_condition": {"field": "combat", "op": "eq", "value": True}},
                        {"effects": [{**hit.effects[0], "quantity": 2}]},
                        {"effects": [{**hit.effects[0], "controller": "$target.0"}]})):
            with self.subTest(hit_index=hit_index):
                result = bind_semantic_program_runtime(replace(hit, **changes),
                                                       capability_registry=self.registry, profile=profile)
                self.assertFalse(result["strict"])
                self.assertTrue(any("runtime_goaded_damage_treasure:invalid" in b for b in result["blockers"]),
                                result["blockers"])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        investigation = "trigger.the_rani.goaded_combat_damage_investigate"
        for capability in (*GOADED_DAMAGE_DEPENDENCIES, investigation):
            with self.subTest(withdrawn=capability):
                withdrawn = copy.deepcopy(raw)
                row, = [r for r in withdrawn["capabilities"] if r["id"] == capability]
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withheld in goaded damage test"],
                           dependency_fail_closed_status="not_run")
                registry = build_verified_capability_registry(
                    withdrawn, declaration_source=declarations, discovered_test_ids=known)
                ir = compile_oracle_card(card, capability_registry=registry, capability_profile=profile)
                blockers = [b for r in ir.material_residuals if r.span.line == 2 for b in r.blockers]
                program = compile_best_available_card_program(
                    self.db, card, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile=profile)
                binding = bind_card_program_runtime(program, capability_registry=registry, profile=profile)
                if capability == investigation:
                    self.assertFalse(blockers)
                    self.assertTrue(binding["strict_capability_ready"])
                    continue
                self.assertTrue(any("status:" + capability + ":blocked" in b for b in blockers), blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers))
                self.assertFalse(binding["strict_capability_ready"])
                if capability == PUPPET_MASTER_CAPABILITY:
                    self.assertTrue(ir.faces[0].nodes[0].lowerable and ir.faces[0].nodes[0].exact)
                    self.assertTrue(registry.closure((investigation,), profile=profile).trusted)

        def observe(session):
            self._declare(session, "B", [(bodies[0], "C")])
            self._damage_window(session)
            self.assertEqual(38, session.state.players["C"].life)
            self.assertIsNone(self.resolve(session))
            return len(self._tokens(session))

        omitted = self.replay(game, load=True)
        restored = self.replay(game, load=True)
        self.assertEqual(1, observe(game))
        with patch("quorune.semantic_runtime.combat_triggers_06_runtime.goaded_combat_hit",
                   return_value=False):
            self.assertEqual(0, observe(omitted))
        self.assertEqual(1, observe(restored))
        self.replay(restored, load=True)
