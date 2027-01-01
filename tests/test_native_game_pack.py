from copy import deepcopy
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest import TestCase

from quorune.card_programs.adapters import _record_faces
from scripts.native_game_pack import _parse_input, _unique_object, canonical_json, merge_inputs
from scripts.native_pack.context import LoweringContext
from scripts.native_pack.activated_actions import fixed_one
from scripts.native_pack.inventory import FORMAT, SCHEMA_VERSION, validate_snapshot
from scripts.native_pack.lowering import (
    ANY_TARGET, ONE_CREATURE, PackError, _ability_wire, _fixed_intrinsic_land_inventory,
    _lower_ability, _lower_effect, _targets, lower_card,
)


class NativeGamePackTests(TestCase):
    def test_dual_intrinsic_source_inventory_keeps_each_distinct_printed_subtype(self):
        card = "land"
        forest = _ability_wire(f"{card}:static:front:intrinsic-mana-forest", fixed_one("G"))
        island = _ability_wire(f"{card}:static:front:intrinsic-mana-island", fixed_one("U"))
        self.assertTrue(_fixed_intrinsic_land_inventory([forest, island], {"forest", "island"}, card))
        self.assertFalse(_fixed_intrinsic_land_inventory([forest, forest], {"forest", "island"}, card))
        self.assertFalse(_fixed_intrinsic_land_inventory(
            [forest, _ability_wire(island["id"], fixed_one("R"))], {"forest", "island"}, card,
        ))

    def test_ability_face_uses_verified_printed_row_even_when_compiler_order_differs(self):
        faces = (
            {"name": "Zither", "type_line": "Creature", "oracle_text": "Flying", "mana_cost": "{2}{U}"},
            {"name": "Amber", "type_line": "Instant", "oracle_text": "Draw a card.", "mana_cost": "{U}"},
        )
        record = SimpleNamespace(oracle_id="source", name="Zither // Amber", faces=faces,
                                 layout="prepare", type_line="Creature // Instant", mana_cost="{2}{U} // {U}")
        compiled = _record_faces(record, compiled_face_ids=("Zither", "Amber"))
        program = SimpleNamespace(oracle_id="source", faces=tuple(sorted(compiled, key=lambda face: face.face_id)))
        ctx = LoweringContext(record, program, None, 4)
        creature = SimpleNamespace(ability_id="static:Zither:n1", provenance={"face_id": "Zither"})
        spell = SimpleNamespace(ability_id="spell:Amber", provenance={"face_id": "Amber"})
        self.assertEqual(("Amber", "Zither"), tuple(face.face_id for face in program.faces))
        bound = ctx.for_ability(spell)
        self.assertEqual(("Amber", "Instant", "{U}"),
                         (bound.current_face.face_id, bound.current_face.type_line, bound.current_face.mana_cost))
        self.assertTrue(bound.is_current_face(spell))
        self.assertFalse(bound.is_current_face(creature))
        self.assertEqual("{2}{U}", ctx.for_ability(creature).current_face.mana_cost)

        for explicit in (None, "Missing", " Amber"):
            unknown = SimpleNamespace(ability_id="spell:Amber", provenance={"face_id": explicit})
            with self.subTest(explicit=explicit), self.assertRaisesRegex(PackError, "unambiguous"):
                ctx.for_ability(unknown)
        altered = SimpleNamespace(oracle_id="source", faces=(replace(compiled[1], oracle_text_hash="0" * 64),
                                                             compiled[0]))
        drifted = LoweringContext(record, altered, None, 4)
        self.assertEqual("Zither", drifted.for_ability(creature).current_face.face_id)
        with self.assertRaisesRegex(PackError, "unambiguous"):
            drifted.for_ability(spell)
        with self.assertRaisesRegex(PackError, r"unsupported printed card layout or face structure \('prepare'\)"):
            lower_card(record, program, context=ctx)

    def test_merge_native_inputs_preserves_deck_order_and_deduplicates_exact_cards(self):
        entry = {"name": "A", "commander": "Commander A", "main": [{"card": "Plains", "quantity": 99}]}
        base = {"cards": ["Grizzly Bears"], "decks": [entry]}
        additional = {"cards": ["Giant Growth", "Grizzly Bears"], "decks": [{**entry, "name": "B"}]}
        combined = merge_inputs(base, additional)
        self.assertEqual(["Giant Growth", "Grizzly Bears"], combined["cards"])
        self.assertEqual(["A", "B"], [deck["name"] for deck in combined["decks"]])
        with self.assertRaisesRegex(PackError, "duplicate deck name"):
            merge_inputs(base, additional | {"decks": [entry]})

    def test_bundle_digest_encoding_is_canonical_unicode(self):
        self.assertEqual(
            '{"a":{"card":"Tolsimir, Friend to Wolves","qty":1},"z":"créature"}'.encode(),
            canonical_json({"z": "créature", "a": {"qty": 1, "card": "Tolsimir, Friend to Wolves"}}),
        )
        with self.assertRaisesRegex(PackError, "duplicate input field"):
            json.loads('{"cards":[],"cards":[],"decks":[]}', object_pairs_hook=_unique_object)

    def test_commander_quantity_and_repetition_are_explicit(self):
        config = {
            "cards": ["Grizzly Bears"],
            "decks": [{"name": "Mono-green", "commander": "The Lady of the Mountain",
                       "main": [{"card": "Forest", "quantity": 99}]}],
        }
        self.assertEqual(["Forest", "Grizzly Bears", "The Lady of the Mountain"], _parse_input(config)[0])
        for entries in ([{"card": "Forest", "quantity": 98}],
                        [{"card": "Forest", "quantity": 98}, {"card": "Forest", "quantity": 1}],
                        [{"card": "Forest", "quantity": True}]):
            changed = deepcopy(config)
            changed["decks"][0]["main"] = entries
            with self.assertRaises(PackError):
                _parse_input(changed)

    def test_distinct_target_and_operation_paths_preserve_exact_shapes(self):
        effect = {"op": "damage", "source": "$source", "target": "$target.0", "amount": 3}
        self.assertEqual({"op": "damage", "target": 0, "amount": 3}, _lower_effect(effect, _targets(ANY_TARGET)))
        self.assertEqual(["creature"], _targets(ONE_CREATURE))
        # Unspecified cardinality, a non-singleton legacy damageable domain,
        # and a multi-creature group must each fail at their own boundary.
        with self.assertRaisesRegex(PackError, "one exact declared occurrence"):
            _targets({key: value for key, value in ANY_TARGET.items() if key != "count"})
        with self.assertRaisesRegex(PackError, "Unsupported target schema fields"):
            _targets({**ANY_TARGET, "count": 2})
        with self.assertRaisesRegex(PackError, "Multi-target schema requires grouped target lowering"):
            _targets({**ONE_CREATURE, "count": 2})
        for changed in ({**effect, "amount": True}, {**effect, "source": "$target.0"},
                        {**effect, "target": "$target.1"}, {**effect, "preventable": False}):
            with self.assertRaisesRegex(PackError, "damage"):
                _lower_effect(changed, ["any_target"])

    def test_unrepresented_trigger_or_runtime_handler_cannot_be_a_noop(self):
        shape = dict(
            requires_arbiter=False, trust_level="trusted", event="permanent.enter.self",
            active_zone="battlefield", target_schema=None, handlers=[], cost_schema=None,
            event_condition=None, trigger_limit=None, destination=None,
            coverage=["current_ability_fragment_required"], key="fixture:trigger:front:n1",
            effects=[{"op": "draw", "player": "$controller", "count": 1, "private": True}],
        )
        wire, modifier, keywords = _lower_ability(SimpleNamespace(**shape), {"creature"}, set())
        self.assertIsNone(modifier)
        self.assertFalse(keywords)
        self.assertEqual({"kind": "triggered", "event": "self_entered_battlefield"}, wire["kind"])
        self.assertEqual([{"op": "draw", "amount": 1}], wire["instructions"])
        for changed in ({"handlers": [{"handler_id": "unknown"}]},
                        {"event_condition": {"field": "cast_from_zone", "value": "hand"}},
                        {"trigger_limit": {"scope": "turn"}},
                        {"effects": [*shape["effects"], {"op": "lki_hidden_effect"}]},
                        {"effects": []}, {"trust_level": "provisional"}):
            with self.assertRaises(PackError):
                _lower_ability(SimpleNamespace(**(shape | changed)), {"creature"}, set())

    def test_private_inventory_rejects_changed_profile_input_and_roster(self):
        provenance = {"profile": "commander_review", "source_revision": "source"}
        records = {"Mountain": SimpleNamespace(oracle_id="mountain-id")}
        snapshot = {"format": FORMAT, "schema_version": SCHEMA_VERSION, "provenance": provenance,
                    "input_sha256": "input", "cards": {"mountain-id": {}}}
        validate_snapshot(snapshot, records, provenance, "input")
        for changed in ({"provenance": provenance | {"profile": "traditional"}}, {"input_sha256": "changed"},
                        {"cards": {"other-id": {}}}, {"schema_version": 99}):
            with self.assertRaisesRegex(PackError, "private V2 inventory"):
                validate_snapshot(snapshot | changed, records, provenance, "input")

    def test_supported_permanent_cannot_export_second_fixed_mana_or_hidden_static(self):
        record = SimpleNamespace(
            type_line="Creature — Elf", layout="normal", faces=(), loyalty=None, defense=None,
            mana_cost="{G}", color_identity=("G",), power="1", toughness="1", keywords=(),
        )
        program = SimpleNamespace(faces=[SimpleNamespace(face_id="front")])
        two_sources = [
            {"kind": {"kind": "mana", "output": color}} for color in ("green", "blue")
        ]
        with self.assertRaisesRegex(PackError, "fixed mana program inventory"):
            lower_card(record, program, inspected=(two_sources, [], set(), []))
        with self.assertRaisesRegex(PackError, "unsupported continuous characteristic"):
            lower_card(record, program, inspected=(two_sources[:1], [], set(), [{
                "status": "blocked_native", "ability_id": "static:front:n2", "line": 2,
                "reason": "unsupported continuous characteristic handler envelope",
            }]))

    def test_event_child_lowers_closed_variant_predicates(self):
        from scripts.native_pack.triggers import lower

        def shell(event, condition):
            return SimpleNamespace(
                active_zone="battlefield", handlers=[], cost_schema=None,
                target_schema=None, trigger_limit=None, destination=None,
                effects=[{"op": "draw"}],
                coverage=["current_ability_fragment_required"], event=event,
                event_condition=condition,
            )

        controller = {"field": "controller", "op": "eq", "value": "$source.controller"}
        version = {"field": "attacker_characteristics_version", "op": "eq", "value": 1}
        attacker = {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]}
        subtype = {"field": "subtypes", "op": "contains_any", "value": ["equipment"]}
        for bound in (-1, 4):
            with self.subTest(bound=bound):
                power = {"field": "attacker_characteristics_power", "op": "lte", "value": bound}
                result = lower(None, shell("creature.attacks", {"all": [power, attacker, controller, version]}))
                self.assertEqual(
                    {"zones": ["battlefield"], "controller": "context_controller",
                     "types_any": ["creature"], "power": {"at_most": bound}},
                    result["event"]["attacked"]["predicate"],
                )
        for condition in (subtype, {"any": [subtype]}):
            with self.subTest(condition=condition):
                result = lower(None, shell("spell.cast", {"all": [condition, controller]}))
                self.assertEqual(
                    {"zones": ["stack"], "controller": "context_controller", "subtypes_any": ["equipment"]},
                    result["event"]["spell_cast"]["predicate"],
                )

    def test_event_child_rejects_ambiguous_boolean_or_controller_conditions(self):
        from scripts.native_pack.triggers import lower

        controller = {"field": "controller", "op": "eq", "value": "$source.controller"}
        opponent = {"field": "controller", "op": "ne", "value": "$source.controller"}
        subtype = {"field": "subtypes", "op": "contains_any", "value": ["equipment"]}
        spell_type = {"field": "types", "op": "contains_any", "value": ["sorcery"]}
        for condition in (
            {"any": [controller, subtype]},
            {"all": [controller, {"any": [spell_type, subtype]}]},
            {"all": [controller, opponent, subtype]},
            {"all": [controller, controller, subtype]},
            {"all": [controller, {"any": [{**subtype, "field": []}]}]},
        ):
            with self.subTest(condition=condition):
                shape = SimpleNamespace(
                    active_zone="battlefield", handlers=[], cost_schema=None,
                    target_schema=None, trigger_limit=None, destination=None,
                    effects=[{"op": "draw"}],
                    coverage=["current_ability_fragment_required"], event="spell.cast",
                    event_condition=condition,
                )
                self.assertIsNone(lower(None, shape))
        for version, threshold in ((True, 4), (1, True), (1, 2**31)):
            with self.subTest(version=version, threshold=threshold):
                shape = SimpleNamespace(
                    active_zone="battlefield", handlers=[], cost_schema=None,
                    target_schema=None, trigger_limit=None, destination=None,
                    effects=[{"op": "draw"}],
                    coverage=["current_ability_fragment_required"], event="creature.attacks",
                    event_condition={"all": [
                        controller,
                        {"field": "attacker_characteristics_version", "op": "eq", "value": version},
                        {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                        {"field": "attacker_characteristics_power", "op": "lte", "value": threshold},
                    ]},
                )
                self.assertIsNone(lower(None, shape))
