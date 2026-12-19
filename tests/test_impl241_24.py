from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.effect_runtime.state_and_permissions import _apply_mana
from quorune.mana import ManaMode, ManaPlanError, ManaSource, ProductionChoice, extract_mana_modes, parsed_cost
from quorune.mana_planning import _pool_after_step
from quorune.mana_provenance import (
    MANA_PROVENANCE_KEY, ManaProvenanceError, ManaProvenanceHostMixin, PlanningManaPool,
    add_mana, mark_existing_mana_restricted, mana_origin_lots, mana_provenance_lots, spend_mana, transfer_unspent_mana,
)
from quorune.mana_restrictions import mana_restriction_allows, spell_mana_spend_context
from quorune.printed_mana_cost_model import PrintedSymbol, phyrexian_mana_choices
from quorune.rules.mana_pool_payment import ManaPoolAllocation, PoolManaUnit, mana_pool_units
from quorune.util import normalize_mana_bundle, pay_mana_from_pool


def empty():
    return PlanningManaPool(normalize_mana_bundle(None), {})


class Host(ManaProvenanceHostMixin):
    active_seats = ("A", "B", "C")
    _mana_restriction_allows = staticmethod(mana_restriction_allows)

    def __init__(self):
        self.state = SimpleNamespace(players={seat: empty() for seat in self.active_seats})
        self.events = []

    def _log(self, *args, **kwargs):
        self.events.append((args, kwargs))

    def _mana_source_is_snow(self, source_ref):
        return False


