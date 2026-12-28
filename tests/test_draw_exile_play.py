"""Actual draws yield separate top-two exile results and ordinary turn play."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION
from quorune.rules.linked_exile_play import LinkedExilePlaySpec, OPPOSING_DRAW_PAIR
from quorune.semantic_runtime.draw_exile_play import (
    OPPOSING_DRAW_CAPABILITY, OpposingDrawReplacementHandler, linked_draw_exile_play_descriptor,
)
from quorune.impulse_access import current_temporary_play_permission
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.operations import ExileTopForTurnPlayInsteadOfDraw, operation_from_dict
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.draw_exile_play import CAPABILITY, DrawExilePlayReplacementHandler, draw_exile_play_descriptor
from scripts.update_capability_evidence import build_index
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


def opposing_draw_options(case, game, source, *, seat="A"):
    decision = game.packet("pilot:" + seat, full=True)["decision"]
    case.assertEqual("draw.replacement", decision["kind"])
    options = decision["ctx"]["options"]
    case.assertNotIn("draw", [row["id"] for row in options])
    rows = [row for row in options if row["label"].startswith(source.ref + ":")]
    opponents = set(game.engine.active_seats) - {seat}
    case.assertEqual(len(opponents), len(rows))
    result = {}
    for opponent in opponents:
        choice, = [row["id"] for row in rows if f"opponent {opponent}" in row["label"]]
        result[opponent] = choice
    case.assertEqual(len(opponents), len(set(result.values())))
    return result


def choose_opposing_draw(case, game, source, opponent, *, seat="A"):
    choice = opposing_draw_options(case, game, source, seat=seat)[opponent]
    scenario.accepted_action(case, game.act, "pilot:" + seat, {"action_id": "choose", "choice": choice})


CONCEALED_SOURCE = "Scarlet Witch, Chaotic Avenger"
CONCEALED_ORIGINAL = (
    "pinned-ci-backfill-part-01-cards.json", CONCEALED_SOURCE, "8c72d54e-97a6-408e-ae77-18d3c96b3bd8",
)


def combat_pool(case, seed, names, *, short=False, response=False, attacker=None):
    from quorune.zone_transitions import ZoneTransitionOwner

    game = case.session(seed)
    if short:
        for oid in list(game.state.players["A"].zones["library"]):
            ZoneTransitionOwner(game.engine).move_card(oid, "graveyard", reason="Short library", semantic_events=False)
    source = case.add(game.engine, CONCEALED_SOURCE, ref="combat-pool")
    source.acquired_control_turn_count = -1
    if attacker:
        other = case.add(game.engine, attacker, ref="other-attacker")
        other.acquired_control_turn_count = -1
    top = [case.add(game.engine, name, zone="library", ref=f"unknown-{i}") for i, name in enumerate(names)]
    for card in top:
        card.known_to = []
        card.revealed_to = []
    if response:
        case.add(game.engine, "Stifle", zone="hand", seat="B", ref="stop-trigger")
        case.add(game.engine, "Island", seat="B", ref="blue-source")
    case.assert_closed(game, source)
    case.prepare(game, mana={})
    case.checkpoint(game)
    case.assertIn("flying", game.engine._combat_keywords(source))
    hit_player(case, game, other if attacker else source)
    return game, source, top


def hit_player(case, game, source):
    life = game.state.players["B"].life
    case.attack(game, [(source, "B")])
    for _ in range(36):
        if game.state.players["B"].life < life:
            return
        commands = {"priority": {"action_id": "pass"}, "combat.blockers": {"action_id": "block", "blocks": {}}}
        scenario.accepted_action(case, game.act, game.pending_principals()[0], commands[game.state.pending_decision.kind])
    case.fail("No combat damage to the defending player")


def pool_options(case, game):
    from quorune.concealed_linked_cast_model import OFFER

    context = game.packet("pilot:A", full=True)["decision"]["ctx"]
    case.assertEqual(OFFER, context["operation"])
    return context["cast_options"]


def play_option(row):
    return {"action_id": "choose", "choice": "play", "cast": {"cost_option": row["id"]}}


class DrawExilePlayTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='draw-exile-play.sqlite3',
        sources=('bound-effect-program-cards.json', 'draw-exile-play-cards.json',
                 'pinned-ci-backfill-part-01-cards.json'),
        original=CONCEALED_ORIGINAL,
        deck_name='Draw exile play',
    )

    def test_complete_descriptor_and_withdrawn_impulse_authority(self):
        source = self.db.lookup("Eruth, Tormented Prophet")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        code = compile_oracle_card(source, **options)
        self.assertEqual("exact", code.status, code.material_residuals)
        node, = code.faces[0].nodes
        self.assertIn(CAPABILITY, node.capability_dependencies)
        self.assertEqual((draw_exile_play_descriptor(),), tuple(node.handlers))
        for old, new in (("top two cards", "top three cards"), ("play those cards", "cast those cards"),
                         ("this turn", "during your next turn")):
            changed = replace(source, oracle_text=source.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        handler = DrawExilePlayReplacementHandler()
        with self.assertRaises(SemanticNodeError):
            handler.validate({**draw_exile_play_descriptor(), "schema_version": True})
        operation = ExileTopForTurnPlayInsteadOfDraw()
        self.assertEqual(operation, operation_from_dict(operation.to_dict()))
        with self.assertRaises(ValueError):
            operation_from_dict({**operation.to_dict(), "count": 2})
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        row = next(row for row in raw["capabilities"] if row["id"] == "zone.impulse_access.fixed")
        row.update(status="blocked", blockers=["Test-only impulse access withdrawal"])
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        current = read_evidence_document(ROOT / "quorune/rules/capability-evidence.json")
        registry = CapabilityRegistry(raw)
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids={row["test_id"] for row in current["declarations"]})
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        changed = compile_oracle_card(source, **{**options, "capability_registry": registry})
        self.assertNotEqual("exact", changed.status)

    def draw_count(self, game, seat):
        return sum(event.code == "card.draw" and event.actor == seat for event in game.state.events)

    def divination_scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Eruth, Tormented Prophet", ref="eruth-provider")
        divination = self.add(game.engine, "Divination", zone="hand")
        self.assert_closed(game, source)
        return game, source, divination

    def opened_divination(self, seed):
        game, source, divination = self.divination_scene(seed)
        land = self.add(game.engine, "Forest", zone="library", ref="exiled-forest")
        bear = self.add(game.engine, "Grizzly Bears", zone="library", ref="exiled-bear")
        top = tuple(reversed(game.state.players["A"].zones["library"][-4:]))
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "U": 1, "G": 1})
        before_hand = len(game.state.players["A"].zones["hand"])
        before_draws = self.draw_count(game, "A")
        self.cast_for(game, "A", divination, reserve={"C": 1, "G": 1})
        self.settle(game)
        self.assertEqual(before_hand - 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(before_draws, self.draw_count(game, "A"))
        card_groups = [event.details["objects"] for event in game.state.events if event.code == "library.impulse_access"]
        self.assertEqual([[game.state.cards[oid].ref for oid in top[:2]],
                          [game.state.cards[oid].ref for oid in top[2:]]], card_groups)
        for object_id in top:
            card = game.state.cards[object_id]
            self.assertEqual("exile", card.zone)
            permission = current_temporary_play_permission(game.state, "A", card)
            self.assertIsNotNone(permission)
            self.assertEqual(game.state.turn_sequence, permission["turn_sequence"])
            self.assertTrue(permission["allow_land"] and permission["allow_spell"])
            self.assertFalse(permission["without_mana_cost"])
            self.assertIsNone(current_temporary_play_permission(game.state, "B", card))
        return game, source, land, bear, top

    def test_native_each_draw_exiles_its_own_cards_and_allows_normal_play(self):
        game, source, land, bear, top = self.opened_divination(1217001)
        game = self.replay(game, load=True)
        self.priority(game, "A")
        land_action = f"play-land:{land.ref}"
        packet = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertIn(land_action, {row["id"] for row in packet["legal"]["actions"]})
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": land_action})
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.cast(game, "A", bear)
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        replayed = self.replay(game, load=True)
        leftover = replayed.state.cards[top[-1]]
        replayed.engine.move_card(source.object_id, "graveyard", log=False)
        self.assertIsNotNone(current_temporary_play_permission(replayed.state, "A", leftover))
        replayed.engine.move_card(leftover.object_id, "hand", log=False)
        replayed.engine.move_card(leftover.object_id, "exile", log=False)
        self.assertIsNone(current_temporary_play_permission(replayed.state, "A", leftover))

    def test_native_short_and_empty_libraries_do_not_fail_the_replaced_draw(self):
        for count in (0, 1):
            with self.subTest(library_count=count):
                game = self.session(1217002 + count)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Eruth, Tormented Prophet")
                draw = self.add(game.engine, "Reach Through Mists", zone="hand")
                self.assert_closed(game, source)
                library = tuple(game.state.players["A"].zones["library"])
                for oid in (library if count == 0 else library[:-1]):
                    game.engine.move_card(oid, "graveyard", log=False)
                scenario.prepare_checkpoint(self, game, mana={"U": 1})
                old_draws = self.draw_count(game, "A")
                self.cast(game, "A", draw)
                self.settle(game)
                self.assertIn("A", game.engine.active_seats)
                self.assertEqual(old_draws, self.draw_count(game, "A"))
                self.assertEqual(count, len(game.state.players["A"].zones["exile"]))
                self.assertFalse(game.state.players["A"].zones["library"])
                self.replay(game, load=True)

    def choose(self, game, source):
        raw = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("draw.replacement", raw["kind"])
        choice, = [row["id"] for row in raw["ctx"]["options"] if row["label"].startswith(source.ref + ":")]
        command = {"action_id": "choose", "choice": choice}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_affected_player_orders_each_draw_and_replays_remaining_draws(self):
        game, source, divination = self.divination_scene(1217004)
        reflection = self.add(game.engine, "Thought Reflection", ref="competing-reflection")
        other = self.add(game.engine, "Reach Through Mists", seat="B", zone="hand")
        self.assert_closed(game, reflection)
        top = set(game.state.players["A"].zones["library"][-6:])
        self.prepare(game, mana={"C": 2, "U": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        before_a, before_b = self.draw_count(game, "A"), self.draw_count(game, "B")
        self.cast(game, "A", divination)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        game = self.replay(game, load=True)
        self.choose(game, reflection)
        self.assertEqual(4, len(game.state.players["A"].zones["exile"]))
        self.assertEqual("draw.replacement", game.state.pending_decision.kind)
        self.choose(game, source)
        self.settle(game)
        self.assertEqual(top, set(game.state.players["A"].zones["exile"]))
        self.assertEqual(before_a, self.draw_count(game, "A"))
        self.cast(game, "B", other)
        self.settle(game)
        self.assertEqual(before_b + 1, self.draw_count(game, "B"))
        self.replay(game, load=True)

    def test_removing_the_typed_exile_result_breaks_the_native_draw_witness(self):
        with patch("quorune.impulse_access.resolve_fixed_impulse_access"):
            with self.assertRaises(AssertionError):
                self.opened_divination(1217005)

    def opposing_scene(self, seed, *, batch=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Shared Fate", seat="D", ref="first-provider")
        draw = self.add(game.engine, "Divination" if batch else "Reach Through Mists", zone="hand")
        self.assert_closed(game, source)
        return game, source, draw

    def open_draw(self, game, spell):
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 1})
        self.cast(game, "A", spell)
        self.assertEqual("draw.replacement", self.resolve(game).kind)

    def test_opposingdraw_binding_denial(self):
        game, source, _ = self.opposing_scene(6141101)
        record = self.db.lookup("Shared Fate", fuzzy=False)
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        result = compile_oracle_card(record, **options)
        self.assertEqual("exact", result.status, result.material_residuals)
        producer, reader = result.faces[0].nodes
        self.assertEqual(record.oracle_text.splitlines(), [
            record.oracle_text[node.span.start:node.span.end] for node in (producer, reader)
        ])
        desc, = producer.handlers
        self.assertEqual(OPPOSING_DRAW_PAIR, OpposingDrawReplacementHandler().validate(desc))
        self.assertIs(desc["requires_complete_card_program"], True)
        with self.assertRaises(SemanticNodeError):
            OpposingDrawReplacementHandler().validate({**desc, "requires_complete_card_program": 1})
        self.assertEqual(OPPOSING_DRAW_PAIR, reader.handlers[0]["ability_pair"])
        for old, new in (("face down", "face up"), ("that player exiles", "that player may exile"),
                         ("this enchantment", "another enchantment"), ("look at", "reveal"),
                         ("cast spells", "cast creature spells")):
            with self.subTest(new=new):
                altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
        with self.assertRaises(SemanticNodeError):
            OpposingDrawReplacementHandler().validate({**desc, "schema_version": True})
        with self.assertRaises(ValueError):
            linked_draw_exile_play_descriptor(OPPOSING_DRAW_PAIR)
        with self.assertRaises(ValueError):
            LinkedExilePlaySpec.from_descriptor({**reader.handlers[0], "private_exiler": 1})
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertEqual({"draw", "action.permission"}, {p.event for p in programs})
        from quorune.rules.linked_landfall_play import exploration_exile_effect, exploration_program_dependencies

        writer, = (program for program in programs if program.event == "draw")
        self.assertEqual((), exploration_program_dependencies(writer))
        mixed = replace(writer, effects=[exploration_exile_effect()])
        with self.assertRaisesRegex(ValueError, "standalone battlefield draw replacement"):
            exploration_program_dependencies(mixed)
        self.assertFalse(bind_semantic_program_runtime(
            mixed, capability_registry=self.registry, profile="commander_review",
        )["strict"])
        for program in programs:
            self.assertIn(OPPOSING_DRAW_CAPABILITY, program.capability_dependencies)
            deps = [key for key in program.capability_dependencies if key != OPPOSING_DRAW_CAPABILITY]
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])

    def test_opposingdraw_opponent_choice(self):
        game, source, spell = self.opposing_scene(6141102)
        top = self.add(game.engine, "Forest", seat="C", zone="library", ref="unseen-opponent-top")
        other = self.add(game.engine, "Reach Through Mists", seat="B", zone="hand", ref="other-draw")
        game.state.players["B"].mana_pool["U"] = 1
        before = {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"}
        self.open_draw(game, spell)
        options = opposing_draw_options(self, game, source)
        self.assertEqual({"B", "C", "D"}, set(options))
        self.assertNotIn(top.ref, json.dumps(game.packet("pilot:A", full=True)))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        choose_opposing_draw(self, game, source, "C")
        self.settle(game)
        for seat, library in before.items():
            self.assertEqual(library[:-1] if seat == "C" else library, tuple(game.state.players[seat].zones["library"]))
        self.assertEqual("exile", game.state.cards[top.object_id].zone)
        self.cast(game, "B", other)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        self.assertIsNone(game.packet("pilot:A", full=True)["decision"])
        choose_opposing_draw(self, game, source, "A", seat="B")
        self.settle(game)
        card = game.state.cards[before["A"][-1]]
        self.assertEqual(("exile", "B"), (card.zone, card.annotations["opposing_draw_exiler"]))
        self.replay(game, load=True)

    def test_opposingdraw_committed_link(self):
        game, source, spell = self.opposing_scene(6141103)
        top = self.add(game.engine, "Grizzly Bears", seat="B", zone="library")
        draws = self.draw_count(game, "A")
        self.open_draw(game, spell)
        choose_opposing_draw(self, game, source, "B")
        self.settle(game)
        game = self.replay(game, load=True)
        card = game.state.cards[top.object_id]
        self.assertEqual(("exile", True, "B"), (card.zone, card.face_down, card.owner))
        self.assertEqual("A", card.annotations["opposing_draw_exiler"])
        link, = card.annotations[LINKED_ABILITY_EXILE_ANNOTATION]
        self.assertEqual(OPPOSING_DRAW_PAIR, link["ability_pair"])
        self.assertEqual(source.logical_object_id, link["source"]["logical_object_id"])
        self.assertEqual(card.logical_object_id, link["exiled"]["logical_object_id"])
        self.assertNotIn("linked_exile_draw_turn", card.annotations)
        self.assertEqual(draws, self.draw_count(game, "A"))

    def test_opposingdraw_empty_libraries(self):
        for empty in ("B", "BCD", "ABCD"):
            with self.subTest(empty=empty):
                game, source, spell = self.opposing_scene(6141110 + len(empty))
                for seat in empty:
                    for oid in tuple(game.state.players[seat].zones["library"]):
                        game.engine.move_card(oid, "graveyard", log=False)
                libraries = {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"}
                draws = self.draw_count(game, "A")
                self.open_draw(game, spell)
                choose_opposing_draw(self, game, source, "B")
                self.settle(game)
                self.assertEqual(libraries, {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"})
                self.assertIn("A", game.engine.active_seats)
                self.assertEqual(draws, self.draw_count(game, "A"))
                self.replay(game, load=True)

    def test_opposingdraw_draw_step_and_batch(self):
        game, source, spell = self.opposing_scene(6141104, batch=True)
        top_b, next_b = reversed(game.state.players["B"].zones["library"][-2:])
        top_c = game.state.players["C"].zones["library"][-1]
        draws = self.draw_count(game, "A")
        self.open_draw(game, spell)
        choose_opposing_draw(self, game, source, "B")
        self.assertEqual("exile", game.state.cards[top_b].zone)
        self.assertEqual("library", game.state.cards[top_c].zone)
        game = self.replay(game, load=True)
        choose_opposing_draw(self, game, source, "C")
        self.settle(game)
        self.assertEqual("exile", game.state.cards[top_c].zone)
        self.assertEqual("library", game.state.cards[next_b].zone)
        self.assertEqual(draws, self.draw_count(game, "A"))
        self.replay(game, load=True)

        game, source, _ = self.opposing_scene(6141105)
        self.enter_owner_upkeep(game)
        draws = self.draw_count(game, "A")
        top = game.state.players["D"].zones["library"][-1]
        self.until(game, lambda g: g.state.pending_decision.kind == "draw.replacement")
        self.assertEqual("draw", game.state.step)
        choose_opposing_draw(self, game, source, "D")
        self.assertTrue(game.state.cards[top].face_down)
        self.assertEqual(draws, self.draw_count(game, "A"))
        self.replay(game, load=True)

    def test_opposingdraw_multiple_sources_and_multiplier(self):
        game, first, spell = self.opposing_scene(6141106, batch=True)
        second = self.add(game.engine, "Shared Fate", seat="B", ref="second-provider")
        reflection = self.add(game.engine, "Thought Reflection")
        top = list(reversed(game.state.players["C"].zones["library"][-4:]))
        self.open_draw(game, spell)
        self.choose(game, reflection)
        for oid, chosen in zip(top, (second, first, second)):
            choose_opposing_draw(self, game, chosen, "C")
            link, = game.state.cards[oid].annotations[LINKED_ABILITY_EXILE_ANNOTATION]
            self.assertEqual(chosen.logical_object_id, link["source"]["logical_object_id"])
        self.settle(game)
        self.assertEqual("library", game.state.cards[top[-1]].zone)
        self.replay(game, load=True)

    def test_opposingdraw_rollback_and_record(self):
        game, source, spell = self.opposing_scene(6141107)
        self.open_draw(game, spell)
        options = opposing_draw_options(self, game, source)
        command = {"action_id": "choose", "choice": options["B"]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        for value in ("draw", "A", "unknown"):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "choice": value})
        game = self.replay(game, load=True)
        self.assertEqual(options, opposing_draw_options(self, game, source))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.settle(game)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.replay(game, load=True)


    def test_concealedpool_private_top_two(self):
        game, source, cards = combat_pool(self, 81201, ("Grizzly Bears", "Divination", "Forest"))
        before = self.draw_count(game, "A")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(before, self.draw_count(game, "A"))
        self.assertEqual(["library", "exile", "exile"], [game.state.cards[c.object_id].zone for c in cards])
        self.assertEqual([cards[1].ref], [row["card"] for row in pool_options(self, game)])
        self.replay(game, load=True)

    def test_concealedpool_short_library(self):
        for n in (0, 1):
            with self.subTest(count=n):
                game, source, cards = combat_pool(self, 81202 + n, ("Grizzly Bears",) * n, short=True)
                self.assertIsNone(self.resolve(game))
                self.assertTrue(game.state.players["A"].in_game)
                self.assertEqual(n, len(game.state.players["A"].zones["exile"]))
                self.replay(game, load=True)

    def test_concealedpool_optional_one(self):
        game, source, cards = combat_pool(self, 81204, ("Divination", CONCEALED_SOURCE))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        offers = pool_options(self, game)
        self.assertEqual({c.ref for c in cards}, {row["card"] for row in offers})
        before = self.draw_count(game, "A")
        command = play_option(next(row for row in offers if row["card"] == cards[0].ref))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(["spell"], [i.kind for i in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 2, self.draw_count(game, "A"))
        self.assertTrue(game.state.cards[cards[1].object_id].face_down)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.replay(game, load=True)

    def test_concealedpool_declined_or_no_target(self):
        game, source, cards = combat_pool(self, 81205, ("Divination", "Disenchant"))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual([cards[0].ref], [row["card"] for row in pool_options(self, game)])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertTrue(all(game.state.cards[c.object_id].face_down for c in cards))
        self.replay(game, load=True)

    def test_concealedpool_older_cards(self):
        from test_hideaway_linked_play import HideawayLinkedPlayTests
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(81206)
        for player in game.state.players.values():
            for oid in player.zones["hand"][:2]:
                ZoneTransitionOwner(game.engine).move_card(oid, "library", reason="Seed library", semantic_events=False)
        source = self.add(game.engine, CONCEALED_SOURCE)
        source.acquired_control_turn_count = -1
        old = self.add(game.engine, "Divination", zone="library", ref="earlier")
        self.prepare(game, mana={})
        self.checkpoint(game)
        hit_player(self, game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        HideawayLinkedPlayTests.turn(self, game, "A")
        hit_player(self, game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        chosen, = pool_options(self, game)
        self.assertEqual(old.ref, chosen["card"])
        scenario.accepted_action(self, game.act, "pilot:A", play_option(chosen))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[old.object_id].zone)
        self.replay(game, load=True)

    def test_concealedpool_foreign_link(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_state import current_linked_ability_exile
        from quorune.concealed_linked_cast_model import PAIR

        game, source, cards = combat_pool(self, 81207, ("Divination", "Forest"))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        current = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        wrong = ContinuousObjectIdentity("foreign", "foreign@1")
        self.assertEqual(2, len(current_linked_ability_exile(game.engine, source=current, ability_pair=PAIR)))
        self.assertFalse(current_linked_ability_exile(game.engine, source=wrong, ability_pair=PAIR))
        self.assertFalse(current_linked_ability_exile(game.engine, source=current, ability_pair=PAIR + "-other"))

    def test_concealedpool_private_identity_leak(self):
        game, source, cards = combat_pool(self, 81208, ("Divination", "Grizzly Bears"))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            rows = {row["id"]: row for row in packet["state"]["players"]["A"]["ex"]}
            for card in cards:
                if principal == "pilot:A":
                    self.assertEqual(card.printed_name, rows[card.ref]["n"])
                else:
                    self.assertEqual({"id": card.ref, "n": "?", "fd": 1}, rows[card.ref])
                    self.assertNotIn(card.printed_name, json.dumps(packet))
                    self.assertNotIn("cast_options", json.dumps(packet))

    def test_concealedpool_old_hidden_pool(self):
        from quorune.zone_object_state import face_down_exile_viewers
        from quorune.rules.private_opponent_top_exile import current_private_top_exile_permission

        game, source, cards = combat_pool(self, 81209, ("Divination", "Forest"))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        for old in cards:
            card = game.state.cards[old.object_id]
            self.assertEqual({"A"}, face_down_exile_viewers(game.state, card))
            self.assertIsNone(current_private_top_exile_permission(game.state, "A", card))
            self.assertIsNone(current_temporary_play_permission(game.state, "A", card))
