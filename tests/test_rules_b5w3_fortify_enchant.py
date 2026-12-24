from __future__ import annotations

import unittest

from quorune.attachments import (
    AttachmentRelationError,
    attach_objects,
    attachment_source_allowed,
    commit_fortify_attachment,
    fortify_abilities_from_lines,
    fortify_attachment_allowed,
)
from quorune.aura.model import AuraControllerRelation, SimpleEnchantSpec
from quorune.aura.runtime import (
    compiled_enchant_specs,
    legal_aura_target_refs_for_specs,
    simple_aura_attachment_is_legal,
)
from quorune.model import PlayerState
from quorune.state_based_actions import PermanentSnapshot, evaluate_permanent_state_based_actions
from test_attached_static_characteristics import card


class _MultiEnchantHost:
    def __init__(self, cards, players, specs_by_id, type_lines_by_id):
        self.state = type("State", (), {"cards": cards, "players": players})()
        self._specs_by_id = specs_by_id
        self._type_lines_by_id = type_lines_by_id

    def _effective_card_data(self, obj):
        return {"type_line": self._type_lines_by_id[obj.object_id]}

    def _compiled_enchant_spec(self, obj, *, face_name=None):
        del face_name
        specs = self._specs_by_id.get(obj.object_id, ())
        return specs[0] if specs else None

    def _compiled_enchant_specs(self, obj, *, face_name=None):
        del face_name
        return self._specs_by_id.get(obj.object_id, ())

    def _target_candidate_rows(self, controller, group):
        del controller, group
        return [
            {"category": "permanent", "ref": obj.ref, "card": obj}
            for obj in self.state.cards.values()
            if obj.zone == "battlefield"
        ]

    def _target_row_matches(self, controller, group, row, *, source_ref, as_target=True):
        del as_target
        obj = row["card"]
        if group.source_exclusion and obj.ref == source_ref:
            return False
        if group.controller_relation == "you" and obj.controller != controller:
            return False
        if group.controller_relation == "opponent" and obj.controller == controller:
            return False
        type_line = self._type_lines_by_id[obj.object_id].casefold()
        if group.types_all and not all(t in type_line for t in group.types_all):
            return False
        if group.types_any and not any(t in type_line for t in group.types_any):
            return False
        return True


