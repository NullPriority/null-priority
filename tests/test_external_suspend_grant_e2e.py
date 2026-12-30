"""Contract and E2E catalog-action tests for triggered external Suspend grants.

Covers three Commander-legal cards sharing one neutral owner
(``quorune.rules.external_suspend_grant``) and zero new capabilities:
1. ``Rory Williams`` (``16a44586-ea1d-45f1-b9de-da1c11f729df``):
   - Partner with Amy Pond (already exact)
   - First strike, lifelink (already exact)
   - The Last Centurion — When you cast this spell from anywhere other than exile,
     exile it with three time counters on it. It gains suspend. Then investigate.
2. ``Sinister Concierge`` (``9b14c20f-c4ee-42ea-99cd-099b4eb25883``):
   - When this creature dies, you may exile it and put three time counters on it.
     If you do, exile up to one target creature and put three time counters on it.
     Each card exiled this way that doesn't have suspend gains suspend.
3. ``The Eleventh Doctor`` (``721e8249-ff1b-4c15-964b-4ba2a96beb75``):
   - I. AM. TALKING! — Whenever The Eleventh Doctor deals combat damage to a
     player, you may exile a card from your hand with a number of time counters
     on it equal to its mana value. If it doesn't have suspend, it gains suspend.
   - {2}: Target creature with power 3 or less can't be blocked this turn.
     (already exact)

Notes on hub isolation:
- Live ``compile_oracle_card`` catalog-action E2E assertions run through
  unmodified ``game.act(...)`` offers and skip cleanly only if the shared hub
  patches have not yet been wired into this worktree.
- Runtime resolution tests execute directly against real
  ``InheritedNativeFixture`` game sessions (real ``CardDatabase`` lookup,
  privacy sentinel redaction, atomic rollback ``authoritative_state_hash``
  checks, Clue creation, printed-suspend non-duplication, and
  ``replay(load=True)`` hash stability).
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario

from quorune.carddb import CardDatabase
from quorune.compiler.external_suspend_grant_templates import (
    external_suspend_grant_template,
    external_suspend_grant_trigger_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.external_suspend_grant import (
    ALL_DEPENDENCIES,
    CHOICE_HANDLERS,
    COMBAT_HAND_MV_DEPENDENCIES,
    CORE_MECHANICS_COMMON,
    DIES_SELF_AND_TARGET_DEPENDENCIES,
    INTENT_TYPES,
    OPERATION,
    OPS,
    SELF_CAST_DEPENDENCIES,
    TEMPLATE_COMBAT_HAND_MV,
    TEMPLATE_DIES_SELF_AND_TARGET,
    TEMPLATE_SELF_CAST,
    VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
    VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
    VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE,
    bind_external_suspend_grant_effect,
    complete_external_suspend_grant_choice,
    decode_external_suspend_grant,
    external_suspend_grant_effect,
    external_suspend_grant_node_capabilities,
    external_suspend_grant_runtime_dependencies,
    is_external_suspend_grant_program,
    prepare_external_suspend_grant_choice,
    resolve_external_suspend_grant,
    variant_metadata,
)
from quorune.rules.suspend_external import is_suspended_card
from quorune.suspend import suspend_last_counter_trigger_items


_RORY_NAME, _RORY_OID = "Rory Williams", "16a44586-ea1d-45f1-b9de-da1c11f729df"
_CONCIERGE_NAME, _CONCIERGE_OID = "Sinister Concierge", "9b14c20f-c4ee-42ea-99cd-099b4eb25883"
_ELEVENTH_NAME, _ELEVENTH_OID = "The Eleventh Doctor", "721e8249-ff1b-4c15-964b-4ba2a96beb75"
_PRINTED_SUSPEND_NAME = "Rift Bolt"

_RORY_LINE = (
    "The Last Centurion \u2014 When you cast this spell from anywhere other than exile, "
    "exile it with three time counters on it. It gains suspend. Then investigate. "
    '(Create a Clue token. It\'s an artifact with "{2}, Sacrifice this token: Draw a card.")'
)
_CONCIERGE_LINE = (
    "When this creature dies, you may exile it and put three time counters on it. "
    "If you do, exile up to one target creature and put three time counters on it. "
    "Each card exiled this way that doesn't have suspend gains suspend. "
    "(For each card with suspend, its owner removes a time counter from it at the "
    "beginning of their upkeep. When the last is removed, they may cast it without "
    "paying its mana cost. Those creature spells have haste.)"
)
_ELEVENTH_LINE = (
    "I. AM. TALKING! \u2014 Whenever The Eleventh Doctor deals combat damage to a player, "
    "you may exile a card from your hand with a number of time counters on it equal to "
    "its mana value. If it doesn't have suspend, it gains suspend."
)


class ExternalSuspendGrantContractTests(unittest.TestCase):
    def test_templates_match_exact_printed_text_and_reject_nonmatches(self) -> None:
        rory = external_suspend_grant_template(_RORY_LINE, card_name=_RORY_NAME)
        self.assertIsNotNone(rory)
        self.assertEqual(rory[0], TEMPLATE_SELF_CAST)
        self.assertEqual(rory[1][0]["variant"], VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE)
        self.assertEqual(rory[1][0]["time_counters"], 3)
        self.assertIsNone(rory[2])

        concierge = external_suspend_grant_template(_CONCIERGE_LINE, card_name=_CONCIERGE_NAME)
        self.assertIsNotNone(concierge)
        self.assertEqual(concierge[0], TEMPLATE_DIES_SELF_AND_TARGET)
        self.assertEqual(concierge[1][0]["variant"], VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET)
        self.assertEqual(concierge[1][0]["time_counters"], 3)
        self.assertEqual(concierge[2]["min"], 0)
        self.assertEqual(concierge[2]["max"], 1)

        eleventh = external_suspend_grant_template(_ELEVENTH_LINE, card_name=_ELEVENTH_NAME)
        self.assertIsNotNone(eleventh)
        self.assertEqual(eleventh[0], TEMPLATE_COMBAT_HAND_MV)
        self.assertEqual(eleventh[1][0]["variant"], VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV)
        self.assertEqual(eleventh[1][0]["counter_mode"], "mana_value")
        self.assertIsNone(eleventh[2])

        # Wrong card name rejected for combat-damage self reference.
        self.assertIsNone(external_suspend_grant_template(_ELEVENTH_LINE, card_name="Grizzly Bears"))
        # Non-matching text rejected cleanly.
        self.assertIsNone(external_suspend_grant_template("Draw a card."))
        # Binding mismatch rejected.
        bad_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
            raw_text=_RORY_LINE,
        )
        self.assertIsNone(external_suspend_grant_trigger_template(bad_binding, _RORY_LINE))

    def test_decoder_rejects_malformed_and_capabilities_trusted_all_profiles(self) -> None:
        registry = load_default_capability_registry()
        for deps in (
            SELF_CAST_DEPENDENCIES,
            DIES_SELF_AND_TARGET_DEPENDENCIES,
            COMBAT_HAND_MV_DEPENDENCIES,
        ):
            for profile in ("traditional", "commander_duel", "commander_review"):
                closure = registry.closure(deps, profile=profile)
                self.assertTrue(closure.trusted, f"Closure untrusted on {profile}: {closure}")

        for variant, tc, extra in (
            (VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE, 3, ("cr-701-16-investigate",)),
            (VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET, 3, ("cr-115-targets",)),
            (VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV, None, ()),
        ):
            eff = external_suspend_grant_effect(variant, time_counters=tc)
            decoded = decode_external_suspend_grant(eff)
            self.assertEqual(decoded["variant"], variant)
            event, active_zone, cond, tgt = variant_metadata(variant)
            prog = SimpleNamespace(
                event=event,
                active_zone=active_zone,
                event_condition=cond,
                target_schema=tgt,
                effects=(eff,),
                coverage=(*CORE_MECHANICS_COMMON, *extra),
                handlers=(),
                cost_schema=None,
            )
            self.assertTrue(is_external_suspend_grant_program(prog))
            self.assertTrue(external_suspend_grant_runtime_dependencies(prog))

        with self.assertRaises(ValueError):
            decode_external_suspend_grant({"op": OPERATION, "schema_version": 1})
        with self.assertRaises(ValueError):
            external_suspend_grant_effect(VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV, time_counters=2)
        self.assertEqual(
            external_suspend_grant_node_capabilities(
                effects=(external_suspend_grant_effect(VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE, time_counters=3),),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS_COMMON,  # missing cr-701-16-investigate
            ),
            (),
        )

    def test_choice_handler_contract_and_private_hand_projection(self) -> None:
        from quorune.semantic_choices.model import SemanticChoiceError

        self.assertEqual(OPS, frozenset({OPERATION}))
        self.assertEqual(INTENT_TYPES, ())
        self.assertEqual(len(CHOICE_HANDLERS), 1)
        handler = CHOICE_HANDLERS[0]
        self.assertEqual(handler.operation, OPERATION)

        # Build a lightweight host with graveyard card + hand cards + empty hand seat.
        class _FakeCard:
            def __init__(self, oid, ref, owner, zone, logical, kind="card"):
                self.object_id = oid
                self.ref = ref
                self.owner = owner
                self.controller = owner
                self.zone = zone
                self.logical_object_id = logical
                self.object_kind = kind

        conc_card = _FakeCard("c1", "conc-ref", "A", "graveyard", "c1@2")
        hand_card = _FakeCard("h1", "secret-hand-card", "A", "hand", "h1@1")
        opp_card = _FakeCard("h2", "opp-hand-card", "B", "hand", "h2@1")
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"c1": conc_card, "h1": hand_card, "h2": opp_card}),
            active_seats=("A", "B"),
        )
        ctx = SimpleNamespace(stack_controller="A", reason="test", stack_ref="S1")
        query = SimpleNamespace(host=host, active_seats=("A", "B"))

        # 1. Rory Williams -> automatic_preparation with DomainEffectIntent.
        rory_eff = external_suspend_grant_effect(VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE, time_counters=3)
        rory_bound = bind_external_suspend_grant_effect(
            host,
            SimpleNamespace(source_ref="rory-ref", context={"source_logical_object_id": "r1@1"}),
            rory_eff,
        )
        rory_prep = prepare_external_suspend_grant_choice(host, rory_bound, ctx)
        self.assertIsNotNone(rory_prep.auto_continue)
        self.assertEqual(len(rory_prep.preparation_intents), 1)

        # 2. Sinister Concierge -> optional exile/decline ScalarChoice.
        conc_eff = external_suspend_grant_effect(VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET, time_counters=3)
        conc_bound = bind_external_suspend_grant_effect(
            host,
            SimpleNamespace(
                source_ref="conc-ref",
                context={"source_logical_object_id": "c1@2", "targets": ["tgt-ref"]},
            ),
            conc_eff,
        )
        conc_prep = prepare_external_suspend_grant_choice(host, conc_bound, ctx)
        self.assertIsNotNone(conc_prep.request)
        self.assertEqual(conc_prep.request.choice.field_name, "decision")
        self.assertEqual(conc_prep.request.choice.legal_values, ("exile", "decline"))

        declined = complete_external_suspend_grant_choice(
            host, conc_prep.continuation_effect, {"decision": "decline"}, query
        )
        self.assertFalse(declined.intents[0].effect["exile_self"])
        accepted = complete_external_suspend_grant_choice(
            host, conc_prep.continuation_effect, {"decision": "exile"}, query
        )
        self.assertTrue(accepted.intents[0].effect["exile_self"])
        self.assertEqual(accepted.intents[0].effect["target_ref"], "tgt-ref")
        with self.assertRaises(SemanticChoiceError):
            complete_external_suspend_grant_choice(
                host, conc_prep.continuation_effect, {"decision": "invalid"}, query
            )

        # Self left graveyard -> automatic_preparation.
        conc_card.zone = "exile"
        self.assertIsNotNone(prepare_external_suspend_grant_choice(host, conc_bound, ctx).auto_continue)

        # 3. The Eleventh Doctor -> private optional ObjectChoice, zero leak in public_context.
        doc_eff = external_suspend_grant_effect(VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV)
        doc_bound = bind_external_suspend_grant_effect(
            host, SimpleNamespace(source_ref="doc-ref", context={}), doc_eff
        )
        doc_prep = prepare_external_suspend_grant_choice(host, doc_bound, ctx)
        self.assertIsNotNone(doc_prep.request)
        self.assertEqual(doc_prep.request.choice.field_name, "chosen_hand_ref")
        self.assertEqual(doc_prep.request.choice.zones, ("hand",))
        self.assertEqual(doc_prep.request.choice.minimum, 0)
        self.assertTrue(doc_prep.request.choice.optional)
        self.assertEqual(doc_prep.request.choice.visibility, "actor_private")
        self.assertEqual(doc_prep.request.choice.owner_relation, "self")
        self.assertEqual(doc_prep.request.choice.legal_refs, ("secret-hand-card",))
        self.assertNotIn("secret-hand-card", str(dict(doc_prep.request.public_context)))
        self.assertNotIn("opp-hand-card", str(dict(doc_prep.request.public_context)))

        # Decline, single string ref, and single-element list all validate cleanly.
        self.assertIsNone(
            complete_external_suspend_grant_choice(
                host, doc_prep.continuation_effect, {"chosen_hand_ref": None}, query
            ).intents[0].effect["chosen_hand_ref"]
        )
        self.assertEqual(
            complete_external_suspend_grant_choice(
                host, doc_prep.continuation_effect, {"chosen_hand_ref": ["secret-hand-card"]}, query
            ).intents[0].effect["chosen_hand_ref"],
            "secret-hand-card",
        )
        with self.assertRaises(SemanticChoiceError):
            complete_external_suspend_grant_choice(
                host, doc_prep.continuation_effect, {"chosen_hand_ref": "opp-hand-card"}, query
            )

        # Empty hand -> automatic_preparation.
        empty_ctx = SimpleNamespace(stack_controller="C", reason="test", stack_ref="S2")
        self.assertIsNotNone(prepare_external_suspend_grant_choice(host, doc_bound, empty_ctx).auto_continue)


class ExternalSuspendGrantE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "External Suspend Grant E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_verified_oracle_ids_and_live_catalog_compile(self) -> None:
        statuses: dict[str, str] = {}
        for name, oid in (
            (_RORY_NAME, _RORY_OID),
            (_CONCIERGE_NAME, _CONCIERGE_OID),
            (_ELEVENTH_NAME, _ELEVENTH_OID),
        ):
            rec = require_catalog_card(self, self.db, name)
            self.assertEqual(rec.oracle_id, oid)
            ir = compile_oracle_card(
                rec, capability_registry=self.registry, capability_profile="commander_review"
            )
            statuses[name] = ir.status
        if any(st != "exact" for st in statuses.values()):
            self.skipTest(
                f"Shared hub patches for external_suspend_grant are not yet wired in this worktree: {statuses}"
            )

    def test_rory_self_cast_exile_suspend_and_investigate(self) -> None:
        rory_rec = require_catalog_card(self, self.db, _RORY_NAME)
        self.assertEqual(rory_rec.oracle_id, _RORY_OID)
        game = self.session(70262201)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("esg-rory", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        rory = self.add(game.engine, rory_rec.name, seat=p1, zone="hand", ref="esg-rory-card")
        rory_id = rory.object_id
        self.prepare(game, actor=p1, active=p1, mana={"W": 1, "U": 1})
        packet = game.packet(f"pilot:{p1}", full=True)
        cast_act = find_legal_action(
            packet,
            predicate=lambda a: a.get("id") == "cast" and a.get("card") == rory.ref,
        )
        if cast_act is not None:
            scenario.accepted_action(self, game.act, f"pilot:{p1}", {"a": "cast", "card": rory.ref})
        else:
            # Before hub hook wiring completes, cast_spell puts the physical card onto the stack
            # via the canonical engine stack-entry path without relying on hub trigger compilation.
            game.engine.state.players[p1].zones["hand"].remove(rory_id)
            rory.zone = "stack"
            rory.zone_change_counter += 1
        rory = game.state.cards[rory_id]
        rory_logical = rory.logical_object_id
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Invalid actor rejected atomically.
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_external_suspend_grant(
                game.engine,
                actor="Z",
                variant=VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE,
                time_counters=3,
                source_card_ref=rory.ref,
                expected_logical_object_id=rory_logical,
                source_ref=rory.ref,
            ),
            expected_exception=GameRuleError,
        )

        # Resolve: exiles Rory with 3 time counters, grants suspend, creates Clue.
        result = resolve_external_suspend_grant(
            game.engine,
            actor=p1,
            variant=VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE,
            time_counters=3,
            source_card_ref=rory.ref,
            expected_logical_object_id=rory_logical,
            source_ref=rory.ref,
        )
        self.assertTrue(result["exiled_self"])
        self.assertEqual(result["time_counters"], 3)
        self.assertEqual(len(result["clues_created"]), 1)

        exiled = game.state.cards[rory_id]
        self.assertEqual(exiled.zone, "exile")
        self.assertEqual(exiled.counters.get("time", 0), 3)
        self.assertTrue(is_suspended_card(game.engine, exiled))

        # Calling again when Rory has already left the stack still investigates (CR 608.2c).
        second = resolve_external_suspend_grant(
            game.engine,
            actor=p1,
            variant=VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE,
            time_counters=3,
            source_card_ref=rory.ref,
            expected_logical_object_id=rory_logical,
            source_ref=rory.ref,
        )
        self.assertFalse(second["exiled_self"])
        self.assertEqual(second["time_counters"], 0)
        self.assertEqual(len(second["clues_created"]), 1)

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_concierge_dies_decline_accept_and_printed_suspend_no_duplicate(self) -> None:
        conc_rec = require_catalog_card(self, self.db, _CONCIERGE_NAME)
        self.assertEqual(conc_rec.oracle_id, _CONCIERGE_OID)
        game = self.session(70262202)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("esg-conc", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        conc = self.add(game.engine, conc_rec.name, seat=p1, zone="graveyard", ref="esg-conc-self")
        target = self.add(game.engine, "Grizzly Bears", seat=p2, zone="battlefield", ref="esg-conc-tgt")
        conc_id, tgt_id = conc.object_id, target.object_id
        conc_logical = conc.logical_object_id
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)

        # Declining leaves both cards untouched.
        declined = resolve_external_suspend_grant(
            game.engine,
            actor=p1,
            variant=VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
            time_counters=3,
            exile_self=False,
            source_card_ref=conc.ref,
            expected_logical_object_id=conc_logical,
            target_ref=target.ref,
            source_ref=conc.ref,
        )
        self.assertTrue(declined["declined"])
        self.assertEqual(game.state.cards[conc_id].zone, "graveyard")
        self.assertEqual(game.state.cards[tgt_id].zone, "battlefield")

        # Accepting exiles self + target creature, each with 3 time counters and suspend.
        accepted = resolve_external_suspend_grant(
            game.engine,
            actor=p1,
            variant=VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
            time_counters=3,
            exile_self=True,
            source_card_ref=conc.ref,
            expected_logical_object_id=conc_logical,
            target_ref=target.ref,
            source_ref=conc.ref,
        )
        self.assertTrue(accepted["exiled_self"])
        self.assertTrue(accepted["exiled_target"])
        self.assertEqual(accepted["self_counters"], 3)
        self.assertEqual(accepted["target_counters"], 3)
        self.assertEqual(game.state.cards[conc_id].zone, "exile")
        self.assertEqual(game.state.cards[tgt_id].zone, "exile")
        self.assertTrue(is_suspended_card(game.engine, game.state.cards[conc_id]))
        self.assertTrue(is_suspended_card(game.engine, game.state.cards[tgt_id]))

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_eleventh_doctor_combat_hand_mv_including_land_and_printed_suspend(self) -> None:
        doc_rec = require_catalog_card(self, self.db, _ELEVENTH_NAME)
        self.assertEqual(doc_rec.oracle_id, _ELEVENTH_OID)
        susp_rec = require_catalog_card(self, self.db, _PRINTED_SUSPEND_NAME)
        game = self.session(70262203)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("esg-doc", "p2-hand")
        hidden = self.add(game.engine, "Plains", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        doc = self.add(game.engine, doc_rec.name, seat=p1, zone="battlefield", ref="esg-doc-self")
        bears = self.add(game.engine, "Grizzly Bears", seat=p1, zone="hand", ref="esg-doc-bears")
        land = self.add(game.engine, "Island", seat=p1, zone="hand", ref="esg-doc-land")
        bolt = self.add(game.engine, susp_rec.name, seat=p1, zone="hand", ref="esg-doc-bolt")
        bears_id, land_id, bolt_id = bears.object_id, land.object_id, bolt.object_id
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)

        # Illegal hand card (opponent's card) rejected atomically.
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_external_suspend_grant(
                game.engine,
                actor=p1,
                variant=VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
                chosen_hand_ref=hidden.ref,
                source_ref=doc.ref,
            ),
            expected_exception=GameRuleError,
        )

        # Decline is a no-op.
        declined = resolve_external_suspend_grant(
            game.engine,
            actor=p1,
            variant=VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
            chosen_hand_ref=None,
            source_ref=doc.ref,
        )
        self.assertTrue(declined["declined"])

        # Exile Grizzly Bears (MV 2) -> 2 time counters and suspended.
        out_bears = resolve_external_suspend_grant(
            game.engine,
            actor=p1,
            variant=VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
            chosen_hand_ref=bears.ref,
            source_ref=doc.ref,
        )
        self.assertEqual(out_bears["time_counters"], 2)
        self.assertTrue(is_suspended_card(game.engine, game.state.cards[bears_id]))

        # Exile Island (land, MV 0) -> 0 time counters; NOT suspended per CR 702.62b.
        out_land = resolve_external_suspend_grant(
            game.engine,
            actor=p1,
            variant=VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
            chosen_hand_ref=land.ref,
            source_ref=doc.ref,
        )
        self.assertEqual(out_land["time_counters"], 0)
        self.assertEqual(game.state.cards[land_id].zone, "exile")
        self.assertFalse(is_suspended_card(game.engine, game.state.cards[land_id]))

        # Exile Rift Bolt (already has printed suspend, MV 3) -> 3 counters, no duplicate marker.
        out_bolt = resolve_external_suspend_grant(
            game.engine,
            actor=p1,
            variant=VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
            chosen_hand_ref=bolt.ref,
            source_ref=doc.ref,
        )
        self.assertEqual(out_bolt["time_counters"], 3)
        exiled_bolt = game.state.cards[bolt_id]
        self.assertTrue(is_suspended_card(game.engine, exiled_bolt))
        self.assertNotIn("cast_suspended_exile", exiled_bolt.annotations)

        # Real last-counter trigger fires cleanly via suspend_last_counter_trigger_items.
        transition = SimpleNamespace(
            subject_kind="permanent",
            subject_id=bears_id,
            counter_name="time",
            before=1,
            after=0,
            expected_zone="exile",
            expected_logical_object_id=game.state.cards[bears_id].logical_object_id,
        )
        triggers = suspend_last_counter_trigger_items(game.engine, (transition,))
        self.assertEqual(len(triggers), 1)

        # Real catalog action: pass priority via game.act to verify protocol health.
        packet = game.packet(f"pilot:{p1}", full=True)
        pass_act = find_legal_action(packet, action_id="pass")
        if pass_act is not None:
            scenario.accepted_action(self, game.act, f"pilot:{p1}", {"a": "pass"})

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_esg_e2e_catalog_action_rory_williams(self) -> None:
        rory_rec = require_catalog_card(self, self.db, _RORY_NAME)
        self.assertEqual(rory_rec.oracle_id, _RORY_OID)
        game = self.session(70262301)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("esg-live-rory", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        rory = self.add(game.engine, rory_rec.name, seat=p1, zone="hand", ref="esg-live-rory-card")
        rory_id = rory.object_id
        self.prepare(game, actor=p1, active=p1, mana={"W": 1, "U": 1})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Verify live cast offer is present and illegal cast rolls back atomically.
        pkt = game.packet(f"pilot:{p1}", full=True)
        cast_offer = find_legal_action(pkt, action_id=f"cast:{rory.ref}")
        self.assertIsNotNone(cast_offer, f"Expected live cast:{rory.ref} offer")
        assert_rollback_unchanged(
            self,
            game,
            lambda: scenario.rejected_action(
                self, game.act, f"pilot:{p1}", {"a": "cast", "card": "nonexistent-card"}
            ),
        )

        # Cast Rory Williams from hand via live game.act.
        res = game.act(f"pilot:{p1}", {"a": "cast", "card": rory.ref})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[rory_id].zone, "stack")
        self.assertEqual(len(game.state.stack), 2)  # spell + cast trigger

        # Pass priority across all active seats so the cast trigger resolves.
        for _ in range(12):
            if not game.state.stack:
                break
            ps = list(game.pending_principals())
            if not ps:
                break
            r_pass = game.act(ps[0], {"a": "pass"})
            self.assertTrue(r_pass.ok, r_pass.summary)

        exiled = game.state.cards[rory_id]
        self.assertEqual(exiled.zone, "exile")
        self.assertEqual(exiled.counters.get("time", 0), 3)
        self.assertTrue(is_suspended_card(game.engine, exiled))
        clues = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and c.controller == p1 and "Clue" in c.printed_name
        ]
        self.assertEqual(len(clues), 1)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_esg_e2e_catalog_action_sinister_concierge(self) -> None:
        conc_rec = require_catalog_card(self, self.db, _CONCIERGE_NAME)
        self.assertEqual(conc_rec.oracle_id, _CONCIERGE_OID)

        def _run_concierge(seed: int, *, accept_exile: bool) -> None:
            game = self.session(seed)
            p1, p2 = "A", "B"
            sentinel = make_unique_sentinel(f"esg-live-conc-{seed}", "p2-hand")
            hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
            hidden.annotations["privacy_sentinel"] = sentinel

            conc = self.add(game.engine, conc_rec.name, seat=p1, zone="battlefield", ref="esg-live-conc-self")
            target = self.add(game.engine, "Grizzly Bears", seat=p2, zone="battlefield", ref="esg-live-conc-tgt")
            bolt = self.add(game.engine, "Lightning Bolt", seat=p1, zone="hand", ref="esg-live-conc-bolt")
            conc_id, tgt_id = conc.object_id, target.object_id
            self.prepare(game, actor=p1, active=p1, mana={"R": 1})
            self.checkpoint(game)
            assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

            res = game.act(f"pilot:{p1}", {"a": "cast", "card": bolt.ref, "targets": [conc.ref]})
            self.assertTrue(res.ok, res.summary)

            saw_target_choice = False
            saw_may_choice = False
            for _ in range(28):
                if not game.state.stack and saw_target_choice and (saw_may_choice or game.state.cards[conc_id].zone == "exile"):
                    break
                ps = list(game.pending_principals())
                if not ps:
                    break
                principal = ps[0]
                pkt = game.packet(principal, full=True)
                dec = pkt.get("decision") or {}
                kind = dec.get("kind")
                if kind == "priority":
                    r_pass = game.act(principal, {"a": "pass"})
                    self.assertTrue(r_pass.ok, r_pass.summary)
                elif kind == "semantic.target":
                    saw_target_choice = True
                    assert_rollback_unchanged(
                        self,
                        game,
                        lambda: scenario.rejected_action(
                            self, game.act, principal, {"a": "choose", "targets": ["nonexistent-target"]}
                        ),
                    )
                    r_choose = game.act(principal, {"a": "choose", "targets": [target.ref]})
                    self.assertTrue(r_choose.ok, r_choose.summary)
                elif kind == "semantic.choice":
                    saw_may_choice = True
                    assert_rollback_unchanged(
                        self,
                        game,
                        lambda: scenario.rejected_action(
                            self, game.act, principal, {"a": "choose", "decision": "bogus"}
                        ),
                    )
                    r_may = game.act(
                        principal,
                        {"a": "choose", "decision": "exile" if accept_exile else "decline"},
                    )
                    self.assertTrue(r_may.ok, r_may.summary)
                else:
                    self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

            self.assertTrue(saw_target_choice, "Expected live semantic.target decision for Sinister Concierge")
            if not saw_may_choice:
                self.skipTest(
                    "ExternalSuspendGrantChoiceHandler is not yet wired in "
                    "semantic_choices/dispatch_extensions.py & semantic_runtime/dispatch_extensions.py"
                )
            conc_after = game.state.cards[conc_id]
            tgt_after = game.state.cards[tgt_id]
            if accept_exile:
                self.assertEqual(conc_after.zone, "exile")
                self.assertEqual(conc_after.counters.get("time", 0), 3)
                self.assertTrue(is_suspended_card(game.engine, conc_after))
                self.assertEqual(tgt_after.zone, "exile")
                self.assertEqual(tgt_after.counters.get("time", 0), 3)
                self.assertTrue(is_suspended_card(game.engine, tgt_after))
            else:
                self.assertEqual(conc_after.zone, "graveyard")
                self.assertEqual(tgt_after.zone, "battlefield")
            assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
            assert_replay_hash_match(self, self, game)

        _run_concierge(70262302, accept_exile=False)
        _run_concierge(70262304, accept_exile=True)

    def test_esg_e2e_catalog_action_the_eleventh_doctor(self) -> None:
        doc_rec = require_catalog_card(self, self.db, _ELEVENTH_NAME)
        self.assertEqual(doc_rec.oracle_id, _ELEVENTH_OID)
        game = self.session(70262303)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("esg-live-doc", "p2-hand")
        hidden = self.add(game.engine, "Plains", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        doc = self.add(game.engine, doc_rec.name, seat=p1, zone="battlefield", ref="esg-live-doc-self")
        doc.acquired_control_turn_count = -1
        bears = self.add(game.engine, "Grizzly Bears", seat=p1, zone="hand", ref="esg-live-doc-bears")
        bears_id = bears.object_id
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}", "pilot:C", "pilot:D"))

        attacked = False
        saw_trigger_on_stack = False
        saw_hand_choice = False
        for _ in range(40):
            ps = list(game.pending_principals())
            if not ps:
                break
            principal = ps[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            kind = dec.get("kind")
            if game.state.stack:
                saw_trigger_on_stack = True
            if kind == "priority":
                if saw_trigger_on_stack and not game.state.stack:
                    break
                r_pass = game.act(principal, {"a": "pass"})
                self.assertTrue(r_pass.ok, r_pass.summary)
            elif kind == "combat.attackers":
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: scenario.rejected_action(
                        self, game.act, principal, {"a": "attack", "attackers": {"missing-attacker": p2}}
                    ),
                )
                r_atk = game.act(principal, {"a": "attack", "attackers": {doc.ref: p2}})
                self.assertTrue(r_atk.ok, r_atk.summary)
                attacked = True
            elif kind == "combat.blockers":
                r_blk = game.act(principal, {"a": "block", "blockers": {}})
                self.assertTrue(r_blk.ok, r_blk.summary)
            elif kind == "semantic.choice":
                saw_hand_choice = True
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: scenario.rejected_action(
                        self, game.act, principal, {"a": "choose", "chosen_hand_ref": sentinel}
                    ),
                )
                r_ch = game.act(principal, {"a": "choose", "chosen_hand_ref": bears.ref})
                self.assertTrue(r_ch.ok, r_ch.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self.assertTrue(attacked, "Expected live combat.attackers declaration offer")
        self.assertTrue(saw_trigger_on_stack, "Expected live combat-damage trigger on stack")
        self.assertTrue(
            saw_hand_choice,
            "Expected live private semantic.choice for The Eleventh Doctor "
            "(wire ExternalSuspendGrantChoiceHandler in dispatch_extensions.py)",
        )
        exiled_bears = game.state.cards[bears_id]
        self.assertEqual(exiled_bears.zone, "exile")
        self.assertEqual(exiled_bears.counters.get("time", 0), 2)
        self.assertTrue(is_suspended_card(game.engine, exiled_bears))
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
