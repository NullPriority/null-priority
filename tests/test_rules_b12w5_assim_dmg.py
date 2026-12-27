"""Live-engine tests for CR 701.72a battlefield assimilation and CR 120.1/2/2b source_snapshot."""
from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import DB_PATH, ROOT
from fixture_db_support import attach_fixture_db_deck
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.phasing import commit_untap_phasing, phase_out_permanent, plan_untap_phasing
from quorune.record import authoritative_state_hash
from quorune.rules import linked_assimilation_chapters as linked
from quorune.rules.borg_assimilation import (
    AssimilationLink,
    assimilate_permanent,
    pair,
)
from quorune.rules.damage_snapshots import source_snapshot
from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT
from quorune.saga_progression import dispatch_saga_chapters
from quorune.semantics import SemanticRegistry
from quorune.trigger_processing import enqueue_trigger_batch
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database, read_card_fixture
from native_database_fixture import finish_bound_native_database

BORG_TEXT = (
    "Affinity for artifact creatures\n"
    "Whenever this Spacecraft enters or attacks, assimilate a creature card exiled with it. "
    "If you can't, exile up to one target creature. "
    "(To assimilate a card, put it onto the battlefield under your control with a +1/+1 counter. "
    "It's a Borg artifact creature and loses all other creature types.)\n"
    "Station\n12+ | Artifact creatures you control have flying."
)

SAGA_NAME = "The Best of Both Worlds"
SAGA_ID = "a53d9c36-a033-450b-a095-7645876c9ef3"


