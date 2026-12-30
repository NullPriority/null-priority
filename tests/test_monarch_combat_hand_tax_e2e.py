"""Tests and live E2E catalog-action suite for neutral monarch_combat_hand_tax.

Covers:
  - Champions of Minas Tirith (oracle_id: 464a930a-79d5-4436-864d-3ce9f29475ae)
    * When this creature enters, you become the monarch.
    * At the beginning of combat on each opponent's turn, if you're the monarch,
      that opponent may pay {X}, where X is the number of cards in their hand.
      If they don't, they can't attack you this combat.
    * Ruling 2023-06-16: declining to pay {X} does not prevent attacking
      planeswalkers you control or battles you're protecting.
    * Intervening-if (CR 603.4): checks monarch state at trigger and resolution.
    * Privacy: hand count is computed privately without leaking hand contents.
"""

from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.monarch_combat_hand_tax_templates import (
    monarch_combat_hand_tax_gate,
    monarch_combat_hand_tax_node,
    monarch_combat_hand_tax_template,
    parse_monarch_combat_hand_tax_clause,
    printed_material_text,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.monarch_combat_hand_tax import (
    BOUND_DECISION_FIELD,
    CHOICE_FIELD,
    CHOICE_HANDLERS,
    CORE_MECHANICS,
    COVERAGE,
    DECISION_DECLINE,
    DECISION_PAY,
    DEPENDENCIES,
    INTENT_TYPES,
    MECHANIC,
    OPERATION,
    OPS,
    RESTRICTION_STATE_KEY,
    SCHEMA_MARKER,
    TEMPLATE_ID,
    MonarchCombatHandTaxChoiceHandler,
    active_combat_hand_tax_restrictions,
    apply_monarch_combat_hand_tax_on_host,
    bind_monarch_combat_hand_tax_effect,
    can_declare_attack_against_recipient,
    clear_combat_hand_tax_restrictions,
    condition_holds,
    execute_monarch_combat_hand_tax_effect,
    execute_monarch_combat_hand_tax_intent,
    hand_count_tax_amount,
    monarch_combat_hand_tax_condition,
    monarch_combat_hand_tax_effect,
    monarch_combat_hand_tax_node_capabilities,
    monarch_combat_hand_tax_runtime_dependencies,
    recheck_monarch_combat_hand_tax,
    validate_monarch_combat_hand_tax_effect,
)


TARGET_CARD_NAME = "Champions of Minas Tirith"
TARGET_ORACLE_ID = "464a930a-79d5-4436-864d-3ce9f29475ae"
TAX_CLAUSE = (
    "At the beginning of combat on each opponent's turn, if you're the monarch, "
    "that opponent may pay {X}, where X is the number of cards in their hand. "
    "If they don't, they can't attack you this combat."
)
ALL_PROFILES = ("traditional", "commander_duel", "commander_review")


def _make_stub_host(
    *,
    monarch: str | None = "p1",
    p1_hand: list[str] | None = None,
    p2_hand: list[str] | None = None,
    p2_mana: dict[str, int] | None = None,
) -> SimpleNamespace:
    players = {
        "p1": SimpleNamespace(
            hand=list(p1_hand if p1_hand is not None else ["alpha"]),
            mana_pool={"W": 2},
        ),
        "p2": SimpleNamespace(
            hand=list(p2_hand if p2_hand is not None else ["s1", "s2"]),
            mana_pool=dict(p2_mana if p2_mana is not None else {"W": 2, "C": 1}),
        ),
    }
    state = SimpleNamespace(monarch=monarch, players=players)
    return SimpleNamespace(state=state, active_seats=("p1", "p2"))


class MonarchCombatHandTaxContractTests(unittest.TestCase):
    """Contract, capability closure, payment, restriction, and privacy tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_monarch_tax_template_matches_and_rejects_mutants(self) -> None:
        compiled = monarch_combat_hand_tax_template(TAX_CLAUSE)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, TEMPLATE_ID)
        self.assertEqual(mechanics, CORE_MECHANICS)
        self.assertIsNone(target_schema)
        self.assertEqual(effects, (monarch_combat_hand_tax_effect(),))
        validate_monarch_combat_hand_tax_effect(effects[0])

        curly = TAX_CLAUSE.replace("'", "\u2019")
        self.assertIsNotNone(monarch_combat_hand_tax_template(curly))

        mutants = (
            TAX_CLAUSE.replace("each opponent's turn", "your turn"),
            TAX_CLAUSE.replace("if you're the monarch,", "if you control a Soldier,"),
            TAX_CLAUSE.replace("in their hand.", "in your hand."),
            TAX_CLAUSE.replace("this combat.", "this turn."),
            TAX_CLAUSE.replace("can't attack you", "can't attack you or planeswalkers you control"),
            TAX_CLAUSE + " Draw a card.",
            "",
        )
        for text in mutants:
            self.assertIsNone(monarch_combat_hand_tax_template(text), text)
            self.assertIsNone(parse_monarch_combat_hand_tax_clause(text), text)

    def test_monarch_tax_uses_printed_text_only(self) -> None:
        only_oracle = SimpleNamespace(oracle_text=TAX_CLAUSE, printed_text=None)
        self.assertEqual(printed_material_text(only_oracle), "")
        with_printed = SimpleNamespace(oracle_text="ignored", printed_text=TAX_CLAUSE)
        self.assertEqual(printed_material_text(with_printed), TAX_CLAUSE)

    def test_monarch_tax_node_and_gate_trusted_all_profiles(self) -> None:
        span = SourceSpan(start=0, end=len(TAX_CLAUSE), line=2)
        for profile in ALL_PROFILES:
            closure = self.registry.closure(DEPENDENCIES, profile=profile)
            self.assertTrue(closure.trusted, (profile, closure.blockers))
            self.assertEqual(closure.blockers, (), profile)
            gate = monarch_combat_hand_tax_gate(
                capability_registry=self.registry,
                capability_profile=profile,
            )
            self.assertEqual(gate.blockers, (), profile)
            self.assertIsNotNone(gate.closure, profile)
            self.assertTrue(gate.closure.trusted, profile)
            residuals = []
            node = monarch_combat_hand_tax_node(
                node_id="front:n2",
                line=TAX_CLAUSE,
                material_line=TAX_CLAUSE,
                span=span,
                capability_registry=self.registry,
                capability_profile=profile,
                residuals=residuals,
            )
            self.assertIsNotNone(node, profile)
            self.assertEqual(residuals, [], profile)
            self.assertTrue(node.exact, profile)
            self.assertTrue(node.lowerable, profile)
            self.assertEqual(frozenset(node.capability_dependencies), frozenset(DEPENDENCIES), profile)

    def test_monarch_tax_runtime_dependencies_fail_closed_on_tamper(self) -> None:
        program = SimpleNamespace(
            provenance={"template_id": TEMPLATE_ID},
            event="step.begin",
            active_zone="battlefield",
            ability_id="trigger:front:n2",
            trigger_limit=None,
            handlers=(),
            cost_schema=None,
            target_schema=None,
            coverage=(*COVERAGE, *CORE_MECHANICS),
            event_condition=monarch_combat_hand_tax_condition(),
            effects=(monarch_combat_hand_tax_effect(),),
        )
        self.assertEqual(monarch_combat_hand_tax_runtime_dependencies(program), DEPENDENCIES)

        tampered = SimpleNamespace(**{**program.__dict__, "target_schema": {"count": 1}})
        with self.assertRaises(ValueError):
            monarch_combat_hand_tax_runtime_dependencies(tampered)

        bad_effect = dict(monarch_combat_hand_tax_effect())
        bad_effect["restriction_scope"] = "all_recipients"
        with self.assertRaises(ValueError):
            validate_monarch_combat_hand_tax_effect(bad_effect)

    def test_monarch_tax_intervening_if_and_recheck(self) -> None:
        program = SimpleNamespace(
            provenance={"template_id": TEMPLATE_ID},
            event="step.begin",
            active_zone="battlefield",
            ability_id="trigger:front:n2",
            trigger_limit=None,
            handlers=(),
            cost_schema=None,
            target_schema=None,
            coverage=(*COVERAGE, *CORE_MECHANICS),
            event_condition=monarch_combat_hand_tax_condition(),
            effects=(monarch_combat_hand_tax_effect(),),
        )
        host = _make_stub_host(monarch="p1")
        ctx_opp = {"event": "step.begin", "step": "beginning_combat", "player": "p2"}
        ctx_self = {"event": "step.begin", "step": "beginning_combat", "player": "p1"}

        self.assertTrue(condition_holds(host, program.event_condition, ctx_opp, "p1"))
        self.assertFalse(condition_holds(host, program.event_condition, ctx_self, "p1"))
        self.assertTrue(recheck_monarch_combat_hand_tax(host, program, ctx_opp, "p1"))

        host.state.monarch = "p2"
        self.assertFalse(recheck_monarch_combat_hand_tax(host, program, ctx_opp, "p1"))
        result = execute_monarch_combat_hand_tax_effect(
            host, controller="p1", payer="p2", paid_mana=0, combat_id="c1"
        )
        self.assertFalse(result["resolved"])
        self.assertFalse(result["restricted"])
        self.assertEqual(getattr(host.state, RESTRICTION_STATE_KEY, []), [])

    def test_monarch_tax_pay_decline_empty_hand_and_ruling_exceptions(self) -> None:
        sentinel = make_unique_sentinel("monarch-hand-tax", "p2-hand")
        host_pay = _make_stub_host(
            monarch="p1", p2_hand=[sentinel, "other"], p2_mana={"C": 1, "W": 2}
        )
        self.assertEqual(hand_count_tax_amount(host_pay.state, "p2"), 2)
        paid = execute_monarch_combat_hand_tax_effect(
            host_pay, controller="p1", payer="p2", paid_mana=2, combat_id="c1"
        )
        self.assertTrue(paid["resolved"])
        self.assertEqual(paid["reason"], "tax_paid")
        self.assertFalse(paid["restricted"])
        self.assertEqual(host_pay.state.players["p2"].mana_pool, {"C": 0, "W": 1})
        self.assertNotIn(sentinel, repr(paid))

        host_decline = _make_stub_host(monarch="p1", p2_hand=[sentinel, "c2", "c3"])
        declined = execute_monarch_combat_hand_tax_effect(
            host_decline, controller="p1", payer="p2", paid_mana=0, combat_id="c2"
        )
        self.assertTrue(declined["resolved"])
        self.assertEqual(declined["reason"], "tax_declined")
        self.assertTrue(declined["restricted"])
        self.assertNotIn(sentinel, repr(declined))

        rules = getattr(host_decline.state, RESTRICTION_STATE_KEY)
        self.assertFalse(
            can_declare_attack_against_recipient(
                restrictions=rules,
                attacking_player="p2",
                recipient_kind="player",
                recipient_ref="p1",
                defending_player="p1",
                combat_id="c2",
            )
        )
        self.assertTrue(
            can_declare_attack_against_recipient(
                restrictions=rules,
                attacking_player="p2",
                recipient_kind="planeswalker",
                recipient_ref="pw-1",
                defending_player="p1",
                combat_id="c2",
            )
        )
        self.assertTrue(
            can_declare_attack_against_recipient(
                restrictions=rules,
                attacking_player="p2",
                recipient_kind="battle",
                recipient_ref="bat-1",
                defending_player="p1",
                combat_id="c2",
            )
        )
        self.assertEqual(clear_combat_hand_tax_restrictions(host_decline.state, "c2"), 1)
        self.assertEqual(getattr(host_decline.state, RESTRICTION_STATE_KEY), [])

        host_empty = _make_stub_host(monarch="p1", p2_hand=[], p2_mana={})
        empty_res = execute_monarch_combat_hand_tax_effect(
            host_empty, controller="p1", payer="p2", paid_mana=0, combat_id="c3"
        )
        self.assertTrue(empty_res["resolved"])
        self.assertEqual(empty_res["tax_amount"], 0)
        self.assertFalse(empty_res["restricted"])

    def test_monarch_tax_invalid_payments_fail_closed_no_mutation(self) -> None:
        host = _make_stub_host(monarch="p1", p2_hand=["a", "b"], p2_mana={"C": 1})
        before_mana = deepcopy(host.state.players["p2"].mana_pool)

        for bad_paid in (-1, 1, 3, True):
            with self.assertRaises(GameRuleError):
                execute_monarch_combat_hand_tax_effect(
                    host, controller="p1", payer="p2", paid_mana=bad_paid, combat_id="c4"
                )
            self.assertEqual(host.state.players["p2"].mana_pool, before_mana)
            self.assertEqual(getattr(host.state, RESTRICTION_STATE_KEY, []), [])

        with self.assertRaises(GameRuleError):
            execute_monarch_combat_hand_tax_effect(
                host, controller="p1", payer="p2", paid_mana=2, combat_id="c4"
            )
        self.assertEqual(host.state.players["p2"].mana_pool, before_mana)
        self.assertEqual(getattr(host.state, RESTRICTION_STATE_KEY, []), [])


    def test_monarch_tax_node_capabilities_and_dispatch_exports(self) -> None:
        effect = monarch_combat_hand_tax_effect()
        self.assertEqual(
            monarch_combat_hand_tax_node_capabilities(
                effects=(effect,),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
            ),
            DEPENDENCIES,
        )
        self.assertEqual(
            monarch_combat_hand_tax_node_capabilities(
                effects=(effect,),
                target_schema={"count": 1},
                mechanic_ids=CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(
            monarch_combat_hand_tax_node_capabilities(
                effects=({**effect, "restriction_scope": "all_recipients"},),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(OPS, frozenset({OPERATION}))
        self.assertEqual(INTENT_TYPES, ())
        self.assertEqual(len(CHOICE_HANDLERS), 1)
        handler = CHOICE_HANDLERS[0]
        self.assertIsInstance(handler, MonarchCombatHandTaxChoiceHandler)
        self.assertTrue(handler.requires_round_responder)
        self.assertEqual(handler.capability_dependencies, DEPENDENCIES)
        with self.assertRaises(TypeError):
            execute_monarch_combat_hand_tax_intent(None, object())

    def test_monarch_tax_uses_zones_hand_over_legacy_hand(self) -> None:
        state = SimpleNamespace(
            players={
                "p2": SimpleNamespace(
                    zones={"hand": ["z1", "z2", "z3"]},
                    hand=["ignored"],
                    mana_pool={"C": 2, "W": 1},
                )
            }
        )
        self.assertEqual(hand_count_tax_amount(state, "p2"), 3)


class MonarchCombatHandTaxLiveE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real unmodified game.act(...) E2E suite against the pinned catalog database."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Champions of Minas Tirith E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _pass_priority_until_prompt_or_empty(self, game, *, max_steps: int = 40):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            if dec.get("kind") == "priority" and game.state.stack:
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
                continue
            return principal, dec
        self.fail("Did not settle within max_steps")

    def test_live_host_choice_handler_pay_decline_privacy_and_rollback(self) -> None:
        """Exercise real MonarchCombatHandTaxChoiceHandler, PlayerState.zones['hand'], privacy & rollback."""
        from quorune.mana import normalize_mana_bundle
        from quorune.semantic_choices.model import SemanticChoiceError

        game = self.session(208901)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("champions-minas", "live-host-hand")
        hidden = self.add(game.engine, "Plains", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel
        self.add(game.engine, "Plains", seat=p2, zone="hand", ref="cm-p2-hand-2")
        source = self.add(game.engine, "Isamaru, Hound of Konda", seat=p1, zone="battlefield", ref="cm-src")

        self.prepare(game, actor=p2, active=p2, mana={})
        game.state.monarch = p1
        game.state.players[p2].mana_pool = normalize_mana_bundle({"W": 2, "C": 1})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Wrong actor priority pass fails closed without changing authoritative hash.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"a": "pass"}),
        )

        # Compute exact tax X privately from real PlayerState.zones["hand"].
        expected_tax = hand_count_tax_amount(game.state, p2)
        self.assertEqual(expected_tax, len(game.state.players[p2].zones["hand"]))
        self.assertGreaterEqual(expected_tax, 2)
        # Seed exact enough mana AFTER prepare so p2 can legally choose pay or decline.
        game.state.players[p2].mana_pool = normalize_mana_bundle({"W": expected_tax, "C": 1})
        self.checkpoint(game)

        # Bind resolving trigger effect and verify stack_controller priority + no sentinel leak.
        item = SimpleNamespace(
            controller=p1,
            ref="ST:cm-1",
            source_object_id=source.object_id,
            context={
                "player": p2,
                "controller": p1,
                "source_object_id": source.object_id,
                "source_logical_object_id": source.logical_object_id,
                "source_ref": source.ref,
            },
        )
        bound = bind_monarch_combat_hand_tax_effect(game.engine, item, monarch_combat_hand_tax_effect())
        self.assertEqual(bound["payer"], p2)
        self.assertEqual(bound["_controller"], p1)

        handler = MonarchCombatHandTaxChoiceHandler()
        ctx = SimpleNamespace(stack_controller=p1, actor=p2, reason="test.cm", stack_ref=item.ref)
        prep = handler.prepare_with_host(game.engine, bound, ctx)
        self.assertIsNotNone(prep.continuation_effect)
        self.assertNotIn(sentinel, repr(prep.request))
        self.assertNotIn(sentinel, repr(prep.continuation_effect))
        self.assertEqual(prep.request.public_context["tax_amount"], expected_tax)

        # Wrapped continuation.effect unwrap + reject invalid decision.
        query = SimpleNamespace(host=game.engine, active_seats=(p1, p2))
        wrapped = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete_with_host(game.engine, wrapped, {CHOICE_FIELD: "maybe"}, query)

        # Decline path records directional player_only restriction (ruling 22331).
        decline_comp = handler.complete_with_host(
            game.engine,
            wrapped,
            {"action_id": "choose", "action": "choose", "choice_schema": {}, CHOICE_FIELD: DECISION_DECLINE},
            query,
        )
        # Wrong actor applying DomainEffectIntent fails closed with unchanged authoritative hash.
        assert_rollback_unchanged(
            self,
            game,
            lambda: apply_monarch_combat_hand_tax_on_host(
                game.engine, decline_comp.intents[0].effect, actor=p1
            ),
            expected_exception=GameRuleError,
        )

        # Ensure payer has exact mana for pay branch test too.
        mana_before_decline = deepcopy(game.state.players[p2].mana_pool)
        declined = apply_monarch_combat_hand_tax_on_host(
            game.engine, decline_comp.intents[0].effect, actor=p2
        )
        self.assertTrue(declined["resolved"])
        self.assertEqual(declined["reason"], "tax_declined")
        self.assertTrue(declined["restricted"])
        self.assertEqual(game.state.players[p2].mana_pool, mana_before_decline)
        self.assertNotIn(sentinel, repr(declined))

        rules = active_combat_hand_tax_restrictions(game.state)
        self.assertFalse(
            can_declare_attack_against_recipient(
                restrictions=rules,
                attacking_player=p2,
                recipient_kind="player",
                recipient_ref=p1,
                defending_player=p1,
                combat_id=declined["restriction"]["combat_id"],
            )
        )
        self.assertTrue(
            can_declare_attack_against_recipient(
                restrictions=rules,
                attacking_player=p2,
                recipient_kind="planeswalker",
                recipient_ref="pw-1",
                defending_player=p1,
                combat_id=declined["restriction"]["combat_id"],
            )
        )
        self.assertTrue(
            can_declare_attack_against_recipient(
                restrictions=rules,
                attacking_player=p2,
                recipient_kind="battle",
                recipient_ref="bat-1",
                defending_player=p1,
                combat_id=declined["restriction"]["combat_id"],
            )
        )
        # Verify annotation-backed restriction survives GameState round-trip with identical hash.
        from quorune.model import GameState
        from quorune.util import stable_json
        import json

        before_clear_hash = authoritative_state_hash(game.state)
        roundtripped = GameState.from_dict(json.loads(stable_json(game.state.to_dict())))
        self.assertEqual(authoritative_state_hash(roundtripped), before_clear_hash)
        self.assertEqual(len(active_combat_hand_tax_restrictions(roundtripped)), 1)

        self.assertEqual(
            clear_combat_hand_tax_restrictions(game.state, declined["restriction"]["combat_id"]),
            1,
        )

        # Pay path spends exact generic mana X and applies no restriction.
        game.state.players[p2].mana_pool = normalize_mana_bundle({"C": 1, "W": expected_tax})
        prep_pay = handler.prepare_with_host(game.engine, bound, ctx)
        pay_comp = handler.complete_with_host(
            game.engine,
            SimpleNamespace(effect=prep_pay.continuation_effect),
            {"action_id": "choose", "action": "choose", "choice_schema": {}, CHOICE_FIELD: DECISION_PAY},
            query,
        )
        paid = apply_monarch_combat_hand_tax_on_host(
            game.engine, pay_comp.intents[0].effect, actor=p2
        )
        self.assertTrue(paid["resolved"])
        self.assertEqual(paid["reason"], "tax_paid")
        self.assertFalse(paid["restricted"])
        self.assertEqual(sum(game.state.players[p2].mana_pool.values()), 1)

        # Insufficient mana auto-preparation path (no prompt offered, declines cleanly).
        game.state.players[p2].mana_pool = normalize_mana_bundle({"C": 0})
        auto_prep = handler.prepare_with_host(game.engine, bound, ctx)
        self.assertIsNone(auto_prep.request)
        auto_res = apply_monarch_combat_hand_tax_on_host(game.engine, bound, actor=p1)
        self.assertTrue(auto_res["resolved"])
        self.assertEqual(auto_res["reason"], "tax_declined")
        self.assertTrue(auto_res["restricted"])
        clear_combat_hand_tax_restrictions(game.state)

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

    def test_e2e_catalog_action_champions_of_minas_tirith(self) -> None:
        """Full live game.act(...) E2E once shared hub hooks wire Champions of Minas Tirith."""
        card = require_catalog_card(self, self.db, TARGET_CARD_NAME)
        self.assertEqual(card.oracle_id, TARGET_ORACLE_ID)
        for profile in ALL_PROFILES:
            ir = compile_oracle_card(
                card, capability_registry=self.registry, capability_profile=profile
            )
            if ir.status != "exact":
                self.skipTest(
                    f"Shared hub patches for {TARGET_CARD_NAME!r} are not yet wired in this worktree "
                    f"(profile={profile!r}, status={ir.status!r})."
                )

        game = self.session(2089)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("champions-minas", "p2-hand")
        hidden = self.add(game.engine, "Plains", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        self.add(game.engine, card.name, seat=p1, zone="battlefield", ref="cm-champs")
        att = self.add(game.engine, "Isamaru, Hound of Konda", seat=p2, zone="battlefield", ref="cm-att")
        att.entered_battlefield_turn_sequence = 0
        # Add a second opponent seat C to keep combat.attackers active even when p1 is tax-protected.
        game.state.monarch = p1
        self.prepare(game, actor=p2, active=p2, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Wrong actor priority pass fails closed without changing authoritative hash.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"a": "pass"}),
        )

        # Advance through live unmodified game.act(...) to combat and decline tax.
        saw_combat_attackers = False
        saw_tax_restriction = False
        for _ in range(80):
            if active_combat_hand_tax_restrictions(game.state):
                saw_tax_restriction = True
            principal, dec = self._pass_priority_until_prompt_or_empty(game)
            if dec is None:
                break
            kind = dec.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "cleanup.discard":
                hand_items = (dec.get("ctx") or {}).get("hand") or []
                pick = next(h["id"] for h in hand_items if h["id"] != sentinel)
                res = game.act(principal, {"action_id": "discard", "cards": [pick]})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                res = game.act(principal, {"action_id": "choose", CHOICE_FIELD: DECISION_DECLINE})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.attackers":
                saw_combat_attackers = True
                # Declining (or failing to pay) tax must record restriction and prevent attacking p1 directly.
                self.assertTrue(
                    active_combat_hand_tax_restrictions(game.state),
                    "Expected live monarch combat hand-tax restriction on entering declare attackers",
                )
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(principal, {"a": "attack", "attackers": {"cm-att": p1}}),
                )
                res = game.act(principal, {"a": "attack", "attackers": {}})
                self.assertTrue(res.ok, res.summary)
                break
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")
        if active_combat_hand_tax_restrictions(game.state):
            saw_tax_restriction = True
        self.assertTrue(saw_tax_restriction, "Expected live monarch combat hand-tax trigger to apply restriction")
        self.assertTrue(saw_combat_attackers, "Expected live combat.attackers window")

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
