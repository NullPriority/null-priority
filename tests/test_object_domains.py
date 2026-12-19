from __future__ import annotations

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from quorune import object_query as owner
from quorune.damage_source import DamageSourceSnapshot
from quorune.mana_undo import ReversibleManaActivation
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.object_query import (
    ObjectDescription,
    ObjectDomain,
    ObjectQueryError,
    ObjectQuerySpec,
    is_rules_object,
    object_matches_query,
    object_query_result,
    query_objects,
    stack_domain,
)
from quorune.stack_spell_targeting import StackSpellTargetPredicate, stack_spell_target_predicate


def card(oid, zone, kind="card", seat="A"):
    return CardInstance(oid, "R" + oid, "oracle", "Namesake", seat, seat, zone, object_kind=kind)


def facts(value, *, known=True, subtype="elf"):
    return object_query_result(
        value, {}, type_parts=(("creature",), (subtype,), ()),
        attached_to_ref=None, known_to_actor=known,
    )


class ObjectDomainTests(TestCase):
    def test_object_membership_uses_the_current_stack(self):
        for kind, zone in (
            ("card", "library"), ("card_copy", "outside"), ("token", "battlefield"),
            ("card", "battlefield"), ("spell_copy", "stack"), ("emblem", "command"),
            ("dungeon", "command"),
        ):
            with self.subTest(kind=kind, zone=zone):
                self.assertTrue(is_rules_object(card("one", zone, kind)))
        special = StackItem("x", "X", "special_action", "A", "Namesake")
        self.assertFalse(is_rules_object(special, stack=[special]))
        self.assertIsNone(stack_domain(special))
        self.assertFalse(is_rules_object(PlayerState("B", "Namesake")))
        for kind in ("activated_ability", "triggered_ability"):
            ability = StackItem("s", "S", kind, "B", "Namesake")
            restored = StackItem.from_dict(ability.to_dict())
            self.assertTrue(is_rules_object(ability, stack=[ability]))
            self.assertFalse(is_rules_object(ability))
            self.assertFalse(is_rules_object(ability, stack=[restored]))
            self.assertTrue(is_rules_object(restored, stack=[restored]))
            self.assertIs(stack_domain(restored), ObjectDomain.ABILITY)

    def test_elf_default_precedes_native_selection_and_preserves_order(self):
        rows = tuple(
            facts(card(str(i), zone, kind, seat), subtype=subtype)
            for i, (zone, kind, seat, subtype) in enumerate((
                ("hand", "card", "A", "elf"),
                ("battlefield", "token", "B", "elf"),
                ("graveyard", "card", "C", "elf"),
                ("battlefield", "card", "D", "dwarf"),
                ("battlefield", "card", "A", "elf"),
                ("exile", "card", "B", "elf"),
                ("stack", "spell_copy", "C", "elf"),
                ("battlefield", "token", "D", "elf"),
                ("battlefield", "card", "B", "elf"),
                ("library", "card", "D", "elf"),
            ))
        )
        raw = ObjectQuerySpec(subtypes_all=("elf",))
        desc = ObjectDescription(raw)
        expected = (rows[1], rows[4], rows[7], rows[8])
        self.assertEqual(raw.zones, ())
        self.assertTrue(object_matches_query(rows[0], raw))
        self.assertFalse(object_matches_query(rows[0], desc))
        self.assertEqual(query_objects(iter(rows), desc), expected)
        if owner._quorune_rules_native is not None:
            from quorune.characteristic_read_frames import characteristic_read_frame
            with characteristic_read_frame(object()):
                owner._query_objects_native(rows, desc.query)
                owner._query_objects_native(rows, desc.query)
                self.assertEqual(owner._query_objects_native(rows, desc.query), expected)
        self.assertEqual(query_objects(rows, desc), expected)
        with patch.object(owner, "_quorune_rules_native", None):
            self.assertEqual(query_objects(rows, desc), expected)
        hand = ObjectDescription(replace(raw, zones=("hand",)))
        self.assertEqual(query_objects(rows, hand), (rows[0],))

    def test_card_zone_change_replay_and_private_rows(self):
        desc = ObjectDescription(ObjectQuerySpec(
            zones=("graveyard",), types_all=("creature",),
        ), ObjectDomain.CARD)
        original = card("target", "graveyard")
        checkpoint = original.to_dict()
        before = facts(original)
        others = (
            facts(card("token", "graveyard", "token", "B")),
            facts(card("copy", "graveyard", "card_copy", "C")),
            facts(card("hidden", "graveyard", seat="D"), known=False),
        )
        self.assertEqual(query_objects((before, *others), desc), (before,))
        original.zone = "exile"
        original.zone_change_counter += 1
        self.assertFalse(object_matches_query(facts(original), desc))
        self.assertEqual(query_objects((facts(original), *others), desc), ())
        restored = CardInstance.from_dict(checkpoint)
        self.assertEqual(query_objects((facts(restored), *others), desc), (before,))
        self.assertEqual(restored.to_dict(), checkpoint)
        with self.assertRaises(ObjectQueryError):
            ObjectDescription(ObjectQuerySpec(), ObjectDomain.CARD)

    def test_spell_copy_excludes_permanent_and_ability(self):
        desc = ObjectDescription(ObjectQuerySpec(types_all=("creature",)), ObjectDomain.SPELL)
        copy = facts(card("copy", "stack", "spell_copy"))
        cast = facts(card("cast", "stack"))
        permanent = facts(card("permanent", "battlefield"))
        ability = StackItem("s", "S", "triggered_ability", "A", "Namesake")
        self.assertFalse(object_matches_query(ability, desc))
        self.assertEqual(query_objects((copy, permanent, ability, cast), desc), (copy, cast))
        for kind in ("spell", "spell_copy"):
            item = StackItem("s", "S", kind, "A", "Namesake", card_object_id="copy")
            self.assertIs(stack_domain(item), ObjectDomain.SPELL)
            self.assertTrue(is_rules_object(item, stack=[item]))
        with self.assertRaises(ObjectQueryError):
            ObjectDescription(ObjectQuerySpec(zones=("hand",)), ObjectDomain.SPELL)

    def test_closed_stack_categories_do_not_widen_spell_schemas(self):
        for predicate, categories in (
            (StackSpellTargetPredicate.CREATURE, ["spell"]),
            (StackSpellTargetPredicate.STACK_CONTROLLED_PERMANENT, ["spell", "ability"]),
        ):
            schema = predicate.target_schema()
            self.assertEqual(schema["categories"], categories)
            self.assertIs(stack_spell_target_predicate(schema), predicate)
            schema["categories"] = ["ability"]
            with self.assertRaises(ValueError):
                stack_spell_target_predicate(schema)

    def test_ability_damage_and_mana_sources_pin_incarnations(self):
        spec = ObjectQuerySpec(types_all=("creature",))
        for mode, zone in (("ability", "graveyard"), ("damage", "exile"), ("mana", "battlefield")):
            with self.subTest(mode=mode):
                source = card("source", zone)
                hit = facts(source)
                if mode == "ability":
                    origin = StackItem(
                        "s", "S", "activated_ability", "A", "Namesake",
                        source_object_id=source.object_id,
                        context={"source_logical_object_id": source.logical_object_id},
                    )
                elif mode == "damage":
                    origin = DamageSourceSnapshot(
                        source.ref, source.object_id, source.logical_object_id, "A", "A",
                        zone=zone, types=("creature",),
                    )
                else:
                    origin = ReversibleManaActivation(
                        source.object_id, source.logical_object_id, source.ref, "tap",
                        (("G", 1),), 1, "main", "main", 0,
                    )
                desc = ObjectDescription.for_source(spec, origin)
                source.zone_change_counter += 1
                returned = facts(source)
                namesake = facts(card("other", zone, seat="C"))
                self.assertEqual(query_objects((namesake, returned, hit), desc), (hit,))
                self.assertFalse(object_matches_query(replace(hit, types=("artifact",)), desc))
                self.assertFalse(object_matches_query(replace(hit, known_to_actor=False), desc))
        with self.assertRaises(ObjectQueryError):
            ObjectDescription.for_source(spec, source)
        incomplete = StackItem("s", "S", "activated_ability", "A", "Namesake", source_object_id="source")
        with self.assertRaises(ObjectQueryError):
            ObjectDescription.for_source(spec, incomplete)
        with self.assertRaises(ObjectQueryError):
            ObjectDescription(spec, ObjectDomain.SOURCE)

    def test_stale_source_rollback_keeps_four_private_hands_and_selection(self):
        seats = list("ABCD")
        players = {seat: PlayerState(seat, seat) for seat in seats}
        cards = {"one": card("one", "graveyard")}
        players["A"].zones["graveyard"].append("one")
        for seat in seats:
            cards[seat] = card(seat, "hand", seat=seat)
            players[seat].zones["hand"].append(seat)
        state = GameState(
            "domains", GameConfig(), players, cards, {}, {}, seats, None, None,
        )
        producer = StackItem(
            "s", "S", "activated_ability", "A", "Namesake", source_object_id="one",
            context={"source_logical_object_id": cards["one"].logical_object_id},
        )
        state.stack.append(producer)
        spec = ObjectQuerySpec(subtypes_all=("elf",))

        def selected(current):
            desc = ObjectDescription.for_source(spec, current.stack[0])
            rows = (facts(obj, known=obj.zone != "hand") for obj in current.cards.values())
            return [row.logical_object_id for row in query_objects(rows, desc)]

        original = cards["one"].logical_object_id
        self.assertEqual(selected(state), [original])
        with state.rollback_snapshot() as rollback:
            players["A"].zones["graveyard"].clear()
            players["A"].zones["exile"].append("one")
            cards["one"].zone = "exile"
            cards["one"].zone_change_counter += 1
            self.assertEqual(selected(state), [])
            self.assertEqual(selected(rollback), [original])
            for seat in seats:
                self.assertEqual(rollback.players[seat].zones["hand"], [seat])
                self.assertEqual(rollback.cards[seat].to_dict(), cards[seat].to_dict())
                self.assertEqual(rollback.cards[seat].zone, "hand")
            self.assertEqual(rollback.players["A"].zones["graveyard"], ["one"])
            self.assertEqual(rollback.players["A"].zones["exile"], [])
            replayed = rollback.transaction_snapshot()
            replayed.stack[0] = StackItem.from_dict(producer.to_dict())
            self.assertEqual(selected(replayed), [original])