class RulesB12W5AssimilationAndDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = read_card_fixture(ROOT / "tests/fixtures/bound-effect-program-cards.json")
        cards = [
            r
            for r in base["cards"]
            if r["name"] in {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"}
        ]
        template = base["cards"][0]
        cards.append(
            {
                **template,
                "oracle_id": "a59b854c-0e04-4581-b9d3-1516263d7ace",
                "name": "Borg Cube",
                "type_line": "Artifact — Spacecraft",
                "mana_cost": "{5}{W}{B}",
                "cmc": 7,
                "oracle_text": BORG_TEXT,
                "power": "6",
                "toughness": "6",
                "colors": ["B", "W"],
                "color_identity": ["B", "W"],
                "keywords": ["Assimilate", "Affinity", "Station"],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925239",
                "name": "Model Myr",
                "type_line": "Artifact Creature — Myr",
                "mana_cost": "{1}",
                "cmc": 1,
                "oracle_text": "",
                "power": "2",
                "toughness": "2",
                "colors": [],
                "color_identity": [],
                "keywords": [],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925240",
                "name": "Model Relic",
                "type_line": "Artifact",
                "mana_cost": "{1}",
                "cmc": 1,
                "oracle_text": "",
                "power": None,
                "toughness": None,
                "colors": [],
                "color_identity": [],
                "keywords": [],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925241",
                "name": "Model Vehicle Myr",
                "type_line": "Artifact Creature — Vehicle Myr",
                "mana_cost": "{2}",
                "cmc": 2,
                "oracle_text": "",
                "power": "3",
                "toughness": "3",
                "colors": [],
                "color_identity": [],
                "keywords": [],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925242",
                "name": "Model Ember Mage",
                "type_line": "Creature — Human Wizard",
                "mana_cost": "{1}{R}",
                "cmc": 2,
                "oracle_text": "",
                "power": "2",
                "toughness": "1",
                "colors": ["R"],
                "color_identity": ["R"],
                "keywords": ["Haste"],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925243",
                "name": "Model Bolt",
                "type_line": "Instant",
                "mana_cost": "{R}",
                "cmc": 1,
                "oracle_text": "",
                "power": None,
                "toughness": None,
                "colors": ["R"],
                "color_identity": ["R"],
                "keywords": [],
            }
        )
        fixture = folder / "b12w5.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf8")
        db = folder / "b12w5.sqlite3"
        build_fixture_database([fixture], db)
        finish_bound_native_database(cls, db, deck_name="B12w5")

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "db") and hasattr(cls.db, "close"):
            cls.db.close()
        cls.temporary.cleanup()

    def _saga_game(self, seed, *bodies):
        if self.db is type(self).db:
            attach_fixture_db_deck(self, DB_PATH, "Assimilation chapters", commander="Isamaru, Hound of Konda",
                                   land="Plains", land_count=30)
            self.addCleanup(self.db.close)
        game = self.session(seed)
        saga = self.add(game.engine, SAGA_NAME, zone="hand", ref="saga")
        victims = [self.add(game.engine, name, seat=seat, ref="body-" + seat)
                   for seat, name in zip("BCD", bodies, strict=False)]
        return game, saga, victims

    def _cast_saga(self, game, saga, target=None):
        scenario.prepare_checkpoint(self, game, saga, mana={"C": 4, "U": 1, "W": 1})
        self.cast(game, "A", saga)
        decision = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        if target is not None:
            self.target(game, "A", [target.ref])

    def _renew_priority(self, game, *, after_draw=False):
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.priority_passes = []
        if after_draw:
            from quorune.turn_step_owner import TURN_STEPS

            game.state.phase, game.state.step = "beginning", "draw"
            game.state.phase_index = TURN_STEPS.index(("beginning", "draw"))
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)

    def _cross_chapter(self, game, saga, chapter):
        source = game.state.cards[saga.object_id]
        source.counters["lore"] = chapter
        batch = []
        dispatch_saga_chapters(game.engine, source, previous_lore=chapter - 1, trigger_batch=batch)
        self.assertEqual([f"saga.chapter.{chapter}"], [item.context["event"] for item in batch])
        enqueue_trigger_batch(game.engine, batch)
        self._renew_priority(game)

    def _copy_chapter(self, game, target=None, *, controller="A"):
        original = game.state.stack[-1]
        refs = [] if target is None else [target.ref]
        copy = game.engine._copy_stack_item(
            controller=controller, target=original, targets=refs,
            target_groups={"target_0": refs} if refs else {}, reason="Copy the chapter",
        )
        self.assertEqual((original.ref, original.source_object_id, original.context["source_logical_object_id"]),
                         (copy.context["copied_from_stack"], copy.source_object_id, copy.context["source_logical_object_id"]))
        self._renew_priority(game)

    @staticmethod
    def _set_types(game, target, *types):
        from quorune.continuous_effect_model import ContinuousOperation, Layer
        from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

        create_resolution_continuous_effect(
            game.engine, source=ResolutionEffectSource(stack_ref="change-type"), targets=(target,),
            layer=Layer.TYPE, sublayer="4", operations=(ContinuousOperation("set_types", types, field="card_types"),),
        )

    def test_sagaborg_progression_and_sacrifice(self):
        game, saga, (bear,) = self._saga_game(70172401, "Grizzly Bears")
        self._cast_saga(game, saga, bear)
        self.assertEqual(1, game.state.cards[saga.object_id].counters["lore"])
        self.assertEqual("saga.chapter.1", game.state.stack[-1].context["event"])
        self.assertIsNone(self.resolve(game))
        for number in (2, 3):
            self._renew_priority(game, after_draw=True)
            self.until(game, lambda s: bool(s.state.stack))
            current = game.state.cards[saga.object_id]
            self.assertEqual(("battlefield", number), (current.zone, current.counters["lore"]))
            self.assertEqual([f"saga.chapter.{number}"], [item.context["event"] for item in game.state.stack])
            if number == 3:
                game.engine.change_control(saga.object_id, "C", reason="Change control with III pending")
                self._renew_priority(game)
            self.assertIsNone(self.resolve(game))
            self.replay(game)
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
        self.assertIn(saga.object_id, game.state.players["A"].zones["graveyard"])
        self.assertEqual(1, sum(event.code == "state.saga_sacrificed" for event in game.state.events))
        self.assertEqual("B", game.state.cards[bear.object_id].controller)

        game, saga, _ = self._saga_game(70172402)
        scenario.prepare_checkpoint(self, game, saga, mana={"C": 4, "U": 1, "W": 1})
        self.cast(game, "A", saga)
        self.assertIsNone(self.resolve(game))  # No legal chapter I target.
        source = game.state.cards[saga.object_id]
        source.counters["lore"] = 3
        batch = []
        dispatch_saga_chapters(game.engine, source, previous_lore=1, trigger_batch=batch)
        self.assertEqual([2, 3], [item.context["chapter"] for item in batch])
        enqueue_trigger_batch(game.engine, batch)
        self._renew_priority(game)
        self.until(game, lambda s: len(s.state.stack) == 2)
        self.assertEqual("battlefield", game.state.cards[saga.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)

    def test_sagaborg_target_and_resolution(self):
        for i, change in enumerate(("controller", "artifact", "noncreature", "new incarnation")):
            with self.subTest(change=change):
                game, saga, (bear, metal, other) = self._saga_game(70172410 + i, "Grizzly Bears", "Memnite", "Dryad Arbor")
                own = self.add(game.engine, "Grizzly Bears", ref="own")
                land = self.add(game.engine, "Plains", seat="C", ref="land")
                self._cast_saga(game, saga)
                schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
                self.assertEqual({bear.ref, other.ref}, set(schema["legal_refs"]))
                for invalid in (metal, own, land):
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "choose", "targets": [invalid.ref]},
                    )
                self.target(game, "A", [bear.ref])
                victim = game.state.cards[bear.object_id]
                if change == "controller":
                    game.engine.change_control(victim.object_id, "A", reason="No longer opposing")
                elif change == "new incarnation":
                    game.engine.move_card(victim.object_id, "exile", log=False)
                    game.engine.move_card(victim.object_id, "battlefield", controller="B", log=False)
                else:
                    self._set_types(game, victim, *("Artifact", "Creature") if change == "artifact" else ("Enchantment",))
                self._renew_priority(game)
                self.assertIsNone(self.resolve(game))
                victim = game.state.cards[bear.object_id]
                self.assertEqual("A" if change == "controller" else "B", victim.controller)
                self.assertNotIn("+1/+1", victim.counters)
                self.assertNotIn("borg", game.engine._effective_type_parts(victim)[1])
                self.assertEqual("D", game.state.cards[other.object_id].controller)

    def test_sagaborg_control_counters_types(self):
        for i, (name, types, subtypes, supers, count) in enumerate((
            ("Dryad Arbor", {"land", "artifact", "creature"}, {"forest", "borg"}, set(), 1),
            ("Isamaru, Hound of Konda", {"artifact", "creature"}, {"borg"}, {"legendary"}, 2),
        )):
            with self.subTest(name=name):
                game, saga, (victim,) = self._saga_game(70172420 + i, name)
                if count == 2:
                    self.add(game.engine, "Hardened Scales")
                original = victim.logical_object_id
                self._cast_saga(game, saga, victim)
                self.assertIsNone(self.resolve(game))
                moved = game.state.cards[victim.object_id]
                self.assertEqual(("A", "B", original, count),
                                 (moved.controller, moved.owner, moved.logical_object_id, moved.counters["+1/+1"]))
                self.assertEqual((types, subtypes, supers), game.engine._effective_type_parts(moved))
                self.replay(game, load=True)

    def test_sagaborg_anthem_snapshot_and_cleanup(self):
        game, saga, (bear, enemy) = self._saga_game(70172430, "Grizzly Bears", "Memnite")
        metal = self.add(game.engine, "Memnite", ref="friendly")
        ordinary = self.add(game.engine, "Grizzly Bears", ref="plain")
        self._cast_saga(game, saga, bear)
        self.assertIsNone(self.resolve(game))

        def stats(card):
            return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

        self._cross_chapter(game, saga, 2)
        before = self.add(game.engine, "Memnite", ref="before")
        self._renew_priority(game)
        self.assertIsNone(self.resolve(game))
        after = self.add(game.engine, "Memnite", ref="after")
        game.engine.change_control(metal.object_id, "D", reason="Transfer a recipient")
        game.engine.change_control(enemy.object_id, "A", reason="Transfer a nonrecipient")
        self.assertEqual([(5, 5), (3, 3), (3, 3), (2, 2), (1, 1), (1, 1)],
                         list(map(stats, (bear, metal, before, ordinary, enemy, after))))
        self._renew_priority(game)
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertEqual([(3, 3), (1, 1), (1, 1)], list(map(stats, (bear, metal, before))))
        self.replay(game)

    def test_sagaborg_chapter_copies(self):
        game, saga, (first, second, third) = self._saga_game(70172440, "Grizzly Bears", "Dryad Arbor", "Grizzly Bears")
        self._cast_saga(game, saga, first)
        self._copy_chapter(game, second, controller="B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A", "B"], [game.state.cards[c.object_id].controller for c in (first, second)])
        self._cross_chapter(game, saga, 1)
        self.target(game, "A", [third.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[third.object_id].controller)
        self._cross_chapter(game, saga, 3)
        self._copy_chapter(game, controller="D")
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[saga.object_id].zone)
        returned = [game.state.cards[c.object_id] for c in (first, second, third)]
        self.assertEqual(["B", "C", "D"], [card.controller for card in returned])
        self.assertEqual([2, 2, 2], [card.zone_change_counter for card in returned])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([2, 2, 2], [game.state.cards[c.object_id].zone_change_counter for c in returned])
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
        self.replay(game, load=True)

    def test_sagaborg_link_lifetime_and_identity(self):
        game, saga, (bear, dryad, phased) = self._saga_game(70172450, "Grizzly Bears", "Dryad Arbor", "Grizzly Bears")
        self._cast_saga(game, saga, bear)
        for card in (dryad, phased):
            self._copy_chapter(game, card)
        self.assertIsNone(self.resolve(game))
        engine = game.engine
        foreign = self.add(engine, SAGA_NAME, ref="foreign-saga")
        foreign.counters["lore"] = 1
        self._cross_chapter(game, foreign, 3)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A"] * 3, [game.state.cards[c.object_id].controller for c in (bear, dryad, phased)])

        engine.move_card(dryad.object_id, "exile", log=False)
        engine.move_card(dryad.object_id, "battlefield", controller="C", log=False)
        current = game.state.cards[phased.object_id]
        phase_out_permanent(engine, ContinuousObjectIdentity(current.object_id, current.logical_object_id),
                            actor="A", reason="Temporarily unavailable")
        current = game.state.cards[bear.object_id]
        self._set_types(game, current, "Enchantment")
        engine.change_control(current.object_id, "D", reason="Lose control before III")
        self.assertEqual({"enchantment"}, engine._effective_type_parts(current)[0])
        self.assertNotIn("borg", engine._effective_type_parts(current)[1])
        self._cross_chapter(game, saga, 3)
        engine.move_card(saga.object_id, "graveyard", log=False)
        self._renew_priority(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([2, 2, 0], [game.state.cards[c.object_id].zone_change_counter for c in (bear, dryad, phased)])
        self.assertEqual("B", game.state.cards[bear.object_id].controller)
        self.assertTrue(game.state.cards[phased.object_id].phased_out)
        self.replay(game, load=True)

        game, saga, (bear,) = self._saga_game(70172451, "Grizzly Bears")
        self._cast_saga(game, saga, bear)
        old = game.state.cards[saga.object_id].logical_object_id
        game.engine.move_card(saga.object_id, "exile", log=False)
        self._renew_priority(game)
        self.assertIsNone(self.resolve(game))  # The original I survives its source.
        self.assertEqual("A", game.state.cards[bear.object_id].controller)
        game.engine.move_card(saga.object_id, "battlefield", controller="A", semantic_events=False, log=False)
        self.assertNotEqual(old, game.state.cards[saga.object_id].logical_object_id)
        self._cross_chapter(game, saga, 3)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A", 0), (game.state.cards[bear.object_id].controller,
                                    game.state.cards[bear.object_id].zone_change_counter))

    def test_sagaborg_batch_exile_and_owner_return(self):
        game, saga, (first, second) = self._saga_game(70172460, "Grizzly Bears", "Dryad Arbor")
        self._cast_saga(game, saga, first)
        self._copy_chapter(game, second)
        self.assertIsNone(self.resolve(game))
        self._cross_chapter(game, saga, 3)
        group = {first.object_id, second.object_id}
        moves = []
        original = ZoneTransitionOwner.move_cards_simultaneously

        def watch(owner, changes, **options):
            touched = [(oid, zone) for oid, zone in changes if oid in group]
            if touched:
                moves.append(({game.state.cards[oid].zone for oid in group}, set(touched)))
            return original(owner, changes, **options)

        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", watch):
            self.assertIsNone(self.resolve(game))
        self.assertEqual([
            ({"battlefield"}, {(oid, "exile") for oid in group}),
            ({"exile"}, {(oid, "battlefield") for oid in group}),
        ], moves)
        for victim, seat in ((first, "B"), (second, "C")):
            current = game.state.cards[victim.object_id]
            self.assertEqual(("battlefield", seat, seat, 2),
                             (current.zone, current.controller, current.owner, current.zone_change_counter))
            self.assertNotIn("+1/+1", current.counters)
            self.assertNotIn("borg", game.engine._effective_type_parts(current)[1])
        self.replay(game, load=True)

    def test_sagaborg_attachments_tokens_and_redirects(self):
        game, saga, (bear, token, diverted) = self._saga_game(
            70172470, "Grizzly Bears", "Grizzly Bears", "Grizzly Bears",
        )
        token.is_token, token.object_kind = True, "token"
        aura = self.add(game.engine, "Pacifism", seat="C")
        equipment = self.add(game.engine, "Bonesplitter", seat="B")
        for card in (aura, equipment):
            card.attached_to = bear.object_id
            bear.attachments.append(card.object_id)
        self._cast_saga(game, saga, bear)
        for target in (token, diverted):
            self._copy_chapter(game, target)
        self.assertIsNone(self.resolve(game))
        self._cross_chapter(game, saga, 3)
        original = ZoneTransitionOwner.move_cards_simultaneously
        arrivals = []

        # Inject an outbound diversion to check the committed-exile filter alone.
        def redirect(owner, changes, **options):
            changes = tuple((oid, "graveyard" if oid == diverted.object_id and zone == "exile" else zone)
                            for oid, zone in changes)
            arrivals.extend(oid for oid, zone in changes if zone == "battlefield")
            return original(owner, changes, **options)

        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", redirect):
            self.assertIsNone(self.resolve(game))
        self.assertEqual([bear.object_id], arrivals)
        self.assertEqual("graveyard", game.state.cards[diverted.object_id].zone)
        self.assertNotIn(token.object_id, game.state.players["C"].zones["battlefield"])
        self.assertNotIn(token.object_id, game.state.players["A"].zones["battlefield"])
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        current = game.state.cards[equipment.object_id]
        self.assertEqual(("battlefield", None), (current.zone, current.attached_to))
        self.assertFalse(game.state.cards[bear.object_id].attachments)

        # On the actual return, CR 616 lets the prospective controller choose
        # between competing Priests. Applying one removes the other from consideration.
        for chosen in ("priest-C", "priest-D"):
            with self.subTest(first_replacement=chosen):
                game, saga, (victim,) = self._saga_game(70172471, "Grizzly Bears")
                for seat in ("C", "D"):
                    priest = self.add(game.engine, "Containment Priest", seat=seat, ref="priest-" + seat)
                    self.assert_closed(game, priest)
                self._cast_saga(game, saga, victim)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("A", game.state.cards[victim.object_id].controller)
                self._cross_chapter(game, saga, 3)
                pending = self.resolve(game)
                self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
                exiled = game.state.cards[victim.object_id]
                self.assertEqual(("exile", "B", 1), (exiled.zone, exiled.owner, exiled.zone_change_counter))
                exile_id = exiled.logical_object_id
                game = self.replay(game, load=True)
                self.assertEqual(exile_id, game.state.cards[victim.object_id].logical_object_id)
                decision = game.packet("pilot:B", full=True)["decision"]
                self.assertEqual("replacement.order", decision["kind"])
                options = decision["ctx"]["options"]
                self.assertCountEqual(["priest-C", "priest-D"], [row["source"] for row in options])
                option, = [row for row in options if row["source"] == chosen]
                command = {"action_id": "choose", "replacement": option["id"]}
                for actor in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    assert_rejected_action_preserves_state_hash(self, game, actor, command)
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:B", {**command, "replacement": "forged"},
                )
                scenario.accepted_action(self, game.act, "pilot:B", command)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[victim.object_id]
                self.assertEqual(("exile", "B", 2), (current.zone, current.owner, current.zone_change_counter))
                self.assertNotEqual(exile_id, current.logical_object_id)
                applied = [event.details for event in game.state.events
                           if event.code == "replacement.apply" and event.details.get("object") == current.ref]
                self.assertEqual([(chosen, option["id"], "battlefield", "exile")], [
                    (row["source"], row["effect_id"], row["replaced_destination"], row["destination"])
                    for row in applied
                ])
                self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
                self.replay(game, load=True)

    def test_sagaborg_authority_and_privacy(self):
        game, saga, (bear, other) = self._saga_game(70172480, "Grizzly Bears", "Dryad Arbor")
        private = self.add(game.engine, "Grizzly Bears", zone="hand", seat="B", ref="hidden-defender")
        self._cast_saga(game, saga)
        for actor in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(actor, full=True)
            self.assertNotIn(private.ref, json.dumps(packet))
            if actor != "pilot:A":
                self.assertNotIn("target_schema", (packet.get("decision") or {}).get("ctx", {}))
        for principal, selected in (("pilot:D", [bear.ref]), ("spectator", [bear.ref]), ("pilot:A", []),
                                    ("pilot:A", [private.ref]), ("pilot:A", [bear.ref, other.ref]), ("pilot:A", [False])):
            assert_rejected_action_preserves_state_hash(
                self, game, principal, {"action_id": "choose", "targets": selected},
            )
        self.target(game, "A", [bear.ref])
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "choose", "targets": [other.ref]},
        )
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A", "C"], [game.state.cards[c.object_id].controller for c in (bear, other)])
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertIn(bear.ref, packet)
            self.assertNotIn(private.ref, packet)
        self.replay(game)

    def test_sagaborg_rollback_and_replay(self):
        game, saga, (victim,) = self._saga_game(70172490, "Grizzly Bears")
        self._cast_saga(game, saga)
        game = self.replay(game, load=True)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.target(game, "A", [victim.ref])
        for chapter, hook in ((1, "quorune.rules.borg_entry_setting.commit_permanent_type_change"),
                              (3, "quorune.linked_exile_return.return_linked_exiled_objects")):
            if chapter == 3:
                self._cross_chapter(game, saga, 3)
            for _ in range(3):
                scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
            principal, = game.pending_principals()
            seen = []

            def abort(*args, **kwargs):
                card = game.state.cards[victim.object_id]
                seen.append((card.zone, card.controller, card.counters.get("+1/+1")))
                raise GameRuleError("Rollback a partially resolved chapter")

            with patch(hook, side_effect=abort):
                assert_rejected_action_preserves_state_hash(self, game, principal, {"action_id": "pass"})
            if chapter == 1:
                self.assertEqual([("battlefield", "A", 1)], seen)
            else:
                self.assertEqual(["exile"], [row[0] for row in seen])
            current = game.state.cards[victim.object_id]
            self.assertEqual(("battlefield", "B" if chapter == 1 else "A", 0),
                             (current.zone, current.controller, current.zone_change_counter))
            self.assertIsNone(self.resolve(game))
            game = self.replay(game, load=True)
        result = game.state.cards[victim.object_id]
        self.assertEqual(("B", 2), (result.controller, result.zone_change_counter))
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)

    def _chapter_program(self):
        record = self.db.by_oracle_id(SAGA_ID)
        return compile_best_available_card_program(
            self.db, record, semantic_registry=SemanticRegistry(),
            capability_registry=self.registry, capability_profile="commander_review",
        )

    def test_sagaborg_paired_program_denial(self):
        game, source, _ = self._saga_game(70172500)
        self.assert_closed(game, source)
        whole = self._chapter_program()
        binding = dict(capability_registry=self.registry, profile="commander_review")
        abilities = whole.abilities
        first, last = sorted((p for p in abilities if linked.uses_instruction(p)), key=lambda p: p.event)
        self.assertEqual(first.effects[0]["binding_id"], last.effects[0]["binding_id"])
        linked.validate_chapter_group(abilities)
        before = authoritative_state_hash(game.state)
        middle, = [p for p in abilities if p.event == "saga.chapter.2"]
        for missing in (first, middle, last):
            partial = type(whole).create(
                compiler_version=whole.compiler_version, oracle_id=whole.oracle_id, card_name=whole.card_name,
                faces=whole.faces, oracle_source_hash=whole.oracle_source_hash,
                rulings_source_hash=whole.rulings_source_hash, residuals=whole.residuals, provenance=whole.provenance,
                abilities=[p for p in abilities if p != missing],
            )
            report = bind_card_program_runtime(partial, **binding)
            self.assertFalse(report["strict_capability_ready"])
            self.assertTrue(any("assimilation" in reason for reason in report["blockers"]), report["blockers"])

        for changed in (
            replace(middle, provenance={**middle.provenance, "face_id": "back"}),
            replace(middle, provenance={**middle.provenance, "source_oracle_hash": "0" * 64}),
            replace(middle, provenance={**middle.provenance, "granted_only": True}),
            replace(middle, effects=[]),
        ):
            with self.assertRaises(ValueError):
                linked.validate_chapter_group((first, changed, last))
        with self.assertRaises(ValueError):
            linked.validate_chapter_group((first, middle, middle, last))

        for altered in (
            replace(first, target_schema={**first.target_schema, "types_none": []}),
            replace(first, target_schema={**first.target_schema, "count": True}),
            replace(first, effects=[{**first.effects[0], linked.FIELD: True}]),
            replace(first, effects=[{**first.effects[0], "card": "$source"}]),
            replace(last, effects=[{**last.effects[0], "binding_id": pair("foreign", "front", 1)}]),
            replace(last, effects=[{**last.effects[0], "extra": True}]),
            replace(last, provenance={**last.provenance, "face_id": "back"}),
            replace(last, event="saga.chapter.2"),
        ):
            self.assertFalse(bind_semantic_program_runtime(altered, **binding)["strict"])
            with self.assertRaises(ValueError):
                linked.validate_chapter_group((last if altered.ability_id == first.ability_id else first, middle, altered))
        with self.assertRaises(ValueError):
            linked.validate_chapter_group((first, middle, last, last))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_sagaborg_source_and_dependency_controls(self):
        game, source, _ = self._saga_game(70172510)
        record = self.db.lookup(SAGA_NAME, fuzzy=False)
        self.assertEqual((SAGA_ID, "{4}{W}{U}", "Enchantment — Saga"),
                         (record.oracle_id, record.mana_cost, record.type_line))
        rulings = self.db.rulings(record)
        self.assertEqual(4, len(rulings))
        for text in ("ability was copied", "Equipment attached", "no longer a Borg", "Forest Borg"):
            self.assertTrue(any(text in ruling.comment for ruling in rulings), text)
        ir = self.assert_requires_capability(SAGA_ID, linked.CAPABILITY)
        first, middle, last = ir.faces[0].nodes
        for i, node in enumerate((first, middle, last), start=1):
            self.assertEqual(f"saga.chapter.{i}", node.event)
            self.assertEqual(record.oracle_text.splitlines()[i], node.text)
            self.assertEqual(node.text, record.oracle_text[node.span.start:node.span.end])
            self.assertTrue(node.lowerable and node.exact)
            self.assertEqual(i != 2, linked.CAPABILITY in node.capability_dependencies)
        self.assertEqual(linked.target_schema(), first.target_schema)
        self.assertIsNone(last.target_schema)
        self.assert_closed(game, source)
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        for old, new in (("nonartifact creature", "creature"), ("an opponent controls", "you control"),
                         ("with this Saga", "with another Saga"), ("its owner's control", "your control")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)
        unregistered = compile_oracle_card(record, capability_registry=None)
        self.assertNotEqual("exact", unregistered.status)
        face, = unregistered.faces
        for chapter, node in enumerate(face.nodes, start=1):
            blockers = {b for r in face.residuals if r.span == node.span for b in r.blockers}
            self.assertIn("mechanic:trigger-event-saga-chapter", blockers)
            self.assertEqual(chapter != 2, "capability:" + linked.CAPABILITY in blockers)
            if chapter != 2:
                self.assertFalse(node.exact)
                for dependency in linked.dependencies(chapter):
                    self.assertIn("capability:" + dependency, blockers)
        binding = dict(capability_registry=self.registry, profile="commander_review")
        whole = self._chapter_program()
        report = bind_card_program_runtime(whole, **binding)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        for ability in whole.abilities:
            if not linked.uses_instruction(ability):
                continue
            for withheld in linked.dependencies(ability.effects[0][linked.FIELD]):
                dependencies = [dep for dep in ability.capability_dependencies if dep != withheld]
                altered = replace(ability, capability_dependencies=dependencies,
                                  capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
                denied = bind_semantic_program_runtime(altered, **binding)
                self.assertFalse(denied["strict"], withheld)
                self.assertIn("capability:undeclared_runtime_dependency:" + withheld, denied["blockers"])

    def test_701_72a_assimilate_battlefield_creature_and_replay(self) -> None:
        game = self.session(925301)
        engine = game.engine
        source = self.add(engine, "Borg Cube")
        victim = self.add(engine, "Model Myr", seat="B")
        link = AssimilationLink(
            ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            pair(source.oracle_id, "front", 2),
        )
        self.checkpoint(game)
        ref = assimilate_permanent(
            engine,
            "A",
            victim.ref,
            source_ref=source.ref,
            link=link,
        )
        self.assertEqual(victim.ref, ref)
        result = game.state.cards[victim.object_id]
        self.assertEqual(("battlefield", "A", "B", 1), (result.zone, result.controller, result.owner, result.counters.get("+1/+1")))
        types, subtypes, _ = engine._type_parts(engine._effective_card_data(result)["type_line"])
        self.assertTrue({"artifact", "creature"} <= types)
        self.assertIn("borg", subtypes)
        self.assertNotIn("myr", subtypes)
        self.assertEqual((result,), link.current(game.state))

        self.checkpoint(game)
        game = self.replay(game, load=True)
        result = game.state.cards[victim.object_id]
        self.assertEqual(("battlefield", "A", "B", 1), (result.zone, result.controller, result.owner, result.counters.get("+1/+1")))
        types, subtypes, _ = game.engine._type_parts(game.engine._effective_card_data(result)["type_line"])
        self.assertTrue({"artifact", "creature"} <= types)
        self.assertIn("borg", subtypes)
        self.assertNotIn("myr", subtypes)
        self.assertEqual((result,), link.current(game.state))

    def test_701_72a_noncreature_artifact_and_vehicle_subtype_preservation(self) -> None:
        game = self.session(925302)
        engine = game.engine
        source = self.add(engine, "Borg Cube")
        relic = self.add(engine, "Model Relic", seat="C")
        vehicle = self.add(engine, "Model Vehicle Myr", seat="D")

        self.assertEqual(relic.ref, assimilate_permanent(engine, "A", relic.ref, source_ref=source.ref))
        self.assertEqual(vehicle.ref, assimilate_permanent(engine, "A", vehicle.ref, source_ref=source.ref))

        relic_card = game.state.cards[relic.object_id]
        self.assertEqual(("A", 1), (relic_card.controller, relic_card.counters.get("+1/+1")))
        r_types, r_subtypes, _ = engine._type_parts(engine._effective_card_data(relic_card)["type_line"])
        self.assertTrue({"artifact", "creature"} <= r_types)
        self.assertEqual({"borg"}, r_subtypes)

        vehicle_card = game.state.cards[vehicle.object_id]
        self.assertEqual(("A", 1), (vehicle_card.controller, vehicle_card.counters.get("+1/+1")))
        v_types, v_subtypes, _ = engine._type_parts(engine._effective_card_data(vehicle_card)["type_line"])
        self.assertTrue({"artifact", "creature"} <= v_types)
        self.assertIn("borg", v_subtypes)
        self.assertIn("vehicle", v_subtypes)
        self.assertNotIn("myr", v_subtypes)

    def test_701_72a_negative_cases_leave_state_unchanged(self) -> None:
        game = self.session(925303)
        engine = game.engine
        source = self.add(engine, "Borg Cube")
        exiled = self.add(engine, "Model Myr", seat="B", zone="exile")
        yard = self.add(engine, "Model Relic", seat="C", zone="graveyard")
        phased = self.add(engine, "Model Myr", seat="B", ref="phased-myr")
        phase_out_permanent(
            engine,
            ContinuousObjectIdentity(phased.object_id, phased.logical_object_id),
            actor="B",
            reason="Phase out for test",
        )
        live = self.add(engine, "Model Myr", seat="D", ref="live-myr")
        before = authoritative_state_hash(game.state)

        for card in (exiled, yard, phased):
            with self.subTest(card=card.ref), self.assertRaises(GameRuleError):
                assimilate_permanent(engine, "A", card.ref, source_ref=source.ref)
        with self.assertRaises(GameRuleError):
            assimilate_permanent(engine, "Z", live.ref, source_ref=source.ref)
        for bad_source in ("", "$source"):
            with self.subTest(bad_source=bad_source), self.assertRaises(ValueError):
                assimilate_permanent(engine, "A", live.ref, source_ref=bad_source)
        with self.assertRaises(ValueError):
            assimilate_permanent(engine, "A", live.ref, source_ref=source.ref, link="not-a-link")

        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_701_72a_repeat_assimilation_phasing_and_zone_change_link_interaction(self) -> None:
        game = self.session(925304)
        engine = game.engine
        source = self.add(engine, "Borg Cube")
        victim = self.add(engine, "Model Myr", seat="B")
        link = AssimilationLink(
            ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            pair(source.oracle_id, "front", 2),
        )

        # Assimilating the same permanent twice creates distinct Layer 4 effects and adds +1/+1 each time.
        self.assertEqual(victim.ref, assimilate_permanent(engine, "A", victim.ref, source_ref=source.ref, link=link))
        self.assertEqual(victim.ref, assimilate_permanent(engine, "A", victim.ref, source_ref=source.ref, link=link))
        card = game.state.cards[victim.object_id]
        self.assertEqual(("A", 2), (card.controller, card.counters.get("+1/+1")))
        self.assertEqual((card,), link.current(game.state))

        # Control change does not break link; phasing out hides it until phasing back in.
        identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        engine.change_control(card.object_id, "C", reason="Temporary control")
        self.assertEqual("C", card.controller)
        self.assertEqual((card,), link.current(game.state))
        phase_out_permanent(engine, identity, actor="C", reason="Phase out")
        self.assertEqual((), link.current(game.state))
        game.state.active_player = "C"
        commit_untap_phasing(engine, plan_untap_phasing(engine, "C"))
        self.assertEqual((card,), link.current(game.state))

        # Leaving and returning to battlefield creates a new incarnation, clearing the link.
        moves = ZoneTransitionOwner(engine)
        moves.move_card(card.object_id, "exile")
        moves.move_card(card.object_id, "battlefield", controller="B")
        self.assertEqual((), link.current(game.state))

    def test_120_source_snapshot_resolves_stack_spell_ability_lki_and_hidden_info(self) -> None:
        game = self.session(925305)
        engine = game.engine
        mage = self.add(engine, "Model Ember Mage", seat="A")
        bolt = self.add(engine, "Model Bolt", seat="A", zone="hand")
        game.state.players["A"].zones["hand"].remove(bolt.object_id)
        bolt.zone = "stack"
        hidden = self.add(engine, "Model Ember Mage", seat="B", ref="face-down-mage")
        hidden.face_down = True

        # 1. Spell on stack resolved via card_object_id.
        spell_item = StackItem(
            stack_id="stack-spell-1",
            ref="stack:spell-1",
            kind="spell",
            controller="A",
            label="Model Bolt",
            card_object_id=bolt.object_id,
        )
        game.state.stack.append(spell_item)
        spell_snap = source_snapshot(engine, spell_item.ref, controller="A")
        self.assertTrue(spell_snap.characteristics_known)
        self.assertEqual(bolt.object_id, spell_snap.object_id)
        self.assertEqual(("instant",), spell_snap.types)
        self.assertEqual(("R",), spell_snap.colors)

        # 2. Ability on stack resolved via source_object_id (previously fell back to unrepresented:).
        ability_item = StackItem(
            stack_id="stack-abil-1",
            ref="stack:abil-1",
            kind="activated_ability",
            controller="A",
            label="Model Ember Mage ability",
            card_object_id=None,
            source_object_id=mage.object_id,
            context={"source_logical_object_id": mage.logical_object_id},
        )
        game.state.stack.append(ability_item)
        abil_snap = source_snapshot(engine, ability_item.ref, controller="A")
        self.assertTrue(abil_snap.characteristics_known)
        self.assertEqual(mage.object_id, abil_snap.object_id)
        self.assertEqual(mage.logical_object_id, abil_snap.logical_object_id)
        self.assertEqual(("creature",), abil_snap.types)
        self.assertEqual(("R",), abil_snap.colors)
        self.assertIn("haste", abil_snap.keywords)

        # 3. Face-down source resolved via stack ability hides oracle_id (CR 708).
        hidden_item = StackItem(
            stack_id="stack-abil-hidden",
            ref="stack:abil-hidden",
            kind="triggered_ability",
            controller="B",
            label="Face-down trigger",
            card_object_id=None,
            source_object_id=hidden.object_id,
            context={"source_logical_object_id": hidden.logical_object_id},
        )
        game.state.stack.append(hidden_item)
        hidden_snap = source_snapshot(engine, hidden_item.ref, controller="B")
        self.assertTrue(hidden_snap.characteristics_known)
        self.assertIsNone(hidden_snap.oracle_id)

        # 4. Departed/re-entered source (CR 400.7): without LKI snapshot, does NOT bind new incarnation.
        captured_lki = abil_snap.to_dict()
        moves = ZoneTransitionOwner(engine)
        moves.move_card(mage.object_id, "exile")
        moves.move_card(mage.object_id, "battlefield", controller="A")
        new_mage = game.state.cards[mage.object_id]
        self.assertNotEqual(abil_snap.logical_object_id, new_mage.logical_object_id)

        stale_no_lki = source_snapshot(engine, ability_item.ref, controller="A")
        self.assertFalse(stale_no_lki.characteristics_known)
        self.assertEqual(f"unrepresented:{ability_item.ref}", stale_no_lki.object_id)

        # 5. Departed/re-entered source WITH captured LKI returns exact last-known DamageSourceSnapshot.
        ability_item.context[SOURCE_DAMAGE_CONTEXT] = captured_lki
        lki_snap = source_snapshot(engine, ability_item.ref, controller="A")
        self.assertTrue(lki_snap.characteristics_known)
        self.assertEqual(abil_snap.logical_object_id, lki_snap.logical_object_id)
        self.assertEqual(("creature",), lki_snap.types)
        self.assertEqual(("R",), lki_snap.colors)

        # 6. Completely missing ref retains fail-closed compatibility fallback.
        missing = source_snapshot(engine, "legacy:missing-source", controller="A")
        self.assertFalse(missing.characteristics_known)
        self.assertEqual("unrepresented:legacy:missing-source", missing.object_id)
        self.assertEqual("unknown", missing.zone)


if __name__ == "__main__":
    unittest.main()
