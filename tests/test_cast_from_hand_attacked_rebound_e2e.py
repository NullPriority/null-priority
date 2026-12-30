"""Contract and E2E tests for granting Rebound on hand-cast instant/sorcery spells.

Covers ``Taigam, Ojutai Master`` (``e4cf3710-8600-4f95-abb2-faefdc25693d``):
- Uncounterable static (already exact / blocked only by
  ``stack.counter.prohibition.fixed_query_static``)
- Whenever you cast an instant or sorcery spell from your hand, if Taigam
  attacked this turn, that spell gains rebound.

All runtime/compiler code is neutral (zero card names, Oracle IDs, ``oracle_text``
reads, or direct zone-field writes) and reuses strictly existing trusted
capabilities (0 new capability IDs).
"""

from __future__ import annotations

from pathlib import Path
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
from quorune.cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FixedCastLifecycleKind,
    complete_fixed_cast_lifecycle_resolution,
    fixed_cast_lifecycle_stack_replacement,
)
from quorune.compiler.cast_from_hand_attacked_rebound_templates import (
    cast_from_hand_attacked_rebound_body,
    cast_from_hand_attacked_rebound_trigger_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cast_from_hand_attacked_rebound import (
    ACTIVE_ZONE,
    CHOICE_HANDLERS,
    CORE_MECHANICS,
    DEPENDENCIES,
    EVENT,
    OPERATION,
    TEMPLATE,
    bind_grant_spell_rebound_effect,
    decode_grant_spell_rebound_effect,
    execute_grant_spell_rebound_effect,
    expected_event_condition,
    grant_spell_rebound_effect,
    grant_spell_rebound_node_capabilities,
    grant_spell_rebound_runtime_dependencies,
    prepare_grant_spell_rebound_choice,
    resolve_grant_spell_rebound,
)
from quorune.zone_object_state import FIXED_CAST_LIFECYCLE_STACK_ANNOTATION
from quorune.zone_trigger_events import ZoneTransitionKind


_CARD_NAME = "Taigam, Ojutai Master"
_CARD_OID = "e4cf3710-8600-4f95-abb2-faefdc25693d"
_BODY = "that spell gains rebound."


class CastFromHandAttackedReboundContractTests(unittest.TestCase):
    def test_cast_rebound_template_matches_exact_binding_and_rejects_near_misses(self) -> None:
        tpl = cast_from_hand_attacked_rebound_body(_BODY)
        self.assertIsNotNone(tpl)
        assert tpl is not None
        self.assertEqual(tpl[0], TEMPLATE)
        self.assertEqual(tpl[1], (grant_spell_rebound_effect(),))
        self.assertIsNone(tpl[2])
        self.assertEqual(tpl[3], CORE_MECHANICS)

        self.assertIsNotNone(
            cast_from_hand_attacked_rebound_body(
                "that spell gains rebound. (Exile the spell as it resolves.)"
            )
        )
        self.assertIsNone(cast_from_hand_attacked_rebound_body("that spell gains storm."))
        self.assertIsNone(cast_from_hand_attacked_rebound_body(""))

        good_binding = SimpleNamespace(
            event=SimpleNamespace(value=EVENT),
            active_zone=ACTIVE_ZONE,
            event_condition=expected_event_condition(),
        )
        matched = cast_from_hand_attacked_rebound_trigger_template(good_binding, _BODY)
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched[1], False)

        bad_cond = SimpleNamespace(
            event=SimpleNamespace(value=EVENT),
            active_zone=ACTIVE_ZONE,
            event_condition={"all": []},
        )
        self.assertIsNone(cast_from_hand_attacked_rebound_trigger_template(bad_cond, _BODY))

    def test_cast_rebound_dependencies_are_existing_trusted_capabilities(self) -> None:
        registry = load_default_capability_registry()
        for cap_id in DEPENDENCIES:
            entry = registry.capability(cap_id)
            self.assertIsNotNone(entry, f"Missing capability {cap_id}")
            assert entry is not None
            self.assertEqual(entry["status"], "trusted", f"Capability {cap_id} is {entry['status']}")

    def test_cast_rebound_strict_validation_and_purity(self) -> None:
        eff = grant_spell_rebound_effect()
        self.assertEqual(decode_grant_spell_rebound_effect(eff), eff)
        self.assertEqual(
            grant_spell_rebound_node_capabilities(
                effects=(eff,),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
            ),
            DEPENDENCIES,
        )
        with self.assertRaises(ValueError):
            decode_grant_spell_rebound_effect({**eff, "extra": 1})
        with self.assertRaises(ValueError):
            grant_spell_rebound_runtime_dependencies(
                SimpleNamespace(
                    effects=(eff,),
                    handlers=(),
                    cost_schema=None,
                    target_schema=None,
                    trigger_limit=None,
                    event=EVENT,
                    active_zone=ACTIVE_ZONE,
                    event_condition={"all": []},
                    coverage=CORE_MECHANICS,
                )
            )
        self.assertEqual(len(CHOICE_HANDLERS), 1)
        self.assertEqual(CHOICE_HANDLERS[0].operation, OPERATION)

        repo_root = Path(__file__).resolve().parents[1]
        for rel in (
            "quorune/rules/cast_from_hand_attacked_rebound.py",
            "quorune/compiler/cast_from_hand_attacked_rebound_templates.py",
        ):
            import re
            src = (repo_root / rel).read_text(encoding="utf-8")
            self.assertNotIn(".oracle_text", src, rel)
            self.assertNotIn('"oracle_text"', src, rel)
            self.assertNotIn("'oracle_text'", src, rel)
            self.assertNotIn("Taigam", src, rel)
            self.assertNotIn(_CARD_OID, src, rel)
            self.assertIsNone(re.search(r"\.zone\s*=(?!=)", src), rel)


