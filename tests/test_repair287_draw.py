import unittest

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_static_step_skips as skips
from quorune.compiler.scheduled_turn_skip_templates import resolving_skip_spell_effects
from quorune.compiler.token_templates import static_token_quantity_replacement_handler
from quorune.record import authoritative_state_hash
from quorune.semantics import SemanticProgram
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.token_replacements import (
    TokenCreationOrigin, TokenCreationReplacementContext, TokenQuantityReplacementHandler,
    resolve_token_creation_replacements,
)
from quorune.turn_skip_model import decode_turn_skip_instruction


class OriginTests(unittest.TestCase):
    def test_compiled_doublers_keep_distinct_origin_scopes(self):
        handler = TokenQuantityReplacementHandler()
        context = TokenCreationReplacementContext("season", "C", "C", ("creature",))
        for scoped, text in (
            (True, "If an effect would create one or more tokens under your control, "
                   "it creates twice that many of those tokens instead."),
            (False, "If one or more tokens would be created under your control, "
                    "twice that many of those tokens are created instead."),
        ):
            _, descriptor, _ = static_token_quantity_replacement_handler(text)
            effect = handler.replacement_effect(descriptor, context)
            args = dict(event_id="create", controller="C", apnap_order=("B", "C", "A"),
                        tokens=({"name": "Saproling", "type_line": "Token Creature — Saproling"},),
                        created_types=("creature",), created_subtypes=("saproling",), effects=(effect,))
            if scoped:
                with self.assertRaises(SemanticNodeError):
                    resolve_token_creation_replacements(**args)
            for invalid in (False, 1, "true"):
                with self.assertRaises(SemanticNodeError):
                    handler.validate({**descriptor, "condition": {
                        **descriptor["condition"], "effect_generated": invalid}})
            for origin in (TokenCreationOrigin.NONEFFECT, TokenCreationOrigin.RESOLUTION,
                           TokenCreationOrigin.REPLACEMENT, TokenCreationOrigin.PREVENTION):
                with self.subTest(scoped=scoped, origin=origin):
                    resolved = resolve_token_creation_replacements(**args, origin=origin)
                    expected = 1 if scoped and origin is TokenCreationOrigin.NONEFFECT else 2
                    self.assertEqual(expected, len(resolved.tokens))


class SkipTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(skips.StaticStepSkipNativeTests.setUpClass.__func__)
    first_main = skips.StaticStepSkipNativeTests.first_main

    def advance_main(self, session, seat):
        for _ in range(120):
            if (session.state.active_player, session.state.phase) == (seat, "precombat_main"):
                return
            decision = session.state.pending_decision
            self.assertIsNotNone(decision)
            principal = session.pending_principals()[0]
            if decision.kind == "cleanup.discard":
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                command = {"action_id": "discard", "cards": [row["id"] for row in ctx["hand"][:ctx["count"]]]}
            elif decision.kind == "priority":
                command = {"action_id": "pass"}
            elif decision.kind == "combat.attackers":
                command = {"action_id": "attack", "attackers": {}}
            elif decision.kind == "combat.blockers":
                command = {"action_id": "block", "blocks": {}}
            else:
                self.fail("Unexpected decision: " + decision.kind)
            result = session.act(principal, command)
            self.assertTrue(result.ok, result.summary)
        self.fail(f"Failed to reach {seat} precombat_main")

    def test_spell_mixed_skip_orders_replay(self):
        text = "Target player skips their next turn. That player skips their next turn, then loses 3 life."
        effects = resolving_skip_spell_effects(text)
        with self.assertRaises(ValueError):
            decode_turn_skip_instruction(effects[1])
        for malformed in (text.replace("3", "0"), text + " Draw a card.", text.replace("turn,", "two turns,")):
            self.assertIsNone(resolving_skip_spell_effects(malformed))
        for rider_first in (False, True):
            with self.subTest(rider_first=rider_first):
                session = self.session(28761410)
                engine = session.engine
                spell = self.add(engine, "Generic Bound Draw Loss", zone="hand")
                self.prepare(session, mana={"B": 1})
                self.cast(session, "A", spell, ["B"])
                # Reuse the fixture instant's physical cast and player target. The
                # replacement spell text is arbiter-only, never a trusted program.
                item = session.state.stack[-1]
                self.assertEqual("spell", item.kind)
                key = "fixture:mixed-skip"
                engine.semantics.put(SemanticProgram(
                    key=key, ability_id=key, label=text, effects=[],
                    target_schema=engine.semantics.get(item.semantic_key).target_schema,
                    trust_level="provisional", requires_arbiter=True,
                ))
                item.semantic_key = key
                session.state.config.semantic_policy = "arbitrate_or_pause"
                self.resolve(session)
                self.checkpoint(session)
                result = session.act("arbiter", {"action_id": "resolve", "effects": list(effects)})
                self.assertTrue(result.ok, result.summary)
                grant, = session.state.scheduled_turn_skips
                self.assertEqual(("B", 2), (grant.player, grant.spec.count))
                session = self.replay(session, load=True)
                self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
                session = self.replay(session, load=True)
                options = session.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                rider, = [o["id"] for o in options if "then lose 3 life" in o["label"]]
                command = {"action_id": "choose", "replacement": rider if rider_first else grant.grant_id}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = session.act("pilot:B", command)
                self.assertTrue(result.ok, result.summary)
                self.first_main(session, "C")
                self.assertEqual(37 if rider_first else 40, session.state.players["B"].life)
                remaining, = session.state.scheduled_turn_skips
                self.assertEqual((grant.grant_id, 1), (remaining.grant_id, remaining.spec.count))
                session = self.replay(session, load=True)
                self.advance_main(session, "D")
                self.advance_main(session, "C")
                self.assertFalse(session.state.scheduled_turn_skips)
                self.assertEqual(37, session.state.players["B"].life)
                self.assertFalse(any(row.get("kind") == "turn.skip.then_lose_life"
                                     for row in session.state.annotations))
                self.replay(session, load=True)
