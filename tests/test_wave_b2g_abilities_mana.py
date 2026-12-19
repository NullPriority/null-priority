"""Wave B2g tests for CR 113 Abilities and CR 106 Mana invariants."""

from dataclasses import replace
from types import SimpleNamespace as NS
import unittest

from quorune.abilities import (
    _ability_zones,
    activation_origin_allowed,
    parse_activated_abilities,
)
from quorune.mana_ability_runtime import (
    _fixed_output_modes,
    _independent_land_mana_types,
)
from quorune.mana_provenance import (
    ManaProvenanceError,
    ManaProvenanceHostMixin,
    add_mana,
    mana_origin_lots,
    mana_provenance_lots,
    transfer_unspent_mana,
)
from quorune.mana_undo import _STAT_KEY as MANA_UNDO_STACK_KEY
from quorune.model import PlayerState
from quorune.util import normalize_mana_bundle


class WaveB2gAbilitiesTests(unittest.TestCase):
    def test_everywhere_except_normalizes_ante_and_determiners(self):
        cases = (
            ("This ability functions everywhere except ante.", "ante"),
            ("This ability functions everywhere except the command zone.", "command"),
            ("This ability functions everywhere except its owner's graveyard.", "graveyard"),
            ("This ability functions everywhere except a graveyard.", "graveyard"),
            ("This ability functions in all zones except outside the game and before the game begins.", "outside_game"),
        )
        for suffix, excluded in cases:
            with self.subTest(suffix=suffix):
                zones = _ability_zones(
                    line="{2}: Draw a card. " + suffix,
                    cost_text="{2}",
                    keyword_prefix=None,
                    keywords=(),
                    discard_source=False,
                )
                self.assertNotIn(excluded, zones)
                self.assertIn("battlefield", zones)
                self.assertIn("hand", zones)
                if "before the game begins" in suffix:
                    self.assertNotIn("pregame", zones)

    def test_zone_origin_cannot_be_widened_and_113_6m_inference(self):
        # Cost sacrifices ANOTHER creature -> still infers graveyard return (CR 113.6m).
        another_text = "Sacrifice another creature: Return this card from your graveyard to your hand."
        ability, = parse_activated_abilities(card_name="Relic", oracle_text=another_text)
        self.assertEqual(ability.zones, ("graveyard",))
        self.assertTrue(activation_origin_allowed(ability, "graveyard"))
        # Widening restored ability.zones to include battlefield must still be rejected.
        widened = replace(ability, zones=("battlefield", "graveyard"))
        self.assertFalse(activation_origin_allowed(widened, "battlefield"))

        # Cost sacrifices THIS permanent -> must NOT infer graveyard origin.
        self_sac = "Sacrifice this permanent: Return this card from your graveyard to your hand."
        sac_ability, = parse_activated_abilities(card_name="Relic", oracle_text=self_sac)
        self.assertEqual(sac_ability.zones, ("battlefield",))

    def test_modal_spell_headings_and_ability_word_triggers_excluded(self):
        for heading in (
            "Choose one or both — Draw a card: {2}",
            "Choose one that hasn't been chosen — {2}: Draw a card.",
            "Choose up to three — {2}: Draw a card.",
            "Choose four — {2}: Draw a card.",
            "Landfall — Whenever a land you control enters, create a token with \"{T}: Add {G}.\"",
        ):
            with self.subTest(heading=heading):
                self.assertEqual(parse_activated_abilities(card_name="Card", oracle_text=heading), ())

        # Actual activation whose EFFECT contains a modal heading is preserved.
        real = "{2}: Choose one — Draw a card."
        parsed = parse_activated_abilities(card_name="Card", oracle_text=real)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].cost_text, "{2}")

    def test_repeated_named_and_generic_source_consumption_rejected(self):
        for text in (
            "Sacrifice Relic, Sacrifice this permanent: Draw a card.",
            "Discard Relic, Exile this card from your graveyard: Draw a card.",
            "Exile this card from your graveyard, Exile this card from your graveyard: Draw a card.",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_activated_abilities(card_name="Relic", oracle_text=text)

    def test_mana_eligibility_separates_delayed_terminal_clauses(self):
        plain, = parse_activated_abilities(
            card_name="Rock", oracle_text="{T}: Add {G}.",
        )
        self.assertTrue(plain.mana_ability)

        targeted, = parse_activated_abilities(
            card_name="Rock", oracle_text="{T}: Add {G}. Target creature gets +1/+1.",
        )
        self.assertFalse(targeted.mana_ability)

        delayed_terminal, = parse_activated_abilities(
            card_name="Rock",
            oracle_text="{T}: Add {R}. At the beginning of the next end step, sacrifice this permanent.",
        )
        self.assertTrue(delayed_terminal.mana_ability)


class WaveB2gManaTests(unittest.TestCase):
    def test_self_and_opponent_transfer_preserve_lots_and_clear_undo(self):
        sender = PlayerState("A", "A", life=40)
        recipient = PlayerState("B", "B", life=40)
        restriction = "legendary_spell_uncounterable"
        add_mana(sender, {"G": 2}, restriction=restriction, source_ref="p1", producer_identity=("p1", "p1@0"))
        sender.stats[MANA_UNDO_STACK_KEY] = [{"dummy": True}]

        # Self-transfer keeps every lot & amount, but clears undo (CR 106.13).
        moved = transfer_unspent_mana(sender, sender)
        self.assertEqual(moved, {"G": 2})
        self.assertNotIn(MANA_UNDO_STACK_KEY, sender.stats)
        self.assertEqual(len(mana_provenance_lots(sender)), 1)
        self.assertEqual(mana_provenance_lots(sender)[0].restriction, restriction)
        self.assertEqual(mana_provenance_lots(sender)[0].source_ref, "p1")

        # Distinct players sharing a stats dict must fail closed.
        aliased = PlayerState("C", "C", life=40)
        aliased.stats = sender.stats
        with self.assertRaises(ManaProvenanceError):
            transfer_unspent_mana(sender, aliased)

        # Transfer to opponent preserves producer & restriction and clears both undo stacks.
        recipient.stats[MANA_UNDO_STACK_KEY] = [{"dummy": True}]
        transferred = transfer_unspent_mana(sender, recipient)
        self.assertEqual(transferred, {"G": 2})
        self.assertEqual(normalize_mana_bundle(sender.mana_pool), normalize_mana_bundle(None))
        self.assertEqual(mana_origin_lots(sender), ())
        self.assertNotIn(MANA_UNDO_STACK_KEY, recipient.stats)
        lot, = mana_provenance_lots(recipient)
        self.assertEqual((lot.restriction, lot.source_ref, lot.producer_identity), (restriction, "p1", ("p1", "p1@0")))

        # CR 106.6a: spending increased restricted lot applies rider for each unit produced.
        class Host(ManaProvenanceHostMixin):
            def __init__(self, state):
                self.state = state

            def _mana_restriction_allows(self, r, ctx):
                return True

            def _log(self, *a, **kw):
                pass

        host = Host(NS(players={"A": sender, "B": recipient}))
        recipient.stats.pop("next_spell_uncounterable", None)
        marks = []
        import quorune.mana_provenance as mp
        orig_mark = mp._mark_uncounterable_spell_payment
        mp._mark_uncounterable_spell_payment = lambda p: (marks.append(p.seat), orig_mark(p))
        try:
            host._apply_mana_spend("B", {"G": 2}, "legendary")
        finally:
            mp._mark_uncounterable_spell_payment = orig_mark
        self.assertEqual(marks, ["B", "B"])

    def test_fixed_output_modes_deduplicates_and_orders_wubrgc(self):
        from quorune.fixed_mana_abilities import FixedManaMode
        modes = (
            FixedManaMode(green=1),
            FixedManaMode(blue=1),
            FixedManaMode(green=1),
            FixedManaMode(colorless=1),
        )
        ability = NS(dynamic_mana_output=None, fixed_mana_outputs=modes)
        result = _fixed_output_modes(ability, NS(counters={}))
        self.assertEqual(
            [tuple(c for c, n in m.bundle.items() if n) for m in result],
            [("U",), ("G",), ("C",)],
        )

    def test_independent_land_mana_types_double_unspent_empty_and_populated(self):
        player = PlayerState("A", "A", life=40)
        host = NS(state=NS(players={"A": player}))
        doubler = NS(bundle=normalize_mana_bundle(None), double_unspent=True)
        import quorune.mana_ability_runtime as mar
        orig_public = mar.public_quantity_output
        orig_modes = mar.mana_modes_for_ability
        mar.public_quantity_output = lambda a: None
        mar.mana_modes_for_ability = lambda *a, **kw: (doubler,)
        try:
            # Empty pool -> produces no mana types (CR 106.7).
            self.assertEqual(_independent_land_mana_types(host, "A", None, None, legacy=False), set())
            # Populated pool -> produces the types currently in the pool.
            player.mana_pool = normalize_mana_bundle({"U": 1, "R": 2})
            self.assertEqual(_independent_land_mana_types(host, "A", None, None, legacy=False), {"U", "R"})
        finally:
            mar.public_quantity_output = orig_public
            mar.mana_modes_for_ability = orig_modes
