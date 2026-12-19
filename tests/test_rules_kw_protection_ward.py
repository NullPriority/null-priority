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
    WARD_COLLECT_EVIDENCE_VERSION,
    WARD_DISCARD_OR_MANA_VERSION,
    WARD_EXPERIENCE_VERSION,
    WARD_MANA_AND_LIFE_VERSION,
    WARD_POISON_VERSION,
    WARD_QUALIFIED_DISCARD_VERSION,
    WARD_RANDOM_DISCARD_VERSION,
    WARD_SOURCE_POWER_LIFE_VERSION,
    WardSacrificeScope,
    WardSpec,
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

        # CR 702.21a: all 7 formerly-missing printed Ward costs now parse to typed WardSpecs.
        ferox = fixed_ward_spec("Ward—Collect evidence 4.")
        self.assertIsNotNone(ferox)
        assert ferox is not None
        self.assertEqual(WARD_COLLECT_EVIDENCE_VERSION, ferox.schema_version)
        self.assertEqual(4, ferox.collect_evidence_amount)
        self.assertEqual(ferox, WardSpec.from_dict(ferox.to_dict()))

        emrakul = fixed_ward_spec("Ward—Sacrifice three permanents.")
        self.assertIsNotNone(emrakul)
        assert emrakul is not None
        self.assertIs(WardSacrificeScope.THREE_PERMANENTS, emrakul.sacrifice_scope)
        self.assertEqual(emrakul, WardSpec.from_dict(emrakul.to_dict()))

        mishra_sac = fixed_ward_spec("Ward—Sacrifice a permanent.")
        self.assertIsNotNone(mishra_sac)
        assert mishra_sac is not None
        self.assertIs(WardSacrificeScope.PERMANENT, mishra_sac.sacrifice_scope)
        self.assertEqual("Ward—Sacrifice a permanent", mishra_sac.fixed_query_grant_label)
        self.assertEqual(mishra_sac, WardSpec.from_dict(mishra_sac.to_dict()))

        fleshgorger = fixed_ward_spec("Ward—Pay life equal to this creature's power.")
        self.assertIsNotNone(fleshgorger)
        assert fleshgorger is not None
        self.assertEqual(WARD_SOURCE_POWER_LIFE_VERSION, fleshgorger.schema_version)
        self.assertTrue(fleshgorger.source_power_life)
        self.assertEqual(fleshgorger, WardSpec.from_dict(fleshgorger.to_dict()))

        raubahn = fixed_ward_spec(
            "Ward—Pay life equal to Raubahn's power.",
            source_name="Raubahn, Bull of Ala Mhigo",
        )
        self.assertIsNotNone(raubahn)
        assert raubahn is not None
        self.assertTrue(raubahn.source_power_life)
        self.assertIsNone(fixed_ward_spec("Ward—Pay life equal to Raubahn's power."))
        self.assertIsNone(
            fixed_ward_spec(
                "Ward—Pay life equal to Raubahn's power.",
                source_name="Some Other Creature",
            )
        )

        sauron = fixed_ward_spec("Ward—Sacrifice a legendary artifact or legendary creature.")
        self.assertIsNotNone(sauron)
        assert sauron is not None
        self.assertIs(WardSacrificeScope.LEGENDARY_ARTIFACT_OR_CREATURE, sauron.sacrifice_scope)
        self.assertEqual(sauron, WardSpec.from_dict(sauron.to_dict()))

        serpent = fixed_ward_spec("Ward—Get five poison counters.")
        self.assertIsNotNone(serpent)
        assert serpent is not None
        self.assertEqual(WARD_POISON_VERSION, serpent.schema_version)
        self.assertEqual(5, serpent.poison_counters)
        self.assertEqual(serpent, WardSpec.from_dict(serpent.to_dict()))

        titania = fixed_ward_spec("Ward—Discard a card or pay {2}.")
        self.assertIsNotNone(titania)
        assert titania is not None
        self.assertEqual(WARD_DISCARD_OR_MANA_VERSION, titania.schema_version)
        self.assertEqual(1, titania.discard_cards)
        self.assertEqual(2, titania.generic_cost)
        self.assertEqual(titania, WardSpec.from_dict(titania.to_dict()))

        # Unrepresented/malformed Ward costs remain fail-closed.
        for bad in (
            "Ward—Collect evidence 0.",
            "Ward—Get zero poison counters.",
            "Ward—Discard a card or pay {0}.",
            "Ward—Sacrifice four permanents.",
            "Ward—Discard two cards or pay {2}.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(fixed_ward_spec(bad))

    def test_kw_pw_ward_sacrifice_eligibility_and_power_resolution(self):
        from types import SimpleNamespace
        from quorune.object_query import ObjectQueryResult
        from quorune.rules.ward_experience import ward_price_on_resolution
        from quorune.rules.ward_sacrifice import ward_sacrifice_is_eligible

        leg_artifact = ObjectQueryResult(
            object_id="a", ref="r-a", printed_name="Mox", owner="B", controller="B",
            zone="battlefield", types=("artifact",), supertypes=("legendary",),
        )
        leg_land = ObjectQueryResult(
            object_id="l", ref="r-l", printed_name="Gaea", owner="B", controller="B",
            zone="battlefield", types=("land",), supertypes=("legendary",),
        )
        plain_creature = ObjectQueryResult(
            object_id="c", ref="r-c", printed_name="Bear", owner="B", controller="B",
            zone="battlefield", types=("creature",),
        )
        self.assertTrue(ward_sacrifice_is_eligible(WardSacrificeScope.LEGENDARY_ARTIFACT_OR_CREATURE, leg_artifact, payer="B"))
        self.assertFalse(ward_sacrifice_is_eligible(WardSacrificeScope.LEGENDARY_ARTIFACT_OR_CREATURE, leg_land, payer="B"))
        self.assertFalse(ward_sacrifice_is_eligible(WardSacrificeScope.LEGENDARY_ARTIFACT_OR_CREATURE, plain_creature, payer="B"))
        self.assertTrue(ward_sacrifice_is_eligible(WardSacrificeScope.PERMANENT, leg_land, payer="B"))
        self.assertTrue(ward_sacrifice_is_eligible(WardSacrificeScope.THREE_PERMANENTS, leg_land, payer="B"))

        # Source-power Ward quotes live power, falls back to last-known power, clamps negatives to 0.
        item = SimpleNamespace(
            controller="A",
            source_object_id="src-1",
            context={
                "source_logical_object_id": "log-1",
                "source_power": 3,
                "ward_spec": WardSpec(source_power_life=True).to_dict(),
            },
        )
        self.assertEqual(WardSpec(life_payment=3).to_dict(), ward_price_on_resolution({}, item))
        card = SimpleNamespace(zone="battlefield", logical_object_id="log-1")
        live_host = SimpleNamespace(
            state=SimpleNamespace(cards={"src-1": card}),
            _effective_card_data=lambda _c: {"power": 7},
        )
        self.assertEqual(WardSpec(life_payment=7).to_dict(), ward_price_on_resolution({}, item, host=live_host))
        neg_host = SimpleNamespace(
            state=SimpleNamespace(cards={"src-1": card}),
            _effective_card_data=lambda _c: {"power": -2},
        )
        self.assertEqual(
            WardSpec(source_power_life=True).to_dict(),
            ward_price_on_resolution({}, item, host=neg_host),
        )

    def test_kw_pw_ward_suppression_transformed_and_cast_helpers(self):
        from types import SimpleNamespace
        from quorune.rules.kw2_ward_grants import (
            WARD_SUPPRESSION_ANNOTATION,
            WardSuppressionSpec,
            hexproof_ignored_by_ward_suppressor,
            transformed_ward_grant_applies,
            ward_abilities_suppressed,
        )

        # 4-player Nowhere to Run ruling: Alice's suppressor stops Bob's creature's Ward
        # regardless of which opponent targets it; Alice's own creatures are unaffected.
        suppressor = SimpleNamespace(
            object_id="ntr", zone="battlefield", controller="A", phased_out=False,
            annotations={WARD_SUPPRESSION_ANNOTATION: WardSuppressionSpec().to_dict()},
        )
        bob_creature = SimpleNamespace(
            object_id="bc", zone="battlefield", controller="B", phased_out=False,
            annotations={},
        )
        bob_artifact = SimpleNamespace(
            object_id="ba", zone="battlefield", controller="B", phased_out=False,
            annotations={},
        )
        alice_creature = SimpleNamespace(
            object_id="ac", zone="battlefield", controller="A", phased_out=False,
            annotations={},
        )
        type_map = {
            "ntr": {"card_types": ("enchantment",), "type_line": "Enchantment"},
            "bc": {"card_types": ("creature",), "type_line": "Creature — Bear"},
            "ba": {"card_types": ("artifact",), "type_line": "Artifact"},
            "ac": {"card_types": ("creature",), "type_line": "Creature — Elf"},
        }
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"ntr": suppressor, "bc": bob_creature, "ba": bob_artifact, "ac": alice_creature}),
            _effective_card_data=lambda c: type_map[c.object_id],
        )
        self.assertTrue(ward_abilities_suppressed(host, bob_creature))
        self.assertTrue(hexproof_ignored_by_ward_suppressor(host, bob_creature))
        self.assertFalse(ward_abilities_suppressed(host, bob_artifact))
        self.assertFalse(ward_abilities_suppressed(host, alice_creature))

        # Gargantuan Slabhorn: only other transformed permanents you control.
        slab = SimpleNamespace(object_id="slab", zone="battlefield", controller="A", phased_out=False, transform_count=1, face_down=False)
        other_tx = SimpleNamespace(object_id="otx", zone="battlefield", controller="A", phased_out=False, transform_count=1, face_down=False)
        other_front = SimpleNamespace(object_id="ofr", zone="battlefield", controller="A", phased_out=False, transform_count=0, face_down=False)
        opp_tx = SimpleNamespace(object_id="opptx", zone="battlefield", controller="B", phased_out=False, transform_count=1, face_down=False)
        self.assertFalse(transformed_ward_grant_applies(slab, slab))
        self.assertTrue(transformed_ward_grant_applies(slab, other_tx))
        self.assertFalse(transformed_ward_grant_applies(slab, other_front))
        self.assertFalse(transformed_ward_grant_applies(slab, opp_tx))


if __name__ == "__main__":
    unittest.main()
