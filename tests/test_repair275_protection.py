from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.compiler.qualified_hexproof_keywords import qualified_hexproof_keywords
from quorune.destruction_replacement_options import (
    DestructionReplacementSubject, destruction_replacement_options,
)
from quorune.qualified_hexproof import keyword_is_removed, keyword_type_terms
from quorune.state_based_actions import PermanentSnapshot
from quorune.state_based_execution import _read_state_based_action_inputs
from quorune.target_protection import (
    TargetProtectionSnapshot, TargetProtectionVerdict as V, target_protection_verdict,
)
from quorune.target_protection_engine_adapter import target_protection_verdict_for_row
from quorune.target_source import TargetingSource


class ProtectionTests(TestCase):
    def test_team_relation(self):
        config = NS(format_name="archenemy", archenemy_seat="A")
        state = NS(config=config, players={seat: NS(stats={}) for seat in "ABC"})
        host = NS(state=state, _source_colors_for_ref=lambda ref: set())
        adapter = "quorune.target_protection_engine_adapter."
        with patch(adapter + "current_player_protection_characteristics",
                   return_value={"ability_fragments": ()}), patch(
                   adapter + "current_player_target_keywords") as keywords:
            for kind in ("spell", "ability"):
                for keyword in ("hexproof", "hexproof from black"):
                    keywords.return_value = frozenset({keyword})
                    for actor, color, expected in (
                        ("C", "B", V.ALLOWED), ("A", "B", V.HEXPROOF),
                        ("A", "U", V.ALLOWED if keyword.endswith("black") else V.HEXPROOF),
                    ):
                        self.assertIs(expected, target_protection_verdict_for_row(
                            host, acting_controller=actor, row={"category": "player", "ref": "B"},
                            source_ref=None, acting_source=TargetingSource(kind, frozenset(color)),
                        ))

    def test_scoped_bypass(self):
        variants = frozenset({"hexproof from red", "hexproof from blue"})
        self.assertIn("hexproof", keyword_type_terms(variants))
        self.assertTrue(all(keyword_is_removed(k, "hexproof") for k in variants))
        facts = TargetProtectionSnapshot("A", "B", target_keywords=variants,
            source_qualities=TargetingSource("spell", frozenset("R")),
            hexproof_bypass_controllers=frozenset({"A"}))
        self.assertIs(V.ALLOWED, target_protection_verdict(facts))
        self.assertIs(V.HEXPROOF, target_protection_verdict(replace(facts, acting_controller="C")))
        self.assertIs(V.SHROUD, target_protection_verdict(replace(
            facts, target_keywords=variants | {"shroud"})))

    def test_each_color(self):
        variants = qualified_hexproof_keywords("Hexproof from each color")
        self.assertEqual(5, len(set(variants)))
        self.assertIsNone(qualified_hexproof_keywords("Hexproof from each unknown"))
        for color, keyword in zip("WUBRG", variants):
            facts = TargetProtectionSnapshot("A", "B", target_keywords=frozenset(variants),
                source_qualities=TargetingSource("ability", frozenset(color)))
            self.assertIs(V.HEXPROOF, target_protection_verdict(facts))
            self.assertIs(V.ALLOWED, target_protection_verdict(replace(
                facts, target_keywords=frozenset(k for k in variants if not keyword_is_removed(k, keyword)))))
        self.assertIs(V.ALLOWED, target_protection_verdict(replace(
            facts, source_qualities=TargetingSource("ability", frozenset()))))
        with self.assertRaises(ValueError):
            target_protection_verdict(replace(facts, target_keywords=frozenset({"hexproof from mystery"})))

    def test_destroy(self):
        subject = DestructionReplacementSubject("p", "ref", "logical", "A", "A", True, 1, 1)
        for cause in ("effect", "state_based_action"):
            def options(item):
                return destruction_replacement_options(
                    (item,), (), cause=cause, batch_id="batch", apnap_order=("A", "B"))
            self.assertFalse(options(subject).effects)
            self.assertTrue(options(replace(subject, indestructible=False)).effects)
        creature = PermanentSnapshot("p", frozenset({"Creature"}), toughness=2,
                                     marked_damage=2, indestructible=True)
        host = NS(_permanent_sba_snapshots=lambda: (creature,), _object_sba_snapshots=lambda: ())
        with patch("quorune.state_based_legend_choices.read_state_based_legend_inputs",
                   return_value=((), ())):
            for _ in range(2):
                self.assertFalse(_read_state_based_action_inputs(host).batch.changed)
                self.assertEqual(2, creature.marked_damage)
            creature = replace(creature, toughness=0)
            self.assertEqual(("p",), _read_state_based_action_inputs(host).batch.put_in_graveyard)
