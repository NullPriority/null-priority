"""Native Aura affinity and cast-time modified target qualification."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.modified_aura_cast import CAPABILITY, modified_aura_cast_condition, modified_aura_cast_holds
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class ModifiedAuraCastTests(InheritedNativeFixture, unittest.TestCase):
    name = "Pearl-Ear, Imperial Advisor"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "modified-aura-cast.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/modified-aura-cast-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Modified Aura cast and affinity", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.name, ref="actual-pearl-ear")
        self.assert_closed(game, source)
        return game, source

    def attach(self, game, name, target, *, controller="A", ref):
        attachment = self.add(game.engine, name, seat=controller, ref=ref)
        attach_objects(game.state.cards, attachment, target, source_timestamp=attachment.zone_timestamp,
                       players=game.state.players)
        return attachment

    def start(self, game, pools, *checked):
        for card in checked:
            self.assert_closed(game, card)
        for seat, mana in pools.items():
            game.state.players[seat].mana_pool.update(mana)
        self.prepare(game)
        self.checkpoint(game)

    def offer(self, game, seat, card):
        self.priority(game, seat)
        return self.action(game, seat, card)

    def assert_price(self, offer, expected, option="normal"):
        row, = (row for row in offer["cost_options"] if row["id"] == option)
        self.assertEqual(expected, {key: value for key, value in row["requirements"].items() if value})

    def pay(self, game, seat, offer, payment, *, targets=(), option="normal", accepted=True):
        command = {"action_id": offer["id"], "targets": list(targets), "cost_option": option,
                   "pay": "manual", "payment": payment}
        baseline = authoritative_state_hash(game.state), len(game.commands)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(baseline, (authoritative_state_hash(game.state), len(game.commands)))

    def test_actual_affinity_adds_across_providers_and_foreign_enchanted_permanents(self):
        game, source = self.scene(60170001)
        source.acquired_control_turn_count = -1
        second = self.add(game.engine, self.name, seat="B", ref="second-real-pearl-ear")
        box = self.add(game.engine, "Mirror Box")
        east = self.add(game.engine, "Grizzly Bears", seat="B", ref="opponent-b-bear")
        south = self.add(game.engine, "Grizzly Bears", seat="C", ref="opponent-c-bear")
        self.attach(game, "Holy Strength", east, ref="owned-aura-on-b")
        self.attach(game, "Holy Strength", south, ref="owned-aura-on-c")
        self.attach(game, "Holy Strength", source, controller="B", ref="opponents-aura-on-a")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        enchantment = self.add(game.engine, "Anointed Procession", zone="hand", ref="private-affinity-offer")
        self.start(game, {"A": {"C": 5, "W": 1, "R": 1}}, second, box, theft, enchantment)
        offer = self.offer(game, "A", enchantment)
        self.assert_price(offer, {"GENERIC": 1, "W": 1})
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(enchantment.ref, json.dumps(game.packet(principal, full=True)))

        offer = self.offer(game, "A", theft)
        self.assert_price(offer, {"GENERIC": 2, "R": 1})
        self.pay(game, "A", offer, {"C": 2, "R": 1}, targets=[second.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B", "A"), (game.state.cards[second.object_id].owner, game.state.cards[second.object_id].controller))
        game = self.replay(game, load=True)
        offer = self.offer(game, "A", enchantment)
        self.assert_price(offer, {"W": 1})
        self.pay(game, "A", offer, {"C": 1}, accepted=False)
        self.pay(game, "D", offer, {"W": 1}, accepted=False)
        self.pay(game, "A", offer, {"W": 1})
        self.assertEqual((3, 0), tuple(game.state.players["A"].mana_pool.get(symbol, 0) for symbol in "CW"))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[enchantment.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(0, self.trigger_count(game, second))

        power = game.engine._numeric_stat(source.object_id, "power")
        own_life, defender_life = game.state.players["A"].life, game.state.players["D"].life
        self.attack(game, [(game.state.cards[source.object_id], "D")])
        self.until(game, lambda current: current.state.phase_index >= 9)
        self.assertEqual((own_life + power, defender_life - power),
                         (game.state.players["A"].life, game.state.players["D"].life))
        self.replay(game)

    def test_actual_draw_checks_each_modified_qualifier_once_and_allows_noncreature_permanents(self):
        game, source = self.scene(60170003)
        counter = self.add(game.engine, "Grizzly Bears", ref="any-counter-body")
        own_aura = self.add(game.engine, "Runeclaw Bear", ref="own-aura-body")
        equipment = self.add(game.engine, "Silvercoat Lion", ref="foreign-equipment-body")
        all_three = self.add(game.engine, "Pillarfield Ox", ref="all-three-modifications")
        artifact = self.add(game.engine, "Sol Ring", ref="modified-noncreature")
        for target in (counter, all_three, artifact):
            target.counters["charge"] = 1
        for target in (own_aura, all_three):
            self.attach(game, "Holy Strength", target, ref=f"controlled-aura-for-{target.ref}")
        for target in (equipment, all_three):
            self.attach(game, "Short Sword", target, controller="B", ref=f"foreign-equipment-for-{target.ref}")
        witness = self.add(game.engine, "Plains", seat="A", zone="library", ref="the-private-pearl-ear-draw")
        entries = []
        for target in (counter, own_aura, equipment, all_three, artifact):
            card = self.add(game.engine, "Minimus Containment" if target is artifact else "Holy Strength",
                            zone="hand", ref=f"qualifying-new-aura-for-{target.ref}")
            entries.append((target, card))
        self.start(game, {"A": {"W": len(entries)}}, *(aura for _, aura in entries))
        for target, spell in entries:
            with self.subTest(target=target.ref):
                before = len(game.state.players["A"].zones["hand"])
                offer = self.offer(game, "A", spell)
                self.assert_price(offer, {"W": 1})
                self.pay(game, "A", offer, {"W": 1}, targets=[target.ref])
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
                current = game.state.cards[spell.object_id]
                self.assertEqual(("battlefield", target.object_id), (current.zone, current.attached_to))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertEqual(principal == "pilot:A", witness.ref in json.dumps(game.packet(principal, full=True)))
        self.replay(game)

    def test_actual_cast_qualification_ignores_foreign_auras_and_keeps_a_queued_draw_after_blink(self):
        game, source = self.scene(60170005)
        body = self.add(game.engine, "Grizzly Bears", ref="body-with-foreign-aura")
        opponent_body = self.add(game.engine, "Grizzly Bears", seat="B", ref="opponents-modified-body")
        opponent_body.counters["charge"] = 1
        self.attach(game, "Holy Strength", body, controller="B", ref="foreign-aura-that-does-not-modify")
        first = self.add(game.engine, "Holy Strength", zone="hand", ref="initial-nonqualifying-aura")
        second = self.add(game.engine, "Holy Strength", zone="hand", ref="qualifies-before-target-blinks")
        target_other = self.add(game.engine, "Holy Strength", zone="hand", ref="cant-qualify-opponents-body")
        foreign_spell = self.add(game.engine, "Holy Strength", seat="B", zone="hand", ref="other-actors-aura")
        orrery = self.add(game.engine, "Vedalken Orrery", seat="B")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        blink = self.add(game.engine, "Ephemerate", zone="hand")
        restore_modifier = self.add(game.engine, "Snakeskin Veil", zone="hand")
        self.start(game, {"A": {"W": 4, "G": 2}, "B": {"W": 1}}, first, target_other, foreign_spell,
                   orrery, blink, growth, restore_modifier)
        self.cast_for(game, "A", first, [body.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", growth, [body.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", target_other, [opponent_body.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "B", foreign_spell, [opponent_body.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))

        contexts = []
        dispatch = game.engine._dispatch_semantic_event

        def observe(event, context, **kwargs):
            if event == "spell.cast" and context.get("card") == second.ref:
                contexts.append(context)
            return dispatch(event, context, **kwargs)

        before = len(game.state.players["A"].zones["hand"])
        with patch.object(game.engine, "_dispatch_semantic_event", side_effect=observe):
            self.cast_for(game, "A", second, [body.ref])
        context, = contexts
        condition = modified_aura_cast_condition()
        current_source = game.state.cards[source.object_id]
        self.assertTrue(modified_aura_cast_holds(game.engine, condition, context, current_source))
        self.assertEqual(1, self.trigger_count(game, source))
        incarnation = game.state.cards[body.object_id].logical_object_id
        self.cast_for(game, "A", blink, [body.ref])
        self.resolve_top(game)
        self.assertNotEqual(incarnation, game.state.cards[body.object_id].logical_object_id)
        self.cast_for(game, "A", restore_modifier, [body.ref])
        self.resolve_top(game)
        self.assertTrue(game.engine._attachment_public_state(game.state.cards[body.object_id])[2])
        self.assertFalse(modified_aura_cast_holds(game.engine, condition, context, current_source))
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.assertEqual(before - 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game)

    def test_actual_bestow_uses_affinity_and_the_chosen_aura_spell_role(self):
        game, source = self.scene(60170007)
        body = self.add(game.engine, "Grizzly Bears", ref="modified-bestow-target")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="bestow-foreign-aura-target")
        body.counters["charge"] = 1
        self.attach(game, "Holy Strength", other, ref="first-affinity-aura")
        self.attach(game, "Holy Strength", other, ref="second-affinity-aura")
        normal = self.add(game.engine, "Nyxborn Shieldmate", zone="hand", ref="plain-enchantment-creature")
        bestowed = self.add(game.engine, "Nyxborn Shieldmate", zone="hand", ref="chosen-bestow-aura")
        self.start(game, {"A": {"W": 2}}, normal, bestowed)
        offer = self.offer(game, "A", normal)
        self.assert_price(offer, {"W": 1})
        self.pay(game, "A", offer, {"W": 1})
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        offer = self.offer(game, "A", bestowed)
        self.assert_price(offer, {"W": 1}, option="bestow")
        self.pay(game, "A", offer, {"W": 1}, targets=[body.ref], option="bestow")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(body.object_id, game.state.cards[bestowed.object_id].attached_to)
        self.assertIsNone(game.state.cards[normal.object_id].attached_to)
        self.replay(game)

    def test_original_cast_mutation_ignoring_modifier_control_is_killed(self):
        game, source = self.scene(60170011)
        body = self.add(game.engine, "Grizzly Bears")
        self.attach(game, "Holy Strength", body, controller="B", ref="foreign-aura-mutant-witness")
        spell = self.add(game.engine, "Holy Strength", zone="hand", ref="cast-on-unmodified-body")
        self.start(game, {"A": {"W": 1}}, spell)
        report = game.engine._attachment_public_state

        def count_any_aura(target, **options):
            enchanted, equipped, modified = report(target, **options)
            return enchanted, equipped, modified or enchanted

        with patch.object(game.engine, "_attachment_public_state", side_effect=count_any_aura):
            self.cast_for(game, "A", spell, [body.ref])
        with self.assertRaisesRegex(AssertionError, "the other player's Aura cannot qualify"):
            self.assertEqual(0, self.trigger_count(game, source), "the other player's Aura cannot qualify")

    def test_scoped_cast_draw_authority_withdraws_independently_of_affinity_and_lifelink(self):
        record = self.db.lookup(self.name, fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(3, len(ir.faces[0].nodes))
        game, card = self.scene(60170013)
        program, = (entry for entry in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if CAPABILITY in entry.capability_dependencies)
        reduced = tuple(capability for capability in program.capability_dependencies if capability != CAPABILITY)
        altered = replace(program, capability_dependencies=reduced,
                          capability_closure=self.registry.closure(reduced, profile=profile).to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=profile)
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, binding["blockers"])
        altered = replace(program, event_condition={**modified_aura_cast_condition(), "value": 1})
        self.assertFalse(bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=profile)["strict"])

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row, = (entry for entry in raw["capabilities"] if entry["id"] == CAPABILITY)
        row.update(status="blocked", blockers=["withdrawn original modified target authority"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        changed = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
        self.assertNotEqual("exact", changed.status)
        residual, = changed.material_residuals
        self.assertIn("Aura spell that targets a modified permanent", residual.text)
        self.assertEqual(["Lifelink", record.oracle_text.splitlines()[1]],
                         [node.text for node in changed.faces[0].nodes if node.exact])
