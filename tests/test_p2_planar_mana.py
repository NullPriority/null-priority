"""Tests for P2 family `p2-planar-mana`: Fractured Powerstone, Ichor Elixir, Eldrazi Temple."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from quorune.carddb import CardDatabase
from quorune.mana_restrictions import (
    ability_mana_spend_context,
    add_spell_colors,
    spell_mana_spend_context,
)
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.planar import PlanarSetup
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.die_roll_occurrence import PlanarRoll, numeric_results
from quorune.rules.p2_planar_mana import (
    ELDRAZI_TEMPLE_RESTRICTION,
    PlanarDieBatch,
    allows_eldrazi_temple_mana,
    apply_planar_die_ignore_choice,
    can_activate_planar_die_ability,
    count_extra_planar_die_replacements,
    is_extra_planar_die_ignore_one_clause,
    is_roll_planar_die_clause,
    resolve_planar_die_ability,
    sample_planar_die_batch,
)
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup

SAMPLE = "quorune.rules.die_roll_occurrence.roll_fixed_die"


class _Host:
    def __init__(self, state: GameState):
        self.state = state
        self.active_seats = tuple(state.turn_order)

    def _stabilize(self) -> bool:
        return False


def _make_elixir(object_id: str, controller: str, zone: str = "battlefield", *, phased_out: bool = False) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        oracle_id="81b06e8d-ed30-4f90-b729-0aa93b0d870f",
        printed_name="Ichor Elixir",
        owner=controller,
        controller=controller,
        zone=zone,
        ref=object_id,
        annotations={"semantic_capabilities": ("random.planar_die.extra_roll_ignore_one",)},
    )
    if phased_out:
        card.phased_out = True
    return card


def _replay_digest(table, host, batch: PlanarDieBatch) -> str:
    payload = {
        "turn": table.turn,
        "events": [
            {
                "seat": e.occurrence.seat,
                "face": e.occurrence.face,
                "price": e.price,
                "trigger_id": e.trigger_id,
                "has_chaos": bool(e.chaos),
            }
            for e in table.events
        ],
        "stack": [
            {"id": item.stack_id, "controller": item.controller, "key": item.semantic_key}
            for item in host.state.stack
        ],
        "samples": [(r.seat, r.face) for r in batch.samples],
        "ignored": list(batch.ignored_indices),
        "retained": [(r.seat, r.face) for r in batch.retained],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class P2PlanarManaTests(unittest.TestCase):
    def setUp(self):
        seats = tuple(
            Seat(
                name,
                tuple(Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True) for i in range(10)),
            )
            for name in "ABCD"
        )
        self.die = ("chaos", "planeswalker") + ("blank",) * 4
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 20261219, die=self.die)
        state = GameState(
            game_id="p2-planar-mana",
            config=GameConfig(format_name="planechase", seed=20261219),
            players={n: PlayerState(n, n, life=40) for n in plan.turn_order},
            cards={},
            deck_names={},
            commander_oracle_ids={},
            turn_order=list(plan.turn_order),
            current_turn=None,
            last_normal_turn_player=None,
        )
        for player in state.players.values():
            player.mulligan_status = "kept"
        self.table = PlanarSetup.open_table(plan, state)
        self.a, self.b, self.c, self.d = plan.turn_order
        state.started = True
        state.current_turn = TurnEntry("turn-1", self.a)
        state.turn_sequence = 1
        state.active_player = state.priority_player = self.a
        state.phase, state.step = "precombat_main", "main"
        state.planar_table = self.table
        self.host = _Host(state)

    def test_clause_recognizers_and_eldrazi_temple_restriction(self):
        self.assertTrue(is_roll_planar_die_clause("Roll the planar die. Activate only as a sorcery."))
        self.assertTrue(is_roll_planar_die_clause("Roll the planar die."))
        self.assertFalse(is_roll_planar_die_clause("Add {C}."))
        self.assertTrue(
            is_extra_planar_die_ignore_one_clause(
                "If you would roll one or more planar dice, instead roll that many planar dice plus one and ignore one."
            )
        )
        self.assertFalse(is_extra_planar_die_ignore_one_clause("Add {C}{C}."))

        self.assertEqual("colorless_eldrazi_spell_or_ability", ELDRAZI_TEMPLE_RESTRICTION)
        self.assertTrue(allows_eldrazi_temple_mana(add_spell_colors(spell_mana_spend_context("Creature — Eldrazi"), ())))
        self.assertFalse(allows_eldrazi_temple_mana(add_spell_colors(spell_mana_spend_context("Creature — Eldrazi"), ("U",))))
        self.assertFalse(allows_eldrazi_temple_mana(add_spell_colors(spell_mana_spend_context("Artifact Creature — Construct"), ())))
        self.assertTrue(allows_eldrazi_temple_mana(ability_mana_spend_context("Creature — Eldrazi", source_colors=())))
        self.assertFalse(allows_eldrazi_temple_mana(ability_mana_spend_context("Creature — Eldrazi", source_colors=("B",))))
        self.assertFalse(allows_eldrazi_temple_mana(ability_mana_spend_context("Creature — Human", source_colors=())))

    @patch(SAMPLE, return_value=2)
    def test_fractured_powerstone_effect_roll_does_not_raise_special_action_cost(self, sample):
        self.assertTrue(can_activate_planar_die_ability(self.host.state, self.a))
        table, staged, batch = resolve_planar_die_ability(self.table, self.host, self.a)
        self.assertEqual(sample.call_count, 1)
        self.assertEqual(len(table.events), 1)
        self.assertIsNone(table.events[0].price)
        self.assertEqual(table.events[0].occurrence.face, "planeswalker")
        self.assertEqual(len(staged.state.stack), 1)
        self.assertEqual(batch.numeric_results, ())
        self.assertEqual(numeric_results(batch.retained[0]), ())
        # Special-action planar roll cost for the turn remains 0 once stack is empty.
        self.assertIsNone(table.offer(staged.state, self.a))  # stack nonempty due to Planeswalk trigger
        staged.state.stack.pop()
        self.assertEqual(table.offer(staged.state, self.a), 0)

    def test_fractured_powerstone_negative_timing_windows(self):
        for attr, value in (
            ("phase", "combat"),
            ("step", "declare_attackers"),
            ("priority_player", self.b),
            ("active_player", self.b),
            ("game_over", True),
            ("pending_decision", object()),
            ("stack", [object()]),
        ):
            host = deepcopy(self.host)
            setattr(host.state, attr, value)
            self.assertFalse(can_activate_planar_die_ability(host.state, self.a), (attr, value))
            with self.assertRaises(ValueError):
                resolve_planar_die_ability(self.table, host, self.a)

    @patch(SAMPLE, side_effect=[2, 3])
    def test_ichor_elixir_rolls_extra_and_ignores_planeswalker_trigger(self, sample):
        self.host.state.cards["e1"] = _make_elixir("e1", self.a)
        self.assertEqual(count_extra_planar_die_replacements(self.host.state, self.a), 1)
        table, staged, batch = resolve_planar_die_ability(
            self.table, self.host, self.a, ignored_indices=(0,),
        )
        self.assertEqual(sample.call_count, 2)
        self.assertEqual([r.face for r in batch.samples], ["planeswalker", "blank"])
        self.assertEqual(batch.ignored_indices, (0,))
        self.assertEqual([r.face for r in batch.retained], ["blank"])
        # Because the planeswalker face was ignored, no Planeswalk trigger is on the stack.
        self.assertEqual(len(staged.state.stack), 0)
        self.assertEqual(len(table.events), 1)
        self.assertEqual(table.events[0].occurrence.face, "blank")
        self.assertIsNone(table.events[0].trigger_id)

    @patch(SAMPLE, side_effect=[1, 2, 3])
    def test_multiple_ichor_elixirs_stack_and_keep_one(self, sample):
        self.host.state.cards["e1"] = _make_elixir("e1", self.a)
        self.host.state.cards["e2"] = _make_elixir("e2", self.a)
        self.assertEqual(count_extra_planar_die_replacements(self.host.state, self.a), 2)
        table, staged, batch = resolve_planar_die_ability(
            self.table, self.host, self.a, ignored_indices=(1, 2),
        )
        self.assertEqual(sample.call_count, 3)
        self.assertEqual([r.face for r in batch.samples], ["chaos", "planeswalker", "blank"])
        self.assertEqual([r.face for r in batch.retained], ["chaos"])
        self.assertEqual(len(staged.state.stack), 0)
        self.assertEqual(table.events[0].occurrence.face, "chaos")
        self.assertEqual(len(table.events[0].chaos), 1)
        self.assertEqual(table.events[0].chaos[0].controller, self.a)

    def test_ichor_elixir_negative_zones_and_invalid_ignore_choices(self):
        self.host.state.cards["h1"] = _make_elixir("h1", self.a, zone="hand")
        self.host.state.cards["g1"] = _make_elixir("g1", self.a, zone="graveyard")
        self.host.state.cards["x1"] = _make_elixir("x1", self.a, zone="exile")
        self.host.state.cards["p1"] = _make_elixir("p1", self.a, zone="battlefield", phased_out=True)
        self.assertEqual(count_extra_planar_die_replacements(self.host.state, self.a), 0)

        samples = (PlanarRoll(self.a, "blank"), PlanarRoll(self.a, "chaos"))
        with self.assertRaises(ValueError):
            apply_planar_die_ignore_choice(samples, seat=self.a, chooser=self.a, extra_ignore_one=1, ignored_indices=())
        with self.assertRaises(ValueError):
            apply_planar_die_ignore_choice(samples, seat=self.a, chooser=self.a, extra_ignore_one=1, ignored_indices=(2,))
        with self.assertRaises(ValueError):
            apply_planar_die_ignore_choice((PlanarRoll(self.a, "blank"),), seat=self.a, chooser=self.a, extra_ignore_one=0, ignored_indices=(0,))
        with self.assertRaises(ValueError):
            apply_planar_die_ignore_choice(
                (PlanarRoll(self.a, "blank"), PlanarRoll(self.a, "chaos"), PlanarRoll(self.a, "planeswalker")),
                seat=self.a,
                chooser=self.a,
                extra_ignore_one=2,
                ignored_indices=(1, 1),
            )

    @patch(SAMPLE, side_effect=[2, 3])
    def test_multiplayer_isolation_and_privacy_projection(self, sample):
        # Opponent B controls Ichor Elixir; it must NOT apply to A's roll.
        self.host.state.cards["opp_elixir"] = _make_elixir("opp_elixir", self.b)
        self.assertEqual(count_extra_planar_die_replacements(self.host.state, self.a), 0)
        self.assertEqual(count_extra_planar_die_replacements(self.host.state, self.b), 1)

        # Even if A has Ichor Elixir, B cannot choose which roll A ignores.
        self.host.state.cards["my_elixir"] = _make_elixir("my_elixir", self.a)
        with self.assertRaises(ValueError):
            resolve_planar_die_ability(self.table, self.host, self.a, chooser=self.b, ignored_indices=(0,))
        sample.assert_not_called()

        _, _, batch = resolve_planar_die_ability(
            self.table, self.host, self.a, ignored_indices=(0,),
        )
        roller_view = batch.public_projection(self.a)
        opp_view = batch.public_projection(self.b)
        self.assertEqual(roller_view["ignored_faces"], ("planeswalker",))
        self.assertIsNone(opp_view["ignored_faces"])
        self.assertEqual(opp_view["retained_faces"], ("blank",))
        self.assertEqual(opp_view["numeric_results"], ())
        self.assertNotIn("seed", opp_view)

    def test_deterministic_replay_hash_with_real_rng(self):
        self.host.state.cards["e1"] = _make_elixir("e1", self.a)
        t1, h1, b1 = resolve_planar_die_ability(self.table, deepcopy(self.host), self.a, ignored_indices=(1,))
        t2, h2, b2 = resolve_planar_die_ability(self.table, deepcopy(self.host), self.a, ignored_indices=(1,))
        self.assertEqual(b1, b2)
        self.assertEqual(_replay_digest(t1, h1, b1), _replay_digest(t2, h2, b2))

        # Different explicit seed produces a deterministic batch from sample_planar_die_batch.
        s1 = sample_planar_die_batch(self.die, seed=99, instruction_key="planar:1:1", seat=self.a, extra_ignore_one=1)
        s2 = sample_planar_die_batch(self.die, seed=99, instruction_key="planar:1:1", seat=self.a, extra_ignore_one=1)
        self.assertEqual(s1, s2)
        self.assertEqual(len(s1), 2)

    def test_pinned_catalog_oracle_texts_and_eldrazi_temple_exactness(self):
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            self.skipTest("pinned catalog DB not configured")
        reg = load_default_capability_registry()
        with CardDatabase(pinned) as db:
            row = db.connection.execute(
                "SELECT oracle_id FROM cards WHERE name = ? LIMIT 1", ("Eldrazi Temple",),
            ).fetchone()
            self.assertIsNotNone(row)
            ir = compile_oracle_card(db.by_oracle_id(row[0]), capability_registry=reg, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertEqual((), ir.material_residuals)

            fp_row = db.connection.execute(
                "SELECT oracle_text FROM cards WHERE name = ? LIMIT 1", ("Fractured Powerstone",),
            ).fetchone()
            self.assertIsNotNone(fp_row)
            self.assertTrue(
                any(is_roll_planar_die_clause(line.partition(": ")[2]) for line in fp_row[0].splitlines() if ": " in line)
            )

            ie_row = db.connection.execute(
                "SELECT oracle_text FROM cards WHERE name = ? LIMIT 1", ("Ichor Elixir",),
            ).fetchone()
            self.assertIsNotNone(ie_row)
            self.assertTrue(any(is_extra_planar_die_ignore_one_clause(line) for line in ie_row[0].splitlines()))


if __name__ == "__main__":
    unittest.main()
