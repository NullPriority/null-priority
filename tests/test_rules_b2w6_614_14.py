"""Focused B2w6 live CommanderEngine tests for CR 614.14 linked replacement exiles."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION
from quorune.linked_ability_exile_state import card_has_current_exile_link
from quorune.linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from quorune.record import authoritative_state_hash
from quorune.replacement import apply_replacement, replacement_choice
from quorune.replacement_effects import ReplaceableEvent, ReplacementClass, ReplacementEffect
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_graveyard_play import EXILE_LINK_FIELD, PRIOR_CONTROL_FIELD, REPLACEMENT_HANDLER
from quorune.rules.void_counter_play import PERMISSIONS_FIELD, eligible_exile_card_refs
from scripts.build_test_database import build_fixture_database


VALGAVOTH = "Valgavoth, Terror Eater"
DAUTHI = "Dauthi Voidwalker"
FIXTURES = (
    "bound-effect-program-cards.json",
    "linked-graveyard-exile-play-cards.json",
    "state-qualified-zone-cards.json",
    "cast-target-copy-cards.json",
    "graveyard-exile-replacement-cards.json",
    "void-counter-play-cards.json",
    "entry-copy-cards.json",
    "face-up-exiled-card-owner-shuffle-cards.json",
    "victimize-cards.json",
)


class Cr614_14Wave6LiveTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b2w6-614-14.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in FIXTURES], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "CR 614.14 linked replacement exile",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    def _ready(self, game, *cards, mana=None, active="A"):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana or {}, active=active)
        self.checkpoint(game)

    def _live(self, game, card):
        return game.state.cards[card.object_id]

    def _link_source_id(self, game, card):
        current = self._live(game, card)
        self.assertEqual("exile", current.zone)
        links = current.annotations.get(LINKED_ABILITY_EXILE_ANNOTATION) or ()
        if not links:
            return None
        self.assertEqual(1, len(links))
        self.assertEqual(current.logical_object_id, links[0]["exiled"]["logical_object_id"])
        return links[0]["source"]["logical_object_id"]

    def _resolve_choosing(self, game, seat, source_ref):
        """Resolve stack, choosing source_ref on every replacement.order prompt."""
        saw_choice = False
        while True:
            pending = self.resolve(game)
            if pending is None:
                return saw_choice
            self.assertEqual(("replacement.order", [seat]), (pending.kind, pending.actors))
            saw_choice = True
            options = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["options"]
            matched = [row["id"] for row in options if f":{source_ref}:" in row["id"]]
            self.assertEqual(1, len(matched), f"expected {source_ref} in {options}")
            result = game.act("pilot:" + seat, {"action_id": "choose", "replacement": matched[0]})
            self.assertTrue(result.ok, result.summary)

    def _has_cast_offer(self, game, seat, card_ref):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return any(row.get("card") == card_ref and row.get("action") == "cast" for row in actions)

    def _reject_cast(self, game, seat, card_ref):
        self.priority(game, seat)
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action": "cast", "card": card_ref, "from": "exile", "pay": "auto"})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_b2w6_cr614_14_replacement_exile_links_direct_result_and_excludes_unrelated_exile(self):
        game = self.session(6141401)
        valgavoth = self.add(game.engine, VALGAVOTH, seat="A", ref="v-main")
        rip = self.add(game.engine, "Rest in Peace", seat="D", ref="rip-other")
        bear_linked = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear-linked")
        bear_other = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear-rip")
        removal_one = self.add(game.engine, "Murder", seat="B", zone="hand", ref="murder-1")
        removal_two = self.add(game.engine, "Murder", seat="B", zone="hand", ref="murder-2")
        game.state.players["B"].mana_pool.update({"C": 2, "B": 4})
        self._ready(game, valgavoth, rip, removal_one, removal_two, active="A")

        # Card 1: select Valgavoth's replacement -> direct result is linked to Valgavoth.
        self.cast_for(game, "B", removal_one, [bear_linked.ref])
        self.assertTrue(self._resolve_choosing(game, "B", valgavoth.ref))
        self.assertEqual(
            self._live(game, valgavoth).logical_object_id,
            self._link_source_id(game, bear_linked),
        )
        self.assertTrue(self._has_cast_offer(game, "A", bear_linked.ref))

        # Card 2: select Rest in Peace -> NOT linked to Valgavoth, cannot be cast by A.
        self.cast_for(game, "B", removal_two, [bear_other.ref])
        self.assertTrue(self._resolve_choosing(game, "B", rip.ref))
        self.assertIsNone(self._link_source_id(game, bear_other))
        self.assertFalse(self._has_cast_offer(game, "A", bear_other.ref))
        self._reject_cast(game, "A", bear_other.ref)

        # Replay preserves exact linked and unlinked exile states.
        expected_hash = authoritative_state_hash(game.state)
        game = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(game.state))
        self.assertEqual(
            self._live(game, valgavoth).logical_object_id,
            self._link_source_id(game, bear_linked),
        )
        self.assertIsNone(self._link_source_id(game, bear_other))
        self.cast_for(game, "A", bear_linked)
        self.assertEqual(38, game.state.players["A"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self._live(game, bear_linked).zone)
        self.replay(game, load=True)

    def test_b2w6_cr614_14_gained_paired_abilities_link_independently_on_copy(self):
        game = self.session(6141402)
        valgavoth = self.add(game.engine, VALGAVOTH, seat="A", ref="v-original")
        clone_card = self.add(game.engine, "Clone", seat="C", zone="hand", ref="c-copy")
        flicker = self.add(game.engine, "Flicker of Fate", seat="A", zone="hand", ref="flicker-v")
        bear_a = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear-for-a")
        bear_c = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear-for-c")
        kill_a = self.add(game.engine, "Murder", seat="B", zone="hand", ref="kill-a")
        kill_c = self.add(game.engine, "Murder", seat="B", zone="hand", ref="kill-c")
        game.state.players["B"].mana_pool.update({"C": 2, "B": 4})
        game.state.players["C"].mana_pool.update({"C": 3, "U": 1})
        self._ready(game, valgavoth, clone_card, flicker, kill_a, kill_c, mana={"C": 1, "W": 1}, active="C")

        # C casts Clone entering as a copy of A's Valgavoth (gaining the linked pair).
        self.cast_for(game, "C", clone_card)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["C"]), (pending.kind, pending.actors))
        decision = game.packet("pilot:C", full=True)["decision"]
        options = decision["ctx"]["options"]
        valgavoth_opt, = [
            row["id"] for row in options
            if valgavoth.ref in row["id"] and not row["id"].startswith("decline:")
        ]
        ok = scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "replacement": valgavoth_opt})
        self.assertIsNone(self.resolve(game))

        v_live = self._live(game, valgavoth)
        c_live = self._live(game, clone_card)
        self.assertEqual("battlefield", c_live.zone)
        self.assertNotEqual(v_live.logical_object_id, c_live.logical_object_id)

        # Card 1 goes to graveyard -> B chooses A's Valgavoth replacement.
        self.cast_for(game, "B", kill_a, [bear_a.ref])
        self.assertTrue(self._resolve_choosing(game, "B", valgavoth.ref))
        self.assertEqual(v_live.logical_object_id, self._link_source_id(game, bear_a))
        self.assertNotEqual(c_live.logical_object_id, self._link_source_id(game, bear_a))

        # Card 2 goes to graveyard -> B chooses C's Clone-as-Valgavoth replacement.
        self.cast_for(game, "B", kill_c, [bear_c.ref])
        self.assertTrue(self._resolve_choosing(game, "B", clone_card.ref))
        self.assertEqual(c_live.logical_object_id, self._link_source_id(game, bear_c))
        self.assertNotEqual(v_live.logical_object_id, self._link_source_id(game, bear_c))

        # On C's turn: C can cast bear_c (linked to Clone), NOT bear_a (linked to A's Valgavoth).
        self.assertTrue(self._has_cast_offer(game, "C", bear_c.ref))
        self.assertFalse(self._has_cast_offer(game, "C", bear_a.ref))
        self._reject_cast(game, "C", bear_a.ref)

        # Flicker A's original Valgavoth -> new incarnation loses link to bear_a, Clone's link is untouched!
        old_v_id = v_live.logical_object_id
        self.cast_for(game, "A", flicker, [valgavoth.ref])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(old_v_id, self._live(game, valgavoth).logical_object_id)

        game = self.replay(game, load=True)
        # C's gained pair still grants permission for bear_c.
        self.assertTrue(self._has_cast_offer(game, "C", bear_c.ref))
        # Old Valgavoth's exiled card is no longer linked to either the new Valgavoth or Clone.
        self.assertFalse(
            card_has_current_exile_link(
                self._live(game, bear_a),
                source_incarnation=self._live(game, valgavoth).logical_object_id,
                ability_pair=self._live(game, bear_a).annotations[LINKED_ABILITY_EXILE_ANNOTATION][0]["ability_pair"],
            )
        )
        self.assertFalse(self._has_cast_offer(game, "C", bear_a.ref))
        # C actually casts bear_c using Clone's gained linked permission and pays 2 life.
        self.cast_for(game, "C", bear_c)
        self.assertEqual(38, game.state.players["C"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "C", "B"), (
            self._live(game, bear_c).zone,
            self._live(game, bear_c).controller,
            self._live(game, bear_c).owner,
        ))
        self.replay(game, load=True)

    def test_b2w6_cr614_14_linked_replacement_vs_void_counter_nonlinked_isolation(self):
        game = self.session(6141403)
        valgavoth = self.add(game.engine, VALGAVOTH, seat="A", ref="v-iso")
        dauthi = self.add(game.engine, DAUTHI, seat="A", ref="d-iso")
        dauthi.acquired_control_turn_count = -1
        bear_v = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear-v")
        bear_d = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear-d")
        kill_v = self.add(game.engine, "Murder", seat="B", zone="hand", ref="kill-v")
        kill_d = self.add(game.engine, "Murder", seat="B", zone="hand", ref="kill-d")
        game.state.players["B"].mana_pool.update({"C": 2, "B": 4})
        self._ready(game, valgavoth, dauthi, kill_v, kill_d, active="A")

        # 1. Valgavoth replaces bear_v -> linked to Valgavoth, NO void counter.
        self.cast_for(game, "B", kill_v, [bear_v.ref])
        self.assertTrue(self._resolve_choosing(game, "B", valgavoth.ref))
        self.assertEqual(
            self._live(game, valgavoth).logical_object_id,
            self._link_source_id(game, bear_v),
        )
        self.assertEqual(0, self._live(game, bear_v).counters.get("void", 0))
        self.assertNotIn(bear_v.ref, eligible_exile_card_refs(game.engine, "A"))
        self.assertTrue(self._has_cast_offer(game, "A", bear_v.ref))

        # 2. Dauthi replaces bear_d -> void counter present, NO CR 614.14 link to Valgavoth.
        self.cast_for(game, "B", kill_d, [bear_d.ref])
        self.assertTrue(self._resolve_choosing(game, "B", dauthi.ref))
        self.assertIsNone(self._link_source_id(game, bear_d))
        self.assertEqual(1, self._live(game, bear_d).counters.get("void", 0))
        self.assertIn(bear_d.ref, eligible_exile_card_refs(game.engine, "A"))
        self.assertFalse(self._has_cast_offer(game, "A", bear_d.ref))
        self._reject_cast(game, "A", bear_d.ref)

        # Replay before activating Dauthi, then verify Dauthi only offers bear_d (not bear_v).
        game = self.replay(game, load=True)
        self.priority(game, "A")
        activate = game.act("pilot:A", {"action_id": f"activate:{dauthi.ref}:ab3", "pay": "auto"})
        self.assertTrue(activate.ok, activate.summary)
        self.resolve(game)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        offered_ids = {row["id"] for row in game.state.pending_decision.payload_by_actor["A"]["objects"]}
        self.assertIn(bear_d.ref, offered_ids)
        self.assertNotIn(bear_v.ref, offered_ids)
        choose = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [bear_d.ref]})
        self.assertIn("A", self._live(game, bear_d).annotations.get(PERMISSIONS_FIELD, {}))
        self.assertNotIn(PERMISSIONS_FIELD, self._live(game, bear_v).annotations)
        self.replay(game, load=True)

    def test_b2w6_cr614_14_redirected_and_reexiled_cards_lose_link_across_incarnations(self):
        # Part 1: replacement pipeline strips EXILE_LINK_FIELD if redirected away from exile.
        def _effect(eid, *ops):
            return ReplacementEffect(
                effect_id=eid,
                source_id="src",
                event_kind="zone.change",
                replacement_class=ReplacementClass.OTHER,
                conditions={},
                operations=tuple(ops),
                label=eid,
            )

        base = ReplaceableEvent(
            event_id="ev-614-14",
            kind="zone.change",
            affected_player="B",
            payload={"destination": "graveyard", PRIOR_CONTROL_FIELD: "B"},
        )
        key = REPLACEMENT_HANDLER + ":source:pair"
        marker = {
            "effect_id": key,
            "source": ContinuousObjectIdentity("obj-1", "log-1").to_dict(),
            "ability_pair": LINKED_ABILITY_BINDING_PREFIX + "a" * 24,
        }
        linked_eff = _effect(
            key,
            {"op": "set", "field": "destination", "value": "exile"},
            {"op": "set", "field": EXILE_LINK_FIELD, "value": marker},
        )
        to_hand = _effect("redirect-hand", {"op": "set", "field": "destination", "value": "hand"})
        back_to_exile = _effect("unrelated-exile", {"op": "set", "field": "destination", "value": "exile"})

        direct = apply_replacement(replacement_choice(base, (linked_eff,)), (linked_eff,), key)
        self.assertEqual(key, direct.payload[EXILE_LINK_FIELD]["effect_id"])
        diverted = apply_replacement(replacement_choice(direct, (to_hand,)), (to_hand,), "redirect-hand")
        reexiled = apply_replacement(replacement_choice(diverted, (back_to_exile,)), (back_to_exile,), "unrelated-exile")
        self.assertNotIn(EXILE_LINK_FIELD, reexiled.payload)

        # Part 2: live CommanderEngine re-exile gives a new incarnation that cannot rejoin the link.
        game = self.session(6141404)
        valgavoth = self.add(game.engine, VALGAVOTH, seat="A", ref="v-reexile")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear-reexile")
        kill = self.add(game.engine, "Murder", seat="B", zone="hand", ref="kill-reexile")
        pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand", ref="pull-back")
        rip = self.add(game.engine, "Rest in Peace", seat="D", ref="rip-reexile")
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="b-plains-for-pull")
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self._ready(game, valgavoth, kill, pull, rip, active="A")

        self.cast_for(game, "B", kill, [bear.ref])
        self.assertTrue(self._resolve_choosing(game, "B", valgavoth.ref))
        first_incarnation = self._live(game, bear).logical_object_id
        self.assertEqual(
            self._live(game, valgavoth).logical_object_id,
            self._link_source_id(game, bear),
        )
        self.assertTrue(self._has_cast_offer(game, "A", bear.ref))

        # Move bear from exile to graveyard while Rest in Peace is also on the battlefield.
        # Selecting Rest in Peace exiles bear via an unrelated replacement, so it must NOT link to Valgavoth.
        self.assertEqual("exile", self._live(game, bear).zone)
        self.assertFalse(self._live(game, bear).face_down)
        self.priority(game, "B")
        self.cast_for(game, "B", pull, [bear.ref])
        self.assertTrue(self._resolve_choosing(game, "B", rip.ref))
        self.assertEqual("exile", self._live(game, bear).zone)
        self.assertNotEqual(first_incarnation, self._live(game, bear).logical_object_id)
        self.assertIsNone(self._link_source_id(game, bear))
        self.assertFalse(self._has_cast_offer(game, "A", bear.ref))
        self._reject_cast(game, "A", bear.ref)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
