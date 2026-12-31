"""Focused CR 702.174b and CR 201.5/201.5a/201.5b/201.5c tests (B7-w3)."""

from __future__ import annotations

import unittest

from quorune.carddb import CardRecord
from common import minimal_card_record
from quorune.compiler.gift_card_spells import (
    PERMANENT_GIFT_COST_FIELD,
    PERMANENT_GIFT_ETB_CONDITION,
    PERMANENT_GIFT_ETB_TEMPLATE,
    compile_gift_card_face,
    compile_permanent_gift_etb_trigger_node,
    gift_kind_from_keyword_line,
    permanent_gift_etb_effect,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.gift_card_model import GIFT_CARD_CAPABILITY, GiftKind
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_references import (
    PUBLIC_ZONES,
    GrantedSourceReference,
    SourceReferenceError,
    SourceReferenceSpec,
    bind_granted_ability_source_reference,
    matches_source_power_reference,
    substitute_gained_ability_self_name,
)


def _record(
    name: str,
    oracle_text: str,
    type_line: str = "Creature — Mouse",
) -> CardRecord:
    is_creature = "Creature" in type_line
    return minimal_card_record(
        oracle_id=f"b7w3-{name.casefold().replace(' ', '-')}",
        name=name,
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power="2" if is_creature else None,
        toughness="2" if is_creature else None,
        colors=("W",),
        color_identity=("W",),
    )


class B7W3GiftAndSourceRefTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_b7w3_permanent_gift_etb_all_six_kinds_cr_702_174b(self) -> None:
        cases = (
            ("Gift a Food", GiftKind.FOOD, "create_token", "Food Token", "Artifact — Food"),
            ("gift a card.", GiftKind.CARD, "draw", None, None),
            ("  Gift   a tapped Fish ", GiftKind.FISH, "create_token", "Fish Token", "Fish"),
            ("Gift an extra turn", GiftKind.EXTRA_TURN, "extra_turn", None, None),
            ("Gift a Treasure", GiftKind.TREASURE, "create_token", "Treasure Token", "Artifact — Treasure"),
            ("Gift an Octopus", GiftKind.OCTOPUS, "create_token", "Octopus Token", "Octopus"),
        )
        for line, expected_kind, op, token_name, type_fragment in cases:
            with self.subTest(line=line):
                self.assertIs(expected_kind, gift_kind_from_keyword_line(line))
                residuals: list = []
                span = SourceSpan(0, len(line), 1)
                node = compile_permanent_gift_etb_trigger_node(
                    node_id="front:gift",
                    record=_record("Gift Fixture", line, "Enchantment — Aura"),
                    keyword_line=line,
                    span=span,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                assert node is not None
                self.assertEqual([], residuals)
                self.assertTrue(node.exact)
                self.assertTrue(node.lowerable)
                self.assertEqual("triggered_ability", node.kind)
                self.assertEqual("battlefield", node.active_zone)
                self.assertEqual("permanent.enter.self", node.event)
                self.assertEqual(PERMANENT_GIFT_ETB_CONDITION, node.event_condition)
                self.assertEqual(PERMANENT_GIFT_ETB_TEMPLATE, node.template_id)
                self.assertEqual(("gift",), node.mechanics)
                self.assertEqual(
                    {PERMANENT_GIFT_COST_FIELD: {"schema_version": 1, "kind": expected_kind.value}},
                    node.cost,
                )
                self.assertTrue(node.text.startswith("When this permanent enters, if its gift cost was paid, "))
                self.assertIn(GIFT_CARD_CAPABILITY, node.capability_dependencies)
                if expected_kind in {GiftKind.FISH, GiftKind.OCTOPUS}:
                    self.assertIn("token.creation.fixed_definition", node.capability_dependencies)
                if expected_kind in {GiftKind.CARD, GiftKind.EXTRA_TURN}:
                    self.assertNotIn("token.creation.fixed_definition", node.capability_dependencies)
                effect, = node.effects
                self.assertEqual(op, effect["op"])
                if op == "draw":
                    self.assertEqual("$gift_recipient", effect["player"])
                    self.assertEqual(1, effect["count"])
                    self.assertTrue(effect["private"])
                elif op == "extra_turn":
                    self.assertEqual("$gift_recipient", effect["player"])
                    self.assertEqual("$source", effect["source"])
                else:
                    self.assertEqual("$gift_recipient", effect["controller"])
                    self.assertEqual(token_name, effect["name"])
                    self.assertIn(type_fragment, effect["characteristics"]["type_line"])
                    if expected_kind is GiftKind.FISH:
                        self.assertTrue(effect.get("tapped"))
                    if expected_kind is GiftKind.OCTOPUS:
                        self.assertEqual("8", effect["characteristics"]["power"])
                        self.assertEqual("8", effect["characteristics"]["toughness"])
                        self.assertFalse(effect.get("tapped", False))

    def test_b7w3_permanent_gift_etb_rejects_nonpermanents_and_unknown_kinds(self) -> None:
        span = SourceSpan(0, 11, 1)
        for type_line in ("Instant", "Sorcery", "Tribal Instant"):
            with self.subTest(type_line=type_line):
                self.assertIsNone(
                    compile_permanent_gift_etb_trigger_node(
                        node_id="front:gift",
                        record=_record("Spell Gift", "Gift a Food", type_line),
                        keyword_line="Gift a Food",
                        span=span,
                    )
                )
        for bad_line in (None, "", "Gift a goat", "Gift a Food extra", "Flying", "Gift two cards"):
            with self.subTest(bad_line=bad_line):
                self.assertIsNone(gift_kind_from_keyword_line(bad_line))
                self.assertIsNone(
                    compile_permanent_gift_etb_trigger_node(
                        node_id="front:gift",
                        record=_record("Bad Gift", str(bad_line), "Creature — Bear"),
                        keyword_line=bad_line,  # type: ignore[arg-type]
                        span=span,
                    )
                )
        with self.assertRaises(ValueError):
            permanent_gift_etb_effect("a card")  # type: ignore[arg-type]

    def test_b7w3_permanent_gift_does_not_regress_spell_gift_face(self) -> None:
        protection_body = (
            "You and permanents you control gain hexproof until end of turn. "
            "If the gift was promised, permanents you control also gain indestructible until end of turn."
        )
        oracle = f"Gift a card\n{protection_body}"
        rows = (
            ("Gift a card", "Gift a card", SourceSpan(0, 11, 1)),
            (protection_body, protection_body, SourceSpan(12, len(oracle), 2)),
        )
        spell_ir = compile_gift_card_face(
            record=_record("Dawn's Truce", oracle, "Instant"),
            face_id="front",
            face_name="Dawn's Truce",
            oracle_text=oracle,
            material_rows=rows,
            capability_registry=self.registry,
            capability_profile="commander_review",
            residuals=[],
        )
        self.assertIsNotNone(spell_ir)
        assert spell_ir is not None
        self.assertTrue(spell_ir.nodes[0].exact)
        self.assertIsNone(
            compile_gift_card_face(
                record=_record("Permanent Gift", oracle, "Enchantment"),
                face_id="front",
                face_name="Permanent Gift",
                oracle_text=oracle,
                material_rows=rows,
                capability_registry=self.registry,
                capability_profile="commander_review",
                residuals=[],
            )
        )

    def test_b7w3_granted_source_reference_binds_physical_object_and_copies_cr_201_5a(self) -> None:
        # Gutter Grime grants an ability referring to the specific granting Gutter Grime.
        bound = bind_granted_ability_source_reference(
            granting_source_object_id="obj-gutter-1",
            printed_name="Gutter Grime",
            granted_to_object_id="obj-ooze-1",
        )
        self.assertIsInstance(bound, GrantedSourceReference)
        self.assertTrue(bound.matches_object("obj-gutter-1", printed_name="Gutter Grime"))
        # Name change on the bound object still matches that specific object (CR 201.5 / 201.5a).
        self.assertTrue(bound.matches_object("obj-gutter-1", printed_name="Renamed Enchantment"))
        # Another permanent with the same printed name does NOT match.
        self.assertFalse(bound.matches_object("obj-gutter-2", printed_name="Gutter Grime"))
        self.assertFalse(bound.matches_object(None, printed_name="Gutter Grime"))

        # Copying the granted ability onto a new token copy preserves the original source binding.
        copied = bound.copy_to_new_object("obj-ooze-copy-2")
        self.assertEqual("obj-ooze-copy-2", copied.granted_to_object_id)
        self.assertEqual("obj-gutter-1", copied.current_object_id)
        self.assertTrue(copied.matches_object("obj-gutter-1"))
        self.assertFalse(copied.matches_object("obj-gutter-2"))

        # Moving the granting source via an unrelated effect does NOT rebind.
        unchanged = copied.rebind_after_public_zone_move(
            "obj-gutter-1-exile", to_zone="exile", moved_by_granted_ability=False
        )
        self.assertEqual("obj-gutter-1", unchanged.current_object_id)

        # Moving the granting source to a public zone via the granted ability itself DOES rebind.
        for zone in sorted(PUBLIC_ZONES):
            with self.subTest(zone=zone):
                rebound = copied.rebind_after_public_zone_move(
                    f"obj-gutter-1-{zone}", to_zone=zone, moved_by_granted_ability=True
                )
                self.assertEqual(f"obj-gutter-1-{zone}", rebound.current_object_id)
                self.assertEqual("obj-gutter-1", rebound.granting_source_object_id)
                self.assertTrue(rebound.matches_object(f"obj-gutter-1-{zone}"))
                self.assertFalse(rebound.matches_object("obj-gutter-1"))

        # Non-public destination zones fail closed.
        for private_zone in ("hand", "library", "sideboard"):
            with self.subTest(private_zone=private_zone):
                with self.assertRaises(SourceReferenceError):
                    copied.rebind_after_public_zone_move(
                        "obj-new", to_zone=private_zone, moved_by_granted_ability=True
                    )

        # Malformed construction fails closed.
        for kwargs in (
            {"granting_source_object_id": "", "printed_name": "Gutter Grime"},
            {"granting_source_object_id": "obj-1", "printed_name": "   "},
            {"granting_source_object_id": "obj-1", "printed_name": "X", "granted_to_object_id": ""},
        ):
            with self.assertRaises(SourceReferenceError):
                bind_granted_ability_source_reference(**kwargs)  # type: ignore[arg-type]

    def test_b7w3_gained_ability_self_name_substitution_cr_201_5b(self) -> None:
        # Quicksilver Elemental gaining Skithiryx's shortened-name ability.
        self.assertEqual(
            "{B}{B}: Regenerate Quicksilver Elemental.",
            substitute_gained_ability_self_name(
                "{B}{B}: Regenerate Skithiryx.",
                original_name="Skithiryx, the Blight Dragon",
                recipient_name="Quicksilver Elemental",
            ),
        )
        # Full name also rewrites as a single unit.
        self.assertEqual(
            "{B}{B}: Regenerate Quicksilver Elemental.",
            substitute_gained_ability_self_name(
                "{B}{B}: Regenerate Skithiryx, the Blight Dragon.",
                original_name="Skithiryx, the Blight Dragon",
                recipient_name="Quicksilver Elemental",
            ),
        )
        # Splice onto Arcane: Glacial Ray -> Kodama's Reach.
        self.assertEqual(
            "Kodama's Reach deals 2 damage to any target.",
            substitute_gained_ability_self_name(
                "Glacial Ray deals 2 damage to any target.",
                original_name="Glacial Ray",
                recipient_name="Kodama's Reach",
            ),
        )
        # Curly vs straight apostrophe: The Ever-Changing 'Dane -> Runeclaw Bear.
        self.assertEqual(
            "{1}, Sacrifice another creature: Runeclaw Bear becomes a copy of the sacrificed creature.",
            substitute_gained_ability_self_name(
                "{1}, Sacrifice another creature: The Ever-Changing ’Dane becomes a copy of the sacrificed creature.",
                original_name="The Ever-Changing 'Dane",
                recipient_name="Runeclaw Bear",
            ),
        )
        # Longest-first, boundary-safe, possessive-safe, and preserves literal `named <X>`.
        self.assertEqual(
            "Clone's power increases. Clone deals 1 damage. Anthem and Ant stay. Target creature named  Ant-Man stays.",
            substitute_gained_ability_self_name(
                "Ant-Man's power increases. Ant-Man, Scott Lang deals 1 damage. Anthem and Ant stay. Target creature named  Ant-Man stays.",
                original_name="Ant-Man, Scott Lang",
                recipient_name="Clone",
            ),
        )
        # Same name is a no-op; backslashes in recipient name are literal.
        self.assertEqual(
            "Glacial Ray deals 2 damage.",
            substitute_gained_ability_self_name(
                "Glacial Ray deals 2 damage.",
                original_name="glacial ray",
                recipient_name="Glacial Ray",
            ),
        )
        self.assertEqual(
            r"Unit \1 deals 2 damage.",
            substitute_gained_ability_self_name(
                "Glacial Ray deals 2 damage.",
                original_name="Glacial Ray",
                recipient_name=r"Unit \1",
            ),
        )
        # Malformed inputs fail closed.
        with self.assertRaises(SourceReferenceError):
            substitute_gained_ability_self_name(None, original_name="A", recipient_name="B")  # type: ignore[arg-type]
        with self.assertRaises(SourceReferenceError):
            substitute_gained_ability_self_name("A deals 1.", original_name="A", recipient_name="  ")

    def test_b7w3_source_reference_shortened_forms_and_self_identity_cr_201_5c(self) -> None:
        # Ranked officer form (CR 201.5c).
        sulu = SourceReferenceSpec("Lieutenant Hikaru Sulu")
        self.assertEqual("Lieutenant Sulu", sulu.shortened_name)
        self.assertTrue(sulu.matches("Lieutenant Sulu"))
        self.assertTrue(sulu.matches("Lieutenant Hikaru Sulu"))
        self.assertFalse(sulu.matches("Lieutenant"))
        self.assertFalse(sulu.matches("Hikaru"))
        self.assertTrue(matches_source_power_reference("this creature", "Lieutenant Hikaru Sulu"))
        self.assertTrue(matches_source_power_reference("Lieutenant Sulu", "Lieutenant Hikaru Sulu"))
        self.assertFalse(matches_source_power_reference("Hikaru", "Lieutenant Hikaru Sulu"))

        # Ensure unrelated card name never matches via shortened form.
        self.assertFalse(sulu.matches("Captain Sulu"))


if __name__ == "__main__":
    unittest.main()