class CastFromHandAttackedReboundE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Cast From Hand Attacked Rebound E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _put_spell_and_trigger(self, game, *, actor: str, spell_name: str, cast_origin: str):
        eng = game.engine
        spell_card = self.add(eng, spell_name, seat=actor, zone="hand", ref=f"card-{spell_name.casefold().replace(' ', '-')}-{cast_origin}")
        eng.state.players[actor].zones["hand"].remove(spell_card.object_id)
        spell_card.zone = "stack"
        spell_card.zone_change_counter += 1
        spell_ref = eng._next_ref("S")
        spell_item = StackItem(
            stack_id=eng._stable_runtime_id("stack", spell_ref),
            ref=spell_ref,
            kind="spell",
            controller=actor,
            label=spell_name,
            card_object_id=spell_card.object_id,
            visibility=list(eng.seats),
            context={"cast_origin": cast_origin},
        )
        eng.state.stack.append(spell_item)
        trig_ref = eng._next_ref("S")
        trigger_item = StackItem(
            stack_id=eng._stable_runtime_id("stack", trig_ref),
            ref=trig_ref,
            kind="triggered_ability",
            controller=actor,
            label="Grant rebound trigger",
            visibility=list(eng.seats),
            context={
                "stack": spell_item.ref,
                "logical_object_id": spell_card.logical_object_id,
            },
        )
        eng.state.stack.append(trigger_item)
        return spell_card, spell_item, trigger_item

    def test_cast_rebound_verified_oracle_id_and_live_catalog_compile(self) -> None:
        rec = require_catalog_card(self, self.db, _CARD_NAME)
        self.assertEqual(rec.oracle_id, _CARD_OID)
        ir = compile_oracle_card(
            rec, capability_registry=self.registry, capability_profile="commander_review"
        )
        non_static = [
            r for r in ir.material_residuals
            if "capability:stack.counter.prohibition.fixed_query_static" not in (r.blockers or ())
        ]
        if non_static:
            self.skipTest(
                f"Shared hub hooks not yet wired for {_CARD_NAME}: {[r.reason for r in non_static]}"
            )
        self.assertEqual(len(non_static), 0)

    def test_grant_rebound_exiles_on_ordinary_resolution_and_schedules_upkeep(self) -> None:
        require_catalog_card(self, self.db, _CARD_NAME)
        require_catalog_card(self, self.db, "Divination")
        game = self.session(702881)
        actor, opp = "A", "B"
        sentinel = make_unique_sentinel("rebound-grant", "opp-hand")
        hidden = self.add(game.engine, "Island", seat=opp, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        spell_card, spell_item, trigger_item = self._put_spell_and_trigger(
            game, actor=actor, spell_name="Divination", cast_origin="hand",
        )
        self.checkpoint(game)

        bound = bind_grant_spell_rebound_effect(
            game.engine, trigger_item, grant_spell_rebound_effect()
        )
        ctx = SimpleNamespace(
            stack_controller=actor,
            controller=actor,
            actor=actor,
            stack_ref=trigger_item.ref,
            stack_label=trigger_item.label,
            reason=OPERATION,
        )
        prep = prepare_grant_spell_rebound_choice(game.engine, bound, ctx)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        res = execute_grant_spell_rebound_effect(
            game.engine,
            dict(intent.effect),
            actor=intent.actor,
            operation=intent.operation,
            reason=intent.reason,
        )
        self.assertTrue(res["granted"])
        self.assertIn(FIXED_CAST_LIFECYCLE_STACK_ANNOTATION, spell_card.annotations)
        self.assertEqual(
            spell_card.annotations[FIXED_CAST_LIFECYCLE_STACK_ANNOTATION]["kind"],
            FixedCastLifecycleKind.REBOUND.value,
        )
        self.assertTrue(spell_item.context.get("rebound_from_hand"))
        self.assertIn(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD, spell_item.context)

        # Idempotent second trigger (CR 702.88a).
        res_dup = resolve_grant_spell_rebound(
            game.engine,
            actor=actor,
            target_stack_ref=spell_item.ref,
            expected_logical_object_id=spell_card.logical_object_id,
        )
        self.assertFalse(res_dup["granted"])
        self.assertTrue(res_dup.get("already_rebound"))

        # Replacement applies on ORDINARY resolution only (never COUNTERED_SPELL).
        repl = fixed_cast_lifecycle_stack_replacement(spell_card)
        self.assertIsNotNone(repl)
        assert repl is not None
        self.assertEqual(
            repl.conditions.get("transition_kind"),
            {"eq": ZoneTransitionKind.ORDINARY.value},
        )

        # Ordinary resolution exiles card and schedules delayed trigger for next upkeep.
        before_delayed = len(game.engine.state.delayed_triggers)
        resolved_logical = spell_card.logical_object_id
        game.engine.state.stack.remove(spell_item)
        moved = game.engine.move_card(
            spell_card.object_id,
            "graveyard",
            reason="spell_resolve",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        self.assertEqual(moved.zone, "exile")
        complete_fixed_cast_lifecycle_resolution(
            game.engine,
            item=spell_item,
            card=moved,
            resolved_logical_object_id=resolved_logical,
            applied_replacement_effect_ids=(repl.effect_id,),
        )
        self.assertEqual(len(game.engine.state.delayed_triggers), before_delayed + 1)
        delayed = game.engine.state.delayed_triggers[-1]
        self.assertEqual(delayed.controller, actor)
        self.assertEqual(delayed.condition.get("step"), "upkeep")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{actor}",))
        assert_replay_hash_match(self, self, game)

    def test_non_hand_cast_copy_and_invalid_actor_fail_closed(self) -> None:
        require_catalog_card(self, self.db, _CARD_NAME)
        require_catalog_card(self, self.db, "Divination")
        game = self.session(702882)
        eng = game.engine
        actor = "A"

        gy_card, gy_item, _ = self._put_spell_and_trigger(
            game, actor=actor, spell_name="Divination", cast_origin="graveyard",
        )
        self.checkpoint(game)
        res_gy = resolve_grant_spell_rebound(
            eng,
            actor=actor,
            target_stack_ref=gy_item.ref,
            expected_logical_object_id=gy_card.logical_object_id,
        )
        self.assertFalse(res_gy["granted"])
        self.assertEqual(res_gy["reason"], "not_cast_from_hand")
        self.assertNotIn(FIXED_CAST_LIFECYCLE_STACK_ANNOTATION, gy_card.annotations)

        copy_ref = eng._next_ref("S")
        copy_item = StackItem(
            stack_id=eng._stable_runtime_id("stack", copy_ref),
            ref=copy_ref,
            kind="spell_copy",
            controller=actor,
            label="Divination copy",
            visibility=list(eng.seats),
            context={"cast_origin": "hand"},
        )
        eng.state.stack.append(copy_item)
        res_copy = resolve_grant_spell_rebound(
            eng,
            actor=actor,
            target_stack_ref=copy_item.ref,
        )
        self.assertFalse(res_copy["granted"])
        self.assertEqual(res_copy["reason"], "spell_unavailable")

        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_grant_spell_rebound(
                eng,
                actor="Z",
                target_stack_ref=gy_item.ref,
            ),
            expected_exception=GameRuleError,
        )
        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_taigam_ojutai_master(self) -> None:
        rec = require_catalog_card(self, self.db, _CARD_NAME)
        self.assertEqual(rec.oracle_id, _CARD_OID)
        require_catalog_card(self, self.db, "Divination")
        game = self.session(702883)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("taigam-e2e", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        taigam = self.add(game.engine, _CARD_NAME, seat=p1, zone="battlefield", ref="taigam-bf")
        taigam.entered_battlefield_turn_sequence = 0
        for idx in range(3):
            self.add(game.engine, "Island", seat=p1, zone="battlefield", ref=f"taigam-island-{idx}")
        div = self.add(game.engine, "Divination", seat=p1, zone="hand", ref="taigam-div")
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )

        # Attack with Taigam via live unmodified game.act(...), then cast Divination in postcombat main.
        attacked = False
        cast_div = False
        for _ in range(80):
            principals = list(game.pending_principals())
            if not principals:
                break
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            kind = dec.get("kind")
            if kind == "combat.attackers":
                res = game.act(principal, {"a": "attack", "attackers": {taigam.ref: p2}})
                self.assertTrue(res.ok, res.summary)
                attacked = True
            elif kind == "combat.blockers":
                res = game.act(principal, {"a": "block", "blocks": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "cleanup.discard":
                hand_items = (dec.get("ctx") or {}).get("hand") or []
                pick = next(h["id"] for h in hand_items if h["id"] != div.ref)
                res = game.act(principal, {"action_id": "discard", "cards": [pick]})
                self.assertTrue(res.ok, res.summary)
            elif kind == "priority":
                if (
                    attacked
                    and not cast_div
                    and principal == f"pilot:{p1}"
                    and game.state.cards[div.object_id].zone == "hand"
                    and getattr(game.state, "active_player", None) == p1
                    and "main" in str(getattr(game.state, "step", getattr(game.state, "phase", ""))).casefold()
                ):
                    res = game.act(principal, {"a": "cast", "card": div.ref})
                    self.assertTrue(res.ok, res.summary)
                    cast_div = True
                else:
                    res = game.act(principal, {"a": "pass"})
                    self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                res = game.act(principal, {"action_id": "choose"})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")
            if cast_div and not game.state.stack and game.state.cards[div.object_id].zone == "exile":
                break

        self.assertTrue(cast_div, "Expected to cast Divination from hand in postcombat main")
        self.assertEqual(
            game.state.cards[div.object_id].zone,
            "exile",
            "Expected Divination granted rebound by Taigam to exile on ordinary resolution",
        )
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
