"""Focused tests for CR 702.16i (protection from each [set]) and CR 702.21a (Ward).

Every test method is uniquely prefixed with ``test_kw_pw_``.
"""

from __future__ import annotations

import unittest

from quorune.ability_fragments import (
    ProtectionQualityKind as Quality,
    ProtectionSpec,
    parse_protection_line,
)
from quorune.compiler.keyword_templates import keyword_mechanics, printed_keyword_parts
from quorune.compiler.ward_cost_templates import (
    fixed_ward_spec,
    is_qualified_ward_clause,
    quoted_fixed_life_ward_spec,
    quoted_other_creature_life_ward,
)
from quorune.native_rules import native
from quorune.protection import (
    ALL_PROTECTION_COLORS,
    ProtectionSource,
    ProtectionVerdict as Verdict,
    expand_protection_set,
    protection_fragments_to_dicts,
    protection_from_each_color_specs,
    protection_from_each_player_specs,
    protection_from_each_verdict,
    protection_verdict,
)
from quorune.trigger_participation import (
    WARD_EXPERIENCE_VERSION,
    WARD_MANA_AND_LIFE_VERSION,
    WARD_QUALIFIED_DISCARD_VERSION,
    WARD_RANDOM_DISCARD_VERSION,
    WardSacrificeScope,
)


class KwProtectionFromEachTests(unittest.TestCase):
    def test_kw_pw_expand_protection_set_dedups_and_validates(self):
        white = ProtectionSpec(Quality.COLOR, "W")
        blue = ProtectionSpec(Quality.COLOR, "U")
        artifact = ProtectionSpec(Quality.CARD_TYPE, "artifact")
        self.assertEqual((), expand_protection_set(()))
        self.assertEqual(
            (white, artifact, blue),
            expand_protection_set((white, artifact, white, blue, artifact)),
        )
        with self.assertRaises(TypeError):
            expand_protection_set((white, "not-a-spec"))  # type: ignore[arg-type]

    def test_kw_pw_each_color_and_complement_match_native_parser(self):
        native_specs = parse_protection_line("Protection from each color")
        helper_specs = protection_from_each_color_specs()
        self.assertEqual(ALL_PROTECTION_COLORS, tuple(s.quality for s in helper_specs))
        self.assertEqual(native_specs, helper_specs)

        combined_line = parse_protection_line("Protection from each color and from artifacts")
        self.assertEqual(
            (*helper_specs, ProtectionSpec(Quality.CARD_TYPE, "artifact")),
            combined_line,
        )

        # Case-insensitive duplicate exclusions.
        comp = protection_from_each_color_specs(excluded=("w", "R", "W"))
        self.assertEqual(("U", "B", "G"), tuple(s.quality for s in comp))
        self.assertEqual((), protection_from_each_color_specs(excluded="WUBRG"))

        for blocked_color in ("U", "B", "G"):
            self.assertIs(
                Verdict.BLOCKED,
                protection_from_each_verdict(comp, ProtectionSource(colors=frozenset({blocked_color}))),
            )
        for allowed_color in ("W", "R"):
            self.assertIs(
                Verdict.ALLOWED,
                protection_from_each_verdict(comp, ProtectionSource(colors=frozenset({allowed_color}))),
            )

    def test_kw_pw_each_player_dedups_and_blocks_matching_seats(self):
        specs = protection_from_each_player_specs(("B", "C", "B", "D"))
        self.assertEqual(("B", "C", "D"), tuple(s.quality for s in specs))
        self.assertTrue(all(s.quality_kind is Quality.PLAYER and s.schema_version == 4 for s in specs))

        src = ProtectionSource(card_types=frozenset({"instant"}))
        self.assertIs(Verdict.ALLOWED, protection_from_each_verdict(specs, src, source_player="A"))
        for seat in ("B", "C", "D"):
            self.assertIs(Verdict.BLOCKED, protection_from_each_verdict(specs, src, source_player=seat))

    def test_kw_pw_each_verdict_kleene_or_and_native_parity(self):
        specs = (
            ProtectionSpec(Quality.COLOR, "G"),
            ProtectionSpec(Quality.CARD_TYPE, "artifact"),
            *parse_protection_line("Protection from Goblins"),
            *parse_protection_line("Protection from snow"),
            ProtectionSpec(Quality.NAME, "Lightning Bolt", schema_version=6),
            ProtectionSpec(Quality.PLAYER, "B", schema_version=4),
        )
        combined = {
            "keywords": ["Protection"],
            "ability_fragments": protection_fragments_to_dicts(specs),
        }
        cases = (
            (ProtectionSource(colors=frozenset({"G"})), "A", Verdict.BLOCKED),
            (ProtectionSource(card_types=frozenset({"artifact"})), "A", Verdict.BLOCKED),
            (ProtectionSource(subtypes=frozenset({"goblin"})), "A", Verdict.BLOCKED),
            (ProtectionSource(supertypes=frozenset({"snow"})), "A", Verdict.BLOCKED),
            (ProtectionSource(name="Lightning Bolt"), "A", Verdict.BLOCKED),
            (ProtectionSource(card_types=frozenset({"sorcery"})), "B", Verdict.BLOCKED),
            (ProtectionSource(colors=frozenset({"U"}), card_types=frozenset({"instant"}), name="Cancel"), "A", Verdict.ALLOWED),
            (ProtectionSource(color_facts_known=False, card_types=frozenset({"instant"}), name="Cancel"), "A", Verdict.UNRESOLVED),
            (ProtectionSource(color_facts_known=False, card_types=frozenset({"artifact"}), name="Sol Ring"), "A", Verdict.BLOCKED),
        )
        for src, player, expected in cases:
            with self.subTest(src=src, player=player):
                actual = protection_from_each_verdict(specs, src, source_player=player)
                self.assertIs(expected, actual)
                self.assertIs(actual, protection_verdict(combined, src, source_player=player))

        # Eager validation even when an earlier spec would block.
        with self.assertRaises(TypeError):
            protection_from_each_verdict(
                (ProtectionSpec(Quality.COLOR, "G"), "bad"),  # type: ignore[arg-type]
                ProtectionSource(colors=frozenset({"G"})),
            )

        # Native surface parity check when installed binary exports the helpers.
        typed_prot = native.TypedProtection
        if hasattr(typed_prot, "protection_from_each_verdict"):
            self.assertEqual(
                protection_from_each_color_specs(excluded=("w", "r")),
                typed_prot.protection_from_each_color_specs(("w", "r")),
            )
            self.assertEqual(
                protection_from_each_player_specs(("B", "C", "B")),
                typed_prot.protection_from_each_player_specs(("B", "C", "B")),
            )
            self.assertEqual(specs, typed_prot.expand_protection_set((*specs, specs[0])))
            for src, player, expected in cases:
                self.assertIs(
                    expected,
                    typed_prot.protection_from_each_verdict(specs, src, None, None, (), player),
                )


