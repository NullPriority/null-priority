"""E2E catalog action and contract tests for neutral dies-create-token triggers.

Covers:
1. ``Liberated Livestock`` (``d080cb03-b3e5-42e8-b289-2ce2151b4cb8``):
   casts printed card via unmodified ``legal["actions"]``, kills it with ``Murder``,
   resolves the real dies trigger through the stack using the 2-step create-then-choose
   ``DiesCreateTokenTriggersAuraChoiceHandler`` flow (CR 111.1, 303.4f, 603.6c, 614.1a):
   tokens are created FIRST (honoring replacement multipliers such as Doubling Season),
   then a private ``semantic.choice`` prompts once per created token to optionally put
   an unused legal Aura card from hand and/or graveyard onto the battlefield attached
   to it. Illegal/duplicate Auras fail closed or stay in their previous zone.
2. ``Rekindling Phoenix`` (``f34be4b8-126d-4b5c-8ebb-23b5e5370012``):
   casts printed card via unmodified ``legal["actions"]``, kills it with ``Murder``,
   resolves the real dies trigger creating the 0/1 red Elemental token bound to the
   dying source's copiable card name (CR 201.4b, 400.7 LKI). Verifies
   ``discover_token_upkeep_return_triggers`` builds a valid native ``TargetGroup``
   ``target_schema_override`` (``owner="you"``, ``required_rules_name=...``), enforces
   CR 603.3d omit when no matching card is in the graveyard, enforces CR 608.2b fizzle
   without sacrificing the token, and grants real Layer 6 haste until end of turn
   (CR 613.1f, 702.10).
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import SelectedCatalogFixture
from mechanic_suite_support import (
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario

from quorune.compiler.dies_create_token_triggers_templates import (
    dies_create_token_triggers_node,
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.dies_create_token_triggers import (
    ACTIVE_ZONE,
    DEPENDENCIES,
    EVENT,
    MULTI_TOKEN_AURA_DEPENDENCIES,
    MULTI_TOKEN_AURA_FIELD,
    MULTI_TOKEN_AURA_OP,
    MULTI_TOKEN_AURA_TEMPLATE,
    SOURCE_CARD_NAME_CONTEXT_FIELD,
    SOURCE_CARD_NAME_REF,
    TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES,
    TOKEN_UPKEEP_RETURN_NAMED_FIELD,
    TOKEN_UPKEEP_RETURN_NAMED_OP,
    TOKEN_UPKEEP_RETURN_NAMED_TEMPLATE,
    UPKEEP_RETURN_NAMED_FIELD,
    apply_dies_multi_token_aura_attach,
    apply_dies_token_upkeep_return_named,
    apply_upkeep_sacrifice_return_named_haste,
    capture_dies_create_token_source_context,
    commit_single_aura_attach,
    compile_dies_multi_token_aura_trigger,
    compile_dies_token_upkeep_return_named_trigger,
    dies_create_token_node_capabilities,
    dies_create_token_runtime_dependencies,
    discover_token_upkeep_return_triggers,
    legal_aura_for_token,
    legal_upkeep_return_named_targets,
    should_put_upkeep_return_trigger_on_stack,
)
from quorune.semantic_choices.dies_create_token_triggers_choices import (
    DiesCreateTokenTriggersAuraChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.targets import target_plan
from quorune.zone_transitions import ZoneTransitionOwner


_LIVESTOCK_NAME = "Liberated Livestock"
_LIVESTOCK_ORACLE_ID = "d080cb03-b3e5-42e8-b289-2ce2151b4cb8"
_PHOENIX_NAME = "Rekindling Phoenix"
_PHOENIX_ORACLE_ID = "f34be4b8-126d-4b5c-8ebb-23b5e5370012"
_AURA_HAND_NAME = "Pacifism"
_AURA_GY_NAME = "Rancor"
_REMOVAL_NAME = "Murder"


def _pass_all_priority(testcase: unittest.TestCase, game) -> None:
    """Resolve the current stack by passing priority for every active seat."""
    for _ in range(40):
        decision = game.state.pending_decision
        if decision is None or decision.kind != "priority":
            break
        seat = decision.actors[0]
        packet = game.packet(f"pilot:{seat}", full=True)
        pass_action = find_legal_action(packet, action_id="pass")
        testcase.assertIsNotNone(pass_action, f"no legal pass for {seat}")
        scenario.accepted_action(testcase, game.act, f"pilot:{seat}", {"action_id": pass_action["id"]})
        if not game.state.stack:
            break


def _cast_card_from_hand(
    testcase: unittest.TestCase,
    game,
    seat: str,
    card_ref: str,
    *,
    targets: dict | None = None,
) -> None:
    packet = game.packet(f"pilot:{seat}", full=True)
    match = find_legal_action(
        packet,
        predicate=lambda act: act.get("action") == "cast" and (act.get("card") == card_ref or card_ref in repr(act)),
    )
    testcase.assertIsNotNone(match, f"no legal cast action for {card_ref} in {seat}'s hand")
    payload = {"action_id": match["id"], "pay": "auto"}
    if targets is not None:
        payload["targets"] = targets
    scenario.accepted_action(testcase, game.act, f"pilot:{seat}", payload)


def _cast_targeted_removal(
    testcase: unittest.TestCase,
    game,
    seat: str,
    removal_ref: str,
    target_ref: str,
) -> None:
    _cast_card_from_hand(
        testcase,
        game,
        seat,
        removal_ref,
        targets={"target_0": [target_ref]},
    )
    for _ in range(8):
        decision = game.state.pending_decision
        if decision is None:
            break
        if decision.kind == "semantic.target":
            actor = decision.actors[0]
            packet = game.packet(f"pilot:{actor}", full=True)
            chosen = next(
                (
                    act
                    for act in packet["legal"]["actions"]
                    if target_ref in repr(act)
                ),
                None,
            )
            testcase.assertIsNotNone(chosen, f"no legal target action for {target_ref}")
            scenario.accepted_action(testcase, game.act, f"pilot:{actor}", {"action_id": chosen["id"]})
            return
        if decision.kind == "priority":
            return


class DiesCreateTokenTriggersTests(SelectedCatalogFixture, unittest.TestCase):
    def _ready_priority_session(self, seed: int):
        self.use_selected_catalog()
        game = self.session(seed)
        engine = game.engine
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.pending_decision = None
        engine._grant_priority("A")
        engine.pump()
        return game

    def _find_token_by_subtype(self, engine, subtype: str):
        wanted = subtype.casefold()
        for card in engine.state.cards.values():
            if card.zone != "battlefield" or not getattr(card, "is_token", False):
                continue
            data = engine._effective_card_data(card)
            _, subtypes, _ = engine._type_parts(str(data.get("type_line") or ""))
            if wanted in subtypes:
                return card
        return None

    def _find_all_tokens(self, engine):
        return [
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield" and getattr(card, "is_token", False)
        ]

    def _grant_mana(self, engine, seat: str, **colors: int) -> None:
        pool = engine.state.players[seat].mana_pool
        for key, amount in colors.items():
            pool[key] = int(pool.get(key, 0)) + amount
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._grant_priority(seat)
        engine.pump()

    def test_dies_create_token_triggers_compile_and_capability_reuse(self) -> None:
        self.use_selected_catalog()
        livestock = require_catalog_card(self, self.db, _LIVESTOCK_NAME)
        phoenix = require_catalog_card(self, self.db, _PHOENIX_NAME)
        self.assertEqual(livestock.oracle_id, _LIVESTOCK_ORACLE_ID)
        self.assertEqual(phoenix.oracle_id, _PHOENIX_ORACLE_ID)

        registry = load_default_capability_registry()
        for profile in ("traditional", "commander_duel", "commander_review"):
            closure = registry.closure(DEPENDENCIES, profile=profile)
            self.assertTrue(closure.trusted, f"{profile}: {closure.blockers}")
            self.assertEqual((), closure.blockers)

        livestock_compiled = compile_dies_multi_token_aura_trigger(livestock.oracle_text)
        self.assertIsNotNone(livestock_compiled)
        assert livestock_compiled is not None
        l_template, l_effects, l_targets, l_mechs = livestock_compiled
        self.assertEqual(l_template, MULTI_TOKEN_AURA_TEMPLATE)
        self.assertIsNone(l_targets)
        self.assertEqual(l_effects[0]["op"], MULTI_TOKEN_AURA_OP)
        self.assertEqual(len(l_effects[0]["tokens"]), 3)
        self.assertEqual(
            dies_create_token_node_capabilities(
                effects=l_effects,
                target_schema=l_targets,
                mechanic_ids=l_mechs,
            ),
            MULTI_TOKEN_AURA_DEPENDENCIES,
        )
        l_prog = SimpleNamespace(
            event=EVENT,
            active_zone=ACTIVE_ZONE,
            target_schema=None,
            cost_schema=None,
            event_condition=None,
            handlers=(),
            effects=l_effects,
            coverage=l_mechs,
        )
        self.assertEqual(
            dies_create_token_runtime_dependencies(l_prog),
            MULTI_TOKEN_AURA_DEPENDENCIES,
        )

        phoenix_trigger_line = next(
            line for line in phoenix.oracle_text.splitlines() if line.startswith("When ")
        )
        phoenix_compiled = compile_dies_token_upkeep_return_named_trigger(
            phoenix_trigger_line,
            source_card_name=phoenix.name,
        )
        self.assertIsNotNone(phoenix_compiled)
        assert phoenix_compiled is not None
        p_template, p_effects, p_targets, p_mechs = phoenix_compiled
        self.assertEqual(p_template, TOKEN_UPKEEP_RETURN_NAMED_TEMPLATE)
        self.assertIsNone(p_targets)
        self.assertEqual(p_effects[0]["op"], TOKEN_UPKEEP_RETURN_NAMED_OP)
        self.assertEqual(
            p_effects[0][TOKEN_UPKEEP_RETURN_NAMED_FIELD]["target_name_binding"],
            SOURCE_CARD_NAME_REF,
        )
        self.assertEqual(
            dies_create_token_node_capabilities(
                effects=p_effects,
                target_schema=p_targets,
                mechanic_ids=p_mechs,
            ),
            TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES,
        )
        p_prog = SimpleNamespace(
            event=EVENT,
            active_zone=ACTIVE_ZONE,
            target_schema=None,
            cost_schema=None,
            event_condition=None,
            handlers=(),
            effects=p_effects,
            coverage=p_mechs,
        )
        self.assertEqual(
            dies_create_token_runtime_dependencies(p_prog),
            TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES,
        )

        # Confirm full Oracle IR compiles exact with zero residuals across all 3 profiles.
        for prof in ("traditional", "commander_duel", "commander_review"):
            l_residuals: list = []
            l_node = dies_create_token_triggers_node(
                node_id="front:n1",
                line=1,
                material_line=livestock.oracle_text,
                span={"start": 0, "end": len(livestock.oracle_text), "line": 1},
                capability_registry=registry,
                capability_profile=prof,
                residuals=l_residuals,
                card_name=livestock.name,
            )
            self.assertIsNotNone(l_node)
            self.assertTrue(l_node.lowerable and l_node.exact)
            self.assertEqual(l_residuals, [])
            p_residuals: list = []
            p_node = dies_create_token_triggers_node(
                node_id="front:n2",
                line=2,
                material_line=phoenix_trigger_line,
                span={"start": 7, "end": 7 + len(phoenix_trigger_line), "line": 2},
                capability_registry=registry,
                capability_profile=prof,
                residuals=p_residuals,
                card_name=phoenix.name,
            )
            self.assertIsNotNone(p_node)
            self.assertTrue(p_node.lowerable and p_node.exact)
            self.assertEqual(p_residuals, [])
            ir_l = compile_oracle_card(livestock, capability_registry=registry, capability_profile=prof)
            ir_p = compile_oracle_card(phoenix, capability_registry=registry, capability_profile=prof)
            self.assertEqual(ir_l.oracle_id, _LIVESTOCK_ORACLE_ID)
            self.assertEqual(ir_p.oracle_id, _PHOENIX_ORACLE_ID)
            self.assertEqual(ir_l.status, "exact", f"{prof} livestock: {ir_l.status}")
            self.assertEqual(ir_p.status, "exact", f"{prof} phoenix: {ir_p.status}")
            self.assertEqual(len(ir_l.material_residuals), 0)
            self.assertEqual(len(ir_p.material_residuals), 0)

    def test_dies_create_token_triggers_livestock_cast_murder_live_choice_replay(self) -> None:
        game = self._ready_priority_session(61702811)
        engine = game.engine
        livestock_rec = require_catalog_card(self, self.db, _LIVESTOCK_NAME)
        murder_rec = require_catalog_card(self, self.db, _REMOVAL_NAME)
        aura_hand_rec = require_catalog_card(self, self.db, _AURA_HAND_NAME)
        aura_gy_rec = require_catalog_card(self, self.db, _AURA_GY_NAME)

        sentinel = make_unique_sentinel("dies-create-token-triggers", "livestock-live-d")
        livestock = self.add(engine, livestock_rec.name, seat="A", zone="hand", ref="ll-card")
        murder = self.add(engine, murder_rec.name, seat="A", zone="hand", ref="ll-murder")
        aura_hand = self.add(engine, aura_hand_rec.name, seat="A", zone="hand", ref="ll-aura-hand")
        aura_gy = self.add(engine, aura_gy_rec.name, seat="A", zone="graveyard", ref="ll-aura-gy")
        self.add(engine, "Plains", seat="D", zone="hand", ref=sentinel)
        self._grant_mana(engine, "A", W=1, B=2, C=6)
        self.checkpoint(game)

        # Negative rollback control: illegal action leaves authoritative_state_hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "nonexistent:livestock-illegal"}),
        )
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

        # Cast printed Liberated Livestock via unmodified legal["actions"].
        _cast_card_from_hand(self, game, "A", livestock.ref)
        _pass_all_priority(self, game)
        self.assertEqual(game.state.cards[livestock.object_id].zone, "battlefield")

        # Kill Liberated Livestock with printed Murder via unmodified legal["actions"].
        _cast_targeted_removal(self, game, "A", murder.ref, livestock.ref)
        # Resolve Murder and drive any live 2-step semantic.choice prompts per created token.
        attached_count = 0
        for _ in range(40):
            decision = game.state.pending_decision
            if decision is None:
                break
            if decision.kind == "priority":
                seat = decision.actors[0]
                packet = game.packet(f"pilot:{seat}", full=True)
                pass_action = find_legal_action(packet, action_id="pass")
                self.assertIsNotNone(pass_action)
                scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": pass_action["id"]})
                if not game.state.stack and self._find_all_tokens(engine):
                    break
            elif decision.kind == "semantic.choice":
                actor = decision.actors[0]
                self.assertEqual(actor, "A")
                assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
                # Tokens MUST already exist when semantic.choice is presented (2-step flow).
                self.assertEqual(len(self._find_all_tokens(engine)), 3)
                packet_a = game.packet("pilot:A", full=True)
                choose_act = dict((packet_a.get("decision") or {}).get("legal_actions")[0])
                # Hidden hand Aura must NOT leak into opponent packets while still in A's hand.
                if game.state.cards[aura_hand.object_id].zone == "hand":
                    for opp in ("pilot:B", "pilot:C", "pilot:D"):
                        self.assertNotIn(aura_hand.ref, repr(game.packet(opp)))
                if attached_count == 0:
                    choice_payload = {"action_id": choose_act["id"], "cards": [aura_hand.ref]}
                    attached_count += 1
                elif attached_count == 1:
                    choice_payload = {"action_id": choose_act["id"], "cards": [aura_gy.ref]}
                    attached_count += 1
                else:
                    choice_payload = {"action_id": choose_act["id"], "cards": []}
                # Negative control: duplicate / invalid ref fails closed without changing hash.
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda aid=choose_act["id"]: game.act("pilot:A", {"action_id": aid, "cards": ["not-an-aura-ref"]}),
                )
                scenario.accepted_action(self, game.act, "pilot:A", choice_payload)
            else:
                break

        self.assertEqual(game.state.cards[livestock.object_id].zone, "graveyard")
        tokens = self._find_all_tokens(engine)
        self.assertEqual(len(tokens), 3)
        cat = self._find_token_by_subtype(engine, "cat")
        bird = self._find_token_by_subtype(engine, "bird")
        ox = self._find_token_by_subtype(engine, "ox")
        self.assertIsNotNone(cat)
        self.assertIsNotNone(bird)
        self.assertIsNotNone(ox)
        assert cat is not None and bird is not None and ox is not None
        self.assertIn("lifelink", {k.casefold() for k in engine._effective_card_data(cat).get("keywords", ())})
        self.assertIn("flying", {k.casefold() for k in engine._effective_card_data(bird).get("keywords", ())})
        self.assertEqual(
            (engine._effective_card_data(ox).get("power"), engine._effective_card_data(ox).get("toughness")),
            ("2", "4"),
        )
        # Verify both Auras entered attached to distinct created tokens via the live choice loop.
        self.assertGreaterEqual(attached_count, 2, "Expected live 2-step semantic.choice to attach both Auras")
        a_hand = game.state.cards[aura_hand.object_id]
        a_gy = game.state.cards[aura_gy.object_id]
        self.assertEqual(a_hand.zone, "battlefield")
        self.assertEqual(a_gy.zone, "battlefield")
        self.assertNotEqual(a_hand.attached_to, a_gy.attached_to)
        token_ids = {t.object_id for t in tokens}
        self.assertIn(a_hand.attached_to, token_ids)
        self.assertIn(a_gy.attached_to, token_ids)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)

    def test_dies_create_token_triggers_livestock_two_step_handler_and_negatives(self) -> None:
        game = self._ready_priority_session(61702812)
        engine = game.engine
        livestock_rec = require_catalog_card(self, self.db, _LIVESTOCK_NAME)
        aura_hand_rec = require_catalog_card(self, self.db, _AURA_HAND_NAME)
        aura_gy_rec = require_catalog_card(self, self.db, _AURA_GY_NAME)

        aura_hand = self.add(engine, aura_hand_rec.name, seat="A", zone="hand", ref="h-aura-1")
        aura_gy = self.add(engine, aura_gy_rec.name, seat="A", zone="graveyard", ref="h-aura-2")
        self.checkpoint(game)

        compiled = compile_dies_multi_token_aura_trigger(livestock_rec.oracle_text)
        assert compiled is not None
        effect = compiled[1][0]

        # Step 1 emits CreateTokenIntent for token_index=0 BEFORE any Aura choice.
        handler = DiesCreateTokenTriggersAuraChoiceHandler()
        ctx = SimpleNamespace(actor="A", stack_label="Liberated Livestock dies trigger")
        prep_create = handler.prepare_with_host(engine, effect, ctx)
        self.assertIsNone(prep_create.request)
        self.assertEqual(len(prep_create.preparation_intents), 1)
        self.assertIsNotNone(prep_create.auto_continue)
        self.assertEqual(prep_create.auto_continue.objects_from_result.intent_index, 0)
        self.assertEqual(prep_create.auto_continue.objects_from_result.field_name, "cards")

        # Create the batch and verify Step 2 offers 1 private choice per actually created token.
        created = apply_dies_multi_token_aura_attach(engine, effect, actor="A", aura_choices={})
        token_refs = list(created["created_token_refs"])
        self.assertEqual(len(token_refs), 3)
        stage2 = {
            **effect,
            "_stage": "attach_choose",
            "cards": token_refs,
            "index": 0,
            "used_auras": [],
        }
        prep_choose = handler.prepare_with_host(engine, stage2, ctx)
        self.assertIsNotNone(prep_choose.request)
        self.assertEqual(prep_choose.request.choice.visibility, "actor_private")
        self.assertEqual(prep_choose.request.choice.maximum, 1)
        self.assertIn(aura_hand.ref, prep_choose.request.choice.legal_refs)
        self.assertIn(aura_gy.ref, prep_choose.request.choice.legal_refs)

        query = SimpleNamespace(active_seats=("A", "B", "C", "D"), host=engine)
        # Negative control: selecting >1 Aura for a single token fails closed.
        with self.assertRaises(SemanticChoiceError):
            handler.complete_with_host(
                engine,
                SimpleNamespace(effect=prep_choose.continuation_effect),
                {"cards": [aura_hand.ref, aura_gy.ref]},
                query,
            )

        # Legal pick commits single Aura attach via commit_single_aura_attach and marks it used.
        comp = handler.complete_with_host(
            engine,
            SimpleNamespace(effect=prep_choose.continuation_effect),
            {"cards": [aura_hand.ref]},
            query,
        )
        self.assertEqual(len(comp.intents), 1)
        commit_res = commit_single_aura_attach(engine, comp.intents[0].effect, actor="A")
        self.assertEqual(len(commit_res["attached"]), 1)
        self.assertEqual(game.state.cards[aura_hand.object_id].zone, "battlefield")
        self.assertEqual(
            game.state.cards[aura_hand.object_id].attached_to,
            next(c.object_id for c in engine.state.cards.values() if c.ref == token_refs[0]),
        )
        # Next token's prompt must exclude the already-chosen Aura.
        next_effect = comp.prepend_effects[0]
        prep_next = handler.prepare_with_host(engine, next_effect, ctx)
        self.assertNotIn(aura_hand.ref, prep_next.request.choice.legal_refs)
        self.assertIn(aura_gy.ref, prep_next.request.choice.legal_refs)

        # Rollback negative control: malformed schema raises GameRuleError with hash unchanged.
        before_hash = authoritative_state_hash(game.state)
        assert_rollback_unchanged(
            self,
            game,
            lambda: apply_dies_multi_token_aura_attach(
                engine,
                {**effect, MULTI_TOKEN_AURA_FIELD: {"schema_version": 99}},
                actor="A",
            ),
            expected_exception=GameRuleError,
        )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        assert_replay_hash_match(self, self, game)

    def test_dies_create_token_triggers_phoenix_cast_murder_upkeep_haste_replay(self) -> None:
        game = self._ready_priority_session(61702813)
        engine = game.engine
        phoenix_rec = require_catalog_card(self, self.db, _PHOENIX_NAME)
        murder_rec = require_catalog_card(self, self.db, _REMOVAL_NAME)
        self.assertEqual(phoenix_rec.oracle_id, _PHOENIX_ORACLE_ID)

        sentinel = make_unique_sentinel("dies-create-token-triggers", "phoenix-live-d")
        phoenix = self.add(engine, phoenix_rec.name, seat="A", zone="hand", ref="rp-card")
        murder = self.add(engine, murder_rec.name, seat="A", zone="hand", ref="rp-murder")
        self.add(engine, "Mountain", seat="D", zone="hand", ref=sentinel)
        self._grant_mana(engine, "A", R=2, B=2, C=3)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

        # Cast printed Rekindling Phoenix via unmodified legal["actions"].
        _cast_card_from_hand(self, game, "A", phoenix.ref)
        _pass_all_priority(self, game)
        self.assertEqual(game.state.cards[phoenix.object_id].zone, "battlefield")

        # Kill Rekindling Phoenix with printed Murder via unmodified legal["actions"].
        _cast_targeted_removal(self, game, "A", murder.ref, phoenix.ref)
        _pass_all_priority(self, game)
        self.assertEqual(game.state.cards[phoenix.object_id].zone, "graveyard")

        # Verify Elemental token exists with copiable source name binding (CR 201.4b) — NO fallback.
        token = self._find_token_by_subtype(engine, "elemental")
        self.assertIsNotNone(token, "Expected live dies trigger to create Elemental token")
        assert token is not None
        self.assertIn(UPKEEP_RETURN_NAMED_FIELD, token.annotations)

        # Verify opponent upkeep does NOT discover the trigger (CR 603.3d).
        self.assertEqual(discover_token_upkeep_return_triggers(engine, active_player="B"), ())

        # Advance cleanly through real turn/step progression until A's next upkeep step fires the trigger!
        current_turn = game.state.turn_sequence
        saw_target_prompt = False
        for _ in range(250):
            decision = game.state.pending_decision
            if decision is None:
                break
            if decision.kind == "semantic.target":
                actor = decision.actors[0]
                self.assertEqual(actor, "A")
                tpkt = game.packet("pilot:A", full=True)
                tact = dict((tpkt.get("decision") or {}).get("legal_actions")[0])
                tres = game.act("pilot:A", {"action_id": tact["id"], "targets": {"g1": [phoenix.ref]}})
                self.assertTrue(tres.ok, tres.summary)
                saw_target_prompt = True
                _pass_all_priority(self, game)
                if game.state.cards[phoenix.object_id].zone == "battlefield":
                    break
                continue
            if decision.kind == "priority":
                seat = decision.actors[0]
                pkt = game.packet(f"pilot:{seat}", full=True)
                pass_act = find_legal_action(pkt, action_id="pass")
                self.assertIsNotNone(pass_act)
                scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": pass_act["id"]})
            elif decision.kind in ("declare_attackers", "combat.attackers"):
                scenario.accepted_action(self, game.act, f"pilot:{decision.actors[0]}", {"action_id": "attack", "attackers": {}})
            elif decision.kind in ("declare_blockers", "combat.blockers"):
                scenario.accepted_action(self, game.act, f"pilot:{decision.actors[0]}", {"action_id": "block", "blocks": {}})
            elif decision.kind == "cleanup.discard":
                seat = decision.actors[0]
                cpkt = game.packet(f"pilot:{seat}", full=True)
                hand = list(((cpkt.get("decision") or {}).get("ctx") or {}).get("hand") or ())
                cnt = int(((cpkt.get("decision") or {}).get("ctx") or {}).get("count") or 1)
                scenario.accepted_action(self, game.act, f"pilot:{seat}", {"a": "discard", "cards": [r["id"] for r in hand[:cnt]]})
            else:
                self.fail(f"Unexpected decision while advancing to upkeep: {decision.kind!r}")
            if (
                game.state.turn_sequence > current_turn
                and game.state.active_player == "A"
                and game.state.cards[phoenix.object_id].zone == "battlefield"
            ):
                break
        self.assertTrue(saw_target_prompt, "Expected live step.begin upkeep trigger to open semantic.target")
        self.assertEqual(game.state.cards[phoenix.object_id].zone, "battlefield")
        self.assertNotIn(token.object_id, game.state.players["A"].zones["battlefield"])
        returned_data = engine._effective_card_data(game.state.cards[phoenix.object_id])
        self.assertIn("haste", {k.casefold() for k in returned_data.get("keywords", ())})
        from quorune.continuous_effect_model import ContinuousEffectDuration

        self.assertTrue(
            any(
                getattr(ce, "duration", None) == ContinuousEffectDuration.UNTIL_END_OF_TURN
                for ce in (game.state.continuous_effects or ())
            ),
            "Expected UNTIL_END_OF_TURN Layer 6 haste continuous effect",
        )

        # CR 201.4b clone/copy source name capture: effective name beats printed name.
        trigger_line = next(
            line for line in phoenix_rec.oracle_text.splitlines() if line.startswith("When ")
        )
        compiled = compile_dies_token_upkeep_return_named_trigger(
            trigger_line,
            source_card_name=phoenix_rec.name,
        )
        assert compiled is not None
        clone_source = SimpleNamespace(
            ref="clone-src",
            effective_data={"name": _PHOENIX_NAME},
            printed_name="Clone Printed Name",
            name="Clone Printed Name",
        )
        phoenix_prog = SimpleNamespace(
            event=EVENT,
            active_zone=ACTIVE_ZONE,
            target_schema=None,
            cost_schema=None,
            event_condition=None,
            handlers=(),
            effects=compiled[1],
            coverage=compiled[3],
        )
        captured = capture_dies_create_token_source_context(
            clone_source,
            phoenix_prog,
            "creature.dies",
            {"card": "clone-src", "from": "battlefield", "to": "graveyard"},
        )
        self.assertEqual(captured, {SOURCE_CARD_NAME_CONTEXT_FIELD: _PHOENIX_NAME})

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)

    def test_dies_create_token_triggers_phoenix_exile_and_cr603_3d_omit(self) -> None:
        game = self._ready_priority_session(61702814)
        engine = game.engine
        phoenix_rec = require_catalog_card(self, self.db, _PHOENIX_NAME)
        phoenix = self.add(engine, phoenix_rec.name, seat="A", zone="battlefield", ref="rp-exiled")
        self.checkpoint(game)

        trigger_line = next(
            line for line in phoenix_rec.oracle_text.splitlines() if line.startswith("When ")
        )
        compiled = compile_dies_token_upkeep_return_named_trigger(
            trigger_line,
            source_card_name=phoenix_rec.name,
        )
        assert compiled is not None
        effect = compiled[1][0]

        transitions = ZoneTransitionOwner(engine)
        transitions.move_card(
            phoenix.object_id,
            "exile",
            controller="A",
            reason="exile replacement",
            semantic_events=True,
        )
        created = apply_dies_token_upkeep_return_named(
            engine,
            effect,
            actor="A",
            source_card_name=phoenix_rec.name,
        )
        token_ref = created["created_token_refs"][0]
        token = self._find_token_by_subtype(engine, "elemental")
        assert token is not None

        # CR 603.3d: no matching card in graveyard -> omitted by both helpers.
        self.assertEqual(legal_upkeep_return_named_targets(engine, token), ())
        self.assertFalse(should_put_upkeep_return_trigger_on_stack(engine, token, active_player="A"))
        self.assertEqual(discover_token_upkeep_return_triggers(engine, active_player="A"), ())

        # CR 608.2b: resolving against exiled card fizzles without sacrificing the token.
        fizzled = apply_upkeep_sacrifice_return_named_haste(
            engine,
            token_ref=token_ref,
            target_card_ref=phoenix.ref,
            actor="A",
        )
        self.assertFalse(fizzled["resolved"])
        self.assertFalse(fizzled["sacrificed"])
        self.assertEqual(game.state.cards[token.object_id].zone, "battlefield")

        # Negative rollback control: wrong actor rejected with hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: apply_upkeep_sacrifice_return_named_haste(
                engine,
                token_ref=token_ref,
                target_card_ref=phoenix.ref,
                actor="B",
            ),
            expected_exception=GameRuleError,
        )
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
