import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.planar_vote import OP, PlanarVoteHandler


class VoteTests(unittest.TestCase):
    def test_thawed_ballot_continuation(self):
        handler = PlanarVoteHandler()
        query = NS(apnap_order=tuple("ABCD"), active_seats=tuple("ABCD"))
        context = NS(stack_controller="C", stack_ref="spell", query=query, actor="D")
        effect = {"op": OP, "schema_version": 1, "player": "D",
                  "_order": list("CDAB"), "_votes": ["chaos"]}
        saved = handler.prepare(effect, context).continuation_effect
        self.assertEqual(tuple("CDAB"), saved["_order"])
        self.assertEqual(("chaos",), saved["_votes"])
        for invalid in ({"_order": list("CDBA")}, {"_votes": ["pass"]}, {"_votes": "chaos"}):
            with self.assertRaises(SemanticChoiceError):
                handler.prepare({**effect, **invalid}, context)

    def test_order_rejection_tie_majority(self):
        handler = PlanarVoteHandler()
        query = NS(apnap_order=tuple("ABCD"), active_seats=tuple("ABCD"))
        for n, expected in ((1, "chaos"), (2, "chaos"), (3, "planeswalk")):
            effect = {"op": OP, "schema_version": 1, "player": "C"}
            for i, actor in enumerate("CDAB"):
                context = NS(stack_controller="C", stack_ref="spell", query=query, actor=actor)
                with self.assertRaises(SemanticChoiceError):
                    handler.prepare({**effect, "player": "B" if actor != "B" else "A"}, context)
                saved = handler.prepare(effect, context).continuation_effect
                cont = NS(effect=saved, semantic_frame=NS(controller="C"))
                with self.assertRaises(SemanticChoiceError):
                    handler.complete(cont, {"choice": "pass"}, query)
                result = handler.complete(cont, {"choice": "planeswalk" if i < n else "chaos"}, query)
                self.assertEqual(actor, result.intents[0].actor)
                if i < 3:
                    effect, = result.prepend_effects
            self.assertEqual(expected, result.intents[-1].details["choice"])
            self.assertFalse(result.prepend_effects)


from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.replacement.immutable import thaw_value
from quorune.rules.planar_vote import CAP
from test_controller_creature_keyword_absence import register_card


class PathTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='paths.sqlite3',
        sources=('bound-effect-program-cards.json', 'precons-finish-cards.json'),
        deck_name='Paths',
    )

    def test_planar_mutation_and_withdrawal(self):
        for suffix in ("Enigma", "Ghosthunter", "Schemer", "Pyromancer", "Animist"):
            with self.subTest(suffix=suffix):
                name = "Path of the " + suffix
                card = self.db.lookup(name, fuzzy=False)
                opts = dict(capability_registry=self.registry, capability_profile="commander_review")
                changed = replace(card, oracle_text=card.oracle_text.replace("or the vote is tied", "or you win"))
                self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)
                self.assertEqual("exact", compile_oracle_card(card, **opts).status)
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report)
                program, = semantics.programs_for_oracle(card.oracle_id)
                self.assertIn(CAP, program.capability_dependencies)
                effects = thaw_value(program.effects)
                effects[-1]["player"] = "B"
                deps = tuple(d for d in program.capability_dependencies if d != CAP)
                for broken in (replace(program, effects=effects), replace(program, capability_dependencies=deps,
                        capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())):
                    self.assertFalse(bind_semantic_program_runtime(broken, capability_registry=self.registry,
                        profile="commander_review")["strict"])

    def start(self, game, suffix, mana, targets=(), x=None):
        spell = self.add(game.engine, "Path of the " + suffix, zone="hand")
        scenario.prepare_checkpoint(self, game, spell, mana=mana)
        if x is None:
            self.cast_for(game, "A", spell, targets)
        else:
            action = self.action(game, "A", spell)
            result = game.act("pilot:A", {"action_id": action["id"], "x": x, "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
        self.resolve(game)
        return spell

    def choose(self, game, actor, **fields):
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": "choose", **fields})

    def reject(self, game, actor, **fields):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + actor, {"action_id": "choose", **fields}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def vote(self, game, spell):
        self.reject(game, "B", choice="chaos")
        self.reject(game, "A", choice="pass")
        for seat in "ABCD":
            self.assertEqual((seat,), tuple(game.state.pending_decision.actors))
            self.choose(game, seat, choice="planeswalk" if seat in "AC" else "chaos")
            if seat == "A":
                self.assertIn("A voted for planeswalk", str(game.packet("pilot:D", full=True)))
                game = self.replay(game, load=True)
        self.assertEqual(list("ABCD"), [e.actor for e in game.state.events if e.code == "planar_vote.cast"])
        self.assertEqual(["chaos"], [e.details["choice"] for e in game.state.events if e.code == "planar_vote.result"])
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_enigma(self):
        game = self.session(7314801)
        hand = game.state.players["B"].zones["hand"]
        before = len(hand)
        spell = self.start(game, "Enigma", {"C": 4, "U": 1}, ["B"])
        self.assertEqual(before + 4, len(game.state.players["B"].zones["hand"]))
        self.vote(game, spell)

    def test_animist(self):
        game = self.session(7314802)
        lands = [self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"private-basic-{i}") for i in range(2)]
        before = game.state.players["A"].stats.get("shuffle_count", 0)
        spell = self.start(game, "Animist", {"C": 3, "G": 1})
        self.assertNotIn("private-basic-0", str(game.packet("pilot:B", full=True)))
        self.reject(game, "A", search_cards=[lands[0].ref] * 2)
        self.choose(game, "A", search_cards=[row.ref for row in lands])
        for row in lands:
            card = game.state.cards[row.object_id]
            self.assertEqual(("battlefield", True), (card.zone, card.tapped))
        self.assertEqual(before + 1, game.state.players["A"].stats["shuffle_count"])
        self.vote(game, spell)

    def test_ghosthunter(self):
        for x in (0, 2):
            game = self.session(7314810 + x)
            spell = self.start(game, "Ghosthunter", {"C": 1 + x, "W": 1}, x=x)
            tokens = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
            self.assertEqual(x, len(tokens))
            for token in tokens:
                data = game.engine._effective_card_data(token)
                self.assertIn("Spirit", data["type_line"])
                self.assertIn("flying", str(data).casefold())
                self.assertEqual(("1", "1"), (str(data["power"]), str(data["toughness"])))
            self.vote(game, spell)

    def test_pyromancer(self):
        for count in (0, 1):
            game = self.session(7314820 + count)
            for oid in tuple(game.state.players["A"].zones["hand"]):
                game.engine.move_card(oid, "library", log=False)
            if count:
                self.add(game.engine, "Grizzly Bears", zone="hand")
            spell = self.start(game, "Pyromancer", {"C": 4, "R": 1})
            player = game.state.players["A"]
            self.assertEqual(count, player.mana_pool.get("R", 0))
            self.assertEqual(count + 1, len(player.zones["hand"]))
            self.vote(game, spell)

    def test_schemer(self):
        game = self.session(7314830)
        bear = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard")
        before = {s: len(game.state.players[s].zones["library"]) for s in "ABCD"}
        spell = self.start(game, "Schemer", {"C": 4, "B": 1})
        for seat in "ABCD":
            self.assertEqual(before[seat] - 2, len(game.state.players[seat].zones["library"]))
        self.reject(game, "A", objects=[])
        self.choose(game, "A", objects=[bear.ref])
        card = game.state.cards[bear.object_id]
        self.assertEqual(("C", "A", "battlefield"), (card.owner, card.controller, card.zone))
        line = game.engine._effective_card_data(card)["type_line"]
        for word in ("Artifact", "Creature", "Bear"):
            self.assertIn(word, line)
        self.vote(game, spell)

    def test_planar_departure(self):
        game = self.session(7314850)
        self.start(game, "Enigma", {"C": 4, "U": 1}, ["B"])
        self.choose(game, "A", choice="planeswalk")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "concede", "confirm_concede": False}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:B", {"action_id": "concede", "confirm_concede": True}).ok)
        game = self.replay(game, load=True)
        self.choose(game, "C", choice="planeswalk")
        self.choose(game, "D", choice="chaos")
        self.assertEqual(["planeswalk"], [e.details["choice"] for e in game.state.events if e.code == "planar_vote.result"])
        self.replay(game, load=True)