class KwWardCostTemplateTests(unittest.TestCase):
    def test_kw_pw_ward_dash_variants_parse_consistently(self):
        for dash in ("\u2014", "\u2013", "-"):
            with self.subTest(dash=repr(dash)):
                life = fixed_ward_spec(f"Ward{dash}Pay 3 life.")
                self.assertIsNotNone(life)
                assert life is not None
                self.assertEqual(3, life.life_payment)

                discard = fixed_ward_spec(f"Ward{dash}Discard a card.")
                self.assertIsNotNone(discard)
                assert discard is not None
                self.assertEqual(1, discard.discard_cards)

                rand_discard = fixed_ward_spec(f"Ward{dash}Discard a card at random.")
                self.assertIsNotNone(rand_discard)
                assert rand_discard is not None
                self.assertEqual(WARD_RANDOM_DISCARD_VERSION, rand_discard.schema_version)
                self.assertTrue(rand_discard.discard_random)

                qual_discard = fixed_ward_spec(
                    f"Ward{dash}Discard an enchantment, instant, or sorcery card."
                )
                self.assertIsNotNone(qual_discard)
                assert qual_discard is not None
                self.assertEqual(WARD_QUALIFIED_DISCARD_VERSION, qual_discard.schema_version)
                self.assertEqual(("enchantment", "instant", "sorcery"), qual_discard.discard_types_any)

                blight = fixed_ward_spec(f"Ward{dash}Blight 2.")
                self.assertIsNotNone(blight)
                assert blight is not None
                self.assertEqual(2, blight.blight_amount)

                mana_life = fixed_ward_spec(f"Ward{dash}{{2}}, Pay 2 life.")
                self.assertIsNotNone(mana_life)
                assert mana_life is not None
                self.assertEqual(WARD_MANA_AND_LIFE_VERSION, mana_life.schema_version)
                self.assertEqual((2, 2), (mana_life.generic_cost, mana_life.life_payment))

    def test_kw_pw_ward_represented_nonmana_and_experience_specs(self):
        self.assertEqual(10, fixed_ward_spec("Ward {10}").generic_cost)
        self.assertEqual(
            WARD_EXPERIENCE_VERSION,
            fixed_ward_spec("Ward {X}, where X is the number of experience counters you have.").schema_version,
        )
        self.assertEqual(
            WardSacrificeScope.TWO_PERMANENTS,
            fixed_ward_spec("Ward—Sacrifice two permanents.").sacrifice_scope,
        )
        self.assertEqual(
            WardSacrificeScope.THREE_NONLAND_PERMANENTS,
            fixed_ward_spec("Ward—Sacrifice three nonland permanents.").sacrifice_scope,
        )
        self.assertEqual(4, fixed_ward_spec("Ward—Waterbend {4}.").waterbend_cost)

    def test_kw_pw_quoted_life_ward_rejects_combined_mana_life(self):
        for dash in ("\u2014", "\u2013", "-"):
            life = quoted_fixed_life_ward_spec(f'"Ward{dash}Pay 2 life."')
            self.assertIsNotNone(life)
            assert life is not None
            self.assertEqual(2, life.life_payment)
            self.assertIsNone(life.generic_cost)
            self.assertEqual("Ward—Pay 2 life", life.fixed_query_grant_label)

            granted = quoted_other_creature_life_ward("other creatures you control", f'"Ward{dash}Pay 2 life."')
            self.assertIsNotNone(granted)

            combined = f'"Ward{dash}{{2}}, Pay 2 life."'
            self.assertIsNone(quoted_fixed_life_ward_spec(combined))
            self.assertIsNone(quoted_other_creature_life_ward("other creatures you control", combined))

    def test_kw_pw_ward_keyword_parts_and_fail_closed_catalog_gaps(self):
        self.assertEqual(
            ("Ward—{2}, Pay 2 life", "haste"),
            printed_keyword_parts("Ward—{2}, Pay 2 life, haste"),
        )
        self.assertEqual(
            ("Ward—Discard an enchantment, instant, or sorcery card",),
            printed_keyword_parts("Ward—Discard an enchantment, instant, or sorcery card."),
        )
        self.assertTrue(
            is_qualified_ward_clause("Ward {X}, where X is the number of experience counters you have.")
        )
        self.assertEqual(
            ("flying", "ward"),
            keyword_mechanics("Flying, ward {2}", ("Flying", "Ward")),
        )
        self.assertIsNone(
            keyword_mechanics("Ward {X}, where X is the number of lands you control.", ("Ward",))
        )

        # Full-catalog CR 702.21a unsupported printed Ward costs must stay fail-closed.
        unsupported_real_cards = (
            "Ward—Collect evidence 4.",  # Axebane Ferox
            "Ward—Sacrifice three permanents.",  # Emrakul, the Exigent Doom
            "Ward—Pay life equal to this creature's power.",  # Phyrexian Fleshgorger
            "Ward—Pay life equal to Raubahn's power.",  # Raubahn, Bull of Ala Mhigo
            "Ward—Sacrifice a legendary artifact or legendary creature.",  # Sauron, the Dark Lord
            "Ward—Get five poison counters.",  # The Serpent Society
            "Ward—Discard a card or pay {2}.",  # Titania, Rugged Rumbler
        )
        for text in unsupported_real_cards:
            with self.subTest(text=text):
                self.assertIsNone(fixed_ward_spec(text))


if __name__ == "__main__":
    unittest.main()
