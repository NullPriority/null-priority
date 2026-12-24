"""Wave B2d tests for Morph/Disguise, Sectors, Craft activation costs, and Zone Exchange."""

from dataclasses import fields, replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quorune.abilities import parse_activated_abilities
from quorune.compiled_morph import current_face_down_spell_is_trusted
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.morph import (
    FixedManaFaceDownMethodSpec,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    MorphError,
    face_down_characteristics,
    morph_face_down_annotation,
    validate_morph_face_down_state,
)
from quorune.rules.activation.model import ActivationProposalError
from quorune.rules.activation_costs import craft_materials, valid_craft_route
from quorune.rules.sectors import (
    SCULPTOR_LKI,
    Sector,
    creatures_in_sector,
    designation,
    same_sector,
)
from quorune.rules.zone_exchange import ZoneExchangePlan
from tests.test_702_sectors import _Table


class WaveB2dMorphDisguiseTests(unittest.TestCase):
    def test_spell_trust_rejects_exposed_faces_and_malformed_annotations(self):
        for method in ("morph", "disguise"):
            with self.subTest(method=method):
                spec = FixedManaFaceDownMethodSpec.from_cost("{2}{U/R}", method=method)
                card = NS(
                    object_id="m1",
                    zone="stack",
                    face_down=True,
                    active_face=None,
                    annotations={
                        MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics(method),
                        MORPH_METHOD_ANNOTATION: morph_face_down_annotation(spec),
                    },
                )
                host = NS(state=NS(cards={"m1": card}))
                item = NS(
                    kind="spell",
                    card_object_id="m1",
                    default_destination="battlefield",
                    semantic_key=f"builtin:{method}-face-down",
                    chosen_face=None,
                )
                with patch(
                    "quorune.compiled_morph.compiled_fixed_mana_face_down_method_spec",
                    return_value=spec,
                ) as lookup:
                    self.assertTrue(current_face_down_spell_is_trusted(host, item, card))
                    for exposed in ("", "Printed Name", False, 0):
                        item.chosen_face = exposed
                        self.assertFalse(current_face_down_spell_is_trusted(host, item, card))
                    item.chosen_face = None
                    for exposed in ("", "Back Face", False, 0):
                        card.active_face = exposed
                        self.assertFalse(current_face_down_spell_is_trusted(host, item, card))
                    card.active_face = None
                    # Swapped mask between morph and disguise must fail closed.
                    other = "disguise" if method == "morph" else "morph"
                    card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(other)
                    self.assertFalse(current_face_down_spell_is_trusted(host, item, card))
                    # Swapped mask is rejected before lookup; lookup ran only for the valid case.
                    self.assertEqual(lookup.call_count, 1)

                # Non-mapping annotations must raise MorphError, not AttributeError.
                card.annotations = None
                with self.assertRaises(MorphError):
                    validate_morph_face_down_state(card, spec)

    def test_fixed_mana_cost_rejects_variable_and_malformed_costs(self):
        for method in ("morph", "disguise"):
            for bad in ("{X}", "{X}{R}", "{2}X", "{2}.", "{R/R}", "{2}, Discard a card", ""):
                with self.subTest(method=method, bad=bad), self.assertRaises(MorphError):
                    FixedManaFaceDownMethodSpec.from_cost(bad, method=method)


class WaveB2dSectorTests(unittest.TestCase):
    def test_sculptor_lki_retains_when_source_left_without_damage_facts(self):
        table = _Table()
        source = table.add("walker", "B", sculptor=True, creature=False)
        first = table.add("one", "D")
        second = table.add("two", "A")
        self.assertTrue(table._stabilize())
        table.choose("beta")
        table.choose("beta")
        self.assertTrue(same_sector(first, second))
        self.assertEqual(set(creatures_in_sector(table, Sector.BETA.value)), {"one", "two"})

        # Simulate source moved to exile (same logical_object_id, zone != battlefield)
        # with SCULPTOR_LKI present and no DamageSourceSnapshot.
        source.zone = "exile"
        item = StackItem(
            "s1", "S1", "activated_ability", "B", "Ability",
            source_object_id="walker",
            context={
                "source_logical_object_id": source.logical_object_id,
                SCULPTOR_LKI: ["walker", source.logical_object_id, True],
            },
        )
        table.state.stack.append(item)
        self.assertFalse(table._stabilize())
        self.assertEqual(designation(first), Sector.BETA)
        self.assertTrue(same_sector(first, second))

        # Once the ability leaves the stack, both designations clear.
        table.state.stack.clear()
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(first))
        self.assertIsNone(designation(second))
        self.assertFalse(same_sector(first, second))
        self.assertEqual(creatures_in_sector(table, Sector.BETA.value), ())

    def test_all_phased_out_recipients_expire_when_last_holder_leaves(self):
        table = _Table()
        holder = table.add("walker", "B", sculptor=True, creature=False)
        one = table.add("one", "A")
        self.assertTrue(table._stabilize())
        table.choose("gamma")
        one.phased_out = True
        holder.zone = "graveyard"
        self.assertFalse(table._stabilize())
        self.assertNotIn("sector_designation", one.annotations)
        one.phased_out = False
        self.assertIsNone(designation(one))

    def test_nonholder_apnap_order_and_reopened_choice_after_return(self):
        table = _Table()
        holder = table.add("walker", "B", sculptor=True, creature=False)
        one = table.add("one", "B")
        two = table.add("two", "D")
        self.assertTrue(table._stabilize())
        # Nonholder D chooses before holder B.
        self.assertEqual(table.pending.actors, ["D"])
        table.choose("alpha")
        self.assertEqual(table.pending.actors, ["B"])
        table.choose("alpha")
        self.assertTrue(same_sector(one, two))
        # Losing and returning holder clears then re-prompts in nonholder-first APNAP.
        holder.phased_out = True
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(one))
        holder.phased_out = False
        self.assertTrue(table._stabilize())
        self.assertEqual(table.pending.actors, ["D"])


