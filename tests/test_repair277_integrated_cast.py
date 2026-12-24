import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.cast_lifecycles import is_warped_in_exile, warp_exile_grant
from quorune.continuous_effect_model import Layer
from quorune.impulse_access import grant_temporary_cast_permission, temporary_play_permission_is_current
from quorune.model import CardInstance
from tests import test_fixed_cleave as fixtures


class IntegratedCastTests(unittest.TestCase):
    def test_live_cleave_layers(self):
        fixture = fixtures.FixedCleaveRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        runner = fixture()
        session = runner.session(70214801)
        source = runner.add(session.engine, "Fierce Retribution", zone="hand", ref="cleave-live")
        target = runner.add(session.engine, "Llanowar Elves", seat="B", ref="cleave-target")
        runner.prepare(session, mana={"C": 5, "W": 1})
        runner.checkpoint(session)
        runner.cast_cleaved(session, source, targets=[target.ref])
        for game in (session, runner.replay(session, load=True)):
            spell = game.state.cards[source.object_id]
            read = game.engine._read_effective_card_data
            for layer in (Layer.COPY, Layer.TEXT, None, Layer.COPY):
                data, _ = read(spell, maximum_layer=layer)
                expected = ("Destroy target [attacking] creature." if layer == Layer.COPY
                            else "Destroy target creature.")
                for field in ("oracle_text", "executable_oracle_text"):
                    self.assertIn(expected, data[field])

    def test_warp_permission_requires_delayed_exile(self):
        permanent = CardInstance("object", "source", "fixture", "Witness", "A", "A", "battlefield",
                                 zone_change_counter=2)
        card = replace(permanent, zone="exile", zone_change_counter=3, annotations={})
        host = SimpleNamespace(state=SimpleNamespace(players={"A": None}, turn_sequence=4), _log=Mock())
        grant_temporary_cast_permission(host, card=card, grant=warp_exile_grant(permanent, 4), reason="warp")
        permission = card.annotations["temporary_play_permission"]
        current = temporary_play_permission_is_current
        later = SimpleNamespace(turn_sequence=5)
        self.assertFalse(current(later, "A", card, permission))
        card.annotations["warped_exile_identity"] = card.logical_object_id
        self.assertFalse(current(host.state, "A", card, permission))
        self.assertTrue(current(later, "A", card, permission))
        for changes in ({"source": "warp:other@2"}, {"player": "B"}, {"without_mana_cost": True}):
            self.assertFalse(current(later, changes.get("player", "A"), card, {**permission, **changes}))
        self.assertFalse(current(later, "A", replace(card, zone_change_counter=5), permission))
        del card.annotations["temporary_play_permission"]
        self.assertTrue(is_warped_in_exile(card))
