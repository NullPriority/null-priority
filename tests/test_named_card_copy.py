"""Original named-copy history, paid outside casts, and exact native replay."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.named_card_copy import CAPABILITY, HISTORY, NAMES, PENDING, instruction, require_outside_cast_copy
from scripts.build_test_database import build_fixture_database


class NamedCardCopyTests(InheritedNativeFixture, TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fixture = ROOT / "tests/fixtures/distinct-named-card-copy-cards.json"
        path = Path(cls.temporary.name) / "named-copy.sqlite3"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Distinct named copies", [
            DeckEntry("Garth One-Eye", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Garth One-Eye"])

    def scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Garth One-Eye")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        return game, source

    def choose(self, game, actor, **choice):
        result = game.act("pilot:" + actor, {"action_id": "choose", **choice})
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, action):
        before = authoritative_state_hash(game.state), len(game.commands)
        result = game.act("pilot:" + actor, action)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def activate(self, game, source, actor="A"):
        self.priority(game, actor)
        card = game.state.cards[source.object_id]
        actions = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        available, = (row for row in actions if row["id"].startswith(f"activate:{card.ref}:"))
        result = game.act("pilot:" + actor, {"action_id": available["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return game.state.stack[-1]

    def decision(self, game, actor):
        pending = game.state.pending_decision
        self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
        return pending.payload_by_actor[actor]["legal_actions"][0]["choice_schema"]

    def names(self, game, actor="A"):
        self.resolve(game)
        return self.decision(game, actor)["legal_values"]

    def offered_copy(self, game, actor, name, *, targets=(), x=None):
        schema = self.decision(game, actor)
        option, = schema["cast_options"]
        card, = (c for c in game.state.cards.values() if c.ref == option["card"])
        self.assertEqual(("outside", "card_copy", NAMES[name]), (card.zone, card.object_kind, card.oracle_id))
        self.assertFalse(any(card.object_id in values for player in game.state.players.values()
                             for values in player.zones.values()))
        self.assertIsNone(game.packet("pilot:" + ("B" if actor == "A" else "A"), full=True)["decision"])
        response = {"card": card.ref, "cost_option": option["id"], "targets": list(targets), "pay": "auto"}
        if x is not None:
            response["x"] = x
        return card, response

    def settle_name(self, game, actor, name):
        old_ids = set(game.state.cards)
        self.choose(game, actor, card_name=name)
        self.assertEqual(old_ids, set(game.state.cards))

    def cast_named(self, game, actor, name, **kwargs):
        card, response = self.offered_copy(game, actor, name, **kwargs)
        self.choose(game, actor, choice="cast", cast=response)
        spell = game.state.stack[-1]
        self.assertEqual((card.object_id, "spell", "outside"),
                         (spell.card_object_id, spell.kind, spell.context["cast_origin"]))
        self.assertIsNotNone(card.logical_object_id)
        self.assertNotIn(PENDING, spell.context)
        return card, spell

    def copy_resolution(self, seed):
        from copy import deepcopy
        from common import keep_all
        from quorune.model import GameConfig, StackItem
        from quorune.session import CommanderSession

        game = CommanderSession.create(
            self.db, {seat: deepcopy(self.deck) for seat in "ABC"}, first_player="A", seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False),
        )
        keep_all(game)
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.priority_passes = []
        game.state.active_player = "A"
        game.state.phase, game.state.step = "precombat_main", "main"
        game.state.players["A"].mana_pool.update({"U": 4, "C": 6})
        # Exercise the internal resolving-effect boundary without claiming
        # compiler admission for a card that has no registered effect yet.
        parent = StackItem("copy-series", "S-copy", "triggered_ability", "A", "Cast copies",
                           context={"currently_resolving": True})
        game.state.stack.append(parent)
        return game, parent

    @staticmethod
    def identity_of(card):
        from quorune.rules.library_selection import LibrarySelectionObjectIdentity

        return LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)

    def copy_intent(self, engine, ref, **response):
        from quorune.discover_model import discover_options_fingerprint
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.named_card_copy import SettleNamedCardCopyIntent, cast_options

        parent = engine.state.stack[0]
        options = cast_options(engine, item=parent, actor="A", ref=ref)
        option, = options
        self.assertEqual(ref, option["card"])
        return SettleNamedCardCopyIntent(
            "A", parent.ref, ref, discover_options_fingerprint(options),
            FrozenMap({"card": ref, "cost_option": option["id"], "pay": "auto", **response}),
        )

    def test_saved_copy_payment_and_decline_decode_without_library_effect(self):
        import json
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.named_card_copy import SettleNamedCardCopyIntent
        from quorune.semantic_choices.completed_choice import decode_remaining_completion, encode_remaining_completion
        from quorune.semantic_choices.model import (
            SemanticChoiceCompletion, SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame,
        )

        continuation = SemanticChoiceContinuation(
            handler_id="choice.scalar.card-name.v1", handler_version=1, stack_ref="S1",
            effect=FrozenMap({**instruction("A"), "stage": "offer", "cards": ["O2"],
                              "options_fingerprint": "a" * 64}),
            remaining=(), destination=None, note="",
            semantic_frame=SemanticChoiceFrame(semantic_program_id="fixture:garth", semantic_program_version=1,
                                              stack_object="S1", instruction_pointer=0, controller="A"),
        )
        for intent in (
            SettleNamedCardCopyIntent("A", "S1", "O2"),
            SettleNamedCardCopyIntent("A", "S1", "O2", "a" * 64,
                                      FrozenMap({"card": "O2", "targets": ["B"], "x": 2})),
        ):
            completion = SemanticChoiceCompletion(intents=(intent,))
            saved = encode_remaining_completion(continuation, "A", {}, completion, 0)
            wire = json.loads(json.dumps(saved))
            restored = decode_remaining_completion(wire)[3]
            self.assertEqual((intent,), restored.intents)
            self.assertEqual(saved, encode_remaining_completion(continuation, "A", {}, restored, 0))
            wire["intents"][0]["fields"]["response"] = ["not", "an", "object"]
            with self.assertRaises(SemanticChoiceError):
                decode_remaining_completion(wire)

    def test_paid_exile_copy_x_counter_and_rejected_pricing(self):
        from quorune.rules.named_card_copy import CopyCastOrigin, begin_copy_series, execute_settlement

        game, parent = self.copy_resolution(70712001)
        engine = game.engine
        original = self.add(engine, "Braingeyser", zone="exile", seat="B")
        first, = begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.EXILE,
                                   originals=(self.identity_of(original),))
        copy, = (card for card in game.state.cards.values() if card.ref == first)
        self.assertTrue(copy.is_card_copy)
        self.assertEqual(("A", "exile"), (copy.owner, copy.zone))
        self.assertIn(copy.object_id, game.state.players["A"].zones["exile"])
        intent = self.copy_intent(engine, first, targets=["C"], x=3)
        for rejected in (replace(intent, options_fingerprint="0" * 64),
                         self.copy_intent(engine, first, targets=["C"], x=100),
                         self.copy_intent(engine, first, targets=["C"], x=3, **{"from": "outside"})):
            before = authoritative_state_hash(game.state)
            with self.assertRaises(GameRuleError):
                execute_settlement(engine, rejected)
            self.assertEqual(before, authoritative_state_hash(game.state))

        mana = sum(game.state.players["A"].mana_pool.values())
        draws = len(game.state.players["C"].draw_history)
        self.assertEqual((), execute_settlement(engine, intent))
        self.assertEqual(5, mana - sum(game.state.players["A"].mana_pool.values()))
        spell = game.state.stack[-1]
        self.assertEqual((copy.object_id, "spell", "exile", 3, ["C"]),
                         (spell.card_object_id, spell.kind, spell.context["cast_origin"], spell.x_value, spell.targets))
        engine._counter_stack_item(spell.ref, source_controller="B")
        self.assertEqual([parent.ref], [row.ref for row in game.state.stack])
        self.assertEqual(draws, len(game.state.players["C"].draw_history))
        self.assertEqual("exile", game.state.cards[original.object_id].zone)
        self.assertNotIn(copy.object_id, game.state.players["A"].zones["exile"])

    def test_independent_middle_decline_reloads_and_keeps_offers_private(self):
        from quorune.engine import CommanderEngine
        from quorune.model import GameState
        from quorune.rules.named_card_copy import (
            CopyCastOrigin, SettleNamedCardCopyIntent, begin_copy_series, cast_options, execute_settlement,
            pending_copy_ref,
        )

        game, parent = self.copy_resolution(70712002)
        engine = game.engine
        originals = tuple(self.add(engine, "Black Lotus", zone="exile", ref=f"lotus-{i}") for i in range(3))
        first, = begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.EXILE,
                                   originals=tuple(map(self.identity_of, originals)))
        copies = [card for card in game.state.cards.values() if card.is_card_copy]
        self.assertEqual(3, len(copies))
        self.assertEqual(first, copies[0].ref)
        self.assertEqual([card.object_id for card in originals],
                         [card.annotations["copied_from"] for card in copies])
        intent = self.copy_intent(engine, first, targets=[])
        for other in "BC":
            with self.assertRaises(GameRuleError):
                cast_options(engine, item=parent, actor=other, ref=first)
            packet = game.packet("pilot:" + other, full=True)
            self.assertNotIn(intent.response["cost_option"], str(packet))
            self.assertNotIn("resolving_card_copy_series_v1", str(packet))
        for invalid in (replace(intent, actor="B"), replace(intent, ref=copies[2].ref)):
            before = authoritative_state_hash(game.state)
            with self.assertRaises(GameRuleError):
                execute_settlement(engine, invalid)
            self.assertEqual(before, authoritative_state_hash(game.state))
        second, = execute_settlement(engine, intent)
        self.assertEqual(copies[1].ref, second)
        restored = CommanderEngine(self.db, GameState.from_dict(game.state.to_dict()), engine.semantics)
        for branch in (engine, restored):
            self.assertEqual(second, pending_copy_ref(branch, item=branch.state.stack[0], actor="A"))
            with self.assertRaises(GameRuleError):
                pending_copy_ref(branch, item=branch.state.stack[0], actor="C")
            decline = SettleNamedCardCopyIntent("A", parent.ref, second)
            third, = execute_settlement(branch, decline)
            self.assertEqual(copies[2].ref, third)
            with self.assertRaises(GameRuleError):
                execute_settlement(branch, decline)
            self.assertEqual((), execute_settlement(branch, self.copy_intent(branch, third, targets=[])))
            self.assertEqual([copies[0].object_id, copies[2].object_id],
                             [row.card_object_id for row in branch.state.stack if row.kind == "spell"])
            self.assertEqual("exile", branch.state.cards[copies[1].object_id].zone)
            with self.assertRaises(GameRuleError):
                execute_settlement(branch, intent)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))

    def test_stack_copy_owner_survives_control_change_and_checkpoint(self):
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.control_effects import gain_control_of_stack_spell
        from quorune.engine import CommanderEngine
        from quorune.model import GameState
        from quorune.targets import TargetGroup

        game = self.session(1122051)
        card = self.add(game.engine, "Vitalize", zone="hand")
        self.prepare(game, mana={"G": 1})
        self.cast(game, "A", card)
        original = game.state.stack[-1]
        copied = game.engine._copy_stack_item(controller="B", target=original, targets=[],
                                               target_groups={}, reason="Copy the original spell")
        self.assertEqual("spell_copy", copied.kind)
        self.assertNotEqual(card.object_id, copied.card_object_id)
        for spell in (original, copied):
            gain_control_of_stack_spell(game.engine, stack_ref=spell.ref, actor="C",
                                        source=ResolutionEffectSource("S-transfer"), reason="Transfer control")
        restored = CommanderEngine(self.db, GameState.from_dict(game.state.to_dict()), game.engine.semantics)
        for engine in (game.engine, restored):
            candidates = {row["ref"]: row for row in engine._target_candidate_rows(
                "C", TargetGroup(zones=("stack",), categories=("spell",)),
            )}
            for spell, owner in ((original, "A"), (copied, "B")):
                snapshot = engine._target_snapshot(spell.ref)
                for view in (snapshot, candidates[spell.ref]):
                    self.assertEqual((owner, "C"), (view["owner"], view["controller"]))
                live = engine.state.cards[spell.card_object_id]
                self.assertEqual((owner, "C"), (live.owner, live.controller))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))

    def test_cardless_copy_snapshot_uses_initial_controller_after_two_transfers(self):
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.control_effects import end_player_stack_control_effects, gain_control_of_stack_spell
        from quorune.engine import CommanderEngine
        from quorune.model import GameState, StackItem

        game, parent = self.copy_resolution(1122052)
        copy = StackItem("copy-no-card", "S-cardless", "spell_copy", "B", "Copy without a card")
        game.state.stack.append(copy)
        self.assertEqual("B", game.engine._target_snapshot(copy.ref)["owner"])
        for seat in ("C", "A"):
            gain_control_of_stack_spell(game.engine, stack_ref=copy.ref, actor=seat,
                                        source=ResolutionEffectSource(parent.ref), reason="Borrow copy")
            snapshot = game.engine._target_snapshot(copy.ref)
            self.assertEqual(("B", seat), (snapshot["owner"], snapshot["controller"]))
        restored = CommanderEngine(self.db, GameState.from_dict(game.state.to_dict()), game.engine.semantics)
        self.assertEqual("B", restored._target_snapshot(copy.ref)["owner"])
        self.assertEqual(frozenset({parent.ref}), end_player_stack_control_effects(restored, ("A",)))
        snapshot = restored._target_snapshot(copy.ref)
        self.assertEqual(("B", "C"), (snapshot["owner"], snapshot["controller"]))
        self.assertEqual(frozenset({copy.ref}), end_player_stack_control_effects(restored, ("B",)))

    def test_zone_series_fails_closed_on_hidden_stale_and_repriced_copies(self):
        from quorune.rules.named_card_copy import (
            CopyCastOrigin, SettleNamedCardCopyIntent, begin_copy_series, execute_settlement,
        )

        game, parent = self.copy_resolution(70712003)
        engine = game.engine
        original = self.add(engine, "Black Lotus", zone="exile")
        old = self.identity_of(original)
        original.face_down = True
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.EXILE, originals=(old,))
        self.assertEqual(before, authoritative_state_hash(game.state))
        original.face_down = False
        engine.move_card(original.object_id, "graveyard")
        current = self.identity_of(original)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.GRAVEYARD,
                              originals=(current, old))
        self.assertEqual(before, authoritative_state_hash(game.state))
        first, = begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.GRAVEYARD,
                                   originals=(current,))
        copy, = (card for card in game.state.cards.values() if card.ref == first)
        self.assertEqual("graveyard", copy.zone)
        copy.annotations["copy_overrides"]["mana_cost"] = "{5}"
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            execute_settlement(engine, SettleNamedCardCopyIntent("A", parent.ref, first))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_graveyard_note_uses_departure_values_after_same_name_returns(self):
        import json
        from quorune.rules.named_card_copy import (
            CopyCastOrigin, GraveyardNote, begin_copy_series, execute_settlement,
        )

        game, parent = self.copy_resolution(70714001)
        engine = game.engine
        original = self.add(engine, "Braingeyser", zone="graveyard", ref="noted-card")
        other = self.add(engine, "Braingeyser", zone="graveyard", ref="same-name")
        identity = self.identity_of(original)
        original.annotations["copy_overrides"] = {"colors": ["R"], "mana_cost": "{X}{R}"}
        note = GraveyardNote.capture(engine, identity)
        original.annotations["copy_overrides"]["colors"].append("B")
        engine.move_card(original.object_id, "hand")
        engine.move_card(original.object_id, "graveyard")
        with self.assertRaises(GameRuleError):
            GraveyardNote.capture(engine, identity)
        with self.assertRaises(GameRuleError):
            begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.GRAVEYARD_LKI,
                              originals=(self.identity_of(other),))
        restored = GraveyardNote.from_dict(json.loads(json.dumps(note.to_dict())))
        self.assertEqual(note, restored)
        self.assertEqual(("R",), restored.values["colors"])
        ref, = begin_copy_series(engine, item=parent, actor="A", origin=CopyCastOrigin.GRAVEYARD_LKI,
                                 originals=(restored,))
        copy, = (card for card in game.state.cards.values() if card.ref == ref)
        self.assertEqual(original.object_id, copy.annotations["copied_from"])
        self.assertEqual("{X}{R}", engine._copyable_characteristics(copy)["mana_cost"])
        self.assertNotEqual("{X}{R}", engine._copyable_characteristics(other)["mana_cost"])
        before = dict(game.state.players["A"].mana_pool)
        execute_settlement(engine, self.copy_intent(engine, ref, targets=["B"], x=0))
        self.assertEqual(before, game.state.players["A"].mana_pool)
        spell = game.state.cards[copy.object_id]
        self.assertEqual("stack", spell.zone)
        self.assertEqual(["R"], engine._copyable_characteristics(spell)["colors"])

    def test_exact_scope_and_omitted_native_owner_leaves_material_residual(self):
        card = self.db.lookup("Garth One-Eye")
        config = {"capability_registry":self.registry,"capability_profile":"commander_review"}
        ir = compile_oracle_card(card, **config)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((instruction(),), node.effects)
        self.assertEqual("{T}", node.cost["text"])
        for old, new in (("{T}", "{1}, {T}"), ("Terror,", "Counterspell,"), ("You may cast", "Cast")):
            with self.subTest(new=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old,new,1))
                self.assertNotEqual("exact", compile_oracle_card(changed,**config).status)
        with patch("quorune.rules.named_card_copy.PRINTED", "changed named result"):
            omitted = compile_oracle_card(card, **config)
        self.assertEqual(1, len(omitted.material_residuals))
        game, source = self.scene(70713000)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.effects)
        deps = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, bound["blockers"])

        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry
        from quorune.session import PreparedDeckRules, _assemble_submitted_deck_rules

        semantic = SemanticRegistry()
        checked = {}
        report = semantic_preflight(self.db, self.deck, registry=semantic, checked_card_programs=checked)
        prepared = PreparedDeckRules.from_preflight(self.db, self.deck, semantic, report, checked)
        self.assertIsNotNone(prepared)
        self.assertTrue(set(NAMES.values()) <= set(prepared.oracle_programs))
        assembled = _assemble_submitted_deck_rules(
            self.db, prepared.database_hash, (prepared.deck_names,), self.registry, "commander_review", (prepared,),
        )
        self.assertIsNotNone(assembled)
        self.assertTrue(all(assembled.programs_for_oracle(oid) for oid in NAMES.values()))

    def test_actual_six_outside_casts_use_normal_paid_x_targets_and_token_entry(self):
        game, source = self.scene(70713001)
        untaps = [self.add(game.engine, "Vitalize", zone="hand", ref=f"vitalize-{i}") for i in range(6)]
        relic = self.add(game.engine,"Sol Ring", seat="B")
        bear = self.add(game.engine,"Grizzly Bears", seat="B")
        artifact_creature = self.add(game.engine,"Ornithopter", seat="B")
        black_creature = self.add(game.engine,"Walking Corpse", seat="B")
        self.add(game.engine,"Thalia, Guardian of Thraben", seat="C")
        for oracle_id in NAMES.values():
            self.assertTrue(game.engine.semantics.programs_for_oracle(oracle_id), oracle_id)
        self.prepare(game, mana={"C":30,"W":2,"U":2,"B":2,"G":8,"R":4})
        self.checkpoint(game)
        remaining = list(NAMES)

        for index, (name, targets) in enumerate((
            ("Disenchant", (relic.ref,)), ("Braingeyser", ("B",)), ("Terror", (bear.ref,)),
            ("Shivan Dragon", ()), ("Regrowth", (untaps[0].ref,)), ("Black Lotus", ()),
        )):
            with self.subTest(name=name):
                self.activate(game, source)
                self.assertEqual(remaining, self.names(game))
                self.choose(game, "A", card_name=name)
                remaining.remove(name)
                if name == "Braingeyser":
                    game = self.replay(game, load=True)
                    _, too_expensive = self.offered_copy(game, "A", name, targets=targets, x=100)
                    self.reject(game, "A", {"action_id":"choose","choice":"cast","cast":too_expensive})
                    before = len(game.state.players["B"].draw_history)
                if name == "Terror":
                    for illegal in (artifact_creature.ref, black_creature.ref):
                        _, rejected = self.offered_copy(game, "A", name, targets=(illegal,))
                        self.reject(game, "A", {"action_id":"choose","choice":"cast","cast":rejected})
                token_events = sum(event.code == "token.create" for event in game.state.events)
                kwargs = {"x":3} if name == "Braingeyser" else {}
                expected_cost = {
                    "Disenchant": 3, "Braingeyser": 6, "Terror": 3,
                    "Shivan Dragon": 6, "Regrowth": 3, "Black Lotus": 1,
                }
                mana_before = sum(game.state.players["A"].mana_pool.values())
                copy, spell = self.cast_named(game, "A", name, targets=targets, **kwargs)
                self.assertEqual(expected_cost[name], mana_before - sum(game.state.players["A"].mana_pool.values()))
                if name == "Braingeyser":
                    self.assertEqual(3, spell.x_value)
                self.resolve_top(game)
                if name == "Braingeyser":
                    self.assertEqual(before + 3, len(game.state.players["B"].draw_history))
                if name == "Disenchant":
                    self.assertEqual("graveyard", game.state.cards[relic.object_id].zone)
                if name == "Terror":
                    self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
                if name == "Regrowth":
                    self.assertEqual("hand", game.state.cards[untaps[0].object_id].zone)
                if name in {"Shivan Dragon", "Black Lotus"}:
                    token = game.state.cards[copy.object_id]
                    self.assertEqual(("battlefield", "token", True), (token.zone, token.object_kind, token.is_token))
                    self.assertEqual(token_events, sum(event.code == "token.create" for event in game.state.events))
                    self.assertTrue(game.engine._activated_abilities(token))
                self.cast(game, "A", game.state.cards[untaps[index].object_id])
                self.resolve_top(game)

        self.assertEqual(list(NAMES), game.state.cards[source.object_id].annotations[HISTORY]["names"])
        ceased = {row["object"] for event in game.state.events if event.code == "state.objects_ceased"
                  for row in event.details["objects"] if row["kind"] == "card_copy" and row["zone"] == "graveyard"}
        outside = {card.ref:card.printed_name for card in game.state.cards.values()
                   if card.is_card_copy and card.zone == "outside"}
        self.assertEqual(set(outside), ceased)
        self.assertEqual({"Disenchant", "Braingeyser", "Terror", "Regrowth"}, set(outside.values()))
        choices = sum(event.code == "copy.named_outside" for event in game.state.events)
        self.activate(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(choices, sum(event.code == "copy.named_outside" for event in game.state.events))
        self.assertFalse(any(PENDING in item.context for item in game.state.stack))
        self.assertEqual(outside, {card.ref:card.printed_name for card in game.state.cards.values()
                                  if card.is_card_copy and card.zone == "outside"})
        for ref in outside:
            with self.assertRaises(GameRuleError):
                game.engine._resolve_object("A", ref, zones={"outside"})
            with self.assertRaises(GameRuleError):
                require_outside_cast_copy(game.engine, "A", ref)
            self.reject(game,"A",{"action_id":"cast:"+ref,"from":"outside","pay":"auto"})
        self.replay(game, load=True)

    def test_decline_retains_history_across_actual_control_transfer_and_no_legal_cast(self):
        game, source = self.scene(70713002)
        untap = self.add(game.engine, "Vitalize", zone="hand")
        transfer = self.add(game.engine, "Donate", zone="hand")
        self.add(game.engine, "Fervor", seat="B")
        self.add(game.engine, "Sol Ring", seat="B")
        self.prepare(game, mana={"C":4,"W":1,"U":1,"G":1})
        self.checkpoint(game)
        self.activate(game, source)
        self.assertEqual(list(NAMES), self.names(game))
        self.reject(game, "B", {"action_id":"choose","card_name":"Disenchant"})
        self.reject(game, "A", {"action_id":"choose","card_name":"Counterspell"})
        self.choose(game, "A", card_name="Disenchant")
        copy, _ = self.offered_copy(game, "A", "Disenchant", targets=())
        game = self.replay(game, load=True)
        self.choose(game, "A", choice="decline")
        self.assertNotIn(copy.object_id, game.state.cards)
        self.cast(game,"A",untap)
        self.resolve_top(game)
        old = game.state.cards[source.object_id].logical_object_id
        self.cast(game,"A",transfer,["B",source.ref])
        self.resolve_top(game)
        live = game.state.cards[source.object_id]
        self.assertEqual((old,"B"),(live.logical_object_id,live.controller))
        self.activate(game, source, actor="B")
        self.assertNotIn("Disenchant",self.names(game,"B"))
        self.settle_name(game,"B","Terror")
        self.assertEqual(["Disenchant","Terror"], game.state.cards[source.object_id].annotations[HISTORY]["names"])
        self.replay(game, load=True)

    def test_two_old_pending_activations_share_the_departed_history_after_blink(self):
        game, source = self.scene(70713003)
        self.add(game.engine,"Fervor")
        untap = self.add(game.engine,"Vitalize",zone="hand")
        blink = self.add(game.engine,"Cloudshift",zone="hand")
        self.prepare(game, mana={"G":1,"W":1})
        self.checkpoint(game)
        first = self.activate(game, source)
        self.cast(game,"A",untap)
        self.resolve_top(game)
        second = self.activate(game, source)
        old = game.state.cards[source.object_id].logical_object_id
        self.cast(game,"A",blink,[source.ref])
        self.resolve_top(game)
        live = game.state.cards[source.object_id]
        self.assertNotEqual(old,live.logical_object_id)
        self.activate(game, source)
        self.assertEqual(list(NAMES),self.names(game))
        self.settle_name(game,"A","Terror")
        self.assertEqual(["Terror"], game.state.cards[source.object_id].annotations[HISTORY]["names"])
        self.assertEqual(second.ref,game.state.stack[-1].ref)
        self.assertEqual(list(NAMES),self.names(game))
        self.settle_name(game,"A","Terror")
        self.assertEqual(first.ref,game.state.stack[-1].ref)
        game = self.replay(game,load=True)
        self.assertNotIn("Terror",self.names(game))
        self.reject(game,"A",{"action_id":"choose","card_name":"Terror"})
        self.settle_name(game,"A","Braingeyser")
        self.assertEqual(["Terror"],game.state.cards[source.object_id].annotations[HISTORY]["names"])
        self.replay(game,load=True)