class ManaOriginTests(TestCase):
    def test_transfer_keeps_restrictions_and_self_transfer_is_exact(self):
        host = Host()
        a, b, c = host.state.players.values()
        add_mana(a, {"R": 3}, restriction="creature_spell_only", snow=True,
                 treasure=True, retention="end_of_turn", source_ref="producer")
        add_mana(b, {"U": 1}, source_ref="island")
        add_mana(c, {"G": 1})
        before = deepcopy((a, b, c))
        self.assertEqual({"R": 3}, transfer_unspent_mana(a, a))
        self.assertEqual(before, (a, b, c))
        self.assertEqual({"R": 3}, transfer_unspent_mana(a, b))
        self.assertEqual(empty(), a)
        self.assertEqual(before[2], c)
        self.assertEqual(mana_origin_lots(before[1]) + mana_origin_lots(before[0]),
                         mana_origin_lots(b))
        self.assertEqual(normalize_mana_bundle({"U": 1, "R": 3}), b.mana_pool)
        replay = deepcopy(before)
        transfer_unspent_mana(replay[0], replay[1])
        self.assertEqual((a, b, c), replay)
        snapshot = deepcopy(b)
        with self.assertRaises(ManaProvenanceError):
            host._apply_mana_spend("B", {"R": 1}, spell_mana_spend_context("Instant"))
        self.assertEqual(snapshot, b)
        receipt = host._apply_mana_spend("B", {"R": 1}, spell_mana_spend_context("Creature"))
        self.assertEqual(1, receipt.bundles()[1]["R"])
        remaining, = mana_provenance_lots(b)
        self.assertEqual((("R", 2),), remaining.bundle)
        self.assertEqual("producer", remaining.source_ref)
        self.assertTrue(remaining.treasure)
        self.assertEqual("end_of_turn", remaining.retention)

    def test_late_restriction_splits_only_available_units(self):
        player = empty()
        add_mana(player, {"R": 2}, source_ref="provider")
        mark_existing_mana_restricted(player, "creature_spell_only", {"R": 1})
        self.assertEqual([("provider", "creature_spell_only", (("R", 1),)),
                          ("provider", None, (("R", 1),))],
                         [(lot.source_ref, lot.restriction, lot.bundle) for lot in mana_origin_lots(player)])
        before = deepcopy(player)
        with self.assertRaises(ManaProvenanceError):
            mark_existing_mana_restricted(player, "artifact_spell_only", {"R": 2})
        self.assertEqual(before, player)

    def test_bad_origin_and_stale_destination_are_atomic(self):
        a, b = empty(), empty()
        for source in ("", " hidden ", 2):
            with self.assertRaises(ManaProvenanceError):
                add_mana(a, {"G": 1}, source_ref=source)
            self.assertEqual(empty(), a)
        add_mana(a, {"C": 1}, source_ref="original")
        add_mana(b, {"G": 1}, source_ref="other")
        b.stats[MANA_PROVENANCE_KEY][0]["bundle"]["G"] = 2
        before = deepcopy((a, b))
        with self.assertRaises(ManaProvenanceError):
            transfer_unspent_mana(a, b)
        self.assertEqual(before, (a, b))

    def test_resolution_source_is_private_and_plain_units_combine(self):
        host = Host()
        player = host.state.players["B"]
        add_mana(player, {"B": 1})
        for source in ("spell-ref", "departed-ability-source"):
            _apply_mana(host, {"source": source, "color": "B", "amount": 1, "player": "B"},
                        actor="A", operation="mana", reason="resolution")
            self.assertNotIn(source, repr(host.events))
            self.assertNotIn(source, repr(mana_pool_units(player)))
        self.assertEqual(["spell-ref", "departed-ability-source"],
                         [lot.source_ref for lot in mana_origin_lots(player)])
        self.assertEqual({PoolManaUnit("B"): 3}, mana_pool_units(player))
        self.assertEqual((), mana_provenance_lots(player))
        selected = ManaPoolAllocation(((PoolManaUnit("B"), 2),))
        host._apply_mana_spend("B", {"B": 2}, None, pool_allocation=selected)
        self.assertEqual({PoolManaUnit("B"): 1}, mana_pool_units(player))
        self.assertEqual((), mana_origin_lots(player))

    def test_increased_output_keeps_one_rider_per_spent_unit(self):
        host = Host()
        mode = ManaMode({"G": 1}, restriction="legendary_spell_uncounterable",
                        tap_mana_multipliers=(("tripler", 3),))
        source = ManaSource("identity", "provider", "Land", (mode,))
        base = host.state.players["A"]
        player, _ = _pool_after_step(base, source, mode, {}, mana_restriction_allows, frozenset())
        ordinary, _ = _pool_after_step(base, source, mode, {}, mana_restriction_allows, frozenset({"tripler"}))
        self.assertEqual(1, ordinary.mana_pool["G"])
        self.assertEqual(empty(), base)
        self.assertEqual(3, player.mana_pool["G"])
        self.assertEqual("provider", mana_origin_lots(player)[0].source_ref)
        host.state.players["A"] = player
        with patch("quorune.mana_provenance._mark_uncounterable_spell_payment") as apply:
            context = spell_mana_spend_context("Legendary Creature")
            host._apply_mana_spend("A", {"G": 1}, context)
            self.assertEqual(1, apply.call_count)
            self.assertEqual((("G", 2),), mana_origin_lots(player)[0].bundle)
            host._apply_mana_spend("A", {"G": 2}, context)
            self.assertEqual(3, apply.call_count)
        self.assertEqual(empty(), player)

    def test_snow_obligation_requires_source_and_records_spent_units(self):
        player = empty()
        amount = ProductionChoice.parse("{S}{S}").select({"C": 2})
        add_mana(player, amount, source_ref="plain")
        original = deepcopy(player)

        def pay():
            return spend_mana(player, {"C": 1}, snow_payment={"C": 1},
                              spend_context=None, restriction_allows=mana_restriction_allows)

        with self.assertRaises(ManaProvenanceError):
            pay()
        self.assertEqual(original, player)
        add_mana(player, {"C": 1}, snow=True, source_ref="snow")
        checkpoint = deepcopy(player)
        receipt = pay()
        self.assertEqual((normalize_mana_bundle({"C": 1}),) * 2, receipt.bundles())
        self.assertEqual(original, player)
        player = checkpoint
        self.assertEqual(receipt, pay())
        self.assertEqual(original, player)


