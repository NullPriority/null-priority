"""Pinned attachment returns and land animation through shared rules owners."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_granted_skulk import record
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.compiler.static_land_animation import static_land_animation_handler
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.reanimation_capability_shapes import attached_event_battlefield_return_runtime_dependencies
from scripts.build_test_database import build_fixture_database


class AttachedReturnCompilerTests(unittest.TestCase):
    def test_printed_attachment_returns_bind_the_departure_and_controller(self):
        registry = load_default_capability_registry()

        def compile_return(subject, body):
            source = replace(record(f"Enchant {subject}\n{body}", "Enchantment — Aura"), keywords=("Enchant",))
            ir = compile_oracle_card(source, capability_registry=registry)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            return next(node for node in ir.faces[0].nodes if node.kind == "triggered_ability")

        node = compile_return(
            "creature",
            "When enchanted creature dies, return that card to the battlefield under your control with a +1/+1 counter on it.",
        )
        effect, = node.effects
        self.assertEqual("$controller", effect["controller"])
        self.assertEqual("$context.card_zone_change_counter", effect["expected_zone_change_counter"])
        self.assertEqual("+1/+1", effect["entry_counter"])
        self.assertIsNone(node.target_schema)
        program = dict(effects=node.effects, active_zone=node.active_zone, event=node.event,
                       event_condition=node.event_condition, target_schema=node.target_schema,
                       capability_dependencies=())
        expected = {"zone.return.fixed_event_battlefield", "attachment.reference.current_or_lki",
                    "counter.producer.effect_entry", "zone.change.destination_replacement"}
        self.assertTrue(expected <= set(node.capability_dependencies))
        self.assertEqual(expected, set(attached_event_battlefield_return_runtime_dependencies(SimpleNamespace(**program))))
        for changed in ({"event": "creature.dies.self"}, {"event_condition": None},
                        {"effects": ({"op": "offer_optional_effect", "effects": [effect]},)}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                attached_event_battlefield_return_runtime_dependencies(SimpleNamespace(**{**program, **changed}))

        owner = compile_return(
            "creature", "When enchanted creature dies, return it to the battlefield tapped under its owner's control.",
        )
        self.assertEqual("$context.owner", owner.effects[0]["controller"])
        self.assertTrue(owner.effects[0]["tapped"])

        for subject, event in (("land", "dies"), ("artifact", "is put into a graveyard")):
            with self.subTest(subject=subject):
                node = compile_return(subject, f"When enchanted {subject} {event}, return that card to its owner's hand.")
                self.assertEqual("permanent.graveyard", node.event)
                self.assertIn({"field": "types", "op": "contains_any", "value": [subject]}, node.event_condition["all"])
                self.assertIn({"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}, node.event_condition["all"])
                self.assertEqual("$context.card_zone_change_counter", node.effects[0]["expected_zone_change_counter"])

    def test_retaining_land_animation_uses_closed_layers_and_attached_subject(self):
        text = "Enchanted land is a 2/2 blue Elemental creature with flying. It's still a land."
        _, descriptor, capabilities = static_land_animation_handler(text)
        self.assertIn("continuous.characteristics.fixed_public_setting", capabilities)
        self.assertEqual("attached", descriptor["target"]["kind"])
        self.assertEqual(["land"], descriptor["target"]["predicate"]["types_all"])
        modifier = descriptor["modifier"]
        self.assertEqual((2, 2), (modifier["base_power"], modifier["base_toughness"]))
        self.assertEqual([{"op": "set_colors", "values": ["U"]}], modifier["color_operations"])
        self.assertEqual(["Flying"], modifier["add_abilities"])
        self.assertEqual([
            {"op": "add_types", "field": "card_types", "values": ["Creature"]},
            {"op": "add_types", "field": "subtypes", "values": ["Elemental"]},
        ], modifier["type_operations"])
        self.assertIsNone(static_land_animation_handler(text.replace("Elemental", "UnrepresentedSubtype")))
        self.assertIsNone(static_land_animation_handler(text.replace("flying", "rewrite history")))


class AttachedReturnNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "attached-return-composition.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/attached-return-composition-cards.json",
            ROOT / "tests/fixtures/typed-token-ability-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Attached returns",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    def test_angelic_destiny_returns_only_its_original_aura_incarnation_after_a_death(self):
        for scenario in ("attached", "exiled", "before_entry"):
            with self.subTest(scenario=scenario):
                game = self.session(400714900 + len(scenario))
                body = self.add(game.engine, "Grizzly Bears")
                destiny = self.add(game.engine, "Angelic Destiny", zone="hand")
                murder = self.add(game.engine, "Murder", seat="B", zone="hand")
                crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
                for card in (destiny, murder, crypt):
                    self.assert_closed(game, card)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game, mana={"C": 2, "W": 2})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(game)
                self.cast(game, "A", destiny, [body.ref])
                if scenario != "before_entry":
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(body.object_id, game.state.cards[destiny.object_id].attached_to)
                    self.assertEqual(6, game.engine._numeric_stat(body.object_id, "power"))
                self.cast(game, "B", murder, [body.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[body.object_id].zone)
                if scenario == "before_entry":
                    self.assertEqual(0, self.trigger_count(game, destiny))
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[destiny.object_id].zone)
                    self.replay(game, load=True)
                    continue
                self.assertEqual(1, self.trigger_count(game, destiny))
                self.assertEqual("graveyard", game.state.cards[destiny.object_id].zone)
                if scenario == "exiled":
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    option, = (row for row in actions if row["id"].startswith(f"activate:{crypt.ref}:"))
                    response = game.act("pilot:B", {"action_id": option["id"], "targets": ["A"], "pay": "auto"})
                    self.assertTrue(response.ok, response.summary)
                    self.resolve_top(game)
                    self.assertEqual("exile", game.state.cards[destiny.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                expected = "exile" if scenario == "exiled" else "hand"
                self.assertEqual(expected, game.state.cards[destiny.object_id].zone)
                self.assertIn(destiny.object_id, game.state.players["A"].zones[expected])
                self.replay(game, load=True)

    def test_angelic_destiny_compiles_only_the_exact_nontargeting_owner_return(self):
        from quorune.attachment_source_return_model import CAPABILITY, validate_attachment_source_return

        source = self.db.lookup("Angelic Destiny", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(source, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for face in ir.faces for node in face.nodes if node.event == "creature.dies")
        self.assertTrue(validate_attachment_source_return(trigger.effects[0], compiled=True).returns_to_owner_hand)
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        neighbor = replace(source, oracle_text=source.oracle_text.replace("to its owner's hand", "to your hand"))
        self.assertNotEqual("exact", compile_oracle_card(neighbor, **options).status)

    def test_blade_of_the_bloodchief_counts_any_creature_death_for_the_current_or_last_equipped_creature(self):
        for case in ("ordinary", "vampire", "left", "unattached"):
            with self.subTest(case=case):
                game = self.session(400712511 + len(case))
                blade = self.add(game.engine, "Blade of the Bloodchief", zone="hand")
                recipient = self.add(game.engine, "Vampire Nighthawk" if case in {"vampire", "left"} else "Grizzly Bears")
                victim = self.add(game.engine, "Grizzly Bears", seat="C", ref="opposing-creature-death")
                murder = self.add(game.engine, "Murder", seat="B", zone="hand")
                shatter = self.add(game.engine, "Shatter", seat="B", zone="hand")
                for card in (blade, recipient, murder, shatter):
                    self.assert_closed(game, card)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game, mana={"C": 2})
                game.state.players["B"].mana_pool.update({"C": 2, "B": 2, "R": 1})
                self.checkpoint(game)
                self.cast(game, "A", blade)
                self.assertIsNone(self.resolve(game))
                if case != "unattached":
                    self.priority(game, "A")
                    equip, = (ability for ability in game.engine._activated_abilities(game.state.cards[blade.object_id])
                              if ability.builtin_semantic_key == "builtin:equip")
                    command = {"action_id": f"activate:{blade.ref}:{equip.ability_id}",
                               "targets": [recipient.ref], "pay": "auto"}
                    before = authoritative_state_hash(game.state)
                    forged = game.act("pilot:A", {**command, "targets": [victim.ref]})
                    self.assertFalse(forged.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    accepted = game.act("pilot:A", command)
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertIsNone(self.resolve(game))
                self.cast(game, "B", murder, [victim.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                self.assertEqual(1, self.trigger_count(game, blade))
                self.assertFalse(game.state.stack[-1].targets)
                if case == "left":
                    self.cast(game, "B", shatter, [blade.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[blade.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                expected = {"ordinary": 1, "vampire": 2, "left": 2, "unattached": 0}[case]
                self.assertEqual(expected, game.state.cards[recipient.object_id].counters.get("+1/+1", 0))
                self.assertFalse(game.state.cards[blade.object_id].counters)
                self.replay(game, load=True)

    def test_blade_of_the_bloodchief_keeps_the_exact_current_subtype_condition_and_occurrence(self):
        from unittest.mock import patch
        from quorune.rules.equipped_death_counters import CAPABILITY, equipped_death_condition, equipped_death_counter_effect

        source = self.db.lookup("Blade of the Bloodchief", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(source, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for face in ir.faces for node in face.nodes if node.event == "creature.dies")
        self.assertEqual(equipped_death_condition(), trigger.event_condition)
        self.assertEqual((equipped_death_counter_effect(),), tuple(trigger.effects))
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        for old, nearby in (("is a Vampire", "is a Zombie"), ("Whenever a creature dies", "Whenever you sacrifice a creature")):
            changed = replace(source, oracle_text=source.oracle_text.replace(old, nearby))
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        with patch("quorune.native_rules.native.native_equipped_death_counter_text", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(source, **options).status)

    def test_original_unholy_indenture_uses_apnap_and_the_winning_trigger_controller(self):
        session = self.session(400712206)
        body = self.add(session.engine, "Grizzly Bears", seat="B")
        body.counters["+1/+1"] = 2
        first = self.add(session.engine, "Unholy Indenture", ref="active-player-aura")
        last = self.add(session.engine, "Unholy Indenture", seat="C", ref="later-player-aura")
        removal = self.add(session.engine, "Murder", zone="hand")
        private = self.add(session.engine, "Generic Bound Growth", seat="D", zone="hand", ref="hidden-return-witness")
        for aura in (first, last):
            self.assert_closed(session, aura)
            attach_objects(session.state.cards, aura, body, players=session.state.players,
                           source_timestamp=session.engine._next_zone_timestamp())
        self.assert_closed(session, removal)
        self.prepare(session, mana={"C": 1, "B": 2})
        self.checkpoint(session)
        counter_before = body.zone_change_counter
        self.cast(session, "A", removal, [body.ref])
        self.resolve_top(session)
        for card in (body, first, last):
            self.assertEqual("graveyard", session.state.cards[card.object_id].zone)
        triggers = [item for item in session.state.stack if item.kind == "triggered_ability"]
        self.assertEqual(["A", "C"], [item.controller for item in triggers])
        for item in triggers:
            self.assertEqual(body.ref, item.context["card"])
            self.assertEqual(counter_before + 1, item.context["card_zone_change_counter"])
            self.assertFalse(item.targets)
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        returned = session.state.cards[body.object_id]
        self.assertEqual(("battlefield", "B", "C"), (returned.zone, returned.owner, returned.controller))
        self.assertEqual(counter_before + 2, returned.zone_change_counter)
        self.assertEqual(1, returned.counters["+1/+1"])
        self.replay(session, load=True)

    def test_original_wind_zendikon_retains_land_and_returns_it_after_simultaneous_destruction(self):
        session = self.session(400712207)
        aura = self.add(session.engine, "Wind Zendikon", zone="hand")
        land = self.add(session.engine, "Island", seat="B", ref="enchanted-island")
        land.counters["+1/+1"] = 1
        other_land = self.add(session.engine, "Island", seat="B", ref="other-island")
        other_creature = self.add(session.engine, "Grizzly Bears", seat="B")
        sweep = self.add(session.engine, "Akroma's Vengeance", zone="hand")
        for spell in (aura, sweep):
            self.assert_closed(session, spell)
        self.prepare(session, mana={"C": 4, "U": 1, "W": 2})
        self.checkpoint(session)
        self.cast_for(session, "A", aura, [land.ref], reserve={"C": 4, "W": 2})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(land.object_id, session.state.cards[aura.object_id].attached_to)
        data = session.engine._effective_card_data(session.state.cards[land.object_id])
        types, subtypes, _ = session.engine._type_parts(data["type_line"])
        self.assertEqual({"land", "creature"}, types)
        self.assertEqual({"island", "elemental"}, subtypes)
        self.assertEqual({"U"}, set(data["colors"]))
        self.assertEqual((3, 3), tuple(session.engine._numeric_stat(land.object_id, stat) for stat in ("power", "toughness")))
        self.assertIn("flying", session.engine._combat_keywords(session.state.cards[land.object_id]))
        self.assertEqual({"land"}, session.engine._type_parts(session.engine._effective_card_data(other_land)["type_line"])[0])

        self.cast(session, "A", sweep)
        self.resolve_top(session)
        for card in (aura, land, other_creature):
            self.assertEqual("graveyard", session.state.cards[card.object_id].zone)
        trigger, = (item for item in session.state.stack if item.kind == "triggered_ability")
        self.assertEqual(land.ref, trigger.context["card"])
        self.assertEqual(aura.object_id, trigger.source_object_id)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertIn(land.object_id, session.state.players["B"].zones["hand"])
        self.assertEqual("graveyard", session.state.cards[other_creature.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[other_land.object_id].zone)
        self.replay(session, load=True)

    def test_nurgles_rot_returns_aura_to_hand_and_creates_demon_token(self):
        from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        class NoRulings:
            def rulings(self, card): return ()

        cards = [
            {
                "oracle_id": "fixture:nurgles-rot",
                "name": "Nurgle's Rot",
                "mana_cost": "{B}", "cmc": 1.0,
                "type_line": "Enchantment — Aura",
                "oracle_text": (
                    "Enchant creature an opponent controls\n"
                    "When enchanted creature dies, return this card to its owner's hand "
                    "and you create a 1/3 black Demon creature token named Plaguebearer of Nurgle."
                ),
                "power": None, "toughness": None, "loyalty": None, "defense": None,
                "colors": ["B"], "color_identity": ["B"], "keywords": ["Enchant"],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2022-10-07",
            },
            {
                "oracle_id": "fixture:test-destroy-creature",
                "name": "Test Destroy Creature",
                "mana_cost": "{B}", "cmc": 1.0,
                "type_line": "Instant",
                "oracle_text": "Destroy target creature.",
                "power": None, "toughness": None, "loyalty": None, "defense": None,
                "colors": ["B"], "color_identity": ["B"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2024-01-01",
            },
        ]
        with TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "nurgles_rot.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Nurgle's Rot witness", "cards": cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "nurgles_rot.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/attached-return-composition-cards.json",
                fixture,
            ], db_path)
            db = CardDatabase(db_path)
            try:
                rec = db.lookup("Nurgle's Rot", fuzzy=False)
                ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                program = _compile_best_available_card_program_from_ir(
                    NoRulings(), rec, ir, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                trigger, = (a for a in program.abilities if a.event == "creature.dies")
                self.assertEqual(2, len(trigger.effects))
                self.assertEqual("create_token", trigger.effects[1]["op"])
                self.assertEqual("Plaguebearer of Nurgle", trigger.effects[1]["name"])

                # Negative: non-hand return + token fails closed.
                bad = replace(
                    rec,
                    oracle_text=(
                        "Enchant creature an opponent controls\n"
                        "When enchanted creature dies, return this card to the battlefield "
                        "and you create a 1/3 black Demon creature token named Plaguebearer of Nurgle."
                    ),
                )
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(bad, capability_registry=self.registry, capability_profile="commander_review").status,
                )

                saved = (self.db, self.deck)
                try:
                    self.db = db
                    self.deck = DeckDefinition("Nurgle's Rot witness", [
                        DeckEntry("Generic Bound Commander", 1, "commander"),
                        DeckEntry("Generic Bound Plains", 30),
                    ], ["Generic Bound Commander"])
                    s = self.session(94827610)
                    rot = self.add(s.engine, "Nurgle's Rot", seat="A", zone="hand", ref="rot-a")
                    victim = self.add(s.engine, "Grizzly Bears", seat="B", ref="victim-b")
                    kill = self.add(s.engine, "Test Destroy Creature", seat="A", zone="hand", ref="kill-b")
                    self.assert_closed(s, rot)
                    self.assert_closed(s, kill)
                    self.prepare(s, mana={"B": 2})
                    self.checkpoint(s)
                    self.cast_for(s, "A", rot, [victim.ref], reserve={"B": 1})
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(victim.object_id, s.state.cards[rot.object_id].attached_to)
                    self.cast(s, "A", kill, [victim.ref])
                    self.resolve_top(s)
                    self.assertEqual("graveyard", s.state.cards[victim.object_id].zone)
                    self.assertEqual("graveyard", s.state.cards[rot.object_id].zone)
                    s = self.replay(s, load=True)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("hand", s.state.cards[rot.object_id].zone)
                    tokens = [
                        c for c in s.state.cards.values()
                        if c.zone == "battlefield" and c.owner == "A" and c.printed_name == "Plaguebearer of Nurgle"
                    ]
                    self.assertEqual(1, len(tokens))
                    self.assertEqual((1, 3), tuple(s.engine._numeric_stat(tokens[0].object_id, stat) for stat in ("power", "toughness")))
                    self.replay(s, load=True)
                finally:
                    self.db, self.deck = saved
            finally:
                db.close()
