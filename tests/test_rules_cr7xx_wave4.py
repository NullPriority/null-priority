from __future__ import annotations

"""Wave 4 self-contained behavioral witnesses for CR 707.9e-f, 707.10e, 710.5, 712.16, 713.9, and 716.5."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.carddb import CardRecord
from quorune.carddb_characteristics import choose_rules_name
from quorune.conditional_copy_model import ConditionalCopyException, EMBALMED_DESIGNATION
from quorune.entry_copy import EntryCopySpec, finalized_copy_event
from quorune.entry_designations import OracleNameChoice
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.replacement.model import ReplaceableEvent, ReplacementClass, ReplacementEffect, ReplacementSelection
from quorune.replacement.operations import CreateAffectedObjectCounter, SetField
from quorune.rules.cast_source_spell_copy import fixed_cast_copy_receivers
from quorune.semantic_runtime.entry_copy import _copiable_values
from quorune.token_copy_recipes import TokenCopyExceptionSpec


def _record(
    oracle_id: str,
    name: str,
    *,
    layout: str = "normal",
    type_line: str = "Creature",
    faces: tuple[dict, ...] = (),
) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        layout=layout,
        type_line=type_line,
        mana_cost="{2}",
        mana_value=2.0,
        colors=(),
        color_identity=(),
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        oracle_text="",
        keywords=(),
        produced_mana=(),
        legalities={"commander": "legal"},
        released_at="2026-01-01",
        faces=faces,
        raw={},
    )


def _type_parts(type_line: str) -> tuple[set[str], set[str], set[str]]:
    left, _, right = type_line.partition("—")
    supertypes = {"legendary", "basic", "snow", "world"}
    types, supers = set(), set()
    for word in left.lower().split():
        (supers if word in supertypes else types).add(word)
    return types, supers, set(right.lower().split())


class _CatalogDB:
    def __init__(self, records: list[CardRecord]):
        self._records = records

    def lookup(self, submitted: str, *, fuzzy: bool = False, nameable_only: bool = True) -> CardRecord:
        target = submitted.strip().casefold()
        for rec in self._records:
            names = [f["name"].casefold() for f in rec.faces] if rec.faces else [rec.name.casefold()]
            if target in names:
                return rec
        raise KeyError(submitted)


class Wave4CR7xxTests(unittest.TestCase):
    def test_cr7w4_707_9e_superseded_copy_choice_drops_its_additional_counter_child(self):
        first_copy = ReplacementEffect(
            effect_id="eff-altered",
            source_id="src-1",
            event_kind="zone.change",
            replacement_class=ReplacementClass.ENTERS_COPY,
            occurrence_id="occ-1",
            operations=(
                SetField("entry_copy", {"name": "Clone", "type_line": "Creature"}),
                SetField("entry_copy_form", "clone"),
                CreateAffectedObjectCounter("+1/+1", 3, "A", "occ-1"),
            ),
        )
        second_copy = ReplacementEffect(
            effect_id="eff-final",
            source_id="src-2",
            event_kind="zone.change",
            replacement_class=ReplacementClass.ENTERS_COPY,
            occurrence_id="occ-2",
            operations=(
                SetField("entry_copy", {"name": "Bear", "type_line": "Creature"}),
                SetField("entry_copy_form", "bear"),
                CreateAffectedObjectCounter("+1/+1", 1, "A", "occ-2"),
            ),
        )
        dropped_child = ReplaceableEvent("c1", "counter.place", "A", {"source": "occ-1", "counter": "+1/+1", "amount": 3})
        kept_child = ReplaceableEvent("c2", "counter.place", "A", {"source": "occ-2", "counter": "+1/+1", "amount": 1})
        event = ReplaceableEvent(
            "ev-1",
            "zone.change",
            "A",
            {"object_ref": "obj-1", "entry_copy": {"name": "Bear", "type_line": "Creature"}, "entry_copy_form": "bear"},
            children=(dropped_child, kept_child),
        )
        journal = (
            ReplacementSelection("ev-1", (), "A", "eff-altered"),
            ReplacementSelection("ev-1", (), "A", "eff-final"),
        )
        finalized = finalized_copy_event(event, (first_copy, second_copy), journal)
        self.assertEqual((kept_child,), finalized.children)

    def test_cr7w4_707_9f_conditional_copy_exception_checks_resulting_type_and_origin(self):
        def _host(target_type: str):
            def copyable(card):
                return {
                    "name": card.printed_name,
                    "type_line": target_type,
                    "mana_cost": "{1}{G}" if "Creature" in target_type else "",
                    "colors": ["G"] if "Creature" in target_type else [],
                    "power": "2" if "Creature" in target_type else None,
                    "toughness": "2" if "Creature" in target_type else None,
                    "keywords": [],
                    "ability_fragments": [],
                }
            return SimpleNamespace(_copyable_characteristics=copyable, _type_parts=_type_parts, card_record=lambda c: None)

        from quorune.object_predicate import ObjectQuerySpec
        creature = CardInstance("cr1", "cr1", "o-cr", "Bear", "A", "A", "battlefield")
        land = CardInstance("ln1", "ln1", "o-ln", "Forest", "A", "A", "battlefield")
        entering = CardInstance("en1", "en1", "o-en", "Moritte", "A", "A", "battlefield")
        spec_moritte = EntryCopySpec(
            selection=ObjectQuerySpec(zones=("battlefield",), controller="$controller"),
            exception=TokenCopyExceptionSpec(schema_version=4, add_supertypes=("legendary", "snow")),
            schema_version=10,
        )
        cr_values = _copiable_values(_host("Creature — Bear"), creature, spec_moritte, entering=entering)
        self.assertTrue(any(f.get("kind") == "all_creature_types_characteristic_definition" for f in cr_values.get("ability_fragments", ())))
        ln_values = _copiable_values(_host("Basic Land — Forest"), land, spec_moritte, entering=entering)
        self.assertFalse(any(f.get("kind") == "all_creature_types_characteristic_definition" for f in ln_values.get("ability_fragments", ())))

        # Conditional embalmed exception applies only when the entering source has EMBALMED_DESIGNATION.
        spec_emb = EntryCopySpec(
            selection=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            exception=TokenCopyExceptionSpec(colors=("W",), add_subtypes=("zombie",)),
            schema_version=5,
            conditional_exception=ConditionalCopyException(),
        )
        plain_vals = _copiable_values(_host("Creature — Bear"), creature, spec_emb, entering=entering)
        self.assertNotIn("zombie", plain_vals["type_line"].lower())
        entering.annotations[EMBALMED_DESIGNATION] = True
        emb_vals = _copiable_values(_host("Creature — Bear"), creature, spec_emb, entering=entering)
        self.assertIn("zombie", emb_vals["type_line"].lower())

    def test_cr7w4_707_10e_fixed_cast_copy_receivers_assign_each_slot_or_skip_illegal(self):
        spell = StackItem(
            "sp1", "S1", "spell", "A", "Dual Buff",
            targets=["old-1", "old-2"], modes=[],
            context={"target_groups": {}, "target_snapshots": {}},
        )
        calls: list[list[dict]] = []

        def fake_prepare(host, *, actor, schema, modes, source_ref, original_targets, original_groups, original_snapshots, submitted, acting_source, record_optimization):
            calls.append(submitted)
            if submitted[0]["ref"] == "illegal":
                raise GameRuleError("Illegal receiver")
            return SimpleNamespace(targets=tuple(item["ref"] for item in submitted))

        with patch("quorune.selection.copy_targets.prepare_copy_targets", side_effect=fake_prepare):
            result = fixed_cast_copy_receivers(
                host=SimpleNamespace(), spell=spell, schema={"groups": []},
                receivers=("tok-1", "illegal", "tok-1", "tok-2"),
                actor="A", acting_source=None, source_ref="src-1",
            )
        # Distinct legal receivers receive every slot bound to themselves; illegal skipped; duplicates deduplicated.
        self.assertEqual(["tok-1", "tok-2"], list(result))
        self.assertEqual(("tok-1", "tok-1"), result["tok-1"].targets)
        self.assertEqual(("tok-2", "tok-2"), result["tok-2"].targets)
        self.assertEqual(3, len(calls))

    def test_cr7w4_710_5_flip_card_alternative_name_is_individually_choosable(self):
        flip = _record(
            "flip-1",
            "Akki Lavarunner // Tok-Tok, Volcano Born",
            layout="flip",
            type_line="Creature — Goblin Warrior // Legendary Creature — Goblin Shaman",
            faces=(
                {"name": "Akki Lavarunner", "type_line": "Creature — Goblin Warrior"},
                {"name": "Tok-Tok, Volcano Born", "type_line": "Legendary Creature — Goblin Shaman"},
            ),
        )
        db = _CatalogDB([flip])
        self.assertEqual("Akki Lavarunner", choose_rules_name(flip, "Akki Lavarunner"))
        self.assertEqual("Tok-Tok, Volcano Born", choose_rules_name(flip, "tok-tok, volcano born"))
        self.assertEqual("Tok-Tok, Volcano Born", OracleNameChoice.lookup(db, "Tok-Tok, Volcano Born").name)
        self.assertIsNone(choose_rules_name(flip, "Akki Lavarunner // Tok-Tok, Volcano Born"))
        with self.assertRaises(ValueError):
            OracleNameChoice.lookup(db, "Akki Lavarunner // Tok-Tok, Volcano Born")

    def test_cr7w4_712_16_dfc_face_names_are_individually_choosable_not_both(self):
        tdfc = _record(
            "tdfc-1",
            "Delver of Secrets // Insectile Aberration",
            layout="transform",
            type_line="Creature // Creature",
            faces=(
                {"name": "Delver of Secrets", "type_line": "Creature — Human Wizard"},
                {"name": "Insectile Aberration", "type_line": "Creature — Human Insect"},
            ),
        )
        mdfc = _record(
            "mdfc-1",
            "Sea Gate Restoration // Sea Gate, Reborn",
            layout="modal_dfc",
            type_line="Sorcery // Land",
            faces=(
                {"name": "Sea Gate Restoration", "type_line": "Sorcery"},
                {"name": "Sea Gate, Reborn", "type_line": "Land"},
            ),
        )
        db = _CatalogDB([tdfc, mdfc])
        for rec, first, second in (
            (tdfc, "Delver of Secrets", "Insectile Aberration"),
            (mdfc, "Sea Gate Restoration", "Sea Gate, Reborn"),
        ):
            self.assertEqual(first, OracleNameChoice.lookup(db, first).name)
            self.assertEqual(second, OracleNameChoice.lookup(db, second).name)
            self.assertIsNone(choose_rules_name(rec, f"{first} // {second}"))

    def test_cr7w4_713_9_meld_combined_back_face_name_is_individually_choosable(self):
        meld = _record(
            "meld-1",
            "Graf Rats // Chittering Host",
            layout="meld",
            type_line="Creature // Creature",
            faces=(
                {"name": "Graf Rats", "type_line": "Creature — Rat"},
                {"name": "Chittering Host", "type_line": "Creature — Eldrazi Horror"},
            ),
        )
        db = _CatalogDB([meld])
        self.assertEqual("Chittering Host", OracleNameChoice.lookup(db, "Chittering Host").name)
        self.assertEqual("Graf Rats", OracleNameChoice.lookup(db, "Graf Rats").name)
        self.assertIsNone(choose_rules_name(meld, "Graf Rats // Chittering Host"))

    def test_cr7w4_716_5_adventurer_alternative_name_is_individually_choosable(self):
        adv = _record(
            "adv-1",
            "Bonecrusher Giant // Stomp",
            layout="adventure",
            type_line="Creature — Giant // Instant — Adventure",
            faces=(
                {"name": "Bonecrusher Giant", "type_line": "Creature — Giant"},
                {"name": "Stomp", "type_line": "Instant — Adventure"},
            ),
        )
        db = _CatalogDB([adv])
        self.assertEqual("Stomp", OracleNameChoice.lookup(db, "stomp").name)
        self.assertEqual("Bonecrusher Giant", OracleNameChoice.lookup(db, "Bonecrusher Giant").name)
        self.assertIsNone(choose_rules_name(adv, "Bonecrusher Giant // Stomp"))


if __name__ == "__main__":
    unittest.main()
