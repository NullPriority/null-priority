"""CR 702.11f-g. Exercise printed mechanics, layer six and targeting together."""

import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.compiler.keyword_templates import keyword_mechanics
from quorune.continuous_effects import (
    CharacteristicState,
    ContinuousOperation,
    _apply_ability_operation,
)
from quorune.target_characteristics import TargetCharacteristicSnapshot
from quorune.target_protection import (
    TargetProtectionError,
    TargetProtectionSnapshot,
    TargetProtectionVerdict,
    target_protection_verdict,
)
from quorune.target_source import TargetingSource, TargetingSourceBinding
from quorune.targets import TargetGroup


class ExpandedHexproofTests(unittest.TestCase):
    def loss(self, keywords, removed):
        state = CharacteristicState("Subject", abilities=list(keywords))
        _apply_ability_operation(state, ContinuousOperation("remove_ability", removed))
        return tuple(state.abilities)

    def check_target(self, keywords, expected, *, colors="", types=(), actor="B"):
        for kind in ("spell", "ability"):
            with self.subTest(kind=kind, actor=actor, colors=colors, types=types):
                source = TargetingSource(
                    kind,
                    colors=None if colors is None else frozenset(colors),
                    card_types=frozenset(types),
                    source_controller=actor,
                )
                snapshot = TargetProtectionSnapshot(
                    acting_controller=actor,
                    protected_controller="A",
                    target_keywords=frozenset(keywords),
                    source_qualities=source,
                )
                self.assertEqual(target_protection_verdict(snapshot), expected)

    def test_two_color_restrictions_survive_selective_loss(self):
        printed = "Hexproof from red and from blue."
        keywords = keyword_mechanics(printed, ("Hexproof",))
        self.assertEqual(keywords, ("hexproof from red", "hexproof from blue"))
        remaining = self.loss(keywords, "hexproof from red")
        self.assertEqual(remaining, ("hexproof from blue",))
        for actor in ("B", "C", "D"):
            for colors in ("R", "U", "UR"):
                self.check_target(keywords, TargetProtectionVerdict.HEXPROOF, colors=colors, actor=actor)
            self.check_target(remaining, TargetProtectionVerdict.ALLOWED, colors="R", actor=actor)
            for colors in ("U", "UR"):
                self.check_target(remaining, TargetProtectionVerdict.HEXPROOF, colors=colors, actor=actor)
        self.check_target(keywords, TargetProtectionVerdict.ALLOWED, colors="UR", actor="A")
        self.assertEqual(self.loss(keywords, "hexproof"), ())

    def test_each_color_is_independently_removable_and_colorless_is_known(self):
        printed = "Hexproof from each color"
        keywords = keyword_mechanics(printed, ("Hexproof",))
        colors = ("white", "blue", "black", "red", "green")
        self.assertEqual(keywords, tuple("hexproof from " + name for name in colors))
        self.check_target(keywords, TargetProtectionVerdict.ALLOWED)
        self.check_target(keywords, TargetProtectionVerdict.HEXPROOF, colors=None)
        for keyword, removed in zip(keywords, "WUBRG", strict=True):
            remaining = self.loss(keywords, keyword)
            self.assertEqual(len(remaining), 4)
            for symbol in "WUBRG":
                self.check_target(keywords, TargetProtectionVerdict.HEXPROOF, colors=symbol)
                expected = (TargetProtectionVerdict.ALLOWED if symbol == removed
                            else TargetProtectionVerdict.HEXPROOF)
                self.check_target(remaining, expected, colors=symbol)
            self.check_target(remaining, TargetProtectionVerdict.HEXPROOF, colors="WUBRG")
        self.assertEqual(keyword_mechanics(printed, ("Hexproof",)), keywords)

    def test_permanent_type_expansion_preserves_multitype_restrictions(self):
        printed = "Hexproof from each permanent type"
        keywords = keyword_mechanics(printed, ("Hexproof",))
        types = ("artifact", "battle", "creature", "enchantment", "land", "planeswalker")
        self.assertEqual(keywords, tuple("hexproof from " + kind + "s" for kind in types))
        for kind in types:
            self.check_target(keywords, TargetProtectionVerdict.HEXPROOF, types=(kind,))
        remaining = self.loss(keywords, "hexproof from artifacts")
        self.check_target(remaining, TargetProtectionVerdict.ALLOWED, types=("artifact",))
        self.check_target(remaining, TargetProtectionVerdict.HEXPROOF, types=("artifact", "land"))
        for kind in ("instant", "sorcery"):
            self.check_target(keywords, TargetProtectionVerdict.ALLOWED, types=(kind,))

    def test_composed_characteristics_expand_atomically(self):
        printed = "Hexproof from each color and from artifacts"
        keywords = keyword_mechanics(printed, ("Hexproof",))
        self.assertEqual(keywords, (
            "hexproof from white", "hexproof from blue", "hexproof from black",
            "hexproof from red", "hexproof from green", "hexproof from artifacts",
        ))
        self.check_target(keywords, TargetProtectionVerdict.HEXPROOF, types=("artifact",))
        self.check_target(keywords, TargetProtectionVerdict.ALLOWED, types=("creature",))
        for unsupported in (
            "each card type", "each creature type", "each ability",
            "each color and from unknown", "red and from each card type",
            "artifacts, lands, and players",
        ):
            with self.subTest(unsupported=unsupported):
                self.assertIsNone(keyword_mechanics("Hexproof from " + unsupported, ("Hexproof",)))

    def test_teammate_and_opponents_share_one_relation_across_grants(self):
        variants = keyword_mechanics("Hexproof from red and from blue", ("Hexproof",))
        for keywords, grant, blocked in (
            (("hexproof",), "", TargetProtectionVerdict.HEXPROOF),
            (variants, "", TargetProtectionVerdict.HEXPROOF),
            ((), "RU", TargetProtectionVerdict.CONTROLLER_HEXPROOF_FROM_COLOR),
        ):
            for actor in "ABCD":
                with self.subTest(actor=actor, keywords=keywords, grant=grant):
                    snapshot = TargetProtectionSnapshot(
                        acting_controller=actor,
                        protected_controller="A",
                        acting_is_opponent=actor in "CD",
                        controller_hexproof_colors=frozenset(grant),
                        target_keywords=frozenset(keywords),
                        source_qualities=TargetingSource(
                            "ability", frozenset("U"), source_controller=actor,
                        ),
                    )
                    expected = blocked if actor in "CD" else TargetProtectionVerdict.ALLOWED
                    self.assertEqual(target_protection_verdict(snapshot), expected)
                    if actor == "B":
                        shrouded = replace(snapshot, target_keywords=frozenset({"shroud"}))
                        self.assertEqual(target_protection_verdict(shrouded), TargetProtectionVerdict.SHROUD)
                        self.assertEqual(target_protection_verdict(snapshot), TargetProtectionVerdict.ALLOWED)

    def test_invalid_relation_and_noncolor_grant_do_not_silently_allow_targets(self):
        for changes in (
            {"acting_is_opponent": 0},
            {"acting_is_opponent": "false"},
            {"acting_is_opponent": True, "acting_controller": "A"},
            {"controller_hexproof_colors": frozenset({"C"})},
        ):
            with self.subTest(changes=changes), self.assertRaises(TargetProtectionError):
                replace(TargetProtectionSnapshot("B", "A"), **changes)

    def test_controller_color_grant_uses_bound_source_before_legacy_colors(self):
        snapshot = TargetProtectionSnapshot(
            "D", "A",
            source_colors=frozenset("R"),
            controller_hexproof_colors=frozenset("RU"),
        )
        blocked = TargetProtectionVerdict.CONTROLLER_HEXPROOF_FROM_COLOR
        self.assertEqual(target_protection_verdict(snapshot), blocked)
        for kind in ("spell", "ability"):
            for colors, expected in (
                (frozenset(), TargetProtectionVerdict.ALLOWED),
                (frozenset("G"), TargetProtectionVerdict.ALLOWED),
                (frozenset("UG"), blocked),
                (None, blocked),
            ):
                source = TargetingSource(kind, colors, source_controller="D")
                bound = replace(snapshot, source_qualities=source)
                self.assertEqual(target_protection_verdict(bound), expected)
                self.assertEqual(target_protection_verdict(snapshot), blocked)

    def test_current_row_after_loss_rechecks_replayed_ability_source(self):
        printed = "Hexproof from red and from blue"
        keywords = keyword_mechanics(printed, ("Hexproof",))
        target = TargetCharacteristicSnapshot.from_effective_data({
            "type_line": "Creature",
            "keywords": keywords,
        })
        query = TargetGroup.from_mapping({"keywords_all": ["hexproof"]})
        self.assertTrue(target.matches(query))
        binding = TargetingSourceBinding(
            object_id="device",
            object_ref="public-device",
            logical_object_id="device@1",
            zone="battlefield",
            controller="A",
            type_line="Artifact",
            colors=("R",),
        )
        # The ability controller is the opponent even if the source isn't theirs.
        offer = TargetProtectionSnapshot(
            "B", "A", target_keywords=target.keywords,
            source_qualities=binding.facts(),
        )
        self.assertEqual(target_protection_verdict(offer), TargetProtectionVerdict.HEXPROOF)
        row = target.row_values()
        row["keywords"] = self.loss(keywords, "hexproof from red")
        current = TargetCharacteristicSnapshot.from_row(row)
        self.assertEqual(current.keywords, frozenset({"hexproof from blue"}))
        self.assertTrue(current.matches(query))
        replayed = TargetingSourceBinding.from_dict(binding.to_dict())
        self.assertEqual(replayed, binding)
        recheck = replace(offer, target_keywords=current.keywords, source_qualities=replayed.facts())
        self.assertEqual(target_protection_verdict(recheck), TargetProtectionVerdict.ALLOWED)
        self.assertEqual(target_protection_verdict(offer), TargetProtectionVerdict.HEXPROOF)
        self.assertEqual(target.keywords, frozenset(keywords))
        row["keywords"] = self.loss(keywords, "hexproof")
        self.assertFalse(TargetCharacteristicSnapshot.from_row(row).matches(query))

    def test_incomplete_permanent_vocabulary_cannot_compile_a_subset(self):
        from quorune.qualified_hexproof import HEXPROOF_TYPES

        partial = {key: value for key, value in HEXPROOF_TYPES.items() if key != "battles"}
        with patch.dict(HEXPROOF_TYPES, partial, clear=True):
            for text in ("Hexproof from each permanent type",
                         "Hexproof from red and from each permanent type"):
                self.assertIsNone(keyword_mechanics(text, ("Hexproof",)))

    def test_compact_source_list_and_explicit_clauses_share_keywords(self):
        compact = "Hexproof from artifacts, creatures, and enchantments"
        repeated = "Hexproof from artifacts and from creatures and from enchantments"
        expected = ("hexproof from artifacts", "hexproof from creatures", "hexproof from enchantments")
        for printed in (compact, repeated):
            with self.subTest(printed=printed):
                self.assertEqual(keyword_mechanics(printed, ("Hexproof",)), expected)
        self.assertEqual(
            keyword_mechanics("Hexproof from red and from red", ("Hexproof",)),
            ("hexproof from red", "hexproof from red"),
        )
