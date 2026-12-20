from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.stack_controller_payment_cost import (
    STACK_CONTROLLER_PAYMENT_CAPABILITY, TARGET_ANNOUNCEMENT_PAYMENT_VERSION,
    bind_target_announcement_payment, target_announcement_counter_payment_effect,
)
from quorune.rules.target_announcements import TARGET_ANNOUNCEMENT_CAPABILITY, TARGET_ANNOUNCEMENT_EVENT
from quorune.tap_state import NEXT_UNTAP_PROHIBITION_ANNOTATION
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


FROST = "Frost Titan"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"


class TargetAnnouncementCounterPaymentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        selections = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
            "attached-destruction-set-cards.json": {"Grizzly Bears", "Murder", "Unsummon", "Island", "Swamp"},
        }
        fixtures = [FIXTURES / "target-announcement-counter-payment-cards.json", FIXTURES / "thunderbreak-regent-cards.json"]
        for name, names in selections.items():
            data = json.loads((FIXTURES / name).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in data["cards"]} == names
            ids = {row["oracle_id"] for row in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            selected = folder / name
            selected.write_text(json.dumps(data), encoding="utf-8")
            fixtures.append(selected)
        path = folder / "target-announcement-counter-payment.sqlite3"
        build_fixture_database(fixtures, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Announced stack controller payment", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_original_keeps_both_abilities_and_seals_the_exact_event_operand(self):
        card = self.db.lookup(FROST, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        new, unchanged = ir.faces[0].nodes
        self.assertEqual(TARGET_ANNOUNCEMENT_EVENT, new.event)
        self.assertIsNone(new.target_schema)
        self.assertTrue({TARGET_ANNOUNCEMENT_CAPABILITY, STACK_CONTROLLER_PAYMENT_CAPABILITY,
            "stack.counter.effect", "trigger.placement.apnap"} <= set(new.capability_dependencies))
        self.assertEqual((target_announcement_counter_payment_effect(),), new.effects)
        self.assertTrue({"permanent.tap.effect", "untap.step.prohibit_next_controller"}
            <= set(unchanged.capability_dependencies))
        ready, semantics = register_card(self.db, self.registry, FROST)
        self.assertTrue(ready["strict_capability_ready"], ready["blockers"])
        program, = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == TARGET_ANNOUNCEMENT_EVENT]
        effect, = thaw_value(program.effects)
        self.assertEqual(TARGET_ANNOUNCEMENT_PAYMENT_VERSION, effect["schema_version"])
        for changes in (
            {"event_condition": None},
            {"effects": [{**effect, "stack": "$target.0"}]},
            {"effects": [{**effect, "cost": {**effect["cost"], "GENERIC": 1}}]},
            {"effects": [effect, {"op": "draw", "player": "$controller", "count": 1}]},
        ):
            with self.subTest(changes=changes):
                result = bind_semantic_program_runtime(replace(program, **changes),
                    capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"], result)
        for text in (
            card.oracle_text.replace("pays {2}", "pays {3}"),
            card.oracle_text.replace(" an opponent controls", ""),
            card.oracle_text.replace("the target of a spell or ability", "the target of a spell"),
        ):
            with self.subTest(text=text):
                result = compile_oracle_card(replace(card, oracle_text=text),
                    capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", result.status)

    def test_thunderbreak_hits_the_announced_spell_controller_after_the_source_leaves(self):
        game = self.session(70296411)
        regent = self.add(game.engine, "Thunderbreak Regent")
        dragon = self.add(game.engine, "Shivan Dragon")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand")
        friendly = self.add(game.engine, "Unsummon", zone="hand", ref="regent-friendly-bounce")
        private = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="regent-unrelated-private")
        for card in (regent, murder, friendly):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.prepare(game, mana={"U": 1})
        self.checkpoint(game)
        self.cast(game, "B", murder, [dragon.ref])
        original, trigger = game.state.stack
        self.assertEqual((original.ref, "B", dragon.ref),
                         (trigger.context["stack"], trigger.context["stack_controller"], trigger.context["card"]))
        self.assertEqual(regent.object_id, trigger.source_object_id)
        self.cast(game, "A", friendly, [regent.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[regent.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, regent))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 37, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual("graveyard", game.state.cards[dragon.object_id].zone)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_thunderbreak_copied_opposing_activation_announces_its_new_dragon_target(self):
        game = self.session(70296412)
        regent = self.add(game.engine, "Thunderbreak Regent")
        dragon = self.add(game.engine, "Shivan Dragon")
        bear = self.add(game.engine, "Grizzly Bears")
        pyromancer = self.add(game.engine, "Prodigal Pyromancer", seat="B")
        copier = self.add(game.engine, "Lithoform Engine", seat="B")
        pyromancer.acquired_control_turn_count = -1
        for card in (regent, pyromancer, copier):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool["C"] = 2
        self.prepare(game)
        self.checkpoint(game)

        def activate(card, target):
            self.priority(game, "B")
            actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = (row for row in actions if row["id"].startswith(f"activate:{card.ref}:")
                       and target in row.get("target_schema", {}).get("legal_refs", ()))
            result = game.act("pilot:B", {"action_id": action["id"], "targets": [target], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)

        activate(pyromancer, bear.ref)
        original, = game.state.stack
        self.assertEqual(0, self.trigger_count(game, regent))
        activate(copier, original.ref)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        selected = game.act("pilot:B", {"action_id": "choose", "targets": [dragon.ref]})
        self.assertTrue(selected.ok, selected.summary)
        copied, trigger = game.state.stack[-2:]
        self.assertEqual(original.ref, copied.context["copied_from_stack"])
        self.assertEqual((regent.object_id, copied.ref, "B"),
                         (trigger.source_object_id, trigger.context["stack"], trigger.context["stack_controller"]))
        self.assertEqual(1, self.trigger_count(game, regent))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players["B"].life)
        self.assertEqual(1, game.state.cards[dragon.object_id].marked_damage)
        self.assertEqual(1, game.state.cards[bear.object_id].marked_damage)
        self.replay(game, load=True)

    def test_thunderbreak_requires_the_closed_dragon_and_announcing_player_role(self):
        from quorune.rules.target_announcements import (
            TARGET_ANNOUNCING_PLAYER_DAMAGE_CAPABILITY, controlled_dragon_opponent_target_condition,
            target_announcing_player_damage_effect,
        )

        card = self.db.lookup("Thunderbreak Regent", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(card, **profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        event, = (node for node in ir.faces[0].nodes if node.event == TARGET_ANNOUNCEMENT_EVENT)
        self.assertEqual(controlled_dragon_opponent_target_condition(), event.event_condition)
        self.assertEqual((target_announcing_player_damage_effect(),), tuple(event.effects))
        self.assertIn(TARGET_ANNOUNCING_PLAYER_DAMAGE_CAPABILITY, event.capability_dependencies)
        with patch("quorune.compiler.target_announcement_bindings.native_target_announcing_player_damage_text", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **profile).status)

    def test_sealed_reference_reads_current_stack_controller_and_disappears_with_that_object(self):
        effect = target_announcement_counter_payment_effect()
        stack = SimpleNamespace(ref="stack-object", controller="C")
        host = SimpleNamespace(state=SimpleNamespace(stack=[stack]))
        actual = bind_target_announcement_payment(host, effect, resolve=lambda value: "stack-object")
        self.assertEqual((2, "stack-object", "C", 2),
            (actual["schema_version"], actual["stack"], actual["player"], actual["cost"]["GENERIC"]))
        host.state.stack.clear()
        self.assertIsNone(bind_target_announcement_payment(host, effect, resolve=lambda value: "stack-object")["stack"])
        with self.assertRaises(ValueError):
            bind_target_announcement_payment(host, effect, resolve=lambda value: None)

    def spell_case(self, seed, *, swamps, reply=False):
        game = self.session(seed)
        frost = self.add(game.engine, FROST)
        murder = self.add(game.engine, "Murder", seat="B", zone="hand")
        private = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="frost-foreign-private")
        lands = [self.add(game.engine, "Swamp", seat="B", ref=f"frost-cost-swamp-{n}") for n in range(swamps)]
        counter = None
        if reply:
            counter = self.add(game.engine, "Counterspell", zone="hand")
            for n in range(2):
                self.add(game.engine, "Island", ref=f"frost-counter-island-{n}")
            self.assert_closed(game, counter)
        for card in (frost, murder):
            self.assert_closed(game, card)
        self.prepare(game, active="B", actor="B")
        self.checkpoint(game)
        with patch.object(game.engine, "_dispatch_semantic_event", wraps=game.engine._dispatch_semantic_event) as dispatch:
            self.cast(game, "B", murder, [frost.ref])
        original, trigger = game.state.stack
        self.assertEqual([{
            "schema_version": 1, "stack": original.ref, "stack_controller": "B", "stack_kind": "spell",
            "card": frost.ref, "controller": "A", "card_object_identity": frost.logical_object_id,
            "types": ["creature"],
        }], [call.args[1] for call in dispatch.call_args_list if call.args[0] == TARGET_ANNOUNCEMENT_EVENT])
        self.assertEqual(("spell", murder.object_id, "B"),
            (original.kind, original.card_object_id, original.controller))
        self.assertEqual(("triggered_ability", frost.object_id, "A"),
            (trigger.kind, trigger.source_object_id, trigger.controller))
        return game, frost, murder, private, lands, original, counter

    def payment_offer(self, game, original):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(["pilot:B"], game.pending_principals())
        payload = game.packet("pilot:B", full=True)["decision"]
        self.assertEqual(original.ref, payload["ctx"]["target_stack"])
        self.assertEqual(2, payload["ctx"]["cost"]["GENERIC"])
        self.assertEqual([True, False], payload["legal_actions"][0]["choice_schema"]["legal_values"])
        return payload

    def test_actual_opponent_spell_pays_on_resolution_and_replays_private_authority(self):
        game, frost, _, private, lands, original, _ = self.spell_case(87310511, swamps=5)
        self.assertEqual(3, sum(game.state.cards[land.object_id].tapped for land in lands))
        self.payment_offer(game, original)
        before = authoritative_state_hash(game.state)
        for seat, pay in (("A", True), ("B", "true")):
            self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "pay": pay}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        for seat in "ACD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        game = self.replay(game, load=True)
        paid = game.act("pilot:B", {"action_id": "choose", "pay": True})
        self.assertTrue(paid.ok, paid.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, sum(game.state.cards[land.object_id].tapped for land in lands))
        self.assertEqual("graveyard", game.state.cards[frost.object_id].zone)
        self.assertTrue(any(event.code == "counter.unless.paid" and event.details.get("stack") == original.ref
            for event in game.state.events))
        for seat in "ABC":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(private.ref, packet)
            self.assertNotIn(private.printed_name, packet)
        self.replay(game, load=True)

    def test_actual_declined_opponent_ability_is_countered_with_the_source_price_retained(self):
        game = self.session(87310512)
        frost = self.add(game.engine, FROST)
        pyromancer = self.add(game.engine, "Prodigal Pyromancer", seat="B")
        pyromancer.acquired_control_turn_count = -1
        lands = [self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"frost-decline-land-{n}") for n in range(2)]
        for card in (frost, pyromancer):
            self.assert_closed(game, card)
        self.prepare(game, active="B", actor="B")
        self.checkpoint(game)
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith("activate:" + pyromancer.ref + ":")]
        accepted = game.act("pilot:B", {"action_id": offer["id"], "targets": [frost.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        source, trigger = game.state.stack
        self.assertEqual(("activated_ability", pyromancer.object_id), (source.kind, source.source_object_id))
        self.assertEqual(frost.object_id, trigger.source_object_id)
        self.payment_offer(game, source)
        declined = game.act("pilot:B", {"action_id": "choose", "pay": False})
        self.assertTrue(declined.ok, declined.summary)
        self.assertFalse(game.state.stack)
        self.assertTrue(game.state.cards[pyromancer.object_id].tapped)
        self.assertFalse(any(game.state.cards[land.object_id].tapped for land in lands))
        self.assertEqual(0, game.state.cards[frost.object_id].marked_damage)
        counters = [event for event in game.state.events if event.code == "stack.counter"
            and event.details.get("stack") == source.ref]
        countered, = counters
        self.assertEqual("A", countered.actor)
        self.replay(game, load=True)

    def test_actual_departed_announcement_stack_object_offers_no_payment(self):
        game, frost, murder, _, _, original, reply = self.spell_case(87310513, swamps=3, reply=True)
        self.cast(game, "A", reply, [original.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[murder.object_id].zone)
        self.assertFalse(any(item.ref == original.ref for item in game.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertEqual("battlefield", game.state.cards[frost.object_id].zone)
        self.replay(game, load=True)

    def test_actual_enters_sibling_can_target_itself_without_an_opponent_trigger(self):
        game = self.session(87310514)
        frost = self.add(game.engine, FROST, zone="hand")
        for n in range(2):
            self.add(game.engine, "Island", ref=f"frost-actual-entry-island-{n}")
        self.assert_closed(game, frost)
        self.prepare(game, mana={"C": 4})
        self.checkpoint(game)
        self.cast(game, "A", frost)
        self.assertIsNotNone(self.resolve(game))
        current = game.state.cards[frost.object_id]
        self.assertEqual("battlefield", current.zone)
        self.target(game, "A", [current.ref])
        self.assertEqual(1, len(game.state.stack))
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[frost.object_id]
        self.assertTrue(current.tapped)
        self.assertIs(current.annotations.get(NEXT_UNTAP_PROHIBITION_ANNOTATION), True)
        self.replay(game, load=True)

    def test_omitting_the_exact_event_scope_blocks_ordinary_complete_registration(self):
        with patch("quorune.rules.stack_controller_payment_shapes.source_opponent_target_announcement_condition_is_closed",
                   return_value=False):
            b, _ = register_card(self.db, self.registry, FROST)
        self.assertFalse(b["strict_capability_ready"], b)

    def test_verified_owner_withdrawal_preserves_independent_tap_trigger(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for cap in (TARGET_ANNOUNCEMENT_CAPABILITY, STACK_CONTROLLER_PAYMENT_CAPABILITY):
            with self.subTest(cap=cap):
                rows = deepcopy(raw)
                next(row for row in rows["capabilities"] if row["id"] == cap).update(
                    status="blocked", blockers=["Exact announced counter payment requirement withdrawn"])
                registry = CapabilityRegistry(rows)
                index = build_index(registry_value=rows, declaration_source=declarations, discovered_test_ids=known)
                registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
                closure = registry.closure((cap,), profile=PROFILE)
                self.assertIn("status:" + cap + ":blocked", closure.blockers)
                self.assertFalse(any("unverified" in item for item in closure.blockers))
                ready, _ = register_card(self.db, registry, FROST)
                self.assertFalse(ready["strict_capability_ready"], ready)
                control, _ = register_card(self.db, registry, "Grizzly Bears")
                self.assertTrue(control["strict_capability_ready"], control["blockers"])
                ir = compile_oracle_card(self.db.lookup(FROST, fuzzy=False), capability_registry=registry,
                    capability_profile=PROFILE)
                self.assertTrue(any(n.exact and "untap.step.prohibit_next_controller" in n.capability_dependencies
                    for n in ir.faces[0].nodes))

class DiffusionSliverTargetPaymentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        snapshot = os.environ.get("MTG_CARD_DB")
        if snapshot:
            cls.db = CardDatabase(snapshot)
        else:
            sources = (
                "target-announcement-counter-payment-cards.json",
                "source-attack-alone-cards.json",
                "cast-creature-targets.json",
                "changeling-characteristics-cards.json",
                "creature-subtype-set-results-cards.json",
                "targeted-spell-control-cards.json",
                "fixed-stack-spell-copy-cards.json",
            )
            path = folder / "diffusion-sliver.sqlite3"
            build_fixture_database([FIXTURES / name for name in sources], path)
            cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Diffusion target payment", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        return game, self.add(game.engine, "Diffusion Sliver")

    def triggers(self, game, source):
        return [item for item in game.state.stack
                if item.kind == "triggered_ability" and item.source_object_id == source.object_id]

    def choose(self, game, seat, **fields):
        result = game.act(f"pilot:{seat}", {"action_id": "choose", **fields})
        self.assertTrue(result.ok, result.summary)

    def payment(self, game, controller, stack_ref):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", [controller]), (decision.kind, decision.actors))
        packet = game.packet(f"pilot:{controller}", full=True)["decision"]
        self.assertEqual(stack_ref, packet["ctx"]["target_stack"])
        self.assertEqual(2, packet["ctx"]["cost"]["GENERIC"])
        for other in set("ABCD") - {controller}:
            self.assertIsNone(game.packet(f"pilot:{other}", full=True)["decision"])

    def test_diffusion_sliver_admits_the_exact_trigger_under_strict_profile(self):
        card = self.db.by_oracle_id("458ca9f4-4622-48e1-9ca1-6a8117188973")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual(TARGET_ANNOUNCEMENT_EVENT, trigger.event)
        self.assertIsNone(trigger.target_schema)
        self.assertTrue({TARGET_ANNOUNCEMENT_CAPABILITY, STACK_CONTROLLER_PAYMENT_CAPABILITY,
            "stack.counter.effect", "trigger.placement.apnap"} <= set(trigger.capability_dependencies))
        binding, _ = register_card(self.db, self.registry, "Diffusion Sliver")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])

    def test_actual_distinct_sliver_targets_each_require_payment_and_duplicate_target_requires_one(self):
        for same_target in (False, True):
            with self.subTest(same_target=same_target):
                game, source = self.scene(87310520 + same_target)
                changeling = self.add(game.engine, "Universal Automaton")
                bond = self.add(game.engine, "Common Bond", seat="B", zone="hand")
                for card in (source, changeling, bond):
                    self.assert_closed(game, card)
                self.prepare(game, active="B", actor="B", mana={"C": 5, "G": 1, "W": 1})
                self.checkpoint(game)
                targets = [source.ref, source.ref if same_target else changeling.ref]
                self.cast(game, "B", bond, targets)
                original, = (item for item in game.state.stack if item.card_object_id == bond.object_id)
                self.assertEqual(targets, original.targets)
                if not same_target:
                    decision = game.state.pending_decision
                    self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
                    refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
                    self.assertEqual(2, len(refs))
                    ordered = game.act("pilot:A", {"action_id": "order", "triggers": refs})
                    self.assertTrue(ordered.ok, ordered.summary)
                count = 1 if same_target else 2
                self.assertEqual([("A", [])] * count,
                    [(trigger.controller, trigger.targets) for trigger in self.triggers(game, source)])
                for _ in range(count):
                    self.payment(game, "B", original.ref)
                    self.choose(game, "B", pay=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2 if same_target else 1, game.state.cards[source.object_id].counters["+1/+1"])
                self.assertEqual(0 if same_target else 1,
                    game.state.cards[changeling.object_id].counters.get("+1/+1", 0))
                self.assertEqual([original.ref] * count, [event.details["stack"]
                    for event in game.state.events if event.code == "counter.unless.paid"])
                self.replay(game, load=True)

    def test_actual_opponent_ability_is_countered_even_after_diffusion_leaves(self):
        game, source = self.scene(87310522)
        changeling = self.add(game.engine, "Universal Automaton")
        pyromancer = self.add(game.engine, "Prodigal Pyromancer", seat="B")
        pyromancer.acquired_control_turn_count = -1
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        for card in (source, changeling, pyromancer, bounce):
            self.assert_closed(game, card)
        self.prepare(game, active="B", actor="B", mana={"C": 2})
        game.state.players["A"].mana_pool["U"] = 1
        self.checkpoint(game)
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{pyromancer.ref}:")]
        result = game.act("pilot:B", {"action_id": offer["id"], "targets": [changeling.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        original, trigger = game.state.stack
        self.assertEqual(("activated_ability", pyromancer.object_id), (original.kind, original.source_object_id))
        self.assertEqual(("A", source.object_id), (trigger.controller, trigger.source_object_id))
        self.cast(game, "A", bounce, [source.ref])
        self.assertEqual([trigger.ref], [item.ref for item in self.triggers(game, source)])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.payment(game, "B", original.ref)
        self.choose(game, "B", pay=False)
        self.assertFalse(game.state.stack)
        self.assertTrue(game.state.cards[pyromancer.object_id].tapped)
        self.assertEqual(0, game.state.cards[changeling.object_id].marked_damage)
        self.assertEqual([original.ref], [event.details["stack"]
            for event in game.state.events if event.code == "stack.counter"])
        self.replay(game, load=True)

    def test_actual_diffusion_losing_sliver_type_keeps_protecting_other_slivers(self):
        game, source = self.scene(87310530)
        amoeboid = self.add(game.engine, "Amoeboid Changeling")
        amoeboid.acquired_control_turn_count = -1
        first = self.add(game.engine, "Giant Growth", seat="B", zone="hand", ref="grow-diffusion")
        second = self.add(game.engine, "Giant Growth", seat="B", zone="hand", ref="grow-amoeboid")
        for card in (source, amoeboid, first):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"G": 2})
        self.checkpoint(game)
        strip, = [ability for ability in game.engine._activated_abilities(amoeboid)
                  if "loses all creature types" in ability.effect_text.casefold()]
        result = game.act("pilot:A", {"action_id": f"activate:{amoeboid.ref}:{strip.ability_id}",
                                     "targets": [source.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "B", first, [source.ref])
        self.assertEqual(["spell"], [item.kind for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.cast(game, "B", second, [amoeboid.ref])
        original, trigger = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.payment(game, "B", original.ref)
        self.choose(game, "B", pay=False)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.engine._numeric_stat(amoeboid.object_id, "power"))
        self.replay(game, load=True)

    def test_actual_friendly_targeting_and_opponent_targeting_unrelated_creatures_do_not_trigger(self):
        for seed, (caster, target_seat, name) in enumerate((
            ("A", "A", "Universal Automaton"),
            ("B", "B", "Universal Automaton"),
            ("B", "A", "Grizzly Bears"),
        ), 87310523):
            with self.subTest(caster=caster, target_seat=target_seat, name=name):
                game, source = self.scene(seed)
                target = self.add(game.engine, name, seat=target_seat)
                growth = self.add(game.engine, "Giant Growth", seat=caster, zone="hand")
                for card in (source, target, growth):
                    self.assert_closed(game, card)
                self.prepare(game, active=caster, actor=caster, mana={"G": 1})
                self.checkpoint(game)
                power = game.engine._numeric_stat(target.object_id, "power")
                self.cast(game, caster, growth, [target.ref])
                self.assertEqual(["spell"], [item.kind for item in game.state.stack])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(power + 3, game.engine._numeric_stat(target.object_id, "power"))
                self.replay(game, load=True)

    def test_actual_opponent_triggered_ability_announces_only_the_chosen_sliver(self):
        game, source = self.scene(87310529)
        frost = self.add(game.engine, FROST, seat="B", zone="hand")
        for card in (source, frost):
            self.assert_closed(game, card)
        self.prepare(game, active="B", actor="B", mana={"C": 6, "U": 2})
        self.checkpoint(game)
        self.cast(game, "B", frost)
        self.assertIsNotNone(self.resolve(game))
        self.assertEqual([], self.triggers(game, source))
        self.target(game, "B", [source.ref])
        original, trigger = game.state.stack
        self.assertEqual(("triggered_ability", frost.object_id, "B"),
            (original.kind, original.source_object_id, original.controller))
        self.assertEqual(("triggered_ability", source.object_id, "A"),
            (trigger.kind, trigger.source_object_id, trigger.controller))
        self.payment(game, "B", original.ref)
        self.choose(game, "B", pay=False)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.replay(game, load=True)

    def test_actual_control_change_keeps_original_object_and_new_target_is_another_occurrence(self):
        for retarget in (False, True):
            with self.subTest(retarget=retarget):
                game, source = self.scene(87310526 + retarget)
                changeling = self.add(game.engine, "Universal Automaton")
                growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
                new_controller = "C" if retarget else "A"
                snatch = self.add(game.engine, "Aethersnatch", seat=new_controller, zone="hand")
                for card in (source, changeling, growth, snatch):
                    self.assert_closed(game, card)
                self.prepare(game, active="B", actor="B", mana={"C": 2, "G": 1})
                game.state.players[new_controller].mana_pool.update({"C": 8, "U": 2})
                self.checkpoint(game)
                self.cast(game, "B", growth, [source.ref])
                original, old_trigger = game.state.stack
                self.cast(game, new_controller, snatch, [original.ref])
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", [new_controller]), (decision.kind, decision.actors))
                chosen = changeling if retarget else source
                self.choose(game, new_controller, targets=[chosen.ref])
                original_item = next(item for item in game.state.stack if item.ref == original.ref)
                self.assertEqual((new_controller, [chosen.ref]), (original_item.controller, original_item.targets))
                triggers = self.triggers(game, source)
                self.assertEqual(2 if retarget else 1, len(triggers))
                self.assertEqual(old_trigger.ref, triggers[0].ref)
                for _ in triggers:
                    self.payment(game, new_controller, original.ref)
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", {"action_id": "choose", "pay": True}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.choose(game, new_controller, pay=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(4, game.engine._numeric_stat(chosen.object_id, "power"))
                self.assertEqual(2, game.state.players["B"].mana_pool["C"])
                self.replay(game, load=True)

    def test_actual_copy_decline_counters_only_the_copy_and_replays_pending_payment(self):
        game, source = self.scene(87310528)
        changeling = self.add(game.engine, "Universal Automaton")
        growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
        twincast = self.add(game.engine, "Twincast", seat="C", zone="hand")
        for card in (source, changeling, growth, twincast):
            self.assert_closed(game, card)
        self.prepare(game, active="B", actor="B", mana={"C": 2, "G": 1})
        game.state.players["C"].mana_pool.update({"C": 2, "U": 2})
        self.checkpoint(game)
        self.cast(game, "B", growth, [source.ref])
        original, old_trigger = game.state.stack
        self.cast(game, "C", twincast, [original.ref])
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (decision.kind, decision.actors))
        self.choose(game, "C", targets=[changeling.ref])
        copy, = (item for item in game.state.stack if item.kind == "spell_copy")
        self.assertEqual(("C", [changeling.ref]), (copy.controller, copy.targets))
        old, new = self.triggers(game, source)
        self.assertEqual(old_trigger.ref, old.ref)
        self.assertNotEqual(old.ref, new.ref)
        self.payment(game, "C", copy.ref)
        game = self.replay(game, load=True)
        self.choose(game, "C", pay=False)
        self.assertEqual([original.ref, old_trigger.ref], [item.ref for item in game.state.stack])
        self.payment(game, "B", original.ref)
        self.choose(game, "B", pay=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(1, game.engine._numeric_stat(changeling.object_id, "power"))
        self.replay(game, load=True)


class ProtectedControllerTargetPaymentTests(InheritedNativeFixture, unittest.TestCase):
    OBSERVER = 'Warden of Glass Halls'
    BODY = 'Lantern Envoy'
    SPELL = 'Cracked Prism'
    ABILITY = 'Tidewatch Ringer'
    COUNTER = 'Lift the Latch'
    SILENCE = 'Quiet the Hall'
    TEXT = ('Whenever you or a permanent you control becomes the target of a spell or ability an opponent '
            'controls, counter that spell or ability unless its controller pays {1}.')

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index,name,kind,text):
            creature = kind.startswith('Creature')
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{994241+index:012d}',
                    'name':name,'type_line':kind,'oracle_text':text,'mana_cost':'{W}','cmc':1,
                    'colors':['W'],'color_identity':['W'],'power':'2' if creature else None,
                    'toughness':'4' if creature else None,'keywords':[]}

        rows = [row(0,cls.OBSERVER,'Creature — Scout',cls.TEXT),row(1,cls.BODY,'Creature — Scout',''),
                row(2,cls.SPELL,'Instant','This spell deals 2 damage to any target.'),
                row(3,cls.ABILITY,'Creature — Scout','{0}: This creature deals 1 damage to any target.'),
                row(4,cls.COUNTER,'Instant','Counter target spell.'),
                row(5,cls.SILENCE,'Instant','Until end of turn, each creature target player controls loses all abilities '
                                             'and becomes a blue Frog with base power and toughness 1/1.')]
        fixture = folder / 'original-protected-target-tax.json'
        fixture.write_text(json.dumps({**base,'cards':[*base['cards'][:2],*rows],'rulings':[]}),encoding='utf-8')
        path = folder / 'original-protected-target-tax.sqlite3'
        build_fixture_database([fixture],path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Distinct player and permanent occurrence tax',
                                  [DeckEntry(commander,1,'commander'),DeckEntry('Generic Bound Plains',30)],[commander])

    def _scope(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.target_announcements import PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY, PROTECTED_TARGET_ANNOUNCEMENT_EVENT

        card = self.db.lookup(self.OBSERVER,fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':PROFILE}
        result = compile_oracle_card(card,**options)
        self.assertEqual('exact',result.status,result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual(PROTECTED_TARGET_ANNOUNCEMENT_EVENT,node.event)
        self.assertIsNone(node.target_schema)
        self.assertIn(PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY,node.capability_dependencies)
        self.assertEqual(1,node.effects[0]['cost']['GENERIC'])
        self.assertEqual(2,target_announcement_counter_payment_effect()['cost']['GENERIC'])
        for text in (self.TEXT.replace('you or a permanent you control','a permanent you control'),
                     self.TEXT.replace(' an opponent controls',''),self.TEXT.replace('pays {1}','pays {2}')):
            with self.subTest(text=text):
                candidate = compile_oracle_card(replace(card,oracle_text=text),**options)
                self.assertFalse(any(PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY in n.capability_dependencies
                                     for face in candidate.faces for n in face.nodes))
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        raw['capabilities'] = [entry for entry in raw['capabilities'] if entry['id'] != PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertNotEqual('exact',compile_oracle_card(card,**(options|{'capability_registry':withheld})).status)

    def test_current_one_mana_scope_and_old_two_mana_wire_are_distinct(self):
        self._scope()

    def test_mutating_the_protected_scope_lowering_is_killed(self):
        with patch('quorune.compiler.target_announcement_bindings.native_target_tax_text',return_value=2):
            with self.assertRaises(AssertionError):
                self._scope()

    def _tax_case(self, case):
        from quorune.rules.target_announcements import PROTECTED_TARGET_ANNOUNCEMENT_EVENT

        game = self.session(934241)
        observer = self.add(game.engine,self.OBSERVER,ref='protected-target-observer')
        defender = self.add(game.engine,self.BODY,ref='protected-permanent')
        opponent = self.add(game.engine,self.ABILITY,seat='B',ref='targeting-ability-source')
        hostile = self.add(game.engine,self.SPELL,seat='B',zone='hand',ref='protected-target-hostile')
        own = self.add(game.engine,self.SPELL,zone='hand',ref='protected-target-own-cast')
        counter = self.add(game.engine,self.COUNTER,zone='hand',ref='remove-the-underlying-spell')
        silence = self.add(game.engine,self.SILENCE,zone='hand',ref='silence-the-protected-observer')
        for source in (observer,opponent,hostile,own,counter,silence):
            self.assert_closed(game,source)
        self.prepare(game,mana={'W':3})
        game.state.players['B'].mana_pool.update({'W':1,'C':1})
        self.checkpoint(game)
        if case == 'silenced':
            self.cast(game,'A',silence,['A'])
            self.assertEqual(0,self.trigger_count(game,observer))
            self.assertIsNone(self.resolve(game))
        if case == 'ability':
            self.priority(game,'B')
            packet = game.packet('pilot:B',full=True)
            action, = (offer for offer in packet['decision']['ctx']['legal']['actions']
                       if offer['id'].startswith(f'activate:{opponent.ref}:'))
            outcome = game.act('pilot:B',{'action_id':action['id'],'targets':[defender.ref],'pay':'auto'})
            self.assertTrue(outcome.ok,outcome.summary)
        else:
            target = 'C' if case == 'foreign-recipient' else defender.ref if case == 'permanent' else 'A'
            self.cast(game,'A' if case == 'same-controller' else 'B',own if case == 'same-controller' else hostile,[target])
        triggered = case not in {'foreign-recipient','same-controller','silenced'}
        self.assertEqual(int(triggered),self.trigger_count(game,observer))
        original = game.state.stack[0]
        if triggered:
            trigger = game.state.stack[-1]
            self.assertEqual(PROTECTED_TARGET_ANNOUNCEMENT_EVENT,trigger.context['event'])
            self.assertEqual(original.stack_id,trigger.context['stack_id'])
            self.assertEqual('permanent' if case in {'ability','permanent'} else 'player',trigger.context['target_kind'])
        life = game.state.players['A'].life
        if case == 'no-stack-object':
            self.cast(game,'A',counter,[original.ref])
            self.resolve_top(game)
            self.assertFalse(any(row.stack_id == original.stack_id for row in game.state.stack))
        game = self.replay(game,load=True)
        if triggered and case != 'no-stack-object':
            self.assertIsNotNone(self.resolve(game))
            self.assertEqual(['pilot:B'],game.pending_principals())
            payload = game.packet('pilot:B',full=True)['decision']
            self.assertEqual(original.ref,payload['ctx']['target_stack'])
            self.assertEqual(1,payload['ctx']['cost']['GENERIC'])
            before = authoritative_state_hash(game.state)
            rejected = game.act('pilot:A',{'action_id':'choose','pay':True})
            self.assertFalse(rejected.ok)
            self.assertEqual(before,authoritative_state_hash(game.state))
            accepted = game.act('pilot:B',{'action_id':'choose','pay':case != 'ability'})
            self.assertTrue(accepted.ok,accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life-2 if case in {'player','same-controller','silenced'} else life,game.state.players['A'].life)
        self.assertEqual(2 if case == 'permanent' else 0,game.state.cards[defender.object_id].marked_damage)
        self.replay(game,load=True)

    def test_exact_player_permanent_ability_and_stale_stack_payment_replay(self):
        for case in ('player','permanent','ability','foreign-recipient','same-controller','silenced','no-stack-object'):
            with self.subTest(case=case):
                self._tax_case(case)
class OrderedCounterPowerTaxTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Tollgate Bloom", "Instant", "{X}{G}{U}", 2, ["G", "U"], None, None,
             "Put X +1/+1 counters on target creature you control. "
             "Then counter up to one target spell unless its controller pays mana equal to the greatest power among creatures you control."),
            ("Rose Quarry Guard", "Creature — Dwarf", "{2}", 2, [], "2", "3", ""),
            ("Overlook Patrol", "Creature — Bird", "{3}", 3, [], "3", "4", ""),
            ("Pond Report", "Instant", "{0}", 0, [], None, None, "Draw a card."),
            ("Dismiss the Lantern", "Instant", "{0}", 0, [], None, None, "Return target creature to its owner's hand."),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original grouped counter and spell payment fixtures", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{124200 + index:012d}", "name": name, "mana_cost": mana,
             "cmc": value, "type_line": type_line, "oracle_text": oracle_text, "colors": colors,
             "color_identity": colors, "power": power, "toughness": toughness, "layout": "normal",
             "keywords": [], "legalities": {"commander": "legal"}}
            for index, (name, type_line, mana, value, colors, power, toughness, oracle_text) in enumerate(specs)]}
        fixture = folder / "ordered-counter-power.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        dbpath = folder / "ordered-counter-power.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], dbpath)
        cls.db = CardDatabase(dbpath)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Ordered counters and toll", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _cast_then_tax(self, *, departed, optional, x=2):
        game = self.session(124201)
        game.state.config.semantic_policy = "trusted_only"
        creature = self.add(game.engine, "Rose Quarry Guard")
        self.add(game.engine, "Overlook Patrol")
        original = self.add(game.engine, "Pond Report", seat="B", zone="hand")
        source = self.add(game.engine, "Tollgate Bloom", zone="hand")
        dismiss = self.add(game.engine, "Dismiss the Lantern", seat="C", zone="hand")
        for row in (source, original, dismiss):
            self.assert_closed(game, row)
        game.state.players["B"].mana_pool["C"] = 4
        self.prepare(game, mana={"C": x, "G": 1, "U": 1})
        self.checkpoint(game)
        self.cast_for(game, "B", original)
        original_item = game.state.stack[-1]
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        targets = [{"group": "clause_0", "ref": creature.ref}]
        if not optional:
            targets.append({"group": "clause_1", "ref": original_item.ref})
        result = game.act("pilot:A", {"action_id": offer["id"], "targets": targets, "x": x, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        if departed:
            self.cast_for(game, "C", dismiss, [creature.ref])
            self.resolve_top(game)
            self.assertEqual("hand", game.state.cards[creature.object_id].zone)
        if optional:
            self.resolve_top(game)
        else:
            decision = self.resolve(game)
            self.assertEqual(["B"], decision.actors)
            ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
            self.assertEqual(original_item.ref, ctx["target_stack"])
            self.assertEqual(3 if departed or x == 0 else 4, ctx["cost"]["GENERIC"])
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "pay": True}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(0 if departed else x, game.state.cards[creature.object_id].counters.get("+1/+1", 0))
        return game, original

    def test_power_toll_observes_committed_counters_and_partial_target_legality(self):
        for departed, x in ((False, 2), (True, 2), (False, 0)):
            with self.subTest(departed=departed, x=x):
                game, spell = self._cast_then_tax(departed=departed, optional=False, x=x)
                game = self.replay(game, load=True)
                result = game.act("pilot:B", {"action_id": "choose", "pay": False})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertFalse(any(item.card_object_id == spell.object_id for item in game.state.stack))
                self.replay(game, load=True)

    def test_stack_target_can_be_omitted_without_stopping_counter_placement(self):
        game, spell = self._cast_then_tax(departed=False, optional=True)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.resolve_top(game)
        self.replay(game, load=True)

    def test_reading_one_less_power_is_detected_by_native_ordered_payment_witness(self):
        from unittest.mock import patch
        from quorune.rules.counter_power_tax import CAPABILITY
        from quorune.rules import stack_controller_payment_cost as payment

        witness = dict(departed=False, optional=False, x=2)
        game, _ = self._cast_then_tax(**witness)
        program = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        retained = tuple(c for c in program.capability_dependencies if c != CAPABILITY)
        altered = replace(program, capability_dependencies=retained,
            capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            altered, capability_registry=self.registry, profile="commander_review")["strict"])
        binder = payment.bind_stack_controller_quantity_payment

        def wrong_amount(host, effect, *, resolve):
            result = binder(host, effect, resolve=resolve)
            return {**result, "cost": {**result["cost"], "GENERIC": result["cost"]["GENERIC"] - 1}}

        with patch.object(payment, "bind_stack_controller_quantity_payment", side_effect=wrong_amount):
            with self.assertRaises(AssertionError):
                self._cast_then_tax(**witness)
