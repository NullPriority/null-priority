"""Independent November CR 700 fixtures for effective characteristics."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT, find_fixture_card, load_fixture_decks, make_rules_fixture_session
from quorune.carddb import CardDatabase
from quorune.casting_payment_keywords import AffinitySpec, CastingPaymentKeywordError
from quorune.compiler.action_permission_templates import _historic_queries, public_spell_queries
from quorune.compiler.direct_target import DirectPermanentTargetSpec, direct_permanent_target_spec
from quorune.errors import GameRuleError
from quorune.model import GameState, StackItem
from quorune.object_query import (
    ObjectQueryResult,
    ObjectQuerySpec,
    count_characteristic_matches,
    object_matches_query,
)
from quorune.rules.casting.costs import _apply_affinity
from quorune.rules.general_object_qualities import CurrentQuality
from quorune.target_characteristics import TargetCharacteristicSnapshot
from quorune.targets import TargetGroup
from scripts.build_test_database import build_fixture_database


def row(**fields):
    return ObjectQueryResult("1", "R1", "Fixture", "A", "A", "battlefield", **fields)


class GeneralQualityTests(unittest.TestCase):
    def group(self, subject):
        spec = direct_permanent_target_spec("target " + subject)
        self.assertIsNotNone(spec)
        schema = json.loads(json.dumps(spec.to_target_schema()))
        self.assertEqual(spec, DirectPermanentTargetSpec.from_target_schema(schema))
        return TargetGroup.from_mapping(schema)

    def test_prior_affinity_and_permission_wire_order(self):
        # Historical order matters for strict descriptor equality during replay.
        historical = (
            {"types_all": ("artifact",)},
            {"supertypes_all": ("legendary",)},
            {"subtypes_all": ("saga",)},
        )
        self.assertEqual(
            [ObjectQuerySpec(**branch).to_dict() for branch in historical],
            AffinitySpec.for_quality("historic permanents").to_dict()["queries_any"],
        )
        self.assertEqual(
            [ObjectQuerySpec(excluded_types=("land",), **branch).to_dict() for branch in historical],
            list(public_spell_queries("historic spells")),
        )
        self.assertEqual(
            [
                ObjectQuerySpec(types_all=("land", "artifact")).to_dict(),
                ObjectQuerySpec(types_all=("land",), supertypes_all=("legendary",)).to_dict(),
                ObjectQuerySpec(types_all=("land",), subtypes_all=("saga",)).to_dict(),
            ],
            _historic_queries(land=True),
        )
        outlaws = ("assassin", "mercenary", "pirate", "rogue", "warlock")
        self.assertEqual(
            [ObjectQuerySpec(subtypes_any=outlaws).to_dict()],
            AffinitySpec.for_quality("outlaws").to_dict()["queries_any"],
        )
        self.assertEqual(
            DirectPermanentTargetSpec(types_any=("creature",), subtypes_none=outlaws),
            direct_permanent_target_spec("target non-outlaw creature"),
        )

    def test_historic_independent_alternatives_and_overlap(self):
        affinity = AffinitySpec.for_quality("historic permanents")
        self.assertEqual(affinity, AffinitySpec.from_dict(json.loads(json.dumps(affinity.to_dict()))))
        self.assertEqual(tuple(_historic_queries(land=False)), public_spell_queries("historic spells"))
        for current, expected in (
            (row(types=("artifact",)), True),
            (row(types=("creature",), supertypes=("legendary",)), True),
            (row(types=("enchantment",), subtypes=("saga",)), True),
            (row(types=("enchantment",)), False),
            (row(types=("artifact",), supertypes=("legendary",)), True),
        ):
            with self.subTest(current=current):
                self.assertEqual(expected, CurrentQuality.HISTORIC.matches(current))
                self.assertEqual(int(expected), count_characteristic_matches((current,), affinity.queries_any))
                for land in (False, True):
                    queries = tuple(ObjectQuerySpec.from_dict(q) for q in _historic_queries(land=land))
                    for is_land in (False, True):
                        types = current.types + (("land",) if is_land else ())
                        candidate = replace(current, types=types)
                        self.assertEqual(
                            expected and land == is_land,
                            any(object_matches_query(candidate, q) for q in queries),
                        )

    def test_outlaw_public_query_scope_and_direct_parity(self):
        from quorune.compiler.public_state_queries import fixed_characteristic_battlefield_query_subject

        compile_subject = fixed_characteristic_battlefield_query_subject
        for subject, direct, creature_only in (
            ("Outlaws", "outlaw", False),
            ("Outlaw creatures", "outlaw creature", True),
        ):
            bare = compile_subject(subject + " you control")
            self.assertIsNotNone(bare)
            relation, query, exclude_source = bare
            self.assertEqual("source_controller", relation)
            self.assertFalse(exclude_source)
            self.assertEqual(("battlefield",), query.zones)
            self.assertFalse(query.include_phased_out)
            self.assertEqual(("creature",) if creature_only else (), query.types_all)
            self.assertEqual(("assassin", "mercenary", "pirate", "rogue", "warlock"), query.subtypes_any)
            self.assertEqual(
                ("source_opponents", query, True),
                compile_subject("Other " + subject + " your opponents control"),
            )
            group = self.group(direct)
            for subtype in ("assassin", "mercenary", "pirate", "rogue", "warlock", "wizard"):
                for creature in (True, False):
                    types = ("creature",) if creature else ("kindred", "enchantment")
                    current = row(types=types, subtypes=(subtype,))
                    snapshot = TargetCharacteristicSnapshot(
                        types=frozenset(types), subtypes=frozenset({subtype}),
                    )
                    expected = subtype != "wizard" and (creature or not creature_only)
                    self.assertEqual(expected, object_matches_query(current, query))
                    self.assertEqual(expected, snapshot.matches(group))
                    for zone in ("stack", "hand", "graveyard", "exile"):
                        self.assertFalse(object_matches_query(replace(current, zone=zone), query))
        for subject in (
            "Outlaw spells you control", "Outlaws in your hand", "Outlaw cards in exile",
            "Outlaw creatures with invented keyword", "Outlaws you control your opponents control",
        ):
            self.assertIsNone(compile_subject(subject), subject)

    def test_outlaw_grants_lower_with_current_controller_and_permanent_scope(self):
        from quorune.compiler.continuous_templates import fixed_query_keyword_grant_handler
        from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
        from quorune.semantic_runtime import (
            ContinuousEffectSourceContext,
            default_continuous_effect_component_registry,
        )

        registry = default_continuous_effect_component_registry()
        source = ContinuousEffectSourceContext(
            source_object_id="lord", source_ref="LORD", source_controller="A",
            source_timestamp=1, component_id="lord:0",
        )
        for subject, creature_only in (("Outlaws", False), ("Outlaw creatures", True)):
            compiled = fixed_query_keyword_grant_handler(
                f"Other {subject} you control have shroud."
            )
            self.assertIsNotNone(compiled)
            descriptor = json.loads(json.dumps(compiled[1]))
            effects = registry.lower(descriptor, source)
            for controller, types, subtype, zone, identity, expected in (
                ("A", {"Kindred", "Enchantment"}, "Pirate", "battlefield", "ally", not creature_only),
                ("A", {"Creature"}, "Warlock", "battlefield", "ally", True),
                ("A", {"Creature"}, "Wizard", "battlefield", "ally", False),
                ("A", {"Creature"}, "Pirate", "stack", "ally", False),
                ("A", {"Creature"}, "Rogue", "battlefield", "lord", False),
                ("B", {"Creature"}, "Mercenary", "battlefield", "ally", False),
                ("C", {"Creature"}, "Assassin", "battlefield", "ally", False),
            ):
                with self.subTest(subject=subject, controller=controller, subtype=subtype, zone=zone):
                    current = CharacteristicState(
                        name="Witness", controller=controller, card_types=types, subtypes={subtype},
                    )
                    result = evaluate_continuous_effects(
                        current, effects, context={
                            "object_id": identity, "logical_object_id": identity + "@0",
                            "ref": identity.upper(), "owner": "B", "controller": controller,
                            "zone": zone,
                        },
                    )
                    self.assertEqual(expected, "Shroud" in result.characteristics["abilities"])

    def test_outlaw_subtypes_and_inverse(self):
        bare = self.group("outlaw")
        positive = self.group("outlaw creature")
        negative = self.group("non-outlaw creature")
        affinity = AffinitySpec.for_quality("outlaws")
        for subtype in ("assassin", "mercenary", "pirate", "rogue", "warlock", "wizard"):
            for creature in (False, True):
                with self.subTest(subtype=subtype, creature=creature):
                    types = ("creature",) if creature else ("kindred", "enchantment")
                    current = row(types=types, subtypes=(subtype,))
                    snapshot = TargetCharacteristicSnapshot(
                        types=frozenset(types), subtypes=frozenset({subtype})
                    )
                    expected = subtype != "wizard"
                    self.assertEqual(expected, CurrentQuality.OUTLAW.matches(current))
                    self.assertEqual(int(expected), count_characteristic_matches((current,), affinity.queries_any))
                    self.assertEqual(expected, snapshot.matches(bare))
                    self.assertEqual(expected and creature, snapshot.matches(positive))
                    self.assertEqual(not expected and creature, snapshot.matches(negative))

    def test_affinity_batch_and_replay_rejects_changed_membership(self):
        rows = tuple(
            replace(row(types=("creature",), subtypes=subtypes), object_id=str(i), ref=f"R{i}")
            for i, subtypes in enumerate((
                ("assassin",), ("mercenary",), ("pirate",), ("rogue",), ("warlock",),
                ("wizard",), ("wizard", "warlock"), ("pirate", "assassin"), (),
            ))
        )
        affinity = AffinitySpec.for_quality("outlaws")
        raw = json.loads(json.dumps(affinity.to_dict()))
        restored = AffinitySpec.from_dict(raw)
        self.assertEqual(7, count_characteristic_matches(rows, restored.queries_any))
        self.assertEqual(7, count_characteristic_matches(reversed(rows), restored.queries_any))
        raw["queries_any"][0]["subtypes_any"].remove("warlock")
        raw["queries_any"][0]["subtypes_any"].append("wizard")
        with self.assertRaises(CastingPaymentKeywordError):
            AffinitySpec.from_dict(raw)

    def test_worthy_requires_all_three_conditions_on_a_creature(self):
        group = self.group("worthy creature")
        self.assertEqual({"R", "W"}, set(group.colors_any))
        for colors, legendary, villain, creature, expected in (
            (("W",), True, False, True, True),
            (("R",), True, False, True, True),
            (("R", "W", "U"), True, False, True, True),
            (("R",), True, True, True, False),
            (("W",), False, False, True, False),
            (("W",), True, False, False, False),
            (("G",), True, False, True, False),
            ((), True, False, True, False),
        ):
            current = row(
                types=("creature",) if creature else ("artifact",),
                subtypes=("villain", "wizard") if villain else ("wizard",),
                supertypes=("legendary",) if legendary else (),
                colors=colors,
            )
            with self.subTest(current=current):
                self.assertEqual(expected, CurrentQuality.WORTHY.matches(current))

        self.assertIsNone(direct_permanent_target_spec("target worthy artifact"))


class LiveQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        database = Path(directory.name) / "qualities.sqlite3"
        build_fixture_database([ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json"], database)
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    def setUp(self):
        self.session = make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=700016, players=3,
        )
        self.engine = self.session.engine
        self.target = find_fixture_card(self.engine, "A", "Mishra, Eminent One")
        self.engine.move_card(self.target.object_id, "battlefield", controller="A")

    def test_stale_controlled_outlaw_choice_is_private_and_unchanged(self):
        target = self.target
        target.annotations["copy_overrides"] = {"type_line": "Kindred Enchantment — Pirate"}
        schema = direct_permanent_target_spec("target outlaw").to_target_schema()
        group = TargetGroup.from_mapping(schema)
        engine = self.engine
        self.assertIn(target.ref, engine._target_candidates("A", group, source_ref=None))
        engine._validate_semantic_targets(
            "A", None, [target.ref], source_ref=None, target_schema=schema,
        )
        target.annotations["copy_overrides"] = {"type_line": "Kindred Enchantment — Wizard"}
        before = json.dumps(engine.state.to_dict(), sort_keys=True)
        with self.assertRaises(GameRuleError):
            engine._validate_semantic_targets(
                "A", None, [target.ref], source_ref=None, target_schema=schema,
                record_optimization=False,
            )
        self.assertEqual(before, json.dumps(engine.state.to_dict(), sort_keys=True))
        engine.state = GameState.from_dict(json.loads(before))
        self.assertNotIn(target.ref, engine._target_candidates("A", group, source_ref=None))
        for observer in ("B", "C"):
            packet = json.dumps(self.session.packet("pilot:" + observer, full=True))
            hand = engine.state.players["A"].zones["hand"]
            self.assertTrue(hand)
            for object_id in hand:
                self.assertNotIn(json.dumps(engine.state.cards[object_id].ref), packet)

    def test_live_outlaw_conditions_agree_with_affinity_across_reload(self):
        from quorune.compiler.public_state_queries import fixed_public_state_condition

        payment = AffinitySpec.for_quality("outlaws").to_payment_mechanic()
        conditions = tuple(
            fixed_public_state_condition(text, source_name="Witness")
            for text in (
                "you control an outlaw",
                "you control another outlaw",
                "you control two or more outlaws",
                "you control an outlaw creature",
            )
        )
        for condition in conditions:
            self.assertIsNotNone(condition)
            self.assertEqual(("battlefield",), condition.quantity.query.zones)

        engine = self.engine
        source_id = self.target.object_id
        self.target.annotations["copy_overrides"] = {
            "type_line": "Kindred Enchantment — Pirate Warlock",
        }
        engine.create_token(
            "B", name="Foreign", characteristics={"type_line": "Creature — Rogue"},
            reason="opposing outlaw",
        )

        def check(count, *, other=False, creature=False):
            source = engine.state.cards[source_id]
            option = {"requirements": {"GENERIC": 5}}
            _apply_affinity(engine, "A", option, payment)
            self.assertEqual(count, 5 - option["requirements"]["GENERIC"])
            for spec, expected in zip(conditions, (count > 0, other, count > 1, creature)):
                self.assertEqual(
                    expected, engine._fixed_public_state_condition_holds(
                        source, spec, require_available=True,
                    ), spec,
                )

        check(1)
        engine.create_token(
            "A", name="Recruit", characteristics={"type_line": "Creature — Wizard"},
            reason="controlled non-outlaw",
        )
        check(1)
        engine.create_token(
            "A", name="Crew", characteristics={"type_line": "Creature — Assassin"},
            reason="controlled outlaw",
        )
        check(2, other=True, creature=True)
        engine.state = GameState.from_dict(json.loads(json.dumps(engine.state.to_dict())))
        check(2, other=True, creature=True)
        # Lose the source's quality. "Another" remains true with just one
        # member because that permanent is distinct from the source.
        source = engine.state.cards[source_id]
        source.annotations["copy_overrides"] = {"type_line": "Kindred Enchantment — Wizard"}
        check(1, other=True, creature=True)
        source.annotations["copy_overrides"] = {"type_line": "Kindred Enchantment — Pirate"}
        check(2, other=True, creature=True)

    def test_controlled_outlaw_permanents_only(self):
        payment = AffinitySpec.for_quality("outlaws").to_payment_mechanic()

        def reduction():
            option = {"requirements": {"GENERIC": 5}}
            _apply_affinity(self.engine, "A", option, payment)
            return 5 - option["requirements"]["GENERIC"]

        self.engine.create_token(
            "B", name="Rival", characteristics={"type_line": "Creature — Pirate"},
            reason="opposing outlaw",
        )
        self.assertEqual(0, reduction())
        self.target.annotations["continuous_add_subtypes"] = ["Pirate", "Warlock"]
        self.assertEqual(1, reduction())
        self.target.phased_out = True
        self.assertEqual(0, reduction())
        self.target.phased_out = False
        self.assertEqual(1, reduction())
        self.engine._remove_from_zone(self.target)
        self.engine._reset_zone_change(self.target, "stack")
        self.target.zone = "stack"
        self.target.controller = "A"
        self.target.known_to = list(self.engine.seats)
        self.target.revealed_to = list(self.engine.seats)
        self.target.annotations["copy_overrides"] = {"type_line": "Creature — Pirate"}
        self.engine.state.stack.append(StackItem(
            stack_id=self.engine._stable_runtime_id("stack", "S-outlaw"),
            ref="S-outlaw", kind="spell", controller="A", label=self.target.printed_name,
            card_object_id=self.target.object_id, default_destination="battlefield",
            visibility=list(self.engine.seats), context={"dynamic_effects": []},
        ))
        effective = self.engine._effective_card_data(self.target)
        self.assertIn("Pirate", effective["type_line"])
        self.assertEqual(0, reduction())

    def test_worthy_rechecks_color_and_rejects_stale_choice(self):
        spec = direct_permanent_target_spec("target worthy creature")
        schema = spec.to_target_schema()
        target = self.target
        target.annotations["copy_overrides"] = {"colors": ["W"]}
        public = self.engine._public_target_schema("B", schema, source_ref=None)
        self.assertIn(target.ref, public["legal_refs"])
        self.engine._validate_semantic_targets(
            "B", None, [target.ref], source_ref=None, target_schema=schema,
        )
        group = TargetGroup.from_mapping(schema)
        for type_line, colors, expected in (
            ("Legendary Creature — Villain", ["R"], False),
            ("Legendary Creature — Wizard", ["W", "R"], True),
            ("Legendary Creature — Wizard", [], False),
            ("Creature — Wizard", ["W"], False),
            ("Legendary Artifact", ["W"], False),
        ):
            with self.subTest(type_line=type_line, colors=colors):
                target.annotations["copy_overrides"] = {"type_line": type_line, "colors": colors}
                legal = self.engine._target_candidates("B", group, source_ref=None)
                self.assertEqual(expected, target.ref in legal)
        target.annotations["copy_overrides"] = {"colors": ["W"]}
        private = self.engine.state.players["A"].zones["hand"]
        self.assertTrue(private)
        observer = json.dumps(self.session.packet("pilot:C", full=True))
        for object_id in private:
            self.assertNotIn(json.dumps(self.engine.state.cards[object_id].ref), observer)
        target.annotations["copy_overrides"] = {"colors": ["U"]}
        before = json.dumps(self.engine.state.to_dict(), sort_keys=True)
        with self.assertRaises(GameRuleError):
            self.engine._validate_semantic_targets(
                "B", None, [target.ref], source_ref=None, target_schema=schema,
                record_optimization=False,
            )
        self.assertEqual(before, json.dumps(self.engine.state.to_dict(), sort_keys=True))
        restored = DirectPermanentTargetSpec.from_target_schema(json.loads(json.dumps(schema)))
        group = TargetGroup.from_mapping(restored.to_target_schema())
        self.assertNotIn(target.ref, self.engine._target_candidates("B", group, source_ref=None))
        self.engine.state = GameState.from_dict(json.loads(before))
        replayed = self.engine.state.cards[target.object_id]
        self.assertNotIn(replayed.ref, self.engine._target_candidates("B", group, source_ref=None))
        replayed.annotations["copy_overrides"] = {"colors": ["R"]}
        self.assertIn(replayed.ref, self.engine._target_candidates("B", group, source_ref=None))
