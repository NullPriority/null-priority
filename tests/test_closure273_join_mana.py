import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.mana_activation import _observe_resolved_production
from quorune.mana_ability_runtime import (
    _land_mana_types_by_controller, _select_land_potential_mana, land_mana_outputs,
)
from quorune.errors import GameRuleError
from quorune.land_mana_potential import LandManaPotential
from quorune.mana_provenance import (
    ManaProvenanceError, ManaProvenanceHostMixin, clear_step_mana,
    mana_origin_lots, transfer_unspent_mana,
)
from quorune.mana_restrictions import mana_restriction_allows, spell_mana_spend_context
from quorune.triggered_mana import FixedManaMode, TapManaSource, _ManaProvider
from quorune.triggered_mana_model import FixedTriggeredManaSpec


class Host(ManaProvenanceHostMixin):
    _mana_restriction_allows = staticmethod(mana_restriction_allows)

    def __init__(self):
        self.state = SimpleNamespace(players={
            seat: SimpleNamespace(mana_pool={}, stats={}) for seat in "ABC"
        })
        self._log = Mock()


class ManaJoinTests(unittest.TestCase):
    def test_remainder(self):
        host = Host()
        host._add_mana_to_pool("A", {"U": 1, "R": 1}, source_ref="private")
        host._apply_mana_spend("A", {}, None)
        with self.assertRaises(ManaProvenanceError):
            host._apply_mana_spend("A", {"U": 2}, None)
        host._log.assert_not_called()
        paid = host._apply_mana_spend("A", {"U": 1}, None)
        self.assertEqual(("A", "mana.remaining"), host._log.call_args.args[:2])
        self.assertEqual({"bundle": {"R": 1}}, host._log.call_args.args[3])
        self.assertNotIn("private", str(host._log.call_args))
        host._apply_mana_spend("A", {"R": 1}, None)
        host._log.assert_called_once()
        host._add_mana_to_pool("A", {"U": 1, "R": 1}, source_ref="private")
        host._apply_mana_spend("A", {"U": 1}, None, pool_allocation=paid)
        self.assertEqual(host._log.call_args_list[0], host._log.call_args_list[1])

    def test_split_transfer(self):
        host = Host()
        a, b = (host.state.players[s] for s in "AB")
        host._add_mana_to_pool("A", land_mana_outputs({"R": 1}, (3,), 0)[0],
                               source_ref="departed", restriction="creature_spell_only")
        original = mana_origin_lots(a)
        self.assertEqual({"R": 3}, transfer_unspent_mana(a, a))
        self.assertEqual(original, mana_origin_lots(a))
        self.assertEqual({"R": 3}, transfer_unspent_mana(a, b))
        self.assertEqual((), mana_origin_lots(a))
        self.assertEqual(original, mana_origin_lots(b))
        with self.assertRaises(ManaProvenanceError):
            host._apply_mana_spend("B", {"R": 1}, spell_mana_spend_context("Instant"))
        host._log.assert_not_called()
        for amount in (1, 2):
            paid = host._apply_mana_spend("B", {"R": amount}, spell_mana_spend_context("Creature"))
            ((unit, count),) = paid.units
            self.assertEqual(("creature_spell_only", amount), (unit.restriction, count))
            if amount == 1:
                lot, = mana_origin_lots(b)
                self.assertEqual(("departed", (("R", 2),)), (lot.source_ref, lot.bundle))
        self.assertFalse(mana_origin_lots(b))

    def test_phase_end(self):
        for phase, step in (("precombat_main", ""), ("combat", "declare_attackers")):
            host = Host()
            for seat in host.state.players:
                host._add_mana_to_pool(seat, {"B": 2}, source_ref="spell")
                host._apply_mana_spend(seat, {"B": 1}, None)
            for player in host.state.players.values():
                self.assertEqual(1, player.mana_pool["B"])
                self.assertEqual({"B": 1}, clear_step_mana(player, phase=phase, step=step))
                self.assertFalse(mana_origin_lots(player))

    def test_observe_final(self):
        source = TapManaSource("id", "logical", "producer", frozenset({"land"}),
                               frozenset(), frozenset())
        spec = FixedTriggeredManaSpec("any", "land", FixedManaMode.from_bundle({"G": 1}),
                                      produced_color="R")
        provider = _ManaProvider("B", spec, "provider", "other", False, None, None)
        with patch("quorune.triggered_mana.fixed_mana_providers", return_value=(provider,)):
            for bundle, match in (({}, False), ({"U": 1}, False), ({"R": 2}, True),
                                  (land_mana_outputs({"R": 1}, (2,), 1)[0], False)):
                host = Host()
                self.assertEqual(match, _observe_resolved_production(host, "A", source, bundle, None))
                self.assertEqual(int(match), host.state.players["A"].mana_pool.get("G", 0))
                self.assertFalse(host.state.players["B"].mana_pool.get("G"))
                if match:
                    self.assertEqual("other", mana_origin_lots(host.state.players["A"])[0].source_ref)

    def test_mirror(self):
        host = Host()
        host.active_seats = ("A", "B")
        for player in host.state.players.values():
            player.zones = {"battlefield": []}
        scope = LandManaPotential.OPPONENT_COLORS
        self.assertFalse(any(_select_land_potential_mana(host, "A", scope, {}, amount=1).values()))
        with self.assertRaises(GameRuleError):
            _select_land_potential_mana(host, "A", scope, {"mana_choice": "G"}, amount=1)
        land = SimpleNamespace(controller="B", phased_out=False, zone="battlefield", tapped=True)
        host.state.cards = {"land": land}
        host.state.players["B"].zones["battlefield"].append("land")
        host._effective_card_data = lambda card: {"type_line": "Land"}
        host._type_parts = lambda line: ({"land"}, set(), set())
        ability = SimpleNamespace(mana_ability=True, target_schema=None, zones=("battlefield",), tap_source=True,
                                  dynamic_mana_output=None)
        host._activated_abilities = lambda card: (ability,)
        runtime = "quorune.mana_ability_runtime."
        with patch(runtime + "land_mana_potential_output", return_value=None), \
             patch(runtime + "public_quantity_output", return_value=None), \
             patch(runtime + "mana_modes_for_ability", return_value=(SimpleNamespace(bundle={"G": 1}, double_unspent=False),)), \
             patch("quorune.semantic_runtime.mana_spending.has_tap_mana_multiplier_program", return_value=True), \
             patch("quorune.triggered_mana.tap_mana_source", return_value=land), \
             patch(runtime + "tap_mana_replacement_providers", return_value=("provider",)), \
             patch(runtime + "_current_tap_mana_multipliers", return_value=(("double", 2),)):
            self.assertEqual(["C"], _land_mana_types_by_controller(host, legacy=False)["B"])
            self.assertFalse(any(_select_land_potential_mana(host, "A", scope, {}, amount=1).values()))
            self.assertEqual({1, 2}, {out["C"] for out in land_mana_outputs({"G": 2}, (2,), 1)})
