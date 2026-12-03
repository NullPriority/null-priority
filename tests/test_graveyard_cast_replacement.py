"""Actual spell origin selects exactly one fixed result before existing owners act."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.cast_origin_replacement import GRAVEYARD_CAST_REPLACEMENT_VERSION
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.flashback import FLASHBACK_CAST_OPTION_ID
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


class OwnInstantEntryFreeCastTests(InheritedNativeFixture, unittest.TestCase):
    """CR 400.7, 601.2, 603.3d, 608.2b/g, and 614.1."""

    SOURCE = "Slatewatch Prospector"
    ORACLE_ID = "277ba466-9f2e-4f4f-9140-ba059bb270a7"
    COST = "{3}{U}"
    BODY = ("When this creature enters, you may cast target instant card in your graveyard without paying its mana cost. "
            "If that spell would go to your graveyard, exile it instead.")
    FRONT = "Kiteledger Signal"
    BACK = "Moss Ink"
    FOLD = f"{FRONT} // {BACK}"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        fixture = scratch / "slatewatch-witnesses.json"
        defaults = {"layout": "normal", "legalities": {"commander": "legal"}, "mana_cost": "{0}", "cmc": 0}
        cards = [
            {"name": cls.SOURCE, "oracle_id": cls.ORACLE_ID, "type_line": "Artifact Creature", "oracle_text": cls.BODY,
             "power": "3", "toughness": "5", "mana_cost": cls.COST, "cmc": 4,
             "colors": ["U"], "color_identity": ["U"]},
            {"name": cls.FOLD, "oracle_id": "decac19c-70e6-4735-89af-43e2026b817a", "layout": "modal_dfc",
             "type_line": "Instant // Artifact Creature", "mana_cost": "", "cmc": 5, "color_identity": ["R", "G"],
             "card_faces": [
                 {"name": cls.FRONT, "type_line": "Instant", "mana_cost": "{4}{R}",
                  "oracle_text": "You gain 8 life.", "colors": ["R"]},
                 {"name": cls.BACK, "type_line": "Artifact Creature", "mana_cost": "{3}{G}",
                  "oracle_text": "", "power": "3", "toughness": "4", "colors": ["G"]},
             ]},
            {"name": "Roomglass Note", "oracle_id": "b0c52a20-5ad6-4c7f-a660-aeb97fa8a665",
             "type_line": "Instant", "oracle_text": "You gain 4 life."},
            {"name": "Terrace Errand", "oracle_id": "4fdcbfce-e17f-4beb-9c82-d7078d3bdecc",
             "type_line": "Sorcery", "oracle_text": "Draw three cards."},
            {"name": "Slate Rebuttal", "oracle_id": "5b593b47-1d8d-48ca-975d-9f87ba6f07cd",
             "type_line": "Instant", "oracle_text": "Counter target spell."},
            {"name": "Stillchime Panel", "oracle_id": "6d13970f-a1ab-43de-a857-ca720246b89a",
             "type_line": "Enchantment", "oracle_text": (
                 "Artifact creatures lose all abilities and have base power and toughness 2/2.")},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [defaults | card for card in cards],
                                      "rulings": []}), encoding="utf-8")
        path = scratch / "slatewatch.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Slatewatch contract", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_self_entry_lowers_one_required_owned_instant_and_exact_exile_rider(self):
        from types import SimpleNamespace

        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.carddb import CardRecord
        from quorune.oracle_ir import generated_programs
        from quorune.targets import target_plan

        record = CardRecord(oracle_id=self.ORACLE_ID, name=self.SOURCE, mana_cost=self.COST, mana_value=4,
                            type_line="Artifact Creature", oracle_text=self.BODY, power="3", toughness="5",
                            loyalty=None, defense=None, colors=("U",), color_identity=("U",), keywords=(),
                            produced_mana=(), layout="normal", released_at=None,
                            legalities={"commander": "legal"}, faces=(), raw={})
        settings = {"capability_registry": self.registry, "capability_profile": self.PROFILE}
        ir = compile_oracle_card(record, **settings)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(("permanent.enter.self", self.BODY), (node.event, self.BODY[node.span.start:node.span.end]))
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, node.runtime_coverage)
        target, = target_plan(node.target_schema).groups
        self.assertEqual((1, 1, ("graveyard",), ("card",), "you"),
                         (target.min_targets, target.max_targets, target.zones, target.categories, target.owner_relation))
        self.assertEqual(("instant",), target.types_any)
        effect, = node.effects
        self.assertEqual(("cast_targeted_graveyard_spell", "$target.0", "$controller", "you", True, 1),
                         tuple(effect[key] for key in ("op", "card", "player", "owner_relation",
                                                       "exile_on_graveyard", "self_entry_instant_cast_version")))
        program, = generated_programs(SimpleNamespace(rulings=lambda _: ()), record, **settings)
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, program.coverage)
        bind = {"capability_registry": self.registry, "profile": self.PROFILE}
        verdict = bind_semantic_program_runtime(program, **bind)
        self.assertTrue(verdict["strict"], verdict["blockers"])
        for mutation in ({"event": "creature.attacks"},
                         {"coverage": [item for item in program.coverage if item != CURRENT_ABILITY_FRAGMENT_COVERAGE]},
                         {"target_schema": {**program.target_schema, "types_any": ["instant", "sorcery"]}},
                         {"effects": [{key: value for key, value in effect.items() if key != "self_entry_instant_cast_version"}]}):
            with self.subTest(mutation=mutation):
                self.assertFalse(bind_semantic_program_runtime(replace(program, **mutation), **bind)["strict"])

    def reject_unchanged(self, game, principal, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(principal, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_paid_entry_offers_free_cast_once_and_replays_decline_resolution_or_counter(self):
        from quorune.rules.cast_grant_riders import CAST_GRANT_RIDER_FIELD, CastGrantRiderBinding

        quiet = self.session(608215900)
        quiet_source = self.add(quiet.engine, self.SOURCE, zone="hand")
        quiet_target = self.add(quiet.engine, self.FOLD, zone="graveyard")
        panel = self.add(quiet.engine, "Stillchime Panel", seat="B")
        for card in (quiet_source, quiet_target, panel):
            self.assert_closed(quiet, card)
        quiet.state.config.semantic_policy = "trusted_only"
        self.prepare(quiet, mana={"C": 3, "U": 1})
        self.checkpoint(quiet)
        self.cast_for(quiet, "A", quiet_source)
        self.assertIsNone(self.resolve(quiet))
        self.assertEqual((2, 2), tuple(quiet.engine._numeric_stat(quiet_source.object_id, stat)
                                      for stat in ("power", "toughness")))
        self.assertEqual("battlefield", quiet.state.cards[quiet_source.object_id].zone)
        self.assertEqual("graveyard", quiet.state.cards[quiet_target.object_id].zone)
        self.assertFalse(any(event.code == "stack.trigger" for event in quiet.state.events))
        self.replay(quiet, load=True)

        game = self.session(608215901)
        source = self.add(game.engine, self.SOURCE, zone="hand")
        target = self.add(game.engine, self.FOLD, zone="graveyard")
        other = self.add(game.engine, "Roomglass Note", zone="graveyard", ref="slatewatch-other")
        foreign = self.add(game.engine, "Roomglass Note", seat="B", zone="graveyard", ref="slatewatch-foreign")
        sorcery = self.add(game.engine, "Terrace Errand", zone="graveyard")
        counter = self.add(game.engine, "Slate Rebuttal", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.assert_closed(game, target)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 3, "U": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        command = {"action_id": "choose", "targets": [target.ref]}
        self.reject_unchanged(game, "pilot:B", command)
        for refs in ([], [foreign.ref], [sorcery.ref], [target.ref, other.ref]):
            self.reject_unchanged(game, "pilot:A", {**command, "targets": refs})
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(target.ref, ctx["card"])
        costs = {option["face"]: option for option in ctx["cast_options"]}
        self.assertEqual({self.FRONT, self.BACK}, set(costs))
        self.assertTrue(all(not any(row["requirements"].values()) for row in costs.values()))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        cast = {"action_id": "choose", "choice": "cast", "cast": {"cost_option": costs[self.FRONT]["id"]}}
        self.reject_unchanged(game, "pilot:B", cast)
        self.reject_unchanged(game, "pilot:A", {**cast, "cast": {**cast["cast"], "card": other.ref}})

        declined = self.replay(game, load=True)
        accepted = declined.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(declined))
        self.assertEqual("graveyard", declined.state.cards[target.object_id].zone)
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, declined.state.cards[target.object_id].annotations)
        self.replay(declined, load=True)

        for route, face in (("resolve", self.FRONT), ("counter", self.FRONT), ("alternate", self.BACK)):
            with self.subTest(route=route):
                fork = self.replay(game, load=True)
                selected = fork.act("pilot:A", {"action_id": "choose", "choice": "cast",
                                                "cast": {"cost_option": costs[face]["id"], "face": face}})
                self.assertTrue(selected.ok, selected.summary)
                item, = fork.state.stack
                self.assertEqual(("A", target.object_id, face), (item.controller, item.card_object_id, item.chosen_face))
                current = fork.state.cards[target.object_id]
                rider = CastGrantRiderBinding.from_dict(current.annotations[CAST_GRANT_RIDER_FIELD])
                self.assertEqual(("A", current.logical_object_id), (rider.caster, rider.logical_object_id))
                self.assertNotIn(CAST_GRANT_RIDER_FIELD, fork.state.cards[other.object_id].annotations)
                if route == "counter":
                    self.cast_for(fork, "B", counter, [item.ref])
                self.assertIsNone(self.resolve(fork))
                self.assertEqual(48 if route == "resolve" else 40, fork.state.players["A"].life)
                destination = "battlefield" if route == "alternate" else "exile"
                self.assertEqual((destination, "graveyard", "graveyard", "graveyard"), tuple(
                    fork.state.cards[card.object_id].zone for card in (target, other, foreign, sorcery)))
                if route == "alternate":
                    self.assertEqual(self.BACK, fork.state.cards[target.object_id].active_face)
                self.assertNotIn(CAST_GRANT_RIDER_FIELD, fork.state.cards[target.object_id].annotations)
                self.replay(fork, load=True)


ORIGINALS = ("Increasing Ambition", "Increasing Devotion", "Increasing Savagery")


class ExileCastPreventionAddendumTests(unittest.TestCase):
    def test_exile_prevention_addendum_keeps_the_mandatory_prefix(self):
        from copy import deepcopy

        from quorune.cast_origin_replacement import (
            EXILE_CAST_ADDITIVE_PREVENTION_VERSION, EXILE_CAST_REPLACEMENT_VERSION,
            validate_cast_origin_replacement,
        )
        from test_granted_skulk import record

        text = (
            "Creatures you control gain indestructible until end of turn. "
            "If this spell was cast from exile, prevent all damage that would be dealt to you this turn."
        )
        result = compile_oracle_card(record(text, "Instant"), capability_registry=load_default_capability_registry())
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        wrapper, = node.effects
        self.assertEqual(EXILE_CAST_ADDITIVE_PREVENTION_VERSION, wrapper["schema_version"])
        condition, (prefix, shield) = validate_cast_origin_replacement(wrapper)
        self.assertEqual("exile", condition.origin)
        self.assertEqual([prefix], wrapper["otherwise_effects"])
        self.assertEqual(("$controller", "all", "until_end_of_turn"),
                         (shield["subject"], shield["mode"], shield["duration"]))
        self.assertIsNone(node.target_schema)
        self.assertIn("damage.prevention.persistent_amount", node.capability_dependencies)
        self.assertIn("permanent.indestructible.ordinary", node.capability_dependencies)
        for mutation in ({"schema_version": EXILE_CAST_REPLACEMENT_VERSION}, {"cast_fact": True},
                         {"otherwise_effects": []}, {"effects": (shield, prefix)}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_cast_origin_replacement({**wrapper, **mutation})
        for mutation in ({"subject": "B"}, {"duration": "until_next_turn"}, {"damage_kind": "combat"}):
            changed = deepcopy(wrapper)
            changed["effects"][1].update(mutation)
            with self.subTest(shield=mutation), self.assertRaises(ValueError):
                validate_cast_origin_replacement(changed)

    def test_exile_damage_v24_still_accepts_only_alternate_damage(self):
        from quorune.cast_origin_replacement import EXILE_CAST_REPLACEMENT_VERSION, validate_cast_origin_replacement
        from quorune.compiler.graveyard_cast_replacement import cast_origin_replacement_template
        from quorune.compiler.damage_templates import fixed_damage_effect_template

        def compile_damage(text):
            result = fixed_damage_effect_template(text, card_name="Quasar Pulse")
            return result.compiled() if result is not None else (None, (), None, ())

        compiled = cast_origin_replacement_template(
            "Quasar Pulse deals 2 damage to each opponent and each creature they control. "
            "If this spell was cast from exile, it deals 4 damage to each opponent and each creature they control instead.",
            source_name="Quasar Pulse", compile_component=compile_damage,
        )
        self.assertIsNotNone(compiled)
        wrapper, = compiled[1]
        self.assertEqual(EXILE_CAST_REPLACEMENT_VERSION, wrapper["schema_version"])
        _, (alternative,) = validate_cast_origin_replacement(wrapper)
        self.assertEqual(2, wrapper["otherwise_effects"][0]["amount"])
        self.assertEqual(4, alternative["amount"])
        with self.assertRaises(ValueError):
            validate_cast_origin_replacement({**wrapper, "effects": [alternative, alternative]})


class GraveyardCastReplacementTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "graveyard-cast-replacement.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/graveyard-cast-replacement-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Actual casting zones", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_originals_retain_flashback_and_reject_unowned_shapes(self):
        for name in ORIGINALS:
            with self.subTest(name=name):
                admitted, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
                card = self.db.lookup(name, fuzzy=False)
                programs = semantics.programs_for_oracle(card.oracle_id)
                spell, = (p for p in programs if p.event == "resolve")
                wrapper, = spell.effects
                self.assertEqual(GRAVEYARD_CAST_REPLACEMENT_VERSION, wrapper["schema_version"])
                self.assertEqual("$context.cast_origin", wrapper["cast_fact"])
                self.assertTrue(any("casting.flashback.fixed_mana" in p.capability_dependencies for p in programs),
                                [p.capability_dependencies for p in programs])
                for substitute in ({**wrapper, "cast_fact": True},
                                   {**wrapper, "otherwise_effects": [{"op": "lose_life", "amount": 5}]}):
                    self.assertFalse(bind_semantic_program_runtime(
                        replace(spell, effects=[substitute]), capability_registry=self.registry,
                        profile="commander_review",
                    )["strict"])
                changed = replace(card, oracle_text=card.oracle_text.replace("a graveyard", "exile"))
                compiled = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", compiled.status)
        card = self.db.lookup("Increasing Savagery", fuzzy=False)
        changed = replace(card, oracle_text=card.oracle_text.replace("that creature instead", "another target creature instead"))
        compiled = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", compiled.status)

    def cast_from_graveyard(self, game, spell, *, targets=(), flashback=True):
        self.priority(game, "A")
        offer = self.action(game, "A", spell)
        option, = (row for row in offer["cost_options"]
                   if row["id"] == FLASHBACK_CAST_OPTION_ID) if flashback else (
                       row for row in offer["cost_options"] if row.get("permission_source")
                   )
        accepted = game.act("pilot:A", {
            "action_id": offer["id"], "from": "graveyard", "cost_option": option["id"],
            "pay": "auto", "targets": list(targets),
        })
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("graveyard", game.state.stack[-1].context["cast_origin"])
        return game.state.stack[-1].ref

    def human_tokens(self, game, seat):
        tokens = [card for card in game.state.cards.values()
                  if card.zone == "battlefield" and card.controller == seat and card.object_kind == "token"]
        for token in tokens:
            data = game.engine._effective_card_data(token)
            self.assertIn("Human", data["type_line"])
            self.assertEqual(["W"], list(data["colors"]))
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, key)
                                           for key in ("power", "toughness")))
        return len(tokens)

    def test_actual_devotion_hand_creates_five_and_flashback_creates_ten_more(self):
        game = self.session(61415001)
        spell = self.add(game.engine, "Increasing Devotion", zone="hand")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 10, "W": 4})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, reserve={"C": 7, "W": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, self.human_tokens(game, "A"))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.cast_from_graveyard(game, game.state.cards[spell.object_id])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(15, self.human_tokens(game, "A"))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_actual_stack_copy_of_a_kess_graveyard_cast_creates_only_five(self):
        game = self.session(61415002)
        source = self.add(game.engine, "Kess, Dissident Mage")
        spell = self.add(game.engine, "Increasing Devotion", zone="graveyard")
        copy_spell = self.add(game.engine, "Twincast", seat="B", zone="hand")
        for card in (source, spell, copy_spell):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "W": 2})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        original = self.cast_from_graveyard(game, spell, flashback=False)
        self.cast_for(game, "B", copy_spell, [original])
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((0, 5), (self.human_tokens(game, "A"), self.human_tokens(game, "B")))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((10, 5), (self.human_tokens(game, "A"), self.human_tokens(game, "B")))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_actual_ambition_searches_for_one_or_two_privately_and_shuffles_once(self):
        for flashback in (False, True):
            with self.subTest(flashback=flashback):
                game = self.session(61415003 + flashback)
                spell = self.add(game.engine, "Increasing Ambition", zone="graveyard" if flashback else "hand")
                cards = [self.add(game.engine, "Grizzly Bears", zone="library", ref=f"ambition-private-{i}")
                         for i in range(3)]
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 7 if flashback else 4, "B": 1})
                self.checkpoint(game)
                if flashback:
                    self.cast_from_graveyard(game, spell)
                else:
                    self.cast_for(game, "A", spell)
                pending = self.resolve(game)
                self.assertEqual(("semantic.search", ["A"]), (pending.kind, pending.actors))
                schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                count = 2 if flashback else 1
                self.assertEqual((count, count, False),
                                 (schema["minimum"], schema["maximum"], schema["rules_may_fail_to_find"]))
                self.assertTrue({card.ref for card in cards} <= set(schema["legal_refs"]))
                for card in cards:
                    self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
                before = authoritative_state_hash(game.state)
                picks = [card.ref for card in cards[:count]]
                for actor, refs in (("B", picks), ("A", picks[:-1]), ("A", [card.ref for card in cards])):
                    result = game.act("pilot:" + actor, {"action_id": "choose", "search_cards": refs})
                    self.assertFalse(result.ok, result.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
                result = game.act("pilot:A", {"action_id": "choose", "search_cards": picks})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(shuffles + 1, game.state.players["A"].stats.get("shuffle_count", 0))
                self.assertEqual(["hand"] * count + ["library"] * (3 - count),
                                 [game.state.cards[card.object_id].zone for card in cards])
                self.assertEqual("exile" if flashback else "graveyard", game.state.cards[spell.object_id].zone)
                for card in cards:
                    self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
                self.replay(game, load=True)

    def test_actual_savagery_keeps_the_announced_creature_for_each_cast(self):
        game = self.session(61415005)
        spell = self.add(game.engine, "Increasing Savagery", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="savagery-first")
        second = self.add(game.engine, "Grizzly Bears", ref="savagery-second")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 7, "G": 4})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, [first.ref], reserve={"C": 5, "G": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.state.cards[first.object_id].counters["+1/+1"])
        self.cast_from_graveyard(game, game.state.cards[spell.object_id], targets=[second.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.state.cards[first.object_id].counters["+1/+1"])
        self.assertEqual(10, game.state.cards[second.object_id].counters["+1/+1"])
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_actual_savagery_with_a_departed_target_has_neither_result(self):
        game = self.session(61415006)
        spell = self.add(game.engine, "Increasing Savagery", zone="graveyard")
        intended = self.add(game.engine, "Grizzly Bears", seat="B", ref="savagery-departs")
        other = self.add(game.engine, "Grizzly Bears", ref="savagery-not-targeted")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, spell)
        self.assert_closed(game, response)
        self.prepare(game, mana={"C": 5, "G": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_from_graveyard(game, spell, targets=[intended.ref])
        self.cast_for(game, "B", response, [intended.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[intended.object_id].zone)
        for card in (intended, other):
            self.assertFalse(game.state.cards[card.object_id].counters.get("+1/+1"))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)


class HandCastTokenAddendumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_granted_skulk import record

        cls.registry = load_default_capability_registry()
        cls.card = replace(record(
            'Draw a card, then discard a card. You lose 1 life. '
            'If this spell was cast from your hand, create a 1/2 green Shaman creature token with '
            '"Whenever you cast a noncreature spell, this token deals 2 damage to each opponent."\nRebound',
            'Instant',
        ), name='Dunesong Reprise', keywords=('Rebound',))

    def spell_wrapper(self):
        compiled = compile_oracle_card(self.card, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', compiled.status, compiled.material_residuals)
        nodes = tuple(node for face in compiled.faces for node in face.nodes)
        spell, = (node for node in nodes if node.event == 'resolve')
        wrapper, = spell.effects
        return nodes, wrapper

    def test_hand_cast_addendum_keeps_prefix_and_existing_rebound_owner(self):
        from quorune.cast_origin_replacement import HAND_CAST_TOKEN_VERSION, validate_cast_origin_replacement

        nodes, wrapper = self.spell_wrapper()
        self.assertEqual(HAND_CAST_TOKEN_VERSION, wrapper['schema_version'])
        condition, results = validate_cast_origin_replacement(wrapper)
        self.assertEqual('hand', condition.origin)
        self.assertEqual(tuple(wrapper['otherwise_effects']), results[:3])
        self.assertEqual(('draw', 'choose_cards_apnap', 'lose_life', 'create_token'),
                         tuple(effect['op'] for effect in results))
        self.assertIn('fixed-public-cast-lifecycle-v1', {node.template_id for node in nodes})

    def test_original_cast_fact_and_mandatory_prefix_fail_closed(self):
        from types import SimpleNamespace

        from quorune.cast_origin_replacement import (
            HAND_CAST_TOKEN_VERSION, validate_cast_origin_replacement, was_cast_from_origin,
        )

        _, wrapper = self.spell_wrapper()
        for kind, origin, expected in (('spell', 'hand', True), ('spell', 'exile', False),
                                       ('spell_copy', 'hand', False)):
            with self.subTest(kind=kind, origin=origin):
                item = SimpleNamespace(kind=kind, context={'cast_origin': origin})
                self.assertIs(was_cast_from_origin(item, HAND_CAST_TOKEN_VERSION), expected)
        for context in ({}, {'cast_origin': True}):
            with self.assertRaises(ValueError):
                was_cast_from_origin(SimpleNamespace(kind='spell', context=context), HAND_CAST_TOKEN_VERSION)
        prefix = wrapper['otherwise_effects']
        token = wrapper['effects'][-1]
        for malformed in (
            {**wrapper, 'schema_version': True},
            {**wrapper, 'cast_fact': True},
            {**wrapper, 'otherwise_effects': []},
            {**wrapper, 'effects': [prefix[1], prefix[0], prefix[2], token]},
            {**wrapper, 'effects': [*prefix, {**token, 'quantity': 0}]},
        ):
            with self.assertRaises(ValueError):
                validate_cast_origin_replacement(malformed)
