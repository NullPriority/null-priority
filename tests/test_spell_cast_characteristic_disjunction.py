"""Spell-cast disjunctions use one immutable occurrence for all alternatives."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import bound_native_database_setup, finish_native_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.object_query import exact_numeric_characteristic
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.spell_cast_events import CREATURE_GROWTH_CAST_CAPABILITY, creature_growth_cast_condition


CARD = "Sram, Senior Edificer"
GROWTH_CARD = "Gwenna, Eyes of Gaea"
PROFILE = "commander_review"


class SpellCastCharacteristicDisjunctionTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="spell-cast-characteristic-disjunction.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "spell-cast-characteristic-disjunction-cards.json",
            "ability-kind-cost-modifier-cards.json",
            "ability-source-counter-cards.json",
            "activation-result-views-cards.json",
            "any-number-target-cards.json",
            "grouped-choose-one-cards.json",
            "creature-spell-growth-cards.json",
        ),
        deck_name="Spell-cast characteristic disjunction",
    )

    def ready_source(self, game, *, owner="A"):
        source = self.add(game.engine, CARD, seat=owner)
        if owner != "A":
            game.engine.change_control(source.object_id, "A", reason="Borrowed source fixture")
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        return source

    def assert_above_spell(self, game, source, spell):
        root, trigger = game.state.stack
        self.assertEqual(spell.object_id, root.card_object_id)
        self.assertEqual(("triggered_ability", "A", source.object_id, []),
                         (trigger.kind, trigger.controller, trigger.source_object_id, trigger.targets))
        self.assertEqual(root.ref, trigger.context["stack"])

    @staticmethod
    def draws_since(game, offset):
        return [event.actor for event in game.state.events[offset:] if event.code == "card.draw"]

    def test_actual_all_three_subtypes_trigger_draw_and_aura_counter_does_not_cancel_it(self):
        game = self.session(60102091)
        source = self.ready_source(game, owner="D")
        aura = self.add(game.engine, "Pacifism", zone="hand")
        equipment = self.add(game.engine, "Bonesplitter", zone="hand")
        vehicle = self.add(game.engine, "Sky Skiff", zone="hand")
        plain = self.add(game.engine, "Ornithopter", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.prepare(game, mana={"C": 4, "W": 1})
        game.state.players["B"].mana_pool.update({"U": 2})
        self.checkpoint(game)

        offset = len(game.state.events)
        self.cast(game, "A", aura, [source.ref])
        self.assert_above_spell(game, source, aura)
        self.assertEqual([], self.draws_since(game, offset))
        self.cast(game, "B", counter, [game.state.stack[0].ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A"], self.draws_since(game, offset))
        draw = game.state.cards[game.state.players["A"].zones["hand"][-1]].ref
        self.assertIn(draw, json.dumps(game.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(draw, json.dumps(game.packet(principal, full=True)))

        offset = len(game.state.events)
        for spell in (equipment, vehicle):
            self.cast(game, "A", spell)
            self.assert_above_spell(game, source, spell)
            self.resolve_top(game)
            self.assertEqual("stack", game.state.cards[spell.object_id].zone)
            self.assertIsNone(self.resolve(game))
        self.cast(game, "A", plain)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A", "A"], self.draws_since(game, offset))
        self.replay(game, load=True)

    def test_opposing_equipment_and_uncast_controller_copy_do_not_trigger(self):
        game = self.session(60102092)
        source = self.ready_source(game)
        equipment = self.add(game.engine, "Bonesplitter", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"C": 1})
        offset = len(game.state.events)
        self.cast(game, "B", equipment)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(1, len(game.state.stack))
        original = game.state.stack[0]
        copy = game.engine._copy_stack_item(
            controller="A", target=original, targets=(), target_groups={},
            reason="Qualifying but uncast Equipment copy fixture",
        )
        self.assertEqual(("spell_copy", "A"), (copy.kind, copy.controller))
        self.assertEqual(0, self.trigger_count(game, source))
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], self.draws_since(game, offset))
        self.replay(game, load=True)

    def test_whole_card_trust_and_unrepresented_list_boundaries(self):
        card = self.db.lookup(CARD, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_card(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("spell.cast", node.event)
        self.assertEqual((card.oracle_text, 0, len(card.oracle_text)), (node.text, node.span.start, node.span.end))
        self.assertIn("trigger.event.normalized_spell_cast", node.capability_dependencies)
        self.assertIsNone(node.target_schema)
        self.assertEqual(
            {"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"any": [{"field": "subtypes", "op": "contains_any", "value": [kind]}
                         for kind in ("aura", "equipment", "vehicle")]},
            ]},
            node.event_condition,
        )
        report, _semantics = register_card(self.db, self.registry, CARD)
        self.assertTrue(report["strict_capability_ready"], report)
        self.assertEqual("capability_closed", report["trust_basis"])
        for variants in (
            "Aura, Equipment, or Equipment", "Aura, Equipment, or InventedSubtype",
            "Aura, Equipment, and Vehicle", "Aura, Equipment, Vehicle, or Saga",
        ):
            changed = replace(card, oracle_text=card.oracle_text.replace("Aura, Equipment, or Vehicle", variants))
            self.assertNotEqual("exact", compile_card(changed).status, variants)
        with patch("quorune.compiler.spell_cast_predicates._spell_cast_characteristic_query", return_value=None):
            self.assertNotEqual("exact", compile_card(card).status)

    def growth_source(self, game, *, owner="A"):
        source = self.add(game.engine, GROWTH_CARD, seat=owner)
        if owner != "A":
            game.engine.change_control(source.object_id, "A", reason="Borrowed growth source fixture")
        source.acquired_control_turn_count = -1
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        return source

    def test_gwenna_cast_threshold_keeps_the_complete_ordered_source_result(self):
        card = self.db.lookup(GROWTH_CARD, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        binding, semantics = register_card(self.db, self.registry, GROWTH_CARD)
        self.assertTrue(binding["strict_capability_ready"], binding)
        trigger, = [program for program in semantics.programs_for_oracle(card.oracle_id) if program.event == "spell.cast"]
        self.assertEqual(creature_growth_cast_condition(), trigger.event_condition)
        self.assertIn(CREATURE_GROWTH_CAST_CAPABILITY, trigger.capability_dependencies)
        for changed in (replace(trigger, event_condition=None),
                        replace(trigger, effects=tuple(reversed(trigger.effects)))):
            with self.subTest(effects=changed.effects):
                self.assertFalse(bind_semantic_program_runtime(
                    changed, capability_registry=self.registry, profile=PROFILE,
                )["strict"])

    def test_gwenna_supported_trigger_mutation_is_detected(self):
        card = self.db.lookup(GROWTH_CARD, fuzzy=False)
        with patch("quorune.compiler.early_typed_event_nodes._creature_growth_cast_node", return_value=None):
            result = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertNotEqual("exact", result.status)
        self.assertTrue(result.material_residuals)

    def test_gwenna_funds_a_creature_and_untaps_after_its_spell_is_countered(self):
        game = self.session(160001)
        source = self.growth_source(game, owner="D")
        wurm = self.add(game.engine, "Spined Wurm", zone="hand")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.prepare(game, mana={"C": 3})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": "cast:" + growth.ref, "targets": [source.ref], "pay": "auto"})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", wurm)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assert_above_spell(game, source, wurm)
        self.cast(game, "B", counter, [game.state.stack[0].ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[wurm.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        original = game.state.cards[source.object_id]
        self.assertEqual(1, original.counters["+1/+1"])
        self.assertFalse(original.tapped)
        self.replay(game, load=True)

    def test_gwenna_star_power_is_read_after_the_spell_leaves_hand(self):
        for hand_size, qualifying in ((5, False), (6, True)):
            with self.subTest(hand_size=hand_size):
                game = self.session(160010 + hand_size)
                source = self.growth_source(game)
                maro = self.add(game.engine, "Maro", zone="hand")
                self.prepare(game, mana={"C": 2, "G": 2})
                hand = game.state.players["A"].zones["hand"]
                cards = [oid for oid in hand if oid != maro.object_id]
                self.assertGreaterEqual(len(cards), hand_size - 1)
                for oid in cards[hand_size - 1:]:
                    game.engine.move_card(oid, "library", reason="Fixture sets the exact opening hand size", log=False)
                self.checkpoint(game)
                self.assertEqual(hand_size, len(hand))
                self.cast(game, "A", maro)
                actual = game.state.cards[maro.object_id]
                self.assertEqual(hand_size - 1, exact_numeric_characteristic(
                    actual, game.engine._effective_card_data(actual), "power",
                ))
                self.assertEqual(int(qualifying), self.trigger_count(game, source))
                self.settle(game)
                self.assertEqual(int(qualifying), game.state.cards[source.object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_gwenna_ignores_an_opponents_qualifying_spell(self):
        game = self.session(160030)
        source = self.growth_source(game)
        wurm = self.add(game.engine, "Spined Wurm", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"C": 4, "G": 1})
        self.cast(game, "B", wurm)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.replay(game, load=True)

    def test_gwenna_untap_follows_prevented_counters_and_ignores_a_returned_source(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game = self.session(160040 + blink)
                source = self.growth_source(game)
                wurm = self.add(game.engine, "Spined Wurm", zone="hand")
                if blink:
                    response = self.add(game.engine, "Cloudshift", zone="hand")
                    self.assert_closed(game, response)
                else:
                    self.add(game.engine, "Solemnity", seat="C")
                source.tapped = True
                scenario.prepare_checkpoint(self, game, mana={"C": 4, "G": 1, "W": 1})
                self.cast_for(game, "A", wurm, reserve={"W": 1} if blink else None)
                self.assert_above_spell(game, source, wurm)
                old_identity = source.logical_object_id
                if blink:
                    self.assertEqual(1, game.state.players["A"].mana_pool.get("W", 0))
                    self.cast(game, "A", response, [source.ref])
                    self.resolve_top(game)
                    returned = game.state.cards[source.object_id]
                    self.assertEqual("battlefield", returned.zone)
                    self.assertNotEqual(old_identity, returned.logical_object_id)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                actual = game.state.cards[source.object_id]
                self.assertFalse(actual.tapped)
                self.assertEqual(0, actual.counters.get("+1/+1", 0))
                self.replay(game, load=True)


_OPPOSING_CAST_CARDS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "3fd23519-ef40-4c84-9407-2626d0c0d792",
            "name": "Chimeric Egg", "mana_cost": "{3}", "cmc": 3.0,
            "type_line": "Artifact",
            "oracle_text": (
                "Whenever an opponent casts a nonartifact spell, put a charge counter on this "
                "artifact.\nRemove three charge counters from this artifact: This artifact becomes a 6/6 "
                "Construct artifact creature with trample until end of turn."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2004-02-06", "colors": [], "color_identity": [], "keywords": [], "faces": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal", "modern": "legal",
                "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
                "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "not_legal", "predh": "legal",
                "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "a5d3af88-2ca6-4e3d-8b6e-67482136a5c9",
            "name": "Witchstalker", "mana_cost": "{1}{G}{G}", "cmc": 3.0,
            "type_line": "Creature — Wolf",
            "oracle_text": (
                "Hexproof (This creature can't be the target of spells or abilities your opponents "
                "control.)\nWhenever an opponent casts a blue or black spell during your turn, put a +1/+1 "
                "counter on this creature."
            ),
            "power": "3", "toughness": "3", "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2013-07-19", "colors": ["G"], "color_identity": ["G"], "keywords": ["Hexproof"],
            "faces": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal", "modern": "legal",
                "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
                "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal", "predh": "not_legal",
                "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "3fd23519-ef40-4c84-9407-2626d0c0d792",
            "published_at": "2008-08-01", "source": "wotc",
            "comment": (
                "A noncreature permanent that turns into a creature can attack, and its {T} abilities can "
                "be activated, only if its controller has continuously controlled that permanent since the "
                "beginning of their most recent turn. It doesn't matter how long the permanent has been a "
                "creature."
            ),
        },
        {
            "oracle_id": "a5d3af88-2ca6-4e3d-8b6e-67482136a5c9",
            "published_at": "2013-07-01", "source": "wotc",
            "comment": (
                "If an opponent casts a copy of a card that’s blue or black during your turn (as opposed "
                "to putting a copy of such a spell directly on the stack), the ability will also trigger. "
                "Check for the word “cast” in the effect that creates the copy."
            ),
        },
        {
            "oracle_id": "a5d3af88-2ca6-4e3d-8b6e-67482136a5c9",
            "published_at": "2013-07-01", "source": "wotc",
            "comment": (
                "The counter will be put on Witchstalker before the spell cast by an opponent resolves."
            ),
        },
    ],
}


class OpposingCastCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = (
            "Isamaru, Hound of Konda", "Plains", "Island", "Swamp", "Forest", "Memnite", "Grizzly Bears",
            "Merfolk of the Pearl Trident", "Reach Through Mists", "Twincast", "Jump", "Disfigure",
            "Giant Growth", "Unsummon", "Cloudshift",
        )
        fixture = folder / "opposing-casts.json"
        fixture.write_text(json.dumps({
            **_OPPOSING_CAST_CARDS,
            "cards": [*_OPPOSING_CAST_CARDS["cards"], *(shared[name] for name in support)],
        }), encoding="utf-8")
        database = folder / "opposing-casts.sqlite3"
        build_fixture_database([
            fixture,
            write_fixture_card_subset(fixtures, folder, "fixed-emblem-event-cards.json", {"Void Rend"}),
            write_fixture_card_subset(fixtures, folder, "linked-instant-copy-cards.json", {"Isochron Scepter"}),
        ], database)
        finish_native_database(cls, database, deck_name="Opposing casts")

    def fund(self, game, seat, colors):
        lands = {"W": "Plains", "U": "Island", "B": "Swamp", "G": "Forest"}
        for i, color in enumerate(colors):
            self.add(game.engine, lands[color], seat=seat, ref=f"land-{seat}-{i}")

    def test_exact_opponent_predicates_bind_one_source_counter_and_reject_extra_filters(self):
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        for name, counter, conditions in (
            ("Chimeric Egg", "charge", [
                {"not": {"field": "types", "op": "contains_any", "value": ["artifact"]}},
            ]),
            ("Witchstalker", "+1/+1", [
                {"any": [{"field": "colors", "op": "contains_any", "value": [color]} for color in "BU"]},
                {"field": "active_player", "op": "eq", "value": "$source.controller"},
            ]),
        ):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                trigger, = [node for node in ir.faces[0].nodes if node.event == "spell.cast"]
                self.assertEqual(("battlefield", None), (trigger.active_zone, trigger.target_schema))
                self.assertEqual({"all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"}, *conditions,
                ]}, trigger.event_condition)
                self.assertIn("trigger.event.normalized_spell_cast", trigger.capability_closure)
                effect, = trigger.effects
                self.assertEqual(("place_counters", "$source.zone_object", counter, 1),
                                 (effect["op"], effect["card"], effect["counter"], effect["amount"]))
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                program, = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "spell.cast"]
                bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
                self.assertTrue(bound["strict"], bound)
                changed = replace(card, oracle_text=card.oracle_text.replace("casts a ", "casts a face-down "))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def resolve_counter(self, game, source, spell, counter, before):
        root, trigger = game.state.stack
        self.assertEqual(spell.object_id, root.card_object_id)
        self.assertEqual((1, "A", root.ref), (self.trigger_count(game, source), trigger.controller,
                                             trigger.context["stack"]))
        self.assertEqual(before, game.state.cards[source.object_id].counters.get(counter, 0))
        self.resolve_top(game)
        self.assertEqual(before + 1, game.state.cards[source.object_id].counters[counter])
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertIsNone(self.resolve(game))

    def test_three_opposing_casts_pay_for_animation_but_only_an_old_source_can_attack(self):
        for fresh in (False, True):
            with self.subTest(fresh=fresh):
                game = self.session(60340800 + fresh)
                game.state.config.semantic_policy = "trusted_only"
                egg = self.add(game.engine, "Chimeric Egg", zone="hand" if fresh else "battlefield")
                if not fresh:
                    egg.acquired_control_turn_count = -1
                bear = self.add(game.engine, "Grizzly Bears")
                bear.acquired_control_turn_count = -1
                own = self.add(game.engine, "Jump", zone="hand")
                spells = [self.add(game.engine, "Reach Through Mists", seat="B", zone="hand", ref=f"mist-{i}")
                          for i in range(3)]
                self.fund(game, "A", "UUUU")
                self.fund(game, "B", "UUU")
                game.engine.move_card(game.state.players["A"].zones["hand"][0], "library", log=False)
                scenario.prepare_checkpoint(self, game, egg)
                if fresh:
                    self.cast_for(game, "A", egg)
                    self.assertIsNone(self.resolve(game))
                self.cast_for(game, "A", own, [bear.ref])
                self.assertEqual(0, self.trigger_count(game, egg))
                self.assertIsNone(self.resolve(game))
                for i, spell in enumerate(spells):
                    self.cast_for(game, "B", spell)
                    self.resolve_counter(game, egg, spell, "charge", i)
                    if i == 1:
                        self.priority(game, "A")
                        source = game.state.cards[egg.object_id]
                        ability, = game.engine._activated_abilities(source)
                        action = f"activate:{source.ref}:{ability.ability_id}"
                        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                        self.assertNotIn(action, [r["id"] for r in actions])
                        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": action})
                self.priority(game, "A")
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, "pay": "auto"})
                self.assertNotIn("charge", game.state.cards[egg.object_id].counters)
                self.assertEqual(1, len(game.state.stack))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                source = game.state.cards[egg.object_id]
                types = game.engine._type_parts(game.engine._effective_card_data(source)["type_line"])
                self.assertEqual(({"artifact", "creature"}, {"construct"}), types[:2])
                self.assertIn("trample", game.engine._combat_keywords(source))
                self.assertEqual((6, 6), tuple(game.engine._numeric_stat(source.object_id, stat)
                                               for stat in ("power", "toughness")))
                if fresh:
                    self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}},
                    )
                self.attack(game, [] if fresh else [(source, "B")])
                self.until(game, lambda g: g.state.active_player != "A")
                self.assertEqual(40 if fresh else 34, game.state.players["B"].life)
                source = game.state.cards[egg.object_id]
                types = game.engine._type_parts(game.engine._effective_card_data(source)["type_line"])
                self.assertEqual(({"artifact"}, set()), types[:2])
                self.assertNotIn("trample", game.engine._combat_keywords(source))
                self.replay(game, load=True)

    def test_opposing_artifact_creature_and_blue_creature_on_another_turn(self):
        game = self.session(60340802)
        egg = self.add(game.engine, "Chimeric Egg")
        wolf = self.add(game.engine, "Witchstalker")
        artifact = self.add(game.engine, "Memnite", seat="B", zone="hand")
        blue = self.add(game.engine, "Merfolk of the Pearl Trident", seat="B", zone="hand")
        self.fund(game, "B", "U")
        scenario.prepare_checkpoint(self, game, egg, wolf, actor="B", active="B")
        self.cast_for(game, "B", artifact)
        self.assertEqual(0, self.trigger_count(game, egg))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "B", blue)
        self.assertEqual(0, self.trigger_count(game, wolf))
        self.resolve_counter(game, egg, blue, "charge", 0)
        self.assertNotIn("+1/+1", game.state.cards[wolf.object_id].counters)
        self.replay(game, load=True)

    def test_blue_or_black_once_per_opposing_cast_on_source_controllers_turn(self):
        game = self.session(60340803)
        game.state.config.semantic_policy = "trusted_only"
        wolf = self.add(game.engine, "Witchstalker", seat="D")
        game.engine.change_control(wolf.object_id, "A", reason="Controlled by the active player")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        own = self.add(game.engine, "Jump", zone="hand", ref="own-jump")
        green, blue, black, both = [
            self.add(game.engine, name, seat="B", zone="hand")
            for name in ("Giant Growth", "Jump", "Disfigure", "Void Rend")
        ]
        self.fund(game, "A", "U")
        self.fund(game, "B", "GUBWUB")
        scenario.prepare_checkpoint(self, game, wolf)
        self.cast_for(game, "A", own, [wolf.ref])
        self.assertEqual(0, self.trigger_count(game, wolf))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "B", green, [bear.ref])
        self.assertEqual(0, self.trigger_count(game, wolf))
        self.assertIsNone(self.resolve(game))
        for i, spell in enumerate((blue, black, both)):
            self.cast_for(game, "B", spell, [bear.ref])
            if spell is both:
                self.assertEqual({"W", "U", "B"}, set(game.state.stack[-1].context["colors"]))
                game = self.replay(game, load=True)
            self.resolve_counter(game, wolf, spell, "+1/+1", i)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual((6, 6), tuple(game.engine._numeric_stat(wolf.object_id, stat)
                                       for stat in ("power", "toughness")))
        self.replay(game, load=True)

    def test_hexproof_rejects_opponent_and_blink_leaves_the_new_creature_unmarked(self):
        game = self.session(60340804)
        wolf = self.add(game.engine, "Witchstalker")
        original = wolf.logical_object_id
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand", ref="private-response")
        self.fund(game, "A", "W")
        self.fund(game, "B", "U")
        scenario.prepare_checkpoint(self, game, wolf, actor="B")
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {
            "action_id": "cast:" + bounce.ref, "targets": [wolf.ref], "pay": "auto",
        })
        self.cast_for(game, "B", bounce, [bear.ref])
        self.assertEqual(1, self.trigger_count(game, wolf))
        self.assertIn(blink.ref, json.dumps(game.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(blink.ref, json.dumps(game.packet(principal, full=True)))
        self.cast_for(game, "A", blink, [wolf.ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, wolf))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[wolf.object_id]
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertEqual("battlefield", returned.zone)
        self.assertNotIn("+1/+1", returned.counters)
        self.assertEqual("hand", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_blue_spell_copied_directly_onto_the_stack_does_not_trigger(self):
        game = self.session(60340805)
        wolf = self.add(game.engine, "Witchstalker")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first")
        second = self.add(game.engine, "Grizzly Bears", seat="B", ref="second")
        jump = self.add(game.engine, "Jump", zone="hand")
        twin = self.add(game.engine, "Twincast", seat="B", zone="hand")
        self.fund(game, "A", "U")
        self.fund(game, "B", "UU")
        scenario.prepare_checkpoint(self, game, wolf)
        self.cast_for(game, "A", jump, [first.ref])
        original, = game.state.stack
        self.cast_for(game, "B", twin, [original.ref])
        self.assertEqual(1, self.trigger_count(game, wolf))
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[wolf.object_id].counters["+1/+1"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "targets": [second.ref]})
        self.assertEqual(("spell_copy", "B"), (game.state.stack[-1].kind, game.state.stack[-1].controller))
        self.assertEqual(0, self.trigger_count(game, wolf))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[wolf.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_casting_a_copy_of_a_blue_card_during_the_controllers_turn_triggers(self):
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        game = self.session(60340806)
        wolf = self.add(game.engine, "Witchstalker")
        scepter = self.add(game.engine, "Isochron Scepter", seat="D", zone="hand")
        blue = self.add(game.engine, "Reach Through Mists", seat="D", zone="hand", ref="hidden-imprint")
        self.fund(game, "D", "WWWW")
        # The active player and normal turn rotation must both start at D so A is next.
        game.state.last_normal_turn_player = "D"
        if game.state.current_turn is not None:
            game.state.current_turn = replace(game.state.current_turn, player="D")
        scenario.prepare_checkpoint(self, game, wolf, scepter, actor="D", active="D")
        imprint_turn = game.state.turn_sequence
        self.cast_for(game, "D", scepter)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(blue.ref, json.dumps(game.packet(principal, full=True)))
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "choose", "cards": [blue.ref]})
        self.assertEqual("exile", game.state.cards[blue.object_id].zone)
        QualifiedPublicHistoryNativeTests.until(
            self, game, lambda g: g.state.active_player == "A" and g.state.phase == "precombat_main",
        )
        self.assertEqual(imprint_turn + 1, game.state.turn_sequence)
        self.priority(game, "D")
        actions = game.packet("pilot:D", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = [r for r in actions if r["id"].startswith(f"activate:{scepter.ref}:")]
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": activation["id"], "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "choose", "choice": "copy"})
        self.assertEqual(0, self.trigger_count(game, wolf))
        option, = game.packet("pilot:D", full=True)["decision"]["ctx"]["cast_options"]
        copy, = [card for card in game.state.cards.values() if card.ref == option["card"]]
        self.assertTrue(copy.is_card_copy)
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:D", {
            "action_id": "choose", "choice": "cast", "cast": {"cost_option": option["id"], "targets": []},
        })
        self.resolve_counter(game, wolf, copy, "+1/+1", 0)
        self.assertEqual("exile", game.state.cards[blue.object_id].zone)
        self.replay(game, load=True)