class WaveB2dCraftRouteTests(unittest.TestCase):
    def test_valid_craft_route_rejects_empty_oracle_id_and_bool_mana(self):
        text = "Craft with artifact {2}"
        route, = [
            a for a in parse_activated_abilities(card_name="Relic", oracle_text=text)
            if a.choices[0].zone == "battlefield"
        ]
        good_source = NS(oracle_id="oid-relic", object_id="r1", ref="ref1")
        key = f"oid-relic:ability:{route.ability_id}"
        self.assertTrue(valid_craft_route(replace(route, builtin_semantic_key=key), good_source))

        # Forged key with empty or None oracle_id must be rejected.
        for bad_oid in ("", None, 123):
            bad_source = NS(oracle_id=bad_oid, object_id="r1", ref="ref1")
            forged = replace(route, builtin_semantic_key=f"{bad_oid}:ability:{route.ability_id}")
            self.assertFalse(valid_craft_route(forged, bad_source))

        # Bool mana amount is rejected at dataclass construction (and also by valid_craft_route).
        with self.assertRaises(ValueError):
            replace(route, mana={**route.mana, "GENERIC": True})
        fake_bool = NS(**{f.name: getattr(route, f.name) for f in fields(route)})
        fake_bool.mana = {**route.mana, "GENERIC": True}
        self.assertFalse(valid_craft_route(fake_bool, good_source))

    def test_craft_materials_rejects_nonstring_logical_id_and_source_reuse(self):
        text = "Craft with artifact {2}"
        route, = [
            a for a in parse_activated_abilities(card_name="Relic", oracle_text=text)
            if a.choices[0].zone == "battlefield"
        ]
        source = CardInstance("s1", "ref-s1", "oid-relic", "Relic", "A", "A", "battlefield")
        bad_mat = NS(object_id="m1", ref="ref-m1", logical_object_id=1)
        host = NS(
            state=NS(cards={"s1": source, "m1": bad_mat}),
            _resolve_object=lambda actor, ref, **kw: bad_mat if ref == "ref-m1" else source,
        )
        with patch("quorune.rules.activation_costs.activation_choice_candidates", return_value=("ref-m1", "ref-s1")):
            with self.assertRaises(ActivationProposalError):
                craft_materials(host, "A", source, route, {"cost_cards": ["ref-m1"]})
            with self.assertRaises(ActivationProposalError):
                craft_materials(host, "A", source, route, {"cost_cards": ["ref-s1"]})


class WaveB2dZoneExchangeTests(unittest.TestCase):
    def test_exchange_rejects_unmoved_card_logical_id_collision_and_stale_plan(self):
        p1 = CardInstance("c1", "r1", "o1", "One", "A", "A", "hand")
        stranger = CardInstance("c2", "r2", "o2", "Two", "B", "B", "hand")
        state = NS(
            cards={"c1": p1, "c2": stranger},
            players={
                "A": NS(zones={"hand": ["c1"], "exile": []}),
                "B": NS(zones={"hand": ["c2"], "exile": []}),
            },
        )
        plan = ZoneExchangePlan.hand_and_exile(state, "A", ("c1",), ())
        changes = (("c1", "exile"),)

        # Simulate c1 moving to exile with a logical_object_id colliding with unmoved stranger.
        p1.zone = "exile"
        p1.zone_change_counter = stranger.zone_change_counter
        # Give c1 the exact same logical_object_id as stranger.
        with patch.object(CardInstance, "logical_object_id", new_callable=lambda: property(lambda self: "collided")):
            self.assertFalse(plan._arrivals_intact(state, changes))

        # aura_only without attachment must fail _changes cleanly.
        bad_aura = ZoneExchangePlan("A", "battlefield", (ContinuousObjectIdentity("c1", "c1@0"),),
                                    (ContinuousObjectIdentity("c2", "c2@0"),), aura_only=True, attachment=None)
        host = NS(state=state, active_seats=("A", "B"))
        self.assertEqual(bad_aura._changes(host), ())

        # Library order on non-whole exchange raises GameRuleError.
        from quorune.hand_library_redraw_model import HandLibraryArrivalOrder
        order = HandLibraryArrivalOrder("A", "bottom", ("c1",))
        p1.zone = "hand"
        p1.zone_change_counter = 0
        with self.assertRaises(GameRuleError):
            plan.commit(host, reason="bad-order", library_order=order)
