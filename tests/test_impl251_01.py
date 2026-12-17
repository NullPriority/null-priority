from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.abilities import ActivatedAbility
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import (
    _pending_exile_links, _write_exile_links, current_linked_ability_exile,
    public_linked_exile_refs, record_linked_ability_exile,
)
from quorune.linked_exile_return_model import ExiledObjectIdentity, LINKED_ABILITY_BINDING_PREFIX
from quorune.model import CardInstance
from quorune.replacement.face_status_copy import (
    COPY_HISTORY_FIELD, CopyExpiry, CopyValueState, ScopedCopyValues,
)
from quorune.rules.activation import battlefield_grants, query
from quorune.rules.linked_exile_activations import source_pair
from quorune.rules.linked_exile_copy import linked_exile_copy_candidates, linked_exile_copy_target_matches


class LinkedOccurrenceTests(unittest.TestCase):
    def setUp(self):
        self.source = CardInstance("source", "S1", "oracle-s", "Source", "A", "A", "battlefield")
        self.donor = CardInstance("donor", "D1", "oracle-d", "Donor", "A", "A", "battlefield")
        self.first = CardInstance("one", "F1", "oracle-f", "First", "B", "B", "exile")
        self.second = CardInstance("two", "F2", "oracle-g", "Second", "C", "C", "exile")
        self.cards = {card.object_id: card for card in (self.second, self.first, self.source, self.donor)}
        self.identity = ContinuousObjectIdentity(self.source.object_id, self.source.logical_object_id)
        self.host = SimpleNamespace(
            state=SimpleNamespace(cards=self.cards),
            _effective_card_data=lambda card, **kw: {"type_line": "Creature", "name": card.printed_name},
            _type_parts=lambda line: ({"creature"}, set(), set()),
        )
        self.binding = LINKED_ABILITY_BINDING_PREFIX + "a" * 24

    @staticmethod
    def as_copy(card, timestamp):
        values = {"name": "Same Form"}
        history = ScopedCopyValues(CopyValueState(None)).apply(
            CopyExpiry.END_OF_TURN, CopyValueState(values, timestamp=timestamp),
        )
        card.annotations.update({"copy_overrides": values, COPY_HISTORY_FIELD: history.to_dict()})

    @staticmethod
    def exile(card):
        return ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)

    def test_two_readers_reject_sibling_and_reacquired_pair(self):
        self.as_copy(self.source, 20)
        pair = source_pair(self.source, self.binding)
        subjects = tuple(map(self.exile, (self.first, self.second)))
        for subject in reversed(subjects):
            record_linked_ability_exile(self.host, source=self.identity, ability_pair=pair, objects=(subject,))

        def read(key, expected):
            self.assertEqual(expected, linked_exile_copy_candidates(self.host, source=self.identity, ability_pair=key))
            for card in (self.first, self.second):
                self.assertEqual(self.exile(card) in expected, linked_exile_copy_target_matches(
                    card, source_incarnation=self.identity.logical_object_id, ability_pair=key,
                ))

        read(pair, subjects)
        read(source_pair(self.source, LINKED_ABILITY_BINDING_PREFIX + "b" * 24), ())
        self.as_copy(self.source, 21)
        read(source_pair(self.source, self.binding), ())
        self.second.face_down = True
        read(pair, subjects[:1])
        self.assertEqual(["F1"], list(public_linked_exile_refs(self.source, self.cards, lambda card: True)))
        self.first.zone_change_counter += 2
        read(pair, ())
        self.assertEqual(subjects[1:], current_linked_ability_exile(self.host, source=self.identity, ability_pair=pair))

    def test_conflicting_component_reservations_roll_back_before_publication(self):
        before = deepcopy(self.first.annotations)
        pending = []
        for key in ("first", "second"):
            pending.extend(_pending_exile_links(self.host, self.identity, key, (self.exile(self.first),)))
        with self.assertRaises(GameRuleError):
            _write_exile_links(pending)
        self.assertEqual(before, self.first.annotations)
        _write_exile_links(pending[:1])
        self.assertEqual((self.exile(self.first),), current_linked_ability_exile(
            self.host, source=self.identity, ability_pair="first"))
        self.assertEqual((), current_linked_ability_exile(self.host, source=self.identity, ability_pair="second"))

    def test_battlefield_catalog_does_not_reuse_copied_grant_occurrences(self):
        self.host.active_seats = ("A", "B", "C", "D")
        self.host.state.players = {seat: SimpleNamespace(zones={"battlefield": []}) for seat in self.host.active_seats}
        self.host.state.players["A"].zones["battlefield"] = ["source", "donor"]
        ability = ActivatedAbility("test", 1, "{1}: Draw a card.", "{1}", "Draw a card.",
                                   ("battlefield",), {"GENERIC": 1})

        def read():
            grants = battlefield_grants._evaluate_battlefield_activation_grants(self.host)
            grant, = grants["source"]
            return grant.ability_id

        with (
            patch.object(query, "current_activation_catalog", return_value=(ability,)),
            patch.object(query, "represented_donor_activation_catalog", return_value=((ability, "semantic"),)),
            patch.object(battlefield_grants, "public_object_rules_names", side_effect=lambda card, data: [card.ref]),
            patch.object(battlefield_grants, "_current_battlefield_grant_scopes",
                         side_effect=lambda host, data: ("own",) if data["name"] == "Source" else ()),
        ):
            native = read()
            self.as_copy(self.source, 10)
            original = read()
            self.assertEqual(original, read())
            self.as_copy(self.source, 11)
            reacquired = read()
            self.as_copy(self.donor, 12)
            replacement = read()
            self.assertEqual(4, len({native, original, reacquired, replacement}))
            self.assertEqual(replacement, read())

    def test_compiled_food_and_self_readers_share_only_one_writer(self):
        from quorune.carddb import CardRecord
        from quorune.linked_exile_activation_model import (
            LINKED_ACTIVATION_BINDING, descriptor_binding, self_descriptor_binding,
        )
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry

        trigger = ("Whenever this creature enters or attacks, exile up to one target card "
                   "from a graveyard and create a Food token.")
        food = "Foods you control have all activated abilities of all creature cards exiled with this creature."
        local = "This creature has all activated abilities of all creature cards exiled with it."
        registry = load_default_capability_registry()

        def compile_face(*lines):
            record = CardRecord(
                oracle_id="5f1ecdfb-d5dc-49d2-a763-3138118f2362", name="Test Keeper",
                mana_cost="{3}{B}", mana_value=4, type_line="Creature — Warlock",
                oracle_text="\n".join(lines), power="3", toughness="4", loyalty=None, defense=None,
                colors=("B",), color_identity=("B",), keywords=(), produced_mana=(), layout="normal",
                released_at="2024-08-02", legalities={}, faces=(), raw={},
            )
            return compile_oracle_card(record, capability_registry=registry,
                                       capability_profile="commander_review").faces[0].nodes

        producer, foods, self_grant = compile_face(trigger, food, local)
        binding = producer.effects[0][LINKED_ACTIVATION_BINDING]
        self.assertEqual(binding, descriptor_binding(foods.handlers[0]))
        self.assertEqual(binding, self_descriptor_binding(self_grant.handlers[0]))
        self.assertEqual(binding, compile_face(trigger, food, local)[0].effects[0][LINKED_ACTIVATION_BINDING])
        self.assertNotEqual(binding, compile_face(trigger, local, food)[0].effects[0][LINKED_ACTIVATION_BINDING])
        ambiguous = compile_face(trigger, trigger, food, local)
        self.assertFalse(any(LINKED_ACTIVATION_BINDING in effect for node in ambiguous for effect in node.effects))
        self.assertFalse(any(node.exact for node in ambiguous[-2:]))