class PrintedOutputTests(TestCase):
    @staticmethod
    def modes(text, fallback=()):
        record = SimpleNamespace(type_line="Artifact", oracle_text="{T}: Add " + text + ".",
                                 produced_mana=fallback)
        return [dict((c, n) for c, n in mode.bundle.items() if n)
                for mode in extract_mana_modes(record)]

    def test_symbol_vocabulary_and_invalid_costs(self):
        pairs = "W/U W/B U/B U/R B/R B/G R/G R/W G/W G/U".split()
        tokens = [*list("WUBRGCSX"), "0", "123", *pairs,
                  *(f"{base}/{c}" for base in ("2", "C") for c in "WUBRG"),
                  *(f"{c}/P" for c in [*list("WUBRG"), *pairs])]
        text = "".join("{" + t + "}" for t in tokens)
        self.assertEqual(tokens, [s.token for s in PrintedSymbol.parse_cost(text)])
        for bad in ("{W/W}", "{Z}", "{C/P}", "{U/W/P}", "{{W}}", "{G}{", "{R}}", "{01}"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    PrintedSymbol.parse_cost(bad)
                with self.assertRaises((ValueError, ManaPlanError)):
                    parsed_cost(bad)
                self.assertEqual([], self.modes(bad, ("W",)))
        self.assertEqual((), phyrexian_mana_choices("W/W/P"))
        self.assertEqual((("mana", "G"), ("mana", "U"), ("life", 2)),
                         phyrexian_mana_choices("G/U/P"))

    def test_one_complete_output_per_choice(self):
        self.assertEqual([{"C": 2}, {"W": 1}], self.modes("{2/W}"))
        self.assertEqual([{"C": 1}, {"R": 1}], self.modes("{C/R}"))
        self.assertEqual([{"R": 1}], self.modes("{R/P}"))
        self.assertEqual([{"G": 1}, {"U": 1}], self.modes("{G/U/P}"))
        self.assertEqual([{"C": 3}], self.modes("{3}"))
        self.assertEqual([{"C": 2}], self.modes("{S}{S}"))
        self.assertEqual([], self.modes("{0}", ("C",)))
        self.assertEqual([{"R": 2}, {"G": 1}], self.modes("{R}{R} or {G}"))
        choice = ProductionChoice.parse("{2/W}{R/P}")
        self.assertEqual(normalize_mana_bundle({"R": 1, "C": 2}), choice.select({"R": 1, "C": 2}))
        self.assertEqual(normalize_mana_bundle({"R": 1, "W": 1}), choice.select({"R": 1, "W": 1}))
        for bad in ({"W": 1}, {"R": 1, "C": 2, "W": 1}, {"R": 1, "C": 1}):
            with self.assertRaises(ValueError):
                choice.select(bad)
        pool = empty()
        add_mana(pool, ProductionChoice.parse("{0}").select({}), source_ref="zero")
        self.assertEqual(empty(), pool)

    def test_colors_types_and_prices(self):
        self.assertEqual([{c: 1} for c in "WUBRG"], self.modes("one mana of any color"))
        self.assertEqual([{c: 1} for c in "WUBRGC"], self.modes("one mana of any type"))
        with self.assertRaises(ValueError):
            normalize_mana_bundle({"S": 1})
        for color in "WUBRGC":
            pool = ProductionChoice.parse("{" + color + "}").select({color: 1})
            left, spent = pay_mana_from_pool(pool, parsed_cost("{1}"))
            self.assertEqual(0, sum(left.values()))
            self.assertEqual(1, spent[color])
            if color == "R":
                self.assertEqual((left, spent), pay_mana_from_pool(pool, parsed_cost("{R}")))
            else:
                with self.assertRaises(ValueError):
                    pay_mana_from_pool(pool, parsed_cost("{R}"))
            self.assertEqual(1, pool[color])
