from copy import deepcopy
import json
from types import SimpleNamespace
from unittest import TestCase

from scripts.native_game_pack import _parse_input, _unique_object, canonical_json
from scripts.native_pack.inventory import FORMAT, SCHEMA_VERSION, validate_snapshot
from scripts.native_pack.lowering import (
    ANY_TARGET, ONE_CREATURE, PackError, _lower_ability, _lower_effect, _targets, lower_card,
)


class NativeGamePackTests(TestCase):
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
        with self.assertRaisesRegex(PackError, "target schema"):
            _targets({**ANY_TARGET, "count": 2})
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