class CouncilsDilemmaVoteTests(unittest.TestCase):
    DILEMMAS = (
        (
            "Orchard Elemental",
            "Council's dilemma \u2014 When this creature enters, starting with you, each player votes for sprout or harvest. "
            "Put two +1/+1 counters on this creature for each sprout vote. You gain 3 life for each harvest vote.",
            "permanent.enter.self",
            ("sprout", "harvest"),
        ),
        (
            "Lieutenants of the Guard",
            "Council's dilemma \u2014 When this creature enters, starting with you, each player votes for strength or numbers. "
            "Put a +1/+1 counter on this creature for each strength vote and create a 1/1 white Soldier creature token for each numbers vote.",
            "permanent.enter.self",
            ("strength", "numbers"),
        ),
        (
            "Expropriate",
            "Council's dilemma \u2014 Starting with you, each player votes for time or money. "
            "For each time vote, take an extra turn after this one. For each money vote, choose a permanent owned by the voter and gain control of it. Exile Expropriate.",
            "spell.resolve",
            ("time", "money"),
        ),
        (
            "Capital Punishment",
            "Council's dilemma \u2014 Starting with you, each player votes for death or taxes. "
            "Each opponent sacrifices a creature of their choice for each death vote and discards a card for each taxes vote.",
            "spell.resolve",
            ("death", "taxes"),
        ),
        (
            "Messenger Jays",
            "Council's dilemma \u2014 When this creature enters, starting with you, each player votes for feather or quill. "
            "Put a +1/+1 counter on this creature for each feather vote and draw a card for each quill vote. For each card drawn this way, discard a card.",
            "permanent.enter.self",
            ("feather", "quill"),
        ),
    )

    @staticmethod
    def _query():
        return NS(
            apnap_order=tuple("ABCD"),
            active_seats=tuple("ABCD"),
            stack_object=lambda _ref: None,
            stack_rows=(),
            resolution_source=None,
        )

    def test_parse_all_councils_dilemma_headers_and_reject_malformed(self):
        from quorune.compiler.vote import parse_councils_dilemma

        for name, text, expected_event, expected_options in self.DILEMMAS:
            with self.subTest(card=name):
                spec = parse_councils_dilemma(text)
                self.assertIsNotNone(spec)
                assert spec is not None
                self.assertEqual(expected_event, spec.event)
                self.assertEqual("you", spec.instruction.starter)
                self.assertEqual("word", spec.instruction.kind)
                self.assertEqual(expected_options, spec.options)
                self.assertTrue(spec.outcome_text)

        for bad in (
            "Starting with you, each player votes for sprout or harvest.",
            "Council's dilemma \u2014 Starting with you, each player votes for sprout or sprout.",
            "Council's dilemma \u2014 Starting with you, each player chooses sprout or harvest.",
            "Will of the council \u2014 Starting with you, each player votes for grace or condemnation.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(parse_councils_dilemma(bad))

    def test_four_seat_dilemma_order_visibility_ties_and_tamper_rejection(self):
        from quorune.compiler.vote import parse_councils_dilemma
        from quorune.semantic_choices.vote import (
            VoteChoiceHandler,
            councils_dilemma_vote_totals,
            prepare_vote,
        )

        spec = parse_councils_dilemma(self.DILEMMAS[0][1])
        assert spec is not None
        handler = VoteChoiceHandler()
        query = self._query()

        for first_votes, expected_totals in ((0, (0, 4)), (2, (2, 2)), (3, (3, 1)), (4, (4, 0))):
            with self.subTest(first_votes=first_votes):
                context = NS(
                    stack_controller="C",
                    stack_ref="orchard-spell",
                    query=query,
                    actor="C",
                    semantic_program_id="prog:orchard",
                    semantic_program_version=1,
                )
                prepared = prepare_vote(spec.vote_text, context)
                assert prepared is not None
                effect = prepared.continuation_effect
                for i, voter in enumerate("CDAB"):
                    step_ctx = NS(
                        stack_controller="C",
                        stack_ref="orchard-spell",
                        query=query,
                        actor=voter,
                        semantic_program_id="prog:orchard",
                        semantic_program_version=1,
                    )
                    # Out-of-turn voter must be rejected.
                    wrong_actor = NS(
                        stack_controller="C",
                        stack_ref="orchard-spell",
                        query=query,
                        actor="B" if voter != "B" else "A",
                        semantic_program_id="prog:orchard",
                        semantic_program_version=1,
                    )
                    with self.assertRaises(SemanticChoiceError):
                        handler.prepare(effect, wrong_actor)

                    step = handler.prepare(effect, step_ctx)
                    # Each voter sees all previously cast ballots in turn order (WotC ruling).
                    self.assertEqual(i, len(step.request.public_context["ballots"]))
                    cont = NS(
                        handler_id=handler.handler_id,
                        handler_version=handler.schema_version,
                        stack_ref="orchard-spell",
                        effect=step.continuation_effect,
                        semantic_frame=NS(
                            controller="C",
                            stack_object="orchard-spell",
                            semantic_program_id="prog:orchard",
                            semantic_program_version=1,
                        ),
                    )
                    # Abstaining / invalid option must be rejected.
                    with self.assertRaises(SemanticChoiceError):
                        handler.complete(cont, {"votes": {"vote:0": "abstain"}}, query)
                    # Tampered checkpoint digest must fail closed (rollback protection).
                    tampered = NS(
                        handler_id=handler.handler_id,
                        handler_version=handler.schema_version,
                        stack_ref="orchard-spell",
                        effect={**step.continuation_effect, "_digest": "0" * 64},
                        semantic_frame=cont.semantic_frame,
                    )
                    with self.assertRaises(SemanticChoiceError):
                        handler.complete(tampered, {"votes": {"vote:0": "sprout"}}, query)

                    pick = "sprout" if i < first_votes else "harvest"
                    result = handler.complete(cont, {"votes": {"vote:0": pick}}, query)
                    self.assertEqual(voter, result.intents[0].actor)
                    if i < 3:
                        effect, = result.prepend_effects
                    else:
                        self.assertFalse(result.prepend_effects)
                        self.assertEqual(
                            expected_totals,
                            councils_dilemma_vote_totals(result.intents[0].details, ("sprout", "harvest")),
                        )

    def test_multi_vote_ballot_and_totals_validation(self):
        from quorune.semantic_choices.vote import (
            VoteChoiceHandler,
            councils_dilemma_vote_totals,
            prepare_vote,
        )

        handler = VoteChoiceHandler()
        query = self._query()
        context = NS(
            stack_controller="A",
            stack_ref="expropriate-spell",
            query=query,
            actor="A",
            semantic_program_id="prog:expropriate",
            semantic_program_version=1,
        )
        prepared = prepare_vote(
            "Starting with you, each player votes for time or money.",
            context,
            vote_counts={"A": 2},
        )
        assert prepared is not None
        effect = prepared.continuation_effect
        for i, voter in enumerate("ABCD"):
            step_ctx = NS(
                stack_controller="A",
                stack_ref="expropriate-spell",
                query=query,
                actor=voter,
                semantic_program_id="prog:expropriate",
                semantic_program_version=1,
            )
            step = handler.prepare(effect, step_ctx)
            cont = NS(
                handler_id=handler.handler_id,
                handler_version=handler.schema_version,
                stack_ref="expropriate-spell",
                effect=step.continuation_effect,
                semantic_frame=NS(
                    controller="A",
                    stack_object="expropriate-spell",
                    semantic_program_id="prog:expropriate",
                    semantic_program_version=1,
                ),
            )
            if voter == "A":
                # Must submit both granted votes together.
                with self.assertRaises(SemanticChoiceError):
                    handler.complete(cont, {"votes": {"vote:0": "time"}}, query)
                answer = {"votes": {"vote:0": "time", "vote:1": "money"}}
            else:
                answer = {"votes": {"vote:0": "money"}}
            result = handler.complete(cont, answer, query)
            if i < 3:
                effect, = result.prepend_effects
            else:
                self.assertEqual(
                    (1, 4),
                    councils_dilemma_vote_totals(result.intents[0].details, ("time", "money")),
                )

        for bad_details in (
            {},
            {"totals": {"time": 1}},
            {"totals": {"time": True, "money": 1}},
            {"totals": {"time": -1, "money": 1}},
            {"totals": {"time": 1, "money": 1, "extra": 0}},
        ):
            with self.subTest(bad_details=bad_details), self.assertRaises(SemanticChoiceError):
                councils_dilemma_vote_totals(bad_details, ("time", "money"))
