from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from quorune.abilities import ActivatedAbility
from quorune.ability_fragments import StaticComponentSpec
from quorune.activation_usage import (
    ActivationLimit, ActivationUsageError, activation_usage_verdict,
    commit_activation_usage, permanent_activated_this_turn,
)
from quorune.model import CardInstance
from quorune.rules.activation import battlefield_grants as grants
from quorune.rules.activation.query import bind_donor_activation_catalog
from quorune.rules.linked_exile_activations import GrantOrigin


class GrantedLimits(TestCase):
    def setUp(self):
        self.card = CardInstance("source", "S1", "oracle-s", "Source", "A", "A", "battlefield")

    def test_independent_instances(self):
        donor = CardInstance("donor", "D1", "oracle-d", "Donor", "A", "A", "battlefield")
        ability = ActivatedAbility("test", 1, "{1}: Draw a card.", "{1}", "Draw a card.",
                                   ("battlefield",), {"GENERIC": 1}, activation_limit=ActivationLimit.ONCE_PER_TURN)
        program = SimpleNamespace(capability_dependencies=(grants.BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY,),
                                  handlers=(grants.battlefield_activation_grant_descriptor(),))
        host = SimpleNamespace(semantics={"static:test": program}, semantic_program_is_current_trusted=lambda p: True)

        def read(stamps):
            fragments = [StaticComponentSpec("static:test", schema_version=3,
                                             event="characteristics.evaluate", grant_timestamp=n) for n in stamps]
            result = {}
            for stamp, instance in grants._grant_instances(host, fragments, grants.BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER):
                binding = grants._grant_binding(GrantOrigin.from_card(self.card), GrantOrigin.from_card(donor), instance)
                bound, = bind_donor_activation_catalog(donor, [(ability, "key")], binding_identity=binding,
                                                       ability_prefix="battlefield-creature", first_line_index=35000)
                self.assertIs(bound.activation_limit, ActivationLimit.ONCE_PER_TURN)
                result[stamp] = dict(ability_id=bound.ability_id, limit=bound.activation_limit)
            return result

        ids = read([4, 7])
        self.assertEqual(ids, read([7, 4]))
        commit_activation_usage(self.card, **ids[4], turn_sequence=2)
        saved = deepcopy(self.card)
        with self.assertRaises(ActivationUsageError):
            commit_activation_usage(saved, **read([4])[4], turn_sequence=2)
        self.assertEqual(saved.annotations, self.card.annotations)
        commit_activation_usage(saved, **ids[7], turn_sequence=2)
        commit_activation_usage(saved, **read([9])[9], turn_sequence=2)
        self.assertTrue(activation_usage_verdict(saved, **ids[4], turn_sequence=3).available)

    def test_unlimited_history(self):
        commit_activation_usage(self.card, ability_id="gone", limit=None, turn_sequence=3)
        self.card.controller = "B"
        self.assertTrue(permanent_activated_this_turn(self.card, turn_sequence=3))
        self.assertFalse(permanent_activated_this_turn(self.card, turn_sequence=4))
        self.card.zone_change_counter += 2
        self.assertFalse(permanent_activated_this_turn(self.card, turn_sequence=3))
