from types import SimpleNamespace
from unittest import TestCase

from quorune.ability_fragments import ability_fragment_from_dict, ability_fragment_to_dict
from quorune.continuous_effect_state import ContinuousOperation
from quorune.departure_grant import ExileOnDeparture
from quorune.object_query import ObjectQueryResult
from quorune.rules.shared_type_return import granted_departures, shared_return_offer
from quorune.semantic_choices.context import SnapshotSemanticChoiceQuery
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.shared_type_return import _price


class SharedTypeReturnTests(TestCase):
    def test_shared_return_mutations_cannot_bypass_the_original_offer(self):
        from quorune.rules.shared_return_shapes import (
            CAPABILITY, closed_shared_return, shared_return_program_dependencies,
        )

        offer = {"op": "offer_optional_mana_payment", "player": "$controller",
                 "schema_version": 1, "shared_type_return": "$target.0"}
        from quorune.rules.graveyard_card_targets import GraveyardCardTargetKind, OwnGraveyardCardTargetSpec
        target = OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.PERMANENT_CARD).to_target_schema()
        original = dict(event="step.begin", active_zone="battlefield", handlers=(), cost_schema=None,
                        effects=(offer,), target_schema=target, capability_dependencies=(CAPABILITY,),
                        event_condition={"all": [
                            {"field": "player", "op": "eq", "value": "$source.controller"},
                            {"field": "step", "op": "eq", "value": "end_step"}]})
        required = shared_return_program_dependencies(SimpleNamespace(**original))
        self.assertIn(CAPABILITY, required)
        original["capability_dependencies"] = required
        self.assertTrue(closed_shared_return(SimpleNamespace(**original)))
        for change in (
            {"active_zone": "graveyard"}, {"event": "step.end"}, {"event_condition": {}},
            {"target_schema": {**target, "owner_relation": "any"}},
            {"target_schema": {**target, "count": True}},
            {"target_schema": {**target, "types_any": ["instant"]}},
            {"effects": ({**offer, "shared_type_return": "$target.1"},)},
            {"effects": ({**offer, "player": "$opponent"},)},
            {"effects": ({**offer, "schema_version": True},)},
            {"effects": ({**offer, "paid_shared_type_identity": "forged"},)},
            {"effects": (offer, offer)}, {"cost_schema": {"mana": "1"}},
        ):
            with self.subTest(change=change):
                mutant = SimpleNamespace(**(original | change))
                self.assertFalse(closed_shared_return(mutant))
                with self.assertRaises(ValueError):
                    shared_return_program_dependencies(mutant)

    def test_payment_uses_card_types_and_rechecks_incarnation(self):
        card = ObjectQueryResult("p", "ref", "Chosen", "A", "A", "graveyard",
                                 types=("artifact", "creature"), logical_object_id="first")
        query = SnapshotSemanticChoiceQuery(("A", "B"), ("A", "B"), object_rows=(card,))
        offer = shared_return_offer("A", "ref")
        price, matches, _ = _price(offer, "A", query, resumed=False)
        self.assertFalse(price.mandatory)
        self.assertTrue(matches(SimpleNamespace(types=("artifact",))))
        self.assertTrue(matches(SimpleNamespace(types=("creature", "land"))))
        self.assertFalse(matches(SimpleNamespace(types=("enchantment",), subtypes=("artifact",))))
        with self.assertRaises(SemanticChoiceError):
            _price(shared_return_offer("B", "ref"), "B", query, resumed=False)
        with self.assertRaises(SemanticChoiceError):
            _price({**offer, "_choice_actor": "A", "_stack_label": "Offer",
                    "_legal_objects": (), "_return_identity": "old"}, "A", query, resumed=True)

    def test_exile_requires_current_ability_and_same_incarnation(self):
        marker = ability_fragment_to_dict(ExileOnDeparture())
        self.assertEqual(ExileOnDeparture(), ability_fragment_from_dict(marker))
        subject = SimpleNamespace(object_id="physical", logical_object_id="first")
        card = SimpleNamespace(zone="battlefield", phased_out=False, logical_object_id="first", ref="returned")
        grant = SimpleNamespace(effect_id="CE1", locked_objects=(subject,),
                                operations=(ContinuousOperation("add_ability_fragment", marker),))
        state = SimpleNamespace(continuous_effects=[grant], cards={"physical": card})
        active = [ExileOnDeparture()]
        host = SimpleNamespace(state=state, _effective_ability_fragments=lambda obj: tuple(active))
        replacement, = granted_departures(host)
        self.assertEqual("returned", replacement.source_id)
        active.clear()
        self.assertFalse(list(granted_departures(host)))
        active.append(ExileOnDeparture())
        card.logical_object_id = "second"
        self.assertFalse(list(granted_departures(host)))
