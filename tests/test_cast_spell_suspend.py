"""Native spell copies and counters suspend only the original cards they exile."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.cast_lifecycles import SUSPEND_HASTE_CONTEXT_FIELD
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.control_effects import gain_control_of_stack_spell
from quorune.counter_removal import CounterRemoval, commit_counter_removal_effect, plan_counter_removal_effect
from quorune.deck import DeckDefinition, DeckEntry
from quorune.haste import has_effective_haste
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY, load_default_capability_registry
from quorune.rules.cast_spell_suspend import CAPABILITY, current_cast_suspended_exile, second_controller_cast_condition
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.suspend import SUSPEND_CAST_SEMANTIC_KEY, SUSPEND_UPKEEP_SEMANTIC_KEY
from quorune.trigger_processing import begin_pending_trigger_batch, collect_trigger_items, enqueue_trigger_batch
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index


class CastSpellSuspendTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "cast-spell-suspend.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/cast-spell-suspend-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cast-linked suspension", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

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
        raw = json.loads(DEFAULT_CAPABILITY_REGISTRY.read_bytes())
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
        accepted = game.act("pilot:A", {"action_id": "cast"})
        self.assertTrue(accepted.ok, accepted.summary)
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
            result = game.act("pilot:A", {
                "action_id": offer["id"], "cost_option": "flashback", "pay": "auto",
            })
            self.assertTrue(result.ok, result.summary)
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
        result = game.act("pilot:A", {"action_id": "cast"})
        self.assertTrue(result.ok, result.summary)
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

        raw = json.loads(DEFAULT_CAPABILITY_REGISTRY.read_bytes())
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



TIME_TRAVEL_DRAW = "Reset the Pendulum"
TIME_TRAVEL_STORM = "Borrowed Midnights"
TIME_TRAVEL_PRIOR = "Wind the Springs"
TIME_TRAVEL_BODY = "Sprocket Bearer"
TIME_TRAVEL_SUSPENDED = "Unfinished Automaton"
TIME_TRAVEL_DOUBLER = "Counterweight Press"
TIME_TRAVEL_INCREMENT = "Counterweight Index"
TIME_TRAVEL_COURIER = "Hourwheel Courier"
TIME_TRAVEL_WALKER = "Dawn Mechanician"


def _time_travel_fixture_rows():
    def card(index, name, oracle, *, kind="Sorcery", keywords=()):
        return {
            "oracle_id": f"00000000-0000-4000-8000-{0x814 + index:012x}",
            "name": name, "mana_cost": "{W}", "cmc": 1, "type_line": kind,
            "oracle_text": oracle, "keywords": list(keywords), "colors": ["W"], "color_identity": ["W"],
            "power": "2" if "Creature" in kind else None,
            "toughness": "4" if "Creature" in kind else None,
            "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
        }

    return [
        card(0, TIME_TRAVEL_DRAW, "Time travel.\nDraw a card.", keywords=("Time Travel",)),
        card(1, TIME_TRAVEL_STORM, "Time travel.\nStorm", keywords=("Time Travel", "Storm")),
        card(2, TIME_TRAVEL_PRIOR, "You gain 1 life.", kind="Instant"),
        card(3, TIME_TRAVEL_BODY, "Vigilance", kind="Creature \u2014 Construct", keywords=("Vigilance",)),
        card(4, TIME_TRAVEL_SUSPENDED, "Suspend 2\u2014{W}", kind="Creature \u2014 Construct", keywords=("Suspend",)),
        card(5, TIME_TRAVEL_DOUBLER, "If an effect would put one or more counters on a permanent you control, "
             "it puts twice that many of those counters on that permanent instead.", kind="Enchantment"),
        card(6, TIME_TRAVEL_INCREMENT, "If an effect would put one or more counters on a permanent you control, "
             "it puts that many plus one of those counters on that permanent instead.", kind="Enchantment"),
        card(7, TIME_TRAVEL_COURIER, "Vigilance\nWhenever this creature deals combat damage to a player, time travel.\n"
             "{T}: This creature deals 1 damage to target player.", kind="Creature — Construct", keywords=("Vigilance",)),
        {**card(8, TIME_TRAVEL_WALKER, "+1: You gain 1 life.", kind="Planeswalker"), "loyalty": "4"},
    ]


class TimeTravelNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "original-time-travel.json"
        generic = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_text(encoding="utf-8"))
        fixture.write_text(json.dumps({**generic, "cards": [*generic["cards"][:2], *_time_travel_fixture_rows()],
                                      "rulings": []}), encoding="utf-8")
        database = folder / "original-time-travel.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original time counter witnesses", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _cast_travel(self, game, spell):
        self.assert_closed(game, spell)
        self.cast(game, "A", spell)
        return self.resolve(game)

    def _options(self, game):
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        return tuple(row["id"] for row in ctx["objects"])

    def _command(self, game, choices):
        return game.act("pilot:A", {"action_id": "choose", "changes": choices})

    def _time_subject(self, game, name, *, ref, seat="A", zone="battlefield", count=1, grant=False):
        from quorune.suspend import record_cast_suspension

        obj = self.add(game.engine, name, seat=seat, zone=zone, ref=ref)
        obj.counters["time"] = count
        if grant:
            record_cast_suspension(game.engine, obj)
        return obj

    def _scene(self, seed):
        game = self.session(seed)
        spell = self.add(game.engine, TIME_TRAVEL_DRAW, zone="hand", ref="travel-spell")
        add_to = self._time_subject(game, TIME_TRAVEL_BODY, ref="add_time", count=2)
        remove_from = self._time_subject(game, TIME_TRAVEL_BODY, ref="remove_time", count=3)
        printed = self._time_subject(game, TIME_TRAVEL_SUSPENDED, ref="printed_suspend", zone="exile")
        granted = self._time_subject(game, TIME_TRAVEL_BODY, ref="granted_suspend", zone="exile", grant=True)
        self._time_subject(game, TIME_TRAVEL_BODY, ref="own_non_suspend", zone="exile")
        self._time_subject(game, TIME_TRAVEL_SUSPENDED, ref="foreign_suspend", seat="B", zone="exile")
        self._time_subject(game, TIME_TRAVEL_BODY, ref="foreign_permanent", seat="C")
        face_down = self._time_subject(game, TIME_TRAVEL_SUSPENDED, ref="face_down_exile", zone="exile")
        face_down.face_down = True
        face_down.known_to = []
        face_down.revealed_to = []
        return game, spell, add_to, remove_from, printed, granted

    def _count(self, game, card):
        return game.state.cards[card.object_id].counters.get("time", 0)

    def test_time_travel_shape_keeps_owned_storm_and_draw_siblings(self):
        from quorune.rules.time_travel import time_travel_node_capabilities
        from quorune.time_travel_model import TIME_TRAVEL_CAPABILITY, TIME_TRAVEL_MECHANIC

        for name in (TIME_TRAVEL_DRAW, TIME_TRAVEL_STORM):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                result = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", result.status, result.material_residuals)
                first, second = result.faces[0].nodes
                self.assertIn(TIME_TRAVEL_CAPABILITY, first.capability_dependencies)
                self.assertEqual("time_travel", first.effects[0]["op"])
                self.assertEqual("draw" if name == TIME_TRAVEL_DRAW else "spell.cast",
                                 second.effects[0]["op"] if name == TIME_TRAVEL_DRAW else second.event)
                bad = ({**first.effects[0], "schema_version": True},)
                self.assertFalse(time_travel_node_capabilities(bad, None, (TIME_TRAVEL_MECHANIC,)))
                raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
                for entry in raw["capabilities"]:
                    if entry["id"] == TIME_TRAVEL_CAPABILITY:
                        entry.update(status="blocked", blockers=["time-travel authority withdrawn"])
                withdrawn = CapabilityRegistry(raw)
                withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
                self.assertNotEqual("exact", compile_oracle_card(
                    card, capability_registry=withdrawn, capability_profile="commander_review",
                ).status)

    def test_combat_trigger_time_travel_withdrawal_leaves_original_spell_authority(self):
        from quorune.rules import capabilities
        from quorune.time_travel_model import COMBAT_TIME_TRAVEL_CAPABILITY

        raw = json.loads(capabilities.DEFAULT_CAPABILITY_REGISTRY.read_text(encoding="utf-8"))
        row, = [row for row in raw["capabilities"] if row["id"] == COMBAT_TIME_TRAVEL_CAPABILITY]
        row.update(status="blocked", blockers=["combat time-travel authority withdrawn"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        source = self.db.lookup(TIME_TRAVEL_COURIER, fuzzy=False)
        retained = self.db.lookup(TIME_TRAVEL_DRAW, fuzzy=False)
        result = compile_oracle_card(source, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertEqual("partial", result.status)
        self.assertEqual([2], [residual.span.line for residual in result.material_residuals])
        self.assertEqual("exact", compile_oracle_card(
            retained, capability_registry=withdrawn, capability_profile="commander_review").status)

    def test_combat_trigger_time_travel_preserves_original_controller_through_replacement_and_replay(self):
        game = self.session(83365621)
        source = self.add(game.engine, TIME_TRAVEL_COURIER, ref="hourwheel-courier")
        source.acquired_control_turn_count = -1
        add_to = self._time_subject(game, TIME_TRAVEL_BODY, ref="travel-counter-add", count=2)
        remove_from = self._time_subject(game, TIME_TRAVEL_BODY, ref="travel-counter-remove", count=3)
        self._time_subject(game, TIME_TRAVEL_BODY, ref="foreign-travel-counter", seat="C")
        first = self.add(game.engine, TIME_TRAVEL_DOUBLER, ref="travel-doubler")
        second = self.add(game.engine, TIME_TRAVEL_INCREMENT, ref="travel-increment")
        for card in (source, first, second):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        trigger = game.state.stack[-1]
        self.assertEqual(("A", "damage.dealt", "player", True, source.object_id),
                         (trigger.controller, trigger.context["event"], trigger.context["target_kind"],
                          trigger.context["combat"], trigger.context["source_object_id"]))
        self.assertTrue(trigger.context["event_id"])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertEqual({add_to.ref, remove_from.ref}, set(self._options(game)))
        command = {"action_id": "choose", "changes": {add_to.ref: "add", remove_from.ref: "remove"}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self.assertEqual((2, 3), (self._count(game, add_to), self._count(game, remove_from)))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected, = [row["id"] for row in options if row["source"] == first.ref]
        result = game.act("pilot:A", {"action_id": "choose", "replacement": selected})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 2), (self._count(game, add_to), self._count(game, remove_from)))
        self.replay(game, load=True)

    def test_combat_trigger_time_travel_rejects_forged_damage_frame(self):
        from quorune.errors import GameRuleError
        from quorune.rules.time_travel import bind_time_travel_choice
        from quorune.time_travel_model import TIME_TRAVEL_INSTRUCTION

        game = self.session(83365623)
        source = self.add(game.engine, TIME_TRAVEL_COURIER, ref="hourwheel-courier")
        source.acquired_control_turn_count = -1
        self._time_subject(game, TIME_TRAVEL_BODY, ref="held-time-counter", count=2)
        self.prepare(game)
        self.attack(game, [(source, "B")])
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        valid = deepcopy(game.state.stack[-1])
        valid.context["currently_resolving"] = True
        self.assertEqual("A", bind_time_travel_choice(game.engine, valid, TIME_TRAVEL_INSTRUCTION)["player"])
        for field, value in (("combat", False), ("target_kind", "planeswalker"),
                             ("source_object_id", "foreign"), ("source_controller", "C"),
                             ("event_id", ""), ("amount", 0), ("source_logical_object_id", "wrong-incarnation")):
            with self.subTest(field=field):
                forged = deepcopy(valid)
                forged.context[field] = value
                with self.assertRaisesRegex(GameRuleError, "original committed combat-damage trigger"):
                    bind_time_travel_choice(game.engine, forged, TIME_TRAVEL_INSTRUCTION)

    def test_combat_trigger_time_travel_ignores_noncombat_planeswalker_and_other_source_damage(self):
        game = self.session(83365622)
        source = self.add(game.engine, TIME_TRAVEL_COURIER, ref="hourwheel-courier")
        source.acquired_control_turn_count = -1
        self._time_subject(game, TIME_TRAVEL_BODY, ref="held-time-counter", count=2)
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        result = game.act("pilot:A", {"action_id": activation["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual(39, game.state.players["B"].life)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

        game = self.session(83365624)
        source = self.add(game.engine, TIME_TRAVEL_COURIER, ref="hourwheel-courier")
        other = self.add(game.engine, TIME_TRAVEL_BODY, ref="other-attacker")
        walker = self.add(game.engine, TIME_TRAVEL_WALKER, ref="walker", seat="B")
        held = self._time_subject(game, TIME_TRAVEL_BODY, ref="held-time-counter", count=2)
        source.acquired_control_turn_count = -1
        other.acquired_control_turn_count = -1
        walker.counters["loyalty"] = 4
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, walker.ref), (other, "B")])
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(2, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(38, game.state.players["B"].life)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(2, self._count(game, held))
        self.replay(game, load=True)

    def test_time_travel_mixed_commit_uses_both_suspend_sources_before_the_draw(self):
        game, spell, add_to, remove_from, printed, granted = self._scene(83365601)
        self.prepare(game, mana={"W": 3})
        self.checkpoint(game)
        before_draw = len(game.state.players["A"].draw_history)
        pending = self._cast_travel(game, spell)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual({"add_time", "remove_time", "printed_suspend", "granted_suspend"}, set(self._options(game)))
        before = authoritative_state_hash(game.state)
        for principal, choices in (
            ("pilot:B", {"add_time": "add"}),
            ("pilot:A", {"foreign_suspend": "remove"}),
            ("pilot:A", {"own_non_suspend": "add"}),
            ("pilot:A", {"add_time": ["add", "remove"]}),
        ):
            with self.subTest(principal=principal, choices=choices):
                bad = game.act(principal, {"action_id": "choose", "changes": choices})
                self.assertFalse(bad.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))

        game = self.replay(game, load=True)
        chosen = {add_to.ref: "add", remove_from.ref: "remove", printed.ref: "remove", granted.ref: "remove"}
        import quorune.rules.time_travel as owner

        finish = owner.finish_counter_placement_commit
        observed = []

        def observe(host, plan, transitions, **options):
            observed.append(tuple(self._count(game, card) for card in (add_to, remove_from, printed, granted)))
            return finish(host, plan, transitions, **options)

        with patch.object(owner, "finish_counter_placement_commit", side_effect=observe):
            accepted = self._command(game, chosen)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([(3, 2, 0, 0)], observed)
        self.assertEqual(before_draw + 1, len(game.state.players["A"].draw_history))
        pending_items = (
            *game.state.stack,
            *(item for batch in game.state.pending_trigger_batches for item in batch.items),
        )
        suspended_sources = {
            data["source_object_id"] for item in pending_items
            if (data := item.to_dict()).get("semantic_key") == SUSPEND_CAST_SEMANTIC_KEY
        }
        self.assertEqual({printed.object_id, granted.object_id}, suspended_sources)
        self.replay(game, load=True)

    def test_time_travel_replacement_resume_keeps_both_deltas_uncommitted(self):
        game, spell, add_to, remove_from, _printed, _granted = self._scene(83365602)
        first = self.add(game.engine, TIME_TRAVEL_DOUBLER, ref="first-travel-doubler")
        second = self.add(game.engine, TIME_TRAVEL_INCREMENT, ref="travel-increment")
        for modifier in (first, second):
            self.assert_closed(game, modifier)
        self.prepare(game, mana={"W": 3})
        self.checkpoint(game)
        self.assertEqual("semantic.choice", self._cast_travel(game, spell).kind)
        before_draw = len(game.state.players["A"].draw_history)
        accepted = self._command(game, {add_to.ref: "add", remove_from.ref: "remove"})
        self.assertTrue(accepted.ok, accepted.summary)
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self.assertEqual((2, 3), (self._count(game, add_to), self._count(game, remove_from)))
        self.assertEqual(before_draw, len(game.state.players["A"].draw_history))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected, = [row["id"] for row in options if row["source"] == first.ref]
        result = game.act("pilot:A", {"action_id": "choose", "replacement": selected})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 2), (self._count(game, add_to), self._count(game, remove_from)))
        self.assertEqual(before_draw + 1, len(game.state.players["A"].draw_history))
        self.replay(game, load=True)

    def test_time_travel_storm_copy_recomputes_the_original_eligible_set(self):
        game = self.session(83365603)
        spell = self.add(game.engine, TIME_TRAVEL_STORM, zone="hand", ref="copy-travel")
        primer = self.add(game.engine, TIME_TRAVEL_PRIOR, zone="hand", ref="first-spell")
        marker = self._time_subject(game, TIME_TRAVEL_BODY, ref="only-timed-permanent")
        self.prepare(game, mana={"W": 4})
        self.checkpoint(game)
        self.cast(game, "A", primer)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", spell)
        held = self.resolve(game)
        self.assertIsNotNone(held)
        if held.kind == "semantic.storm":
            finished = game.act("pilot:A", {"action_id": "choose", "copy_targets": [[]]})
            self.assertTrue(finished.ok, finished.summary)
            held = self.resolve(game)
        self.assertEqual("semantic.choice", held.kind)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.assertEqual((marker.ref,), self._options(game))
        result = self._command(game, {marker.ref: "remove"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, self._count(game, marker))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], game.state.stack)
        self.replay(game, load=True)

    def test_time_travel_unsigned_exile_mutant_is_killed_by_native_eligibility(self):
        import quorune.rules.time_travel as owner

        game, spell, _add_to, _remove_from, _printed, _granted = self._scene(83365604)
        self.prepare(game, mana={"W": 3})
        self.checkpoint(game)

        def native_eligible_only():
            self.assertEqual("semantic.choice", self._cast_travel(game, spell).kind)
            self.assertNotIn("own_non_suspend", self._options(game), "unrelated exile cannot time travel")

        original = owner.is_publicly_suspended_card

        def includes_unrelated_exile(host, card):
            return card.ref == "own_non_suspend" or original(host, card)

        with patch.object(owner, "is_publicly_suspended_card", includes_unrelated_exile):
            with self.assertRaisesRegex(AssertionError, "unrelated exile cannot time travel"):
                native_eligible_only()