class RulesB5W3FortifyEnchantTests(unittest.TestCase):
    def test_b5w3_fortify_702_67a_702_67c_parses_multiple_independent_instances(self):
        abilities = fortify_abilities_from_lines(
            [
                "Fortified land has '{T}: Add {C}.'",
                "Fortify {3}",
                "Fortify {1}{W}",
                "Equip {2}",
            ]
        )
        self.assertEqual(len(abilities), 2)
        first, second = abilities
        self.assertNotEqual(first.ability_id, second.ability_id)
        self.assertEqual(first.cost_text, "{3}")
        self.assertEqual(second.cost_text, "{1}{W}")
        self.assertTrue(first.sorcery_only)
        self.assertTrue(second.sorcery_only)
        self.assertEqual(first.target_schema["types_all"], ["land"])
        self.assertEqual(first.target_schema["controller"], "you")
        self.assertEqual(first.semantic_key, "builtin:fortify")
        self.assertEqual(second.semantic_key, "builtin:fortify")

    def test_b5w3_fortify_301_6_702_67a_attaches_only_to_controlled_land(self):
        fort = card("fort")
        land_a = card("land_a")
        land_b = card("land_b")
        land_b.controller = "B"
        creature = card("creature")
        cards = {obj.object_id: obj for obj in (fort, land_a, land_b, creature)}
        players = {"A": PlayerState("A", "A"), "B": PlayerState("B", "B")}

        # Positive: Fortification attaches to controlled land with new timestamp.
        tx = commit_fortify_attachment(
            cards,
            fort,
            land_a,
            source_types={"artifact"},
            source_subtypes={"fortification"},
            target_types={"land"},
            actor="A",
            source_timestamp=10,
            players=players,
        )
        self.assertTrue(tx.changed)
        self.assertEqual(fort.attached_to, land_a.object_id)
        self.assertEqual(land_a.attachments, [fort.object_id])
        self.assertEqual(fort.zone_timestamp, 10)

        # Negative: cannot fortify non-land; previous relation is preserved.
        with self.assertRaises(AttachmentRelationError):
            commit_fortify_attachment(
                cards,
                fort,
                creature,
                source_types={"artifact"},
                source_subtypes={"fortification"},
                target_types={"creature"},
                actor="A",
                source_timestamp=11,
                players=players,
            )
        self.assertEqual((fort.attached_to, fort.zone_timestamp), (land_a.object_id, 10))
        self.assertEqual(creature.attachments, [])

        # Negative: cannot fortify opponent's land.
        with self.assertRaises(AttachmentRelationError):
            commit_fortify_attachment(
                cards,
                fort,
                land_b,
                source_types={"artifact"},
                source_subtypes={"fortification"},
                target_types={"land"},
                actor="A",
                source_timestamp=12,
                players=players,
            )
        self.assertEqual((fort.attached_to, fort.zone_timestamp), (land_a.object_id, 10))
        self.assertEqual(land_b.attachments, [])

        # Negative: non-controller cannot activate Fortify.
        with self.assertRaises(AttachmentRelationError):
            commit_fortify_attachment(
                cards,
                fort,
                land_a,
                source_types={"artifact"},
                source_subtypes={"fortification"},
                target_types={"land"},
                actor="B",
                source_timestamp=13,
                players=players,
            )

    def test_b5w3_fortification_301_6_creature_cannot_remain_attached(self):
        self.assertFalse(
            attachment_source_allowed({"artifact", "creature"}, {"fortification"})
        )
        self.assertFalse(
            fortify_attachment_allowed(
                {"artifact", "creature"},
                {"fortification"},
                {"land"},
                source_controller="A",
                target_controller="A",
            )
        )
        plan = evaluate_permanent_state_based_actions(
            (
                PermanentSnapshot(
                    object_id="fort",
                    controller="A",
                    card_types=frozenset({"artifact", "creature"}),
                    subtypes=frozenset({"fortification"}),
                    toughness=2,
                    attached_to="land_a",
                    attachment_legal=False,
                ),
            )
        )
        self.assertIn("fort", plan.detach)

    def test_b5w3_enchant_702_5c_multiple_enchant_conjunction(self):
        aura = card("aura")
        artifact_only = card("artifact_only")
        creature_only = card("creature_only")
        artifact_creature = card("artifact_creature")
        opp_artifact_creature = card("opp_artifact_creature")
        opp_artifact_creature.controller = "B"
        cards = {
            obj.object_id: obj
            for obj in (
                aura,
                artifact_only,
                creature_only,
                artifact_creature,
                opp_artifact_creature,
            )
        }
        players = {"A": PlayerState("A", "A"), "B": PlayerState("B", "B")}
        type_lines = {
            "aura": "Enchantment — Aura",
            "artifact_only": "Artifact",
            "creature_only": "Creature — Bear",
            "artifact_creature": "Artifact Creature — Golem",
            "opp_artifact_creature": "Artifact Creature — Golem",
        }
        specs = (
            SimpleEnchantSpec("artifact", AuraControllerRelation.ANY),
            SimpleEnchantSpec("creature", AuraControllerRelation.ANY),
            SimpleEnchantSpec("permanent", AuraControllerRelation.YOU),
        )
        host = _MultiEnchantHost(cards, players, {"aura": specs}, type_lines)

        self.assertEqual(compiled_enchant_specs(host, aura), specs)
        legal = legal_aura_target_refs_for_specs(
            host,
            aura,
            specs,
            controller="A",
            as_target=False,
        )
        self.assertEqual(legal, (artifact_creature.ref,))

        # Attached to a permanent satisfying all three enchant abilities -> legal.
        attach_objects(cards, aura, artifact_creature, source_timestamp=1, players=players)
        self.assertTrue(simple_aura_attachment_is_legal(host, aura))

        # Attached to artifact only -> illegal under conjunction.
        attach_objects(cards, aura, artifact_only, source_timestamp=2, players=players)
        self.assertFalse(simple_aura_attachment_is_legal(host, aura))

        # Attached to creature only -> illegal under conjunction.
        attach_objects(cards, aura, creature_only, source_timestamp=3, players=players)
        self.assertFalse(simple_aura_attachment_is_legal(host, aura))

        # Attached to opponent's artifact creature -> illegal due to 'you control'.
        attach_objects(cards, aura, opp_artifact_creature, source_timestamp=4, players=players)
        self.assertFalse(simple_aura_attachment_is_legal(host, aura))


if __name__ == "__main__":
    unittest.main()
