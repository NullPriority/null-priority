from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune import manifest
from quorune.compiled_cast_timing import ProspectiveMaskFace
from quorune.compiled_morph import compiled_fixed_mana_face_down_method_spec
from quorune.errors import GameRuleError
from quorune.morph import (
    FixedManaFaceDownMethodSpec, MorphError, face_down_characteristics,
    morph_face_down_annotation, validate_morph_face_down_state,
)
from quorune.rules import morph_actions as actions
from quorune.semantic_runtime import static_cast_rules as rules


class ConcealTests(TestCase):
    def test_physical_front(self):
        record = NS(oracle_id="o", layout="adventure", faces=(
            {"type_line": "Creature", "mana_cost": "{X}{G}"},
            {"type_line": "Instant", "mana_cost": "{U}"}))
        card = NS(is_token=False, object_kind="card", oracle_id="o")
        host = NS(card_db=NS(by_oracle_id=lambda key: record),
                  _type_parts=lambda line: (line.lower().split(), ()))
        with patch.object(manifest, "_manifest_source_is_complete", return_value=True):
            for method in ("manifest", "cloak"):
                spec = manifest.physical_manifest_turn_up_spec(host, card, method=method)
                self.assertEqual(("{X}{G}", "{0}{G}"), (spec.printed_cost, spec.cost_text))
            record.faces = record.faces[::-1]
            self.assertIsNone(manifest.physical_manifest_turn_up_spec(host, card))
            record.faces = record.faces[::-1]
            record.oracle_id = "foreign"
            self.assertIsNone(manifest.physical_manifest_turn_up_spec(host, card))

    def test_show_before_debit(self):
        for method in ("manifest", "cloak", "disguise"):
            card = NS(object_id="o", ref="r", oracle_id="oid", owner="A", printed_name="Secret",
                      logical_object_id="first", zone="battlefield", controller="A",
                      face_down=True, phased_out=False, active_face=None, object_kind="card",
                      is_token=False, permanent_composition=None, known_to=("A",), revealed_to=(),
                      transform_count=0, shared_type_doors=None, zone_timestamp=0, annotations={})
            seen = []
            def debit(*args, **kwargs):
                self.assertEqual([("permanent.show_" + method + "_cost",
                                   {"object": "r", "cost": "{2}", **(
                                       {} if method == "disguise" else {"card_type": "Creature"})})], seen)
                card.logical_object_id = "second"
            host = NS(state=NS(face_down_characteristics_version=1, revision=0, cards={"o": card}, players={"A": NS(stats={})}),
                      _check_priority=Mock(), _resolve_object=Mock(return_value=card),
                      _pay_for_cost=debit, _log=lambda actor, code, summary, details: seen.append((code, details)))
            spec = NS(method=method, cost_text="{2}", printed_cost="{2}")
            offer = NS(to_dict=lambda: {"requirements": {}}, matches_submission=lambda *a, **kw: True)
            with patch.object(actions, "_eligible_spec", return_value=spec), patch.object(
                    actions, "_build_turn_face_up_offer", return_value=offer), patch(
                    "quorune.replacement.face_status_copy.split_face_up_copy_payment",
                    return_value=({}, {})), patch.object(actions, "clear_mana_undo_stack"):
                with self.assertRaisesRegex(GameRuleError, "changed during mana payment"):
                    actions.commit_turn_face_up(host, seat="A", response={"card": "r", "method": method})
                self.assertTrue(card.face_down)

    def test_source_and_marker(self):
        card = NS(oracle_id="o", face_down=True, annotations={})
        for method in ("morph", "disguise"):
            host = NS(card_record=lambda subject: NS(oracle_id="wrong"))
            self.assertIsNone(compiled_fixed_mana_face_down_method_spec(host, card, method=method))
        spec = FixedManaFaceDownMethodSpec.from_cost("{2}")
        card.annotations = {"face_down_method": morph_face_down_annotation(spec),
                            "face_down_characteristics": face_down_characteristics(spec.method)}
        validate_morph_face_down_state(card, spec)
        card.face_down = 1
        with self.assertRaises(MorphError):
            validate_morph_face_down_state(card, spec)
        card.face_down = True
        card.annotations["face_down_method"]["schema_version"] = True
        with self.assertRaises(MorphError):
            validate_morph_face_down_state(card, spec)

    def test_mask_cost(self):
        host = NS()
        with patch.object(rules, "split_second_is_active", return_value=False):
            self.assertEqual("static_cast_prohibition", rules.static_cast_prohibition_reason(
                host, "A", NS(), face={}, face_down=True))
        rule = NS(condition=rules.StaticCastCondition.NONCREATURE_MANA_VALUE_AT_LEAST_FOUR,
                  player_scope=rules.StaticCastPlayerScope.ALL_PLAYERS)
        with patch.object(rules, "spell_query_result", return_value=NS(printed_name="")), patch.object(
                rules, "_rule_matches_spell", return_value=True):
            self.assertIsNone(rules._static_cast_maximum_x(host, [rule], "A", NS(),
                                                         ProspectiveMaskFace(mana_cost="")))
