"""One result follows each committed scry or surveil by the observer's controller."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject
from scripts.build_test_database import build_fixture_database


MATOYA = "Matoya, Archon Elder"
COMMANDER = "Isamaru, Hound of Konda"


class MatoyaArchonElderTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER},
            "shared-card-records.json": {"Consider", "Opt"},
        }
        files = [ROOT / "tests/fixtures/matoya-archon-elder-cards.json"]
        files.extend(
            write_fixture_card_subset(ROOT / "tests/fixtures", folder, basename, names)
            for basename, names in support.items()
        )
        db = folder / "matoya-archon-elder.sqlite3"
        build_fixture_database(files, db)
        native_fixture.finish_native_database(cls, db, deck_name='Matoya, Archon Elder', land='Generic Bound Plains')

    def test_matoya_draws_after_each_controller_choice_without_leaking_the_looked_card(self):
        game = self.session(9173260)
        source = self.add(game.engine, MATOYA, ref="matoya-observer")
        opt = self.add(game.engine, "Opt", zone="hand", ref="matoya-controller-scry")
        consider = self.add(game.engine, "Consider", zone="hand", ref="matoya-controller-surveil")
        foreign = self.add(game.engine, "Opt", seat="B", zone="hand", ref="matoya-other-scry")
        self.assert_closed(game, source)
        self.prepare(game, mana={"U": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        for spell, actor, other_partition, reserve in (
            (opt, "A", "bottom", {"U": 1}),
            (consider, "A", "graveyard", None),
            (foreign, "B", "bottom", None),
        ):
            self.cast_for(game, actor, spell, reserve=reserve)
            before_hand = len(game.state.players[actor].zones["hand"])
            decision = self.resolve(game)
            self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
            self.assertEqual(0, self.trigger_count(game, source))
            choose, = (item for item in decision.payload_by_actor[actor]["legal_actions"] if item["id"] == "choose")
            looked, = choose["choice_schema"]["legal_refs"]
            for seat in set("ABCD") - {actor}:
                packet = game.packet("pilot:" + seat, full=True)
                self.assertIsNone(packet["decision"])
                self.assertNotIn(looked, json.dumps(packet))
            command = {"action_id": "choose", "cards": {"top": [looked], other_partition: []}}
            unchanged = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:D", command).ok)
            self.assertEqual(unchanged, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            result = game.act("pilot:" + actor, command)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(int(actor == "A"), self.trigger_count(game, source))
            self.settle(game)
            self.assertEqual(before_hand + 1 + int(actor == "A"), len(game.state.players[actor].zones["hand"]))
        self.replay(game, load=True)

    def test_matoya_uses_both_original_controller_library_occurrences_and_exact_draw(self):
        import _quorune_rules_native as native

        card = self.db.lookup(MATOYA, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        subscriptions = FixedEventSubscriptionSet.from_condition(trigger.event_condition)
        self.assertEqual(("player.scried", "player.surveilled"),
                         tuple(entry.event for entry in subscriptions.subscriptions))
        for entry in subscriptions.subscriptions:
            self.assertEqual({"field": "player", "op": "eq", "value": "$source.controller"}, entry.condition)
        self.assertEqual(({"op": "draw", "player": "$controller", "count": 1, "private": True},), trigger.effects)
        matcher = native.native_controller_scry_or_surveil_draw
        self.assertFalse(matcher("Whenever a player scries or surveils, draw a card."))
        with patch.object(native, "native_controller_scry_or_surveil_draw", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)


DENZILORE = "Denzilore Fatehold"
PROFT = "Proft, Consulting Detective"
_LIBRARY_COUNTERS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "0f8de7f0-c61d-415d-b4db-4959374343da",
            "name": DENZILORE, "mana_cost": "{1}{W}{U}{U}",
            "type_line": "Legendary Creature — Elder Sphinx",
            "oracle_text": "Flash\nFlying\nWhenever you scry or surveil, put a +1/+1 counter on each creature you control.",
            "power": "3", "toughness": "4", "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2026-10-02", "cmc": 4.0,
            "colors": ["U", "W"], "color_identity": ["U", "W"],
            "keywords": ["Flying", "Flash"], "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
                "timeless": "legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "45473bdb-b96f-4213-a46d-b2dbdf6b5e56",
            "name": PROFT, "mana_cost": "{1}{U}",
            "type_line": "Legendary Creature — Human Detective",
            "oracle_text": "Whenever you scry or surveil, you may pay {2}. If you do, put a +1/+1 counter on Proft and draw a card. (Draw after you scry or surveil.)",
            "power": "2", "toughness": "2", "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2026-10-02", "cmc": 2.0,
            "colors": ["U"], "color_identity": ["U"],
            "keywords": [], "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
                "timeless": "legal", "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [{
        "oracle_id": "45473bdb-b96f-4213-a46d-b2dbdf6b5e56",
        "published_at": "2026-08-21", "source": "wotc",
        "comment": "Proft's ability goes on the stack after you finish scrying or surveilling, meaning that "
                   "you've already looked at and moved those cards before choosing whether to pay {2}.",
    }],
}


class ControllerLibraryCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = [shared[name] for name in ("Island", "Plains", "Opt", "Consider", "Cloudshift", "Ornithopter")]
        records = folder / "library-counters.json"
        records.write_text(json.dumps({
            **_LIBRARY_COUNTERS, "cards": [*_LIBRARY_COUNTERS["cards"], *support],
        }), encoding="utf-8")
        deck = write_fixture_card_subset(fixtures, folder, "bound-effect-program-cards.json",
                                         {"Generic Bound Commander", "Generic Bound Plains", "Unsummon"})
        db = folder / "library-counters.sqlite3"
        build_fixture_database([deck, records], db)
        native_fixture.finish_bound_native_database(cls, db, deck_name="Controller library counters")

    def test_exact_subscriptions_and_owned_results_require_both_events(self):
        game = self.session(9173261)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, original, unsupported in (
            (DENZILORE, "each creature you control", "each creature you controlled last turn"),
            (PROFT, "on Proft", "on another Detective"),
        ):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                source = self.add(game.engine, name)
                self.assert_closed(game, source)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "player.scried")
                self.assertIsNone(trigger.target_schema)
                subscriptions = FixedEventSubscriptionSet.from_condition(trigger.event_condition)
                self.assertEqual(("player.scried", "player.surveilled"),
                                 tuple(entry.event for entry in subscriptions.subscriptions))
                for entry in subscriptions.subscriptions:
                    self.assertEqual({"field": "player", "op": "eq", "value": "$source.controller"}, entry.condition)
                result, = trigger.effects
                if name == DENZILORE:
                    self.assertEqual(("place_counters_on_set", "+1/+1", 1, "$source"),
                                     tuple(result[k] for k in ("op", "counter", "amount", "source")))
                    self.assertIn("counter.producer.fixed_public_set_event", trigger.capability_dependencies)
                else:
                    self.assertEqual(("offer_optional_mana_payment", 2, "$controller", "mana"),
                                     (result["op"], result["schema_version"], result["player"], result["payment"]["kind"]))
                    self.assertEqual({"GENERIC": 2}, {k: v for k, v in result["cost"].items() if v})
                    self.assertEqual((
                        {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
                         "amount": 1, "source": "$source"},
                        {"op": "draw", "player": "$controller", "count": 1, "private": True},
                    ), tuple(result["effects"]))
                    self.assertLessEqual({"resolution.effect_sequence.fixed_counter_controller",
                                          "effect.choice.optional_fixed_mana_payment",
                                          "counter.producer.fixed_public_source_event"},
                                         set(trigger.capability_dependencies))
                program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)
                            if p.event == "player.scried")
                self._assert_independent_grants(program, name)
                for before, after in ((original, unsupported), ("you scry or surveil", "a player scries or surveils")):
                    altered = replace(card, oracle_text=card.oracle_text.replace(before, after))
                    self.assertTrue(compile_oracle_card(altered, **options).material_residuals, altered.oracle_text)

    def _binding(self, program):
        return bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")

    def _assert_independent_grants(self, program, name):
        grants = {"trigger.subscription.fixed_multi_event", "trigger.event.normalized_public_action",
                  "trigger.placement.apnap", "counter.producer.fixed_event_trigger"}
        if name == DENZILORE:
            grants.update(("counter.producer.fixed_public_set_event", "counter.producer.fixed_permanent_set_effect"))
        else:
            grants.update(("counter.producer.fixed_public_source_event", "counter.producer.fixed_effect",
                           "effect.choice.optional_fixed_mana_payment", "resolution.effect_sequence.fixed_counter_controller",
                           "zone.draw.library_to_hand"))
        original = self._binding(program)
        self.assertTrue(original["strict"], original["blockers"])
        self.assertEqual(grants, set(program.capability_dependencies))
        self.assertEqual(grants, set(original["required_registered_capabilities"]))
        for capability in sorted(grants):
            with self.subTest(missing=capability):
                remaining = tuple(key for key in program.capability_dependencies if key != capability)
                closure = self.registry.closure(remaining, profile="commander_review")
                self.assertTrue(closure.trusted, closure.blockers)
                changed = replace(program, capability_dependencies=remaining, capability_closure=closure.to_dict(),
                                  provenance={**program.provenance, "capability_closure_fingerprint": closure.fingerprint})
                binding = self._binding(changed)
                self.assertFalse(binding["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + capability, binding["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", binding["blockers"])

    def test_runtime_denies_a_changed_subscription_recipient_price_or_draw(self):
        game = self.session(9173266)
        for name in (DENZILORE, PROFT):
            source = self.add(game.engine, name)
            program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                        if p.event == "player.scried")
            scry, surveil = FixedEventSubscriptionSet.from_condition(program.event_condition).subscriptions
            foreign = replace(surveil, condition={**surveil.condition, "op": "ne"})
            swapped = replace(surveil, event="card.drawn")
            producer = "fixed-public-event-set-counter" if name == DENZILORE else "fixed-public-event-source-counter"
            changed = {
                "lost surveil": replace(program, event_condition=dict(scry.condition)),
                "wrong action": replace(program, event_condition=FixedEventSubscriptionSet((scry, swapped)).to_condition()),
                "other controller": replace(program, event_condition=FixedEventSubscriptionSet((scry, foreign)).to_condition()),
                "lost result": replace(program, effects=[]),
                "lost producer": replace(program, coverage=[k for k in program.coverage if k != producer]),
            }
            effect, = program.effects
            if name == DENZILORE:
                recipients = {**effect["set"], "exclude_source": True}
                changed["other creatures"] = replace(program, effects=[{**effect, "set": recipients}])
            else:
                counter, draw = effect["effects"]
                cheaper = {**effect["cost"], "GENERIC": 1}
                payment = {**effect["payment"], "requirements": cheaper}
                changed["price"] = replace(program, effects=[{**effect, "cost": cheaper, "payment": payment}])
                for key, children in (
                    ("new incarnation", [{**counter, "card": "$source"}, draw]),
                    ("order", [draw, counter]), ("no draw", [counter]), ("no counter", [draw]),
                    ("public draw", [counter, {**draw, "private": False}]),
                ):
                    changed[key] = replace(program, effects=[{**effect, "effects": children}])
            for case, altered in changed.items():
                with self.subTest(name=name, case=case):
                    binding = self._binding(altered)
                    self.assertFalse(binding["strict"])
                    self.assertTrue(any(b.startswith("runtime_controller_library_counter:invalid:")
                                        for b in binding["blockers"]), binding["blockers"])

    def _lands(self, game, seat, *names):
        return [self.add(game.engine, name, seat=seat, ref=f"{seat}-land-{i}") for i, name in enumerate(names)]

    def _move_looked_card(self, game, actor, partition, *observers):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        for observer in observers:
            self.assertEqual(0, self.trigger_count(game, observer))
        top, next_card = game.state.players[actor].zones["library"][-2:][::-1]
        choose, = (a for a in decision.payload_by_actor[actor]["legal_actions"] if a["id"] == "choose")
        looked, = choose["choice_schema"]["legal_refs"]
        self.assertEqual(game.state.cards[top].ref, looked)
        command = {"action_id": "choose", "cards": {"top": [], partition: [looked]}}
        reject(self, game, "pilot:D", command)
        game = self.replay(game, load=True)
        for seat in set("ABCD") - {actor}:
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(looked, json.dumps(packet))
        scenario.accepted_action(self, game.act, "pilot:" + actor, command)
        zones = game.state.players[actor].zones
        self.assertIn(next_card, zones["hand"])
        if partition == "bottom":
            self.assertEqual(top, zones["library"][0])
        else:
            self.assertIn(top, zones["graveyard"])
        return game

    def _payment(self, game, *, pay, affordable=True):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        draw = game.state.players["A"].zones["library"][-1]
        hand = set(game.state.players["A"].zones["hand"])
        command = {"action_id": "choose", "pay": pay}
        reject(self, game, "pilot:C", command)
        reject(self, game, "pilot:A", {**command, "pay": "yes"})
        if not affordable:
            reject(self, game, "pilot:A", {**command, "pay": True})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand | ({draw} if pay else set()), set(game.state.players["A"].zones["hand"]))
        for seat in "BCD":
            self.assertNotIn(game.state.cards[draw].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        return game

    def test_flash_and_two_observers_stack_once_after_either_action_and_ignore_other_players(self):
        for index, (name, partition, event, pay) in enumerate((
            ("Opt", "bottom", "player.scried", True),
            ("Consider", "graveyard", "player.surveilled", False),
        )):
            with self.subTest(name=name):
                game = self.session(9173262 + index)
                detective = self.add(game.engine, PROFT)
                sphinx = self.add(game.engine, DENZILORE, zone="hand")
                ally = self.add(game.engine, "Ornithopter", ref="ally")
                other = self.add(game.engine, "Ornithopter", ref="other", seat="B")
                spell = self.add(game.engine, name, zone="hand")
                foreign = self.add(game.engine, name, seat="B", zone="hand", ref="foreign-spell")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                lands = self._lands(game, "A", "Plains", *("Island",) * 6)
                self._lands(game, "B", "Island", "Island")
                scenario.prepare_checkpoint(self, game, detective, sphinx)
                self.cast_for(game, "A", spell)
                self.cast_for(game, "A", sphinx)
                self.assertEqual(2, len(game.state.stack))
                self.resolve_top(game)
                self.assertIn("flying", game.engine._combat_keywords(game.state.cards[sphinx.object_id]))
                game = self._move_looked_card(game, "A", partition, sphinx, detective)
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                refs = [row["id"] for row in game.state.pending_decision.payload_by_actor["A"]["triggers"]]
                self.assertEqual(2, len(refs))
                order = {"action_id": "order", "triggers": refs[::-1]}
                reject(self, game, "pilot:B", order)
                scenario.accepted_action(self, game.act, "pilot:A", order)
                self.assertEqual(order["triggers"], [t.ref for t in game.state.stack])
                self.assertCountEqual([sphinx.object_id, detective.object_id], [t.source_object_id for t in game.state.stack])
                for trigger in game.state.stack:
                    self.assertEqual(("A", event, []), (trigger.controller, trigger.context["event"], trigger.targets))
                self.assertEqual(5, sum(game.state.cards[land.object_id].tapped for land in lands))
                if not pay:
                    self.cast_for(game, "B", bounce, [sphinx.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[sphinx.object_id].zone)
                game = self._payment(game, pay=pay)
                self.assertEqual(5 + 2 * pay, sum(game.state.cards[land.object_id].tapped for land in lands))
                subjects = (sphinx, detective, ally, other, *lands)
                counters = [game.state.cards[c.object_id].counters.get("+1/+1", 0) for c in subjects]
                self.assertEqual([int(pay), 1 + pay, 1, 0] + [0] * len(lands), counters)
                self.cast_for(game, "B", foreign)
                game = self._move_looked_card(game, "B", partition, sphinx, detective)
                self.assertFalse(game.state.stack)
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertEqual(counters, [game.state.cards[c.object_id].counters.get("+1/+1", 0) for c in subjects])
                self.replay(game, load=True)

    def test_payment_checks_available_mana_and_draw_survives_a_changed_source(self):
        for index, blink in enumerate((False, True)):
            with self.subTest(blink=blink):
                game = self.session(9173264 + index)
                detective = self.add(game.engine, PROFT)
                spell = self.add(game.engine, "Consider", zone="hand")
                if blink:
                    response = self.add(game.engine, "Cloudshift", zone="hand")
                    self._lands(game, "A", "Island", "Plains", "Island", "Island")
                else:
                    self._lands(game, "A", "Island", "Island")
                scenario.prepare_checkpoint(self, game, detective)
                self.cast_for(game, "A", spell)
                game = self._move_looked_card(game, "A", "graveyard", detective)
                self.assertEqual(1, self.trigger_count(game, detective))
                if blink:
                    original = game.state.cards[detective.object_id].logical_object_id
                    self.cast_for(game, "A", response, [detective.ref])
                    self.resolve_top(game)
                    current = game.state.cards[detective.object_id]
                    self.assertEqual("battlefield", current.zone)
                    self.assertNotEqual(original, current.logical_object_id)
                game = self._payment(game, pay=blink, affordable=blink)
                self.assertFalse(game.state.cards[detective.object_id].counters)
                self.replay(game, load=True)
