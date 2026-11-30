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
