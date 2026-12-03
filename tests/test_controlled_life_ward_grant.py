"""Fixed life Ward grants through normal spell targeting and replay."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.continuous_templates import fixed_query_keyword_grant_handler
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.continuous_components import FixedQueryKeywordGrantHandler
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.trigger_participation import WardSpec
from scripts.build_test_database import build_fixture_database


CARD = "Hexing Squelcher"
FIXTURE = "controlled-life-ward-cards.json"
SUPPORT = {
    "Unsummon": "ability-label-composition-cards.json",
    "Lightning Bolt": "activation-restriction-material-cards.json",
    "Counterspell": "source-cast-copy-cards.json",
}


class ControlledLifeWardGrantTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        work = Path(cls.temp.name)
        fixtures = ROOT / "tests/fixtures"
        base = fixtures / "bound-effect-program-cards.json"
        covered = {row["name"] for row in json.loads(base.read_bytes())["cards"]}
        neighbors = []
        for name, path in SUPPORT.items():
            if name not in covered:
                payload = json.loads((fixtures / path).read_bytes())
                card, = (row for row in payload["cards"] if row["name"] == name)
                neighbors.append(card)
        subset = work / "support.json"
        subset.write_text(json.dumps({"schema_version": 1, "cards": neighbors, "rulings": []}), encoding="utf8")
        db = work / "controlled-life-ward.sqlite3"
        build_fixture_database([base, fixtures / FIXTURE, subset], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        command = "Generic Bound Commander"
        cls.deck = DeckDefinition("Life Ward grant", [
            DeckEntry(command, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [command])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_exact_life_ward_grant_requires_original_typed_cost_and_recipient(self):
        card = self.db.lookup(CARD, fuzzy=False)
        def compile(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        ir = compile(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[-1]
        self.assertIn("trigger.keyword.ward.fixed_nonmana", node.capability_dependencies)
        _, descriptor, _ = fixed_query_keyword_grant_handler(card.oracle_text.splitlines()[-1])
        handler = FixedQueryKeywordGrantHandler()
        self.assertEqual((WardSpec(life_payment=2),), handler.validate(descriptor).fragments)
        for change in ({"exclude_source": False}, {"target_controller": "any"}):
            invalid = {**descriptor, "condition": {**descriptor["condition"], **change}}
            with self.subTest(change=change), self.assertRaises(SemanticNodeError):
                handler.validate(invalid)
        invalid = {**descriptor, "modifier": {**descriptor["modifier"], "add_abilities": ["Ward—Pay 3 life"]}}
        with self.assertRaises(SemanticNodeError):
            handler.validate(invalid)
        wrong = replace(card, oracle_text=card.oracle_text.replace('have "Ward—Pay 2 life."', 'have "Ward—Discard a card."'))
        self.assertNotEqual("exact", compile(wrong).status)

    def test_actual_grant_pays_once_and_excludes_the_source_and_foreign_creature(self):
        game = self.session(702210901)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD)
        ally = self.add(game.engine, "Grizzly Bears", ref="ward-controlled-ally")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="ward-foreign-creature")
        spells = [self.add(game.engine, "Unsummon", seat="B", zone="hand", ref=f"ward-bounce-{i}")
                  for i in range(3)]
        for card in (source, *spells):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.players["B"].mana_pool.update(U=3)
        self.checkpoint(game)
        self.cast_for(game, "B", spells[0], [foreign.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual("hand", game.state.cards[foreign.object_id].zone)
        for target, spell, pay in ((ally, spells[1], True), (source, spells[2], False)):
            self.cast_for(game, "B", spell, [target.ref])
            pending = self.resolve(game)
            self.assertEqual(["B"], pending.actors)
            self.assertEqual(1, sum(item.kind == "triggered_ability" for item in game.state.stack))
            game = self.replay(game, load=True)
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "pay": pay}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:B", {"action_id": "choose", "pay": pay, "plan": "RULES_CHOICE"})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["B"].life)
        self.assertEqual("hand", game.state.cards[ally.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_actual_static_spell_protection_composes_with_ordinary_counter_target(self):
        game = self.session(702210902)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD)
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        for card in (source, bolt, counter):
            self.assert_closed(game, card)
        self.prepare(game, mana={"R": 1})
        game.state.players["B"].mana_pool.update(U=2)
        self.checkpoint(game)
        self.cast_for(game, "A", bolt, ["C"])
        original = game.state.stack[-1].ref
        self.cast_for(game, "B", counter, [original])
        self.resolve_top(game)
        self.assertEqual([original], [row.ref for row in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players["C"].life)
        self.replay(game, load=True)


class SingularSubtypeWardCharacteristicTests(InheritedNativeFixture, unittest.TestCase):
    CLAUSE = "Each other Badger you control gets +2/+1 and has ward {2}."

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        definitions = (
            ("Birch Navigator", "Legendary Creature — Scout", ""),
            ("Slate Landing", "Basic Land — Plains", ""),
            ("Root Cellar Marshal", "Creature — Badger", cls.CLAUSE),
            ("Clay Badger", "Creature — Badger", ""),
            ("Badger Chronicle", "Kindred Enchantment — Badger", ""),
            ("Bend a Stem", "Instant", "Tap target creature."),
        )
        cards = []
        for index, (name, type_line, text) in enumerate(definitions, 1):
            row = {
                "oracle_id": f"00000000-0000-4000-8000-0000003534{index:02}",
                "name": name, "type_line": type_line, "oracle_text": text, "keywords": [],
                "mana_cost": "{0}", "cmc": 0, "legalities": {"commander": "legal"},
            }
            if "Creature" in type_line:
                row.update(power="2", toughness="3")
            cards.append(row)
        fixture = root / "singular-ward.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = root / "singular-ward.sqlite3"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Slate marsh", [DeckEntry("Birch Navigator", 1, "commander"), DeckEntry("Slate Landing", 30)],
            ["Birch Navigator"],
        )

    def _profile(self, game, card):
        from quorune.ability_fragments import canonical_ability_fragments

        current = game.state.cards[card.object_id]
        effective = game.engine._effective_card_data(current)
        costs = [ward.generic_cost for ward in canonical_ability_fragments(effective.get("ability_fragments", ()))
                 if isinstance(ward, WardSpec)]
        if "creature" not in game.engine._type_parts(effective["type_line"])[0]:
            return None, None, costs
        return game.engine._numeric_stat(current.object_id, "power"), game.engine._numeric_stat(current.object_id, "toughness"), costs

    def test_singular_fixed_ward_uses_the_existing_subtype_only_joint_owner(self):
        from quorune.compiler.continuous_templates import fixed_query_characteristic_grant_handler
        from quorune.semantic_runtime.continuous_components import FixedQueryCharacteristicGrantHandler

        lowered = fixed_query_characteristic_grant_handler(self.CLAUSE)
        self.assertEqual(lowered, fixed_query_characteristic_grant_handler(
            "Other Badgers you control get +2/+1 and have ward {2}."
        ))
        _, descriptor, dependencies = lowered
        self.assertIn("trigger.keyword.ward.fixed_generic", dependencies)
        self.assertIn("continuous.power_toughness.fixed_anthem", dependencies)
        result = FixedQueryCharacteristicGrantHandler().validate(descriptor)
        self.assertTrue(result.exclude_source)
        self.assertEqual(("badger",), result.predicate.subtypes_all)
        self.assertEqual((), result.predicate.types_all)
        self.assertEqual((WardSpec(generic_cost=2),), result.fragments)
        for text in (
            self.CLAUSE.replace("Badger", "Glimmerfield"),
            self.CLAUSE.replace("Each other", "Each"),
            self.CLAUSE.replace("ward {2}", "Ward—Discard a card"),
            self.CLAUSE + " Draw a card.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(fixed_query_characteristic_grant_handler(text))

    def test_singular_fixed_ward_native_stack_payments_and_live_stats_replay(self):
        game = self.session(353401)
        first = self.add(game.engine, "Root Cellar Marshal", ref="first-provider")
        second = self.add(game.engine, "Root Cellar Marshal", zone="hand", ref="second-provider")
        chosen = self.add(game.engine, "Clay Badger", ref="controlled-receiver")
        nearby = self.add(game.engine, "Clay Badger", ref="same-controller-receiver")
        foreign = self.add(game.engine, "Clay Badger", seat="B", ref="initial-foreign")
        kindred = self.add(game.engine, "Badger Chronicle", ref="kindred-receiver")
        friendly = self.add(game.engine, "Bend a Stem", zone="hand", ref="friendly-spell")
        no_ward = self.add(game.engine, "Bend a Stem", seat="B", zone="hand", ref="foreign-spell")
        opposed = self.add(game.engine, "Bend a Stem", seat="B", zone="hand", ref="opposed-spell")
        self.assert_closed(game, first)
        self.prepare(game)
        game.state.players["B"].mana_pool["C"] = 4
        self.checkpoint(game)
        self.assertEqual((2, 3, []), self._profile(game, first))
        self.assertEqual((4, 4, [2]), self._profile(game, chosen))
        self.assertEqual((2, 3, []), self._profile(game, foreign))
        self.assertEqual((None, None, [2]), self._profile(game, kindred))
        self.cast(game, "A", second)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((6, 5, [2, 2]), self._profile(game, chosen))
        self.assertEqual((4, 4, [2]), self._profile(game, first))
        self.cast(game, "A", friendly, [nearby.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[nearby.object_id].tapped)
        self.cast(game, "B", no_ward, [foreign.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[foreign.object_id].tapped)
        self.assertEqual(4, game.state.players["B"].mana_pool["C"])

        self.cast(game, "B", opposed, [chosen.ref])
        if game.state.pending_decision.kind == "trigger.order":
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
            self.assertEqual(2, len(rows))
            ordered = game.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in rows]})
            self.assertTrue(ordered.ok, ordered.summary)
        for remaining in (2, 0):
            decision = self.resolve(game)
            self.assertEqual(["pilot:B"], list(game.pending_principals()))
            self.assertIsNotNone(decision)
            self.assertFalse(game.state.cards[chosen.object_id].tapped)
            before = authoritative_state_hash(game.state)
            request = {"action_id": "choose", "pay": True, "plan": "auto"}
            self.assertFalse(game.act("pilot:A", request).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            paid = game.act("pilot:B", request)
            self.assertTrue(paid.ok, paid.summary)
            self.assertEqual(remaining, game.state.players["B"].mana_pool.get("C", 0))
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[chosen.object_id].tapped)
        game = self.replay(game, load=True)

        game.engine.change_control(second.object_id, "B", reason="Prepared controller change")
        self.assertEqual((4, 4, [2]), self._profile(game, chosen))
        self.assertEqual((4, 4, [2]), self._profile(game, foreign))
        game.engine.move_card(second.object_id, "graveyard", reason="Prepared provider departure")
        self.assertEqual((4, 4, [2]), self._profile(game, chosen))
        self.assertEqual((2, 3, []), self._profile(game, foreign))

_PERMISSION_TEXT = (
    "Spells and abilities can target creatures your opponents control as though those creatures didn't have hexproof. "
    "Ward abilities of those creatures don't trigger."
)


def _permission_fixture(name, text, *, cost, mana_value, type_line, color, stats=None, keywords=()):
    from test_qualified_zone_event_queries import query_record

    power, toughness = stats or (None, None)
    return replace(
        query_record(text), oracle_id=str(uuid5(NAMESPACE_URL, "quorune-test:opponent-target-permission:" + name)),
        name=name, mana_cost=cost, mana_value=mana_value, type_line=type_line,
        colors=(color,), color_identity=(color,), power=power, toughness=toughness, keywords=keywords,
    )


def _permission_enchantment():
    return _permission_fixture(
        "Gloamward Lens", "When this enchantment enters, draw a card.\n" + _PERMISSION_TEXT,
        cost="{3}{B}", mana_value=4, type_line="Enchantment", color="B",
    )


class OpponentCreaturePermissionModelTests(unittest.TestCase):
    def test_permission_is_exact_current_and_kills_omitted_provider_lookup(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, StaticComponentSpec
        from quorune.model import CardInstance
        from quorune.protection import ProtectionVerdict
        from quorune.rules.opponent_creature_target_permission import (
            CAPABILITY, EVENT, descriptor, opposing_creature_permission_applies, validate,
        )
        from quorune.target_protection_engine_adapter import target_protection_verdict_for_row
        from quorune.target_protection import TargetProtectionVerdict

        record = _permission_enchantment()
        registry = load_default_capability_registry()
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        permission, = (node for node in ir.faces[0].nodes if node.event == EVENT)
        self.assertIn(CAPABILITY, permission.capability_dependencies)
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, permission.runtime_coverage)
        self.assertEqual((descriptor(),), permission.handlers)
        self.assertTrue(any(node.event == "permanent.enter.self" for node in ir.faces[0].nodes))
        altered = replace(record, oracle_text=record.oracle_text.replace("your opponents control", "you control"))
        other = compile_oracle_card(altered, capability_registry=registry, capability_profile="commander_review")
        self.assertFalse(any(node.event == EVENT for node in other.faces[0].nodes))
        invalid = {**descriptor(), "schema_version": True}
        with self.assertRaises(ValueError):
            validate(invalid)

        provider = CardInstance("provider", "P1", record.oracle_id, record.name, "A", "A", "battlefield")
        target = CardInstance("target", "P2", "fixture:permission-receiver", "Reed", "C", "C", "battlefield")
        program = SimpleNamespace(
            key="permission", active_zone="battlefield", effects=(), target_schema=None,
            event_condition=None, handlers=(descriptor(),),
        )
        fragments = {provider.object_id: (StaticComponentSpec(program.key),)}
        characteristics = {"type_line": "Creature — Bird", "keywords": ("Hexproof",), "ability_fragments": ()}
        host = SimpleNamespace(
            active_seats=("A", "B", "C", "D"), state=SimpleNamespace(cards={provider.object_id: provider}, players={}),
            semantics=SimpleNamespace(programs_for_event=lambda event: (program,) if event == EVENT else ()),
            _effective_ability_fragments=lambda card: fragments.get(card.object_id, ()),
            _effective_card_data=lambda card: characteristics,
            _source_colors_for_ref=lambda ref: {"U"},
            semantic_program_is_current_trusted=lambda value: value is program,
        )
        row = {"category": "permanent", "zone": "battlefield", "controller": "C", "card": target}

        def witness():
            self.assertEqual(TargetProtectionVerdict.ALLOWED, target_protection_verdict_for_row(
                host, acting_controller="B", row=row, source_ref=None, prohibitions=(),
            ))

        adapter = "quorune.target_protection_engine_adapter"
        with patch(adapter + ".protection_verdict_for_ref", return_value=ProtectionVerdict.ALLOWED):
            witness()
            with patch(adapter + ".opposing_creature_permission_applies", return_value=False):
                with self.assertRaisesRegex(AssertionError, "HEXPROOF"):
                    witness()
        self.assertFalse(opposing_creature_permission_applies(
            host, replace(target, controller="A"), characteristics,
        ))
        self.assertFalse(opposing_creature_permission_applies(
            host, target, {**characteristics, "type_line": "Artifact"},
        ))
        for inactive in (replace(provider, phased_out=True), replace(provider, zone="graveyard")):
            host.state.cards[provider.object_id] = inactive
            self.assertFalse(opposing_creature_permission_applies(host, target, characteristics))
        host.state.cards[provider.object_id] = provider
        fragments.clear()
        self.assertFalse(opposing_creature_permission_applies(host, target, characteristics))


class OpponentCreaturePermissionNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import _card_payload

        cls.temp = TemporaryDirectory()
        path = Path(cls.temp.name)
        records = (
            _permission_enchantment(),
            _permission_fixture(
                "Azure Reed Sentinel", "Hexproof\nWard {3}\nProtection from red",
                cost="{2}{U}", mana_value=3, type_line="Creature — Bird Cleric", color="U",
                stats=("2", "4"), keywords=("Hexproof", "Ward", "Protection"),
            ),
            _permission_fixture(
                "Wake Dispersal", "Return target creature to its owner's hand.",
                cost="{U}", mana_value=1, type_line="Instant", color="U",
            ),
            _permission_fixture(
                "Brazen Ember", "Brazen Ember deals 2 damage to any target.",
                cost="{R}", mana_value=1, type_line="Instant", color="R",
            ),
            _permission_fixture(
                "Shatter the Lattice", "Destroy target artifact or enchantment.",
                cost="{1}{W}", mana_value=2, type_line="Instant", color="W",
            ),
        )
        fixture = path / "original.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [_card_payload(card) for card in records],
                                       "rulings": []}), encoding="utf8")
        db = path / "target-permission.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        command = "Generic Bound Commander"
        cls.deck = DeckDefinition("Opponent target permission", [
            DeckEntry(command, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [command])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_live_permission_preserves_protection_and_restores_hexproof_on_resolution(self):
        game = self.session(23530721)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Gloamward Lens", zone="hand")
        own = self.add(game.engine, "Azure Reed Sentinel", ref="lens-provider-controlled")
        first = self.add(game.engine, "Azure Reed Sentinel", seat="C", ref="lens-first")
        exposed = self.add(game.engine, "Azure Reed Sentinel", seat="C", ref="lens-rechecked")
        blue = self.add(game.engine, "Wake Dispersal", seat="B", zone="hand", ref="lens-bounce-first")
        later = self.add(game.engine, "Wake Dispersal", seat="B", zone="hand", ref="lens-bounce-later")
        red = self.add(game.engine, "Brazen Ember", seat="B", zone="hand")
        remove = self.add(game.engine, "Shatter the Lattice", seat="B", zone="hand")
        for card in (source, own, first, blue, red, remove):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "B": 1})
        game.state.players["B"].mana_pool.update(U=2, R=1, C=1, W=1)
        self.checkpoint(game)

        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.priority(game, "B")
        legal_blue = self.action(game, "B", blue)
        self.assertIn(first.ref, legal_blue["target_schema"]["legal_refs"])
        self.assertNotIn(own.ref, legal_blue["target_schema"]["legal_refs"])
        protection = self.action(game, "B", red)
        self.assertNotIn(first.ref, protection["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        denied = game.act("pilot:B", {"action_id": protection["id"], "targets": [first.ref], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        self.cast_for(game, "B", blue, [first.ref])
        self.assertFalse(any(item.semantic_key == "builtin:ward" for item in game.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[first.object_id].zone)

        self.cast_for(game, "B", later, [exposed.ref])
        original = game.state.stack[-1].ref
        self.assertEqual([original], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        self.cast_for(game, "B", remove, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual([original], [item.ref for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[exposed.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[later.object_id].zone)
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)
