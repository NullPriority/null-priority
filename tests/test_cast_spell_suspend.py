"""Native spell copies and counters suspend only the original cards they exile."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import bound_native_database_setup
from quorune.cast_lifecycles import SUSPEND_HASTE_CONTEXT_FIELD
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.control_effects import gain_control_of_stack_spell
from quorune.counter_removal import CounterRemoval, commit_counter_removal_effect, plan_counter_removal_effect
from quorune.haste import has_effective_haste
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
from quorune.rules.cast_spell_suspend import CAPABILITY, current_cast_suspended_exile, second_controller_cast_condition
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.suspend import SUSPEND_CAST_SEMANTIC_KEY, SUSPEND_UPKEEP_SEMANTIC_KEY
from quorune.trigger_processing import begin_pending_trigger_batch, collect_trigger_items, enqueue_trigger_batch
from scripts.update_capability_evidence import build_index
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject


PLATFORM = "Doom's Time Platform"
KANG = "Kang Prime"


class CastSpellSuspendTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="cast-spell-suspend.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "cast-spell-suspend-cards.json",
        ),
        deck_name="Cast-linked suspension",
    )

    def test_exact_shape_and_dependency_withdrawal(self):
        card = self.db.lookup("Taigam, Master Opportunist")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        compiled = compile_oracle_card(card, **options)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        ability, = compiled.faces[0].nodes
        self.assertEqual(second_controller_cast_condition(), ability.event_condition)
        self.assertEqual(["copy_stack_item", "exile"], [effect["op"] for effect in ability.effects])
        self.assertIn(CAPABILITY, ability.capability_dependencies)
        for old, new in (("second spell", "third spell"), ("four time counters", "three time counters"),
                         ("it gains suspend", "it gains haste")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        row = next(row for row in raw["capabilities"] if row["id"] == "token.creation.defined_transforming")
        row.update(status="blocked", blockers=["Test-only physical copy faces withdrawn"])
        current = read_evidence_document(ROOT / "quorune/rules/capability-evidence.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        registry = CapabilityRegistry(raw)
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids={row["test_id"] for row in current["declarations"]})
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        self.assertNotEqual("exact", compile_oracle_card(card, **{**options, "capability_registry": registry}).status)

    def scene(self, seed, second_card, *, answer=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        taigam = self.add(game.engine, "Taigam, Master Opportunist", ref="taigam-observer")
        first = self.add(game.engine, "Grizzly Bears", zone="hand", ref="first-cast-bears")
        second = self.add(game.engine, second_card, zone="hand", ref="second-cast-original")
        third = self.add(game.engine, "Grizzly Bears", zone="hand", ref="third-cast-bears") if answer else None
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand") if answer else None
        self.assert_closed(game, taigam)
        self.prepare(game, mana={"C": 4, "G": 2, **({"R": 1} if answer else {})})
        if answer:
            game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        reserve = {"C": 3, "G": 1, **({"R": 1} if answer else {})}
        self.cast_for(game, "A", first, reserve=reserve)
        self.assertEqual(["spell"], [item.kind for item in game.state.stack])
        self.resolve_top(game)
        return game, taigam, second, third, counter

    def suspended_creature(self, seed):
        game, taigam, original, _, _ = self.scene(seed, "Grizzly Bears")
        before = game.state.cards[original.object_id].logical_object_id
        self.cast(game, "A", original)
        self.assertEqual(["spell", "triggered_ability"], [item.kind for item in game.state.stack])
        self.assertEqual(taigam.object_id, game.state.stack[-1].source_object_id)
        self.resolve_top(game)
        card = game.state.cards[original.object_id]
        self.assertEqual(("exile", 4), (card.zone, card.counters.get("time")))
        self.assertNotEqual(before, card.logical_object_id)
        marker = current_cast_suspended_exile(card)
        self.assertIsNotNone(marker)
        self.assertTrue(marker.grants_suspend)
        copies = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual(1, len(copies))
        self.assertNotEqual(card.object_id, copies[0].card_object_id)
        self.resolve_top(game)
        tokens = [body for body in game.state.cards.values() if body.zone == "battlefield" and body.is_token]
        self.assertEqual(1, len(tokens))
        self.assertEqual(2, len([row for row in game.engine._current_turn_history("spell_cast") if row.actor == "A"]))
        return self.replay(game, load=True), original.object_id

    def place_trigger_batch(self, game, items=()):
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        if items:
            enqueue_trigger_batch(engine, items)
        self.assertFalse(begin_pending_trigger_batch(engine))
        engine._grant_priority("A")
        engine.pump()

    def test_original_creature_uses_owner_upkeep_and_any_last_counter_removal(self):
        game, object_id = self.suspended_creature(70262071)
        every_actor = {
            seat: collect_trigger_items(game.engine, "step.begin", {
                "phase": "beginning", "step": "upkeep", "player": seat, "previous_upkeep_timestamp": 0,
            })
            for seat in "ABCD"
        }
        self.assertEqual([1, 0, 0, 0], [len(every_actor[seat]) for seat in "ABCD"])
        self.place_trigger_batch(game, every_actor["A"])
        self.assertEqual(SUSPEND_UPKEEP_SEMANTIC_KEY, game.state.stack[-1].semantic_key)
        self.checkpoint(game)
        self.resolve_top(game)
        card = game.state.cards[object_id]
        self.assertEqual(3, card.counters["time"])
        self.assertFalse(any(item.semantic_key == SUSPEND_CAST_SEMANTIC_KEY for item in game.state.stack))
        game = self.replay(game, load=True)
        card = game.state.cards[object_id]
        # Seed the ordinary counter-removal transaction outside the upkeep producer.
        # The player-facing cast triggered by that transaction is replayed below.
        removal = CounterRemoval(object_id, "time", 3, expected_zone="exile",
                                 expected_logical_object_id=card.logical_object_id)
        commit_counter_removal_effect(game.engine, plan_counter_removal_effect(game.engine, removal))
        self.place_trigger_batch(game)
        self.assertEqual(SUSPEND_CAST_SEMANTIC_KEY, game.state.stack[-1].semantic_key)
        self.assertEqual(0, card.counters.get("time", 0))
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.checkpoint(game)
        decision = self.resolve(game)
        self.assertEqual("selection.exile_cast", decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "cast"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast"})
        changed = self.replay(game, load=True)
        stack_spell = next(item for item in changed.state.stack if item.card_object_id == object_id)
        self.assertIn(SUSPEND_HASTE_CONTEXT_FIELD, stack_spell.context)
        for seat in ("B", "A"):
            gain_control_of_stack_spell(changed.engine, stack_ref=stack_spell.ref, actor=seat,
                                        source=ResolutionEffectSource("fixture-control"),
                                        reason="Fixture changes the resolving creature's spell control")
        self.assertNotIn(SUSPEND_HASTE_CONTEXT_FIELD, stack_spell.context)
        self.settle(game)
        current = game.state.cards[object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertTrue(has_effective_haste(game.engine, current))
        self.assertIsNone(current_cast_suspended_exile(current))
        replayed = self.replay(game, load=True)
        replayed.engine.change_control(object_id, "B", reason="Fixture transfers the resolved creature")
        self.assertFalse(has_effective_haste(replayed.engine, replayed.state.cards[object_id]))
        replayed.engine.move_card(object_id, "exile", log=False)
        self.assertIsNone(current_cast_suspended_exile(replayed.state.cards[object_id]))

    def test_countered_second_cast_still_copies_x_and_keeps_the_same_target(self):
        game, taigam, spell, third, answer = self.scene(70262072, "Blaze", answer=True)
        offer = self.action(game, "A", spell)
        result = game.act("pilot:A", {"action_id": offer["id"], "x": 2, "targets": ["C"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        original = next(item for item in game.state.stack if item.card_object_id == spell.object_id)
        self.assertEqual(taigam.object_id, game.state.stack[-1].source_object_id)
        self.cast(game, "B", answer, [original.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.resolve_top(game)
        copy, = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual((2, ["C"]), (copy.x_value, copy.targets))
        self.resolve_top(game)
        self.assertEqual(38, game.state.players["C"].life)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertIsNone(current_cast_suspended_exile(game.state.cards[spell.object_id]))
        self.cast(game, "A", third)
        self.assertEqual(["spell"], [item.kind for item in game.state.stack])
        self.settle(game)
        self.assertEqual(3, len([row for row in game.engine._current_turn_history("spell_cast") if row.actor == "A"]))
        self.replay(game, load=True)

    def test_omitting_the_grant_breaks_the_native_exile_witness(self):
        with patch("quorune.effect_runtime.cast_spell_suspend.record_cast_suspension"):
            with self.assertRaises(AssertionError):
                self.suspended_creature(70262073)


    def _delay_case(self, seed, target_name, *, flashback=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        target = self.add(game.engine, target_name, zone="graveyard" if flashback else "hand", ref="delay-target-card")
        delay = self.add(game.engine, "Delay", seat="B", zone="hand", ref="delay-counter-spell")
        self.assert_closed(game, delay)
        self.assert_closed(game, target)
        self.prepare(game, mana={"C": 4, "G": 2, "U": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        self.checkpoint(game)
        if flashback:
            offer = self.action(game, "A", target)
            result = scenario.accepted_action(self, game.act, "pilot:A", {
                "action_id": offer["id"], "cost_option": "flashback", "pay": "auto",
            })
        else:
            self.cast(game, "A", target)
        victim, = [item for item in game.state.stack if item.card_object_id == target.object_id]
        self.cast(game, "B", delay, [victim.ref])
        self.resolve_top(game)
        return game, victim, game.state.cards[target.object_id]

    def test_delay_counters_and_suspends_the_exact_physical_spell(self):
        game, victim, card = self._delay_case(70262081, "Grizzly Bears")
        self.assertFalse(any(item.ref == victim.ref for item in game.state.stack))
        self.assertEqual(("exile", 3, "A"), (card.zone, card.counters.get("time"), card.owner))
        marker = current_cast_suspended_exile(card)
        self.assertIsNotNone(marker)
        self.assertTrue(marker.grants_suspend)
        counter = next(row for row in game.state.events
                       if row.code == "stack.counter" and row.details.get("stack") == victim.ref)
        self.assertEqual("exile", counter.details["destination"])
        game = self.replay(game, load=True)

        upkeep = {"phase": "beginning", "step": "upkeep", "previous_upkeep_timestamp": 0}
        owner = collect_trigger_items(game.engine, "step.begin", {**upkeep, "player": "A"})
        opponent = collect_trigger_items(game.engine, "step.begin", {**upkeep, "player": "B"})
        self.assertEqual([SUSPEND_UPKEEP_SEMANTIC_KEY], [item.semantic_key for item in owner])
        self.assertFalse(opponent)
        self.place_trigger_batch(game, owner)
        self.checkpoint(game)
        self.resolve_top(game)
        card = game.state.cards[card.object_id]
        self.assertEqual(2, card.counters["time"])
        removal = CounterRemoval(card.object_id, "time", 2, expected_zone="exile",
                                 expected_logical_object_id=card.logical_object_id)
        commit_counter_removal_effect(game.engine, plan_counter_removal_effect(game.engine, removal))
        self.place_trigger_batch(game)
        self.checkpoint(game)
        self.assertEqual(SUSPEND_CAST_SEMANTIC_KEY, game.state.stack[-1].semantic_key)
        self.assertEqual("selection.exile_cast", self.resolve(game).kind)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "cast"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        mana = dict(game.state.players["A"].mana_pool)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast"})
        self.assertEqual(mana, game.state.players["A"].mana_pool)
        self.settle(game)
        new = game.state.cards[card.object_id]
        self.assertEqual("battlefield", new.zone)
        self.assertTrue(has_effective_haste(game.engine, new))
        self.assertIsNone(current_cast_suspended_exile(new))
        self.replay(game, load=True)

    def test_delay_respects_counter_prohibition_and_flashback(self):
        with self.subTest(case="uncounterable"):
            game, victim, card = self._delay_case(70262082, "Carnage Tyrant")
            self.assertEqual("stack", card.zone)
            self.assertTrue(any(item.ref == victim.ref for item in game.state.stack))
            self.assertFalse(card.counters.get("time"))
            self.assertIsNone(current_cast_suspended_exile(card))
            self.settle(game)
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
            self.replay(game, load=True)
        with self.subTest(case="flashback"):
            game, victim, card = self._delay_case(70262083, "Think Twice", flashback=True)
            self.assertFalse(any(item.ref == victim.ref for item in game.state.stack))
            self.assertEqual(("exile", 3), (card.zone, card.counters.get("time")))
            self.assertTrue(current_cast_suspended_exile(card).grants_suspend)
            self.replay(game, load=True)

    def test_delay_countering_a_spell_copy_creates_no_suspended_card(self):
        game, _, original, _, _ = self.scene(70262084, "Grizzly Bears")
        delay = self.add(game.engine, "Delay", seat="B", zone="hand", ref="delay-counter-copy")
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", original)
        self.resolve_top(game)
        copy, = [item for item in game.state.stack if item.kind == "spell_copy"]
        original_exile = game.state.cards[original.object_id]
        self.assertEqual(("exile", 4), (original_exile.zone, original_exile.counters.get("time")))
        self.cast(game, "B", delay, [copy.ref])
        self.resolve_top(game)
        self.assertFalse(any(item.ref == copy.ref for item in game.state.stack))
        self.assertFalse(any(body.zone == "exile" and current_cast_suspended_exile(body)
                             for body in game.state.cards.values() if body.ref != original_exile.ref))
        self.assertEqual(4, game.state.cards[original.object_id].counters.get("time"))
        self.replay(game, load=True)

    def test_delay_complete_shape_and_dependency_withdrawal(self):
        from quorune.zone_trigger_events import COUNTER_SUSPEND_CAPABILITY, COUNTER_SUSPEND_DESTINATION

        card = self.db.lookup("Delay", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        exact = compile_oracle_card(card, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        node, = exact.faces[0].nodes
        effect, = node.effects
        self.assertEqual("counter_stack_target", effect["op"])
        self.assertEqual(COUNTER_SUSPEND_DESTINATION, effect["counter_destination"])
        self.assertIn(COUNTER_SUSPEND_CAPABILITY, node.capability_dependencies)
        for before, after in (("three time counters", "two time counters"), ("gains suspend", "gains haste"),
                             ("Counter target spell", "Counter target creature spell")):
            changed = replace(card, oracle_text=card.oracle_text.replace(before, after, 1))
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)

        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        entry = next(row for row in raw["capabilities"] if row["id"] == COUNTER_SUSPEND_CAPABILITY)
        entry.update(status="blocked", blockers=["Test-only counter suspension authority withdrawal"])
        current = read_evidence_document(ROOT / "quorune/rules/capability-evidence.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        registry = CapabilityRegistry(raw)
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids={row["test_id"] for row in current["declarations"]})
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        changed = compile_oracle_card(card, **{**options, "capability_registry": registry})
        self.assertNotEqual("exact", changed.status)

    def test_delay_native_witness_detects_missing_suspend_grant(self):
        with patch("quorune.effect_runtime.cast_spell_suspend.record_cast_suspension"):
            with self.assertRaises(AssertionError):
                self.test_delay_counters_and_suspends_the_exact_physical_spell()

    def _public_session(self, seed):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        if "db" not in self.__dict__:
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            commander = "Isamaru, Hound of Konda"
            self.deck = DeckDefinition("External suspension", [
                DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
            ], [commander])
        game = self.session(seed)
        for seat in "ABCD":
            for oid in tuple(game.state.players[seat].zones["hand"]):
                game.engine.move_card(oid, "library", log=False)
        return game

    def _platform(self, seed, name="Grizzly Bears", *, printed=False):
        game = self._public_session(seed)
        platform = self.add(game.engine, PLATFORM, zone="hand" if printed else "battlefield")
        attacker = self.add(game.engine, "Grizzly Bears", ref="attacker")
        attacker.acquired_control_turn_count = -1
        target = self.add(game.engine, name, zone="graveyard", ref="suspend-candidate") if name else None
        self.assert_closed(game, platform)
        return game, platform, attacker, target

    def _declared_platform(self, seed, name="Grizzly Bears", *, tax=False, payment=False):
        game, platform, attacker, target = self._platform(seed, name)
        if tax:
            self.add(game.engine, "Sphere of Resistance", seat="C")
        if payment:
            self.add(game.engine, "Wastes", ref="tax-source")
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, "B")])
        self.target(game, "A", [target.ref])
        self.assertEqual(1, self.trigger_count(game, platform))
        return game, target

    def _assert_suspended(self, game, target, *, count=2, printed=False):
        from quorune.suspend import suspended_card_spec

        arrived = game.state.cards[target.object_id]
        self.assertEqual(("exile", count), (arrived.zone, arrived.counters.get("time", 0)))
        marker = current_cast_suspended_exile(arrived)
        self.assertIsNotNone(marker)
        self.assertEqual(arrived.logical_object_id, marker.logical_object_id)
        self.assertIs(marker.grants_suspend, not printed)
        self.assertEqual(bool(count), suspended_card_spec(game.engine, arrived) is not None)
        for seat in "ABCD":
            self.assertIn(arrived.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        return arrived

    def _kang(self, seed, names, *, in_play=False, empty=False):
        game = self._public_session(seed)
        source = self.add(game.engine, KANG, zone="battlefield" if in_play else "hand", ref="villain")
        source.acquired_control_turn_count = -1
        if empty:
            for oid in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "graveyard", semantic_events=False, log=False)
        prefix = [self.add(game.engine, name, zone="library", ref=f"unseen-top-{index}")
                  for index, name in reversed(tuple(enumerate(names)))]
        self.assert_closed(game, source)
        return game, source, list(reversed(prefix))

    def _enter_and_scan(self, game, source):
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "U": 1, "B": 1})
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("permanent.enter", game.state.stack[-1].context["event"])
        self.assertFalse(game.state.stack[-1].targets)

    def _next_upkeep(self, game, card):
        for seat in "BCDA":
            self.until(game, lambda current: current.state.active_player == seat and current.state.step == "upkeep")
            triggers = [item for item in game.state.stack
                        if item.semantic_key == SUSPEND_UPKEEP_SEMANTIC_KEY and item.source_object_id == card.object_id]
            self.assertEqual(["A"] if seat == "A" else [], [item.controller for item in triggers])
        self.resolve_top(game)

    def _cast_window(self, game, card):
        self._next_upkeep(game, card)
        self.assertEqual(1, game.state.cards[card.object_id].counters["time"])
        self._next_upkeep(game, card)
        self.assertEqual(0, game.state.cards[card.object_id].counters.get("time", 0))
        self.assertEqual([SUSPEND_CAST_SEMANTIC_KEY], [item.semantic_key for item in game.state.stack])
        return self.resolve(game)

    def _replacement(self, *, destination=None, amount=None, optional=False):
        from quorune.replacement import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField

        field = "destination" if destination else "amount"
        value = destination or amount
        return ReplacementEffect(
            effect_id=f"external-{field}-{value}", source_id="counter-or-move", optional=optional,
            event_kind="zone.change" if destination else "counter.place", replacement_class=ReplacementClass.OTHER,
            conditions={"destination": {"eq": "exile"}} if destination else {"counter_name": {"eq": "time"}},
            operations=(SetField(field, value),),
        )

    def test_external_suspend_exact_authority_and_omission(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        game = self._public_session(70262810)
        for name, oid, version, cap, event, timing, coverage in (
                (PLATFORM, "78019626-1154-483f-b862-73982f9ddc7f", 3,
                 "trigger.attack.graveyard_nonland_exile_two_time_suspend", "creature.attacks",
                 "with_time_counters", "one_or_more_event_batch"),
                (KANG, "c8e0b90c-edfb-4024-9ed5-398966f4ac72", 4,
                 "trigger.enter_or_attack.exile_until_nonland_suspend_two", "permanent.enter",
                 "then_time_counters", "fixed_multi_event_subscription")):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual(oid, record.oracle_id)
                self.assertFalse(self.db.rulings(record))
                row, = semantic_preflight(self.db, DeckDefinition("Suspend", [DeckEntry(name)], []))["cards"]
                self.assertEqual("fully_playable", row["status"], row)
                self.assertTrue(row["card_program_strict_capability_ready"])
                source = self.add(game.engine, name)
                self.assert_closed(game, source)
                programs = game.engine.semantics.programs_for_oracle(oid)
                trigger, = [p for p in programs if p.event == event]
                self.assertEqual("battlefield", trigger.active_zone)
                self.assertIn(coverage, trigger.coverage)
                effect, = trigger.effects
                self.assertEqual(("exile", version, 2), (effect["op"], effect["cast_spell_suspend_version"], effect[timing]))
                if name == PLATFORM:
                    self.assertEqual({"categories": ["card"], "zones": ["graveyard"], "owner_relation": "you",
                                      "count": 1, "types_none": ["land"]}, trigger.target_schema)
                else:
                    self.assertIsNone(trigger.target_schema)
                    self.assertEqual({"static:front:n1", "trigger:front:n2"}, {p.ability_id for p in programs})
                self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=None).status)
                for before, after in (("two time counters", "three time counters"), ("nonland", "land"),
                                      ("it gains suspend", "it gains haste")):
                    altered = replace(record, oracle_text=record.oracle_text.replace(before, after))
                    ir = compile_oracle_card(altered, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertTrue(ir.material_residuals, altered.oracle_text)
                for dependency in (cap, "counter.placement.quantity_replacement", "casting.lifecycle.fixed_zone_cast",
                                   "casting.permission.one_shot_exile_without_mana", "zone.change.destination_replacement",
                                   "trigger.effect.fixed_event", "trigger.placement.apnap",
                                   "target.revalidate_resolution" if name == PLATFORM else "trigger.subscription.fixed_multi_event"):
                    self.assertIn(dependency, trigger.capability_dependencies)
                    deps = tuple(d for d in trigger.capability_dependencies if d != dependency)
                    reduced = replace(trigger, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                    denial = bind_semantic_program_runtime(reduced, capability_registry=self.registry,
                                                           profile="commander_review")
                    self.assertIn("capability:undeclared_runtime_dependency:" + dependency, denial["blockers"])
                if name == KANG:
                    # A retained pair rejects a mismatched primary event at construction.
                    with self.assertRaisesRegex(ValueError, "primary event must match its first subscription"):
                        replace(trigger, event="spell.cast")
                    wrong_event = replace(trigger, event="spell.cast", event_condition=second_controller_cast_condition())
                else:
                    wrong_event = replace(trigger, event="spell.cast")
                for mutant in (wrong_event, replace(trigger, event_condition=None),
                               replace(trigger, effects=[{**effect, "cast_spell_suspend_version": 1}]),
                               replace(trigger, effects=[{**effect, timing: True}]),
                               replace(trigger, effects=[{**effect, timing: 3}]),
                               replace(trigger, effects=[{**effect, "additional": True}]),
                               replace(trigger, target_schema={**(trigger.target_schema or {}), "count": 2}),
                               replace(trigger, coverage=tuple(x for x in trigger.coverage if x != coverage))):
                    result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
                    self.assertFalse(result["strict"])
        with patch("quorune.effect_runtime.cast_spell_suspend.record_cast_suspension"):
            broken, target = self._declared_platform(70262811)
            self.assertIsNone(self.resolve(broken))
            self.assertEqual(2, broken.state.cards[target.object_id].counters["time"])
            with self.assertRaises(AssertionError):
                self._assert_suspended(broken, target)
        with patch("quorune.effect_runtime.cast_spell_suspend._place_exile_time_counters"):
            broken, source, cards = self._kang(70262812, ("Grizzly Bears",))
            self._enter_and_scan(broken, source)
            self.assertIsNone(self.resolve(broken))
            self.assertIn("flying", broken.engine._combat_keywords(broken.state.cards[source.object_id]))
            with self.assertRaises(AssertionError):
                self._assert_suspended(broken, cards[0])

    def test_time_platform_attack_batch_target_and_response(self):
        game, platform, attacker, target = self._platform(70262820, printed=True)
        second = self.add(game.engine, "Grizzly Bears", ref="second-attacker")
        second.acquired_control_turn_count = -1
        land = self.add(game.engine, "Island", zone="graveyard", ref="grave-land")
        foreign = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B", ref="foreign-card")
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        for name in ("Plains", "Wastes"):
            self.add(game.engine, name, seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 4})
        self.cast(game, "A", platform)
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(attacker, "B"), (second, "C")])
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.target", decision["kind"])
        self.assertEqual([target.ref], decision["ctx"]["target_schema"]["legal_refs"])
        for seat, refs in (("A", []), ("B", [target.ref]), ("A", [land.ref]), ("A", [foreign.ref]),
                           ("A", [target.ref, target.ref])):
            reject(self, game, "pilot:" + seat, {"action_id": "choose", "targets": refs})
        self.target(game, "A", [target.ref])
        self.assertEqual(1, self.trigger_count(game, platform))
        self.cast(game, "B", destroy, [platform.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[platform.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, target)
        self.replay(game, load=True)

        game, platform, attacker, target = self._platform(70262821)
        walker = self.add(game.engine, "Chandra Nalaar", seat="C")
        walker.counters["loyalty"] = 6
        response = self.add(game.engine, "Cremate", seat="B", zone="hand")
        self.add(game.engine, "Swamp", seat="B")
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, walker.ref)])
        self.target(game, "A", [target.ref])
        self.cast(game, "B", response, [target.ref])
        self.resolve_top(game)
        stale = self.replay(game, load=True)
        stale.engine.move_card(target.object_id, "graveyard", log=False)
        self.assertNotEqual(target.logical_object_id, stale.state.cards[target.object_id].logical_object_id)
        self.assertIsNone(self.resolve(stale))
        self.assertEqual("graveyard", stale.state.cards[target.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(current_cast_suspended_exile(game.state.cards[target.object_id]))
        self.replay(game, load=True)

        game, platform, attacker, _ = self._platform(70262822, None)
        self.add(game.engine, "Island", zone="graveyard")
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, "B")])
        self.assertFalse(self.trigger_count(game, platform))
        self.assertNotEqual("semantic.target", game.state.pending_decision.kind)
        self.replay(game, load=True)

        game, platform, attacker, first = self._platform(70262823)
        second = self.add(game.engine, "Sol Ring", zone="graveyard")
        assault = self.add(game.engine, "Relentless Assault", zone="hand")
        for index, land in enumerate(("Mountain", "Mountain", "Forest", "Forest")):
            self.add(game.engine, land, ref=f"assault-payment-{index}")
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, "B")])
        self.target(game, "A", [first.ref])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.cast_for(game, "A", assault)
        self.resolve_top(game)
        self.attack(game, [(attacker, "C")])
        self.target(game, "A", [second.ref])
        self.assertEqual(1, self.trigger_count(game, platform))
        self.assertIsNone(self.resolve(game))
        for card in (first, second):
            self._assert_suspended(game, card)
        self.replay(game, load=True)

        game, platform, _, target = self._platform(70262824)
        opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="opponent")
        opponent.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, actor="B", active="B")
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": "attack", "attackers": {opponent.ref: "A"}})
        self.assertNotEqual("semantic.target", game.state.pending_decision.kind)
        self.assertFalse(self.trigger_count(game, platform))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)

    def _check_external_counter_receipt(self, game, target, command, origin):
        from copy import deepcopy

        original = deepcopy(game.state.pending_decision.continuation)
        event, = original["replacement_batch"]["events"]
        current = game.state.cards[target.object_id]
        self.assertEqual(origin, current.zone)
        origin_identity = current.logical_object_id
        self.assertEqual(target.object_id, event["affected_object"]["object_id"])
        self.assertEqual("counter.place", event["kind"])
        self.assertEqual(f"counter.place:suspend:{original['stack_ref']}:{current.logical_object_id}",
                         event["event_id"])
        self.assertEqual("exile", event["payload"]["target_zone"])
        destination = event["payload"]["target_logical_object_id"]
        self.assertNotEqual(current.logical_object_id, destination)
        for field in ("origin", "destination", "physical"):
            with self.subTest(changed_receipt=field):
                saved, = game.state.pending_decision.continuation["replacement_batch"]["events"]
                if field == "origin":
                    saved["event_id"] += ":stale"
                elif field == "destination":
                    saved["payload"]["target_logical_object_id"] = destination + ":stale"
                else:
                    saved["affected_object"]["object_id"] = game.state.stack[-1].source_object_id
                reject(self, game, "pilot:A", command)
                game.state.pending_decision.continuation = deepcopy(original)
                self.assertEqual(origin, game.state.cards[target.object_id].zone)
                self.assertEqual(origin_identity, game.state.cards[target.object_id].logical_object_id)
        return destination

    def test_time_platform_with_counters_replacement_and_rollback(self):
        from quorune.semantic_runtime import zone_replacements

        game, target = self._declared_platform(70262830, "Sol Ring")
        old = game.state.cards[target.object_id].logical_object_id
        arrivals = []
        dispatch = game.engine._dispatch_zone_change_events

        def observe(card, *args, **kwargs):
            if card.object_id == target.object_id and kwargs["destination"] == "exile":
                arrivals.append((card.logical_object_id, card.counters.get("time", 0)))
            return dispatch(card, *args, **kwargs)

        with patch.object(game.engine, "_dispatch_zone_change_events", side_effect=observe):
            self.assertIsNone(self.resolve(game))
        card = self._assert_suspended(game, target)
        self.assertNotEqual(old, card.logical_object_id)
        self.assertEqual([(card.logical_object_id, 2)], arrivals)
        self.replay(game, load=True)

        collect = zone_replacements.collect_zone_change_replacement_effects
        redirects = tuple(self._replacement(destination=zone) for zone in ("library", "hand"))

        def with_redirect(host, **kwargs):
            return (*collect(host, **kwargs), *redirects)

        game, target = self._declared_platform(70262831)
        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", side_effect=with_redirect):
            self.assertEqual("replacement.order", self.resolve(game).kind)
            self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            choice, = [v["id"] for v in options if "external-destination-hand" in v["id"]]
            command = {"action_id": "choose", "replacement": choice}
            reject(self, game, "pilot:C", command)
            reject(self, game, "pilot:A", {**command, "replacement": "stale"})
            game = self.replay(game, load=True)
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertIsNone(self.resolve(game))
            diverted = game.state.cards[target.object_id]
            self.assertEqual(("hand", 0), (diverted.zone, diverted.counters.get("time", 0)))
            self.assertIsNone(current_cast_suspended_exile(diverted))
            self.replay(game, load=True)

        game, target = self._declared_platform(70262832)
        with patch("quorune.counter_placement.collect_counter_placement_replacement_effects",
                   return_value=(self._replacement(amount=4, optional=True),)):
            self.assertEqual("replacement.order", self.resolve(game).kind)
            self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
            game = self.replay(game, load=True)
            choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            selected = next(x["id"] for x in choices if not x.get("decline") and "external-amount-4" in x["id"])
            command = {"action_id": "choose", "replacement": selected}
            reject(self, game, "pilot:B", command)
            expected = self._check_external_counter_receipt(game, target, command, "graveyard")
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertIsNone(self.resolve(game))
            arrived = self._assert_suspended(game, target, count=4)
            self.assertEqual(expected, arrived.logical_object_id)
            self.replay(game, load=True)

    def test_time_platform_grant_owner_cast_and_haste(self):
        for index, mode in enumerate(("untaxed", "paid", "unpayable", "declined", "printed", "targeted")):
            with self.subTest(mode=mode):
                name = {"printed": "Lotus Bloom", "targeted": "Lightning Bolt"}.get(mode, "Grizzly Bears")
                game, target = self._declared_platform(70262840 + index, name,
                                                     tax=mode in {"paid", "unpayable"}, payment=mode == "paid")
                self.assertIsNone(self.resolve(game))
                self._assert_suspended(game, target, printed=mode == "printed")
                game = self.replay(game, load=True)
                decision = self._cast_window(game, target)
                if mode == "unpayable":
                    self.assertIsNone(decision)
                    self.assertEqual("exile", game.state.cards[target.object_id].zone)
                    self.replay(game, load=True)
                    continue
                self.assertEqual(("selection.exile_cast", ["A"]), (decision.kind, list(decision.actors)))
                for seat in "BCD":
                    self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                if mode == "paid":
                    offer, = decision.payload_by_actor["A"]["cast_options"]
                    self.assertEqual(("without_mana_cost", 1), (offer["id"], offer["requirements"]["GENERIC"]))
                command = {"action_id": "cast"}
                if mode == "targeted":
                    reject(self, game, "pilot:A", {**command, "targets": ["missing"]})
                    command["targets"] = ["D"]
                reject(self, game, "pilot:C", command)
                reject(self, game, "pilot:A", {**command, "cost_option": "normal"})
                game = self.replay(game, load=True)
                life = game.state.players["D"].life
                if mode == "declined":
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "decline"})
                    self._assert_suspended(game, target, count=0)
                    self.assertFalse(game.state.stack)
                else:
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertEqual("stack", game.state.cards[target.object_id].zone)
                    self.assertEqual(target.object_id, game.state.stack[-1].card_object_id)
                    if mode == "paid":
                        self.assertTrue(game.state.cards["fixture:tax-source"].tapped)
                    self.assertIsNone(self.resolve(game))
                    arrived = game.state.cards[target.object_id]
                    self.assertIsNone(current_cast_suspended_exile(arrived))
                    if mode == "targeted":
                        self.assertEqual("graveyard", arrived.zone)
                        self.assertEqual(life - 3, game.state.players["D"].life)
                    else:
                        self.assertEqual("battlefield", arrived.zone)
                        self.assertEqual(mode != "printed", has_effective_haste(game.engine, arrived))
                self.replay(game, load=True)

        # Exercise the same last-counter observer outside upkeep using the real removal owner.
        game, target = self._declared_platform(70262846)
        self.assertIsNone(self.resolve(game))
        current = self._assert_suspended(game, target)
        removal = CounterRemoval(current.object_id, "time", 2, expected_zone="exile",
                                 expected_logical_object_id=current.logical_object_id)
        commit_counter_removal_effect(game.engine, plan_counter_removal_effect(game.engine, removal))
        self.place_trigger_batch(game)
        self.assertEqual([SUSPEND_CAST_SEMANTIC_KEY], [i.semantic_key for i in game.state.stack])
        self.checkpoint(game)
        stale = self.replay(game, load=True)
        stale.engine.move_card(target.object_id, "hand", log=False)
        stale.engine.move_card(target.object_id, "exile", log=False)
        self.assertIsNone(self.resolve(stale))
        self.assertIsNone(current_cast_suspended_exile(stale.state.cards[target.object_id]))
        self.assertEqual("selection.exile_cast", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "decline"})
        self.replay(game, load=True)

    def test_kang_prime_entry_scan_exhaustion_and_privacy(self):
        for index, (prefix, moved) in enumerate((
                ((), 0), (("Island", "Plains"), 2), (("Grizzly Bears", "Swamp"), 1),
                (("Island", "Forest", "Sol Ring", "Grizzly Bears"), 3))):
            with self.subTest(prefix=prefix):
                game, source, cards = self._kang(70262850 + index, prefix, empty=True)
                self._enter_and_scan(game, source)
                for seat in "BCD":
                    view = json.dumps(game.packet("pilot:" + seat, full=True))
                    for card in cards:
                        self.assertNotIn(card.ref, view)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                zones = game.state.players["A"].zones
                self.assertEqual([card.object_id for card in cards[:moved]], zones["exile"])
                self.assertEqual([card.object_id for card in reversed(cards[moved:])], zones["library"])
                for seat in "BCD":
                    view = json.dumps(game.packet("pilot:" + seat, full=True))
                    for n, card in enumerate(cards):
                        self.assertEqual(n < moved, card.ref in view)
                for card in cards[:moved]:
                    if card.printed_name in ("Island", "Forest", "Plains"):
                        self.assertFalse(game.state.cards[card.object_id].counters)
                        self.assertIsNone(current_cast_suspended_exile(game.state.cards[card.object_id]))
                    else:
                        self._assert_suspended(game, card)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

        game, source, cards = self._kang(70262854, ("Sol Ring", "Grizzly Bears", "Forest"))
        response = self.add(game.engine, "Reach Through Mists", zone="hand")
        kill = self.add(game.engine, "Murder", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "U": 2, "B": 1})
        self.cast_for(game, "A", source, reserve={"U": 1})
        self.resolve_top(game)
        self.cast(game, "A", response)
        self.resolve_top(game)
        self.cast(game, "B", kill, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[cards[0].object_id].zone)
        self._assert_suspended(game, cards[1])
        self.assertEqual("library", game.state.cards[cards[2].object_id].zone)
        self.replay(game, load=True)

        from quorune.semantic_runtime import zone_replacements
        game, source, cards = self._kang(70262855, ("Island", "Sol Ring", "Grizzly Bears", "Plains"))
        self._enter_and_scan(game, source)
        redirect = replace(self._replacement(destination="graveyard"), conditions={
            "object_ref": {"eq": cards[1].ref}, "origin": {"eq": "library"}, "destination": {"eq": "exile"},
        })
        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", return_value=(redirect,)):
            self.assertIsNone(self.resolve(game))
            self.assertEqual("graveyard", game.state.cards[cards[1].object_id].zone)
            self.assertIsNone(current_cast_suspended_exile(game.state.cards[cards[1].object_id]))
            self._assert_suspended(game, cards[2])
            self.assertEqual("library", game.state.cards[cards[3].object_id].zone)
            self.replay(game, load=True)

    def test_kang_prime_flying_and_attack_scan(self):
        for index, mode in enumerate(("other", "unblocked", "blocked")):
            with self.subTest(mode=mode):
                game, source, cards = self._kang(70262860 + index, ("Island", "Sol Ring", "Forest"), in_play=True)
                other = self.add(game.engine, "Grizzly Bears", ref="other-bear")
                other.acquired_control_turn_count = -1
                ground = self.add(game.engine, "Grizzly Bears", ref="ground-only", seat="B")
                flyer = self.add(game.engine, "Wind Drake", ref="flyer", seat="B")
                scenario.prepare_checkpoint(self, game)
                self.assertIn("flying", game.engine._combat_keywords(source))
                if mode == "other":
                    self.attack(game, [(other, "B")])
                    self.assertFalse(self.trigger_count(game, source))
                    self.assertEqual("library", game.state.cards[cards[0].object_id].zone)
                    self.replay(game, load=True)
                    continue
                self.attack(game, [(source, "B")])
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual("creature.attacks", game.state.stack[-1].context["event"])
                self.assertIsNone(self.resolve(game))
                self._assert_suspended(game, cards[1])
                self.assertEqual([c.object_id for c in cards[:2]], game.state.players["A"].zones["exile"])
                self.until(game, lambda current: current.state.pending_decision.kind == "combat.blockers")
                reject(self, game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
                before = game.state.players["B"].life
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "block", "blocks": {flyer.ref: source.ref} if mode == "blocked" else {},
                })
                self.until(game, lambda current: current.state.phase == "postcombat_main")
                self.assertEqual(before - (0 if mode == "blocked" else 3), game.state.players["B"].life)
                if mode == "blocked":
                    self.assertEqual("graveyard", game.state.cards[flyer.object_id].zone)
                    self.assertEqual(2, game.state.cards[source.object_id].marked_damage)
                self.replay(game, load=True)

        game, source, cards = self._kang(70262864, ("Grizzly Bears", "Forest"), in_play=True)
        defending = self.add(game.engine, "Hissing Miasma", seat="B")
        scenario.prepare_checkpoint(self, game, defending)
        life = game.state.players["A"].life
        self.attack(game, [(source, "B")])
        self.assertEqual([("A", source.object_id), ("B", defending.object_id)],
                         [(s.controller, s.source_object_id) for s in game.state.stack])
        self.resolve_top(game)
        self.assertEqual(life - 1, game.state.players["A"].life)
        self.assertEqual("library", game.state.cards[cards[0].object_id].zone)
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, cards[0])
        self.replay(game, load=True)

        game, source, cards = self._kang(70262863, ("Sol Ring", "Forest"))
        boar = self.add(game.engine, "Ilharg, the Raze-Boar")
        boar.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(boar, "C")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": source.ref})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "B"})
        self.assertEqual("B", game.state.combat.attackers[source.object_id])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("permanent.enter", game.state.stack[-1].context["event"])
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, cards[0])
        self.assertEqual("library", game.state.cards[cards[1].object_id].zone)
        self.replay(game, load=True)

    def test_kang_prime_post_exile_time_and_cast(self):
        game, source, cards = self._kang(70262870, ("Plains", "Grizzly Bears"))
        self._enter_and_scan(game, source)
        arrivals = []
        dispatch = game.engine._dispatch_zone_change_events

        def observe(card, *args, **kwargs):
            if kwargs["destination"] == "exile":
                arrivals.append((card.ref, card.counters.get("time", 0)))
            return dispatch(card, *args, **kwargs)

        with patch.object(game.engine, "_dispatch_zone_change_events", side_effect=observe):
            self.assertIsNone(self.resolve(game))
        self.assertEqual([(cards[0].ref, 0), (cards[1].ref, 0)], arrivals)
        self._assert_suspended(game, cards[1])
        game = self.replay(game, load=True)
        self.assertEqual("selection.exile_cast", self._cast_window(game, cards[1]).kind)
        decline = self.replay(game, load=True)
        scenario.accepted_action(self, decline.act, "pilot:A", {"action_id": "decline"})
        self._assert_suspended(decline, cards[1], count=0)
        self.replay(decline, load=True)
        reject(self, game, "pilot:B", {"action_id": "cast"})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast"})
        self.assertIsNone(self.resolve(game))
        creature = game.state.cards[cards[1].object_id]
        self.assertTrue(has_effective_haste(game.engine, creature))
        self.assertIsNone(current_cast_suspended_exile(creature))
        self.assertEqual("exile", game.state.cards[cards[0].object_id].zone)
        transferred = self.replay(game, load=True)
        transferred.engine.change_control(creature.object_id, "B", reason="Verify control-bound haste")
        self.assertFalse(has_effective_haste(transferred.engine, transferred.state.cards[creature.object_id]))

        for index, amount in enumerate((0, 4)):
            with self.subTest(amount=amount):
                game, source, cards = self._kang(70262871 + index, ("Island", "Lotus Bloom", "Plains"))
                self._enter_and_scan(game, source)
                with patch("quorune.counter_placement.collect_counter_placement_replacement_effects",
                           return_value=(self._replacement(amount=amount, optional=True),)):
                    self.assertEqual("replacement.order", self.resolve(game).kind)
                    self.assertTrue(all(game.state.cards[c.object_id].zone == "library" for c in cards))
                    self.assertFalse(game.state.players["A"].zones["exile"])
                    game = self.replay(game, load=True)
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    choice = next(row["id"] for row in options
                                  if not row.get("decline") and f"external-amount-{amount}" in row["id"])
                    command = {"action_id": "choose", "replacement": choice}
                    reject(self, game, "pilot:D", command)
                    reject(self, game, "pilot:A", {**command, "replacement": "nonexistent"})
                    expected = self._check_external_counter_receipt(game, cards[1], command, "library")
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(game))
                    arrived = self._assert_suspended(game, cards[1], count=amount, printed=True)
                    self.assertEqual(expected, arrived.logical_object_id)
                    self.assertEqual([c.object_id for c in cards[:2]], game.state.players["A"].zones["exile"])
                    self.assertEqual("library", game.state.cards[cards[-1].object_id].zone)
                    self.replay(game, load=True)
