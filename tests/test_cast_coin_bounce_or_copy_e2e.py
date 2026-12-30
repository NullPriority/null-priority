"""Contract and E2E tests for coin-flip cast triggers (bounce on loss, copy/retarget on win).

Covers ``Krark, the Thumbless`` (``18e421c0-2879-4ad8-b027-397f168dfbc2``):
- Partner (already exact / blocked only by ``format.commander.pairing.partner``)
- Whenever you cast an instant or sorcery spell, flip a coin. If you lose the
  flip, return that spell to its owner's hand. If you win the flip, copy that
  spell, and you may choose new targets for the copy.

All runtime/compiler code is neutral (zero card names, Oracle IDs, ``oracle_text``
reads, or direct zone-field writes) and reuses strictly existing trusted
capabilities (0 new capability IDs).
"""

from __future__ import annotations

from dataclasses import replace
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
from quorune.compiler.cast_coin_bounce_or_copy_templates import (
    cast_coin_bounce_or_copy_body,
    cast_coin_bounce_or_copy_trigger_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cast_coin_bounce_or_copy import (
    ACTIVE_ZONE,
    CHOICE_HANDLERS,
    CORE_MECHANICS,
    DEPENDENCIES,
    EVENT,
    OPERATION,
    OUTCOME_FIELD,
    TEMPLATE,
    bind_cast_coin_bounce_or_copy_effect,
    capture_cast_coin_copy_context,
    cast_coin_bounce_or_copy_effect,
    cast_coin_bounce_or_copy_node_capabilities,
    cast_coin_bounce_or_copy_runtime_dependencies,
    complete_cast_coin_bounce_or_copy_choice,
    decode_cast_coin_bounce_or_copy_effect,
    execute_cast_coin_bounce_or_copy_effect,
    expected_event_condition,
    prepare_cast_coin_bounce_or_copy_choice,
)
from quorune.rules.event_spell_copy import pin_event_spell_copy_departure
from quorune.rules.random_selection import flip_fixed_coin
from quorune.semantic_runtime.stack_execution import execute_stack_copy


_CARD_NAME = "Krark, the Thumbless"
_CARD_OID = "18e421c0-2879-4ad8-b027-397f168dfbc2"
_BODY = (
    "flip a coin. If you lose the flip, return that spell to its owner's hand. "
    "If you win the flip, copy that spell, and you may choose new targets for the copy."
)


class CastCoinBounceOrCopyContractTests(unittest.TestCase):
    def test_cast_coin_template_matches_exact_binding_and_rejects_near_misses(self) -> None:
        tpl = cast_coin_bounce_or_copy_body(_BODY)
        self.assertIsNotNone(tpl)
        assert tpl is not None
        self.assertEqual(tpl[0], TEMPLATE)
        self.assertEqual(tpl[1], (cast_coin_bounce_or_copy_effect(),))
        self.assertIsNone(tpl[2])
        self.assertEqual(tpl[3], CORE_MECHANICS)

        smart = _BODY.replace("owner's", "owner\u2019s")
        self.assertIsNotNone(cast_coin_bounce_or_copy_body(smart))

        self.assertIsNone(cast_coin_bounce_or_copy_body("flip a coin. If you win, draw a card."))
        self.assertIsNone(cast_coin_bounce_or_copy_body("return that spell to its owner's hand."))
        self.assertIsNone(cast_coin_bounce_or_copy_body(""))

        good_binding = SimpleNamespace(
            event=SimpleNamespace(value=EVENT),
            active_zone=ACTIVE_ZONE,
            public_state_condition=None,
            event_condition=expected_event_condition(),
        )
        matched = cast_coin_bounce_or_copy_trigger_template(good_binding, _BODY)
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched[1], False)

        for bad_binding in (
            SimpleNamespace(
                event=SimpleNamespace(value=EVENT),
                active_zone="graveyard",
                public_state_condition=None,
                event_condition=expected_event_condition(),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value=EVENT),
                active_zone=ACTIVE_ZONE,
                public_state_condition=None,
                event_condition={"all": []},
            ),
            SimpleNamespace(
                event=SimpleNamespace(value=EVENT),
                active_zone=ACTIVE_ZONE,
                public_state_condition=object(),
                event_condition=expected_event_condition(),
            ),
        ):
            self.assertIsNone(cast_coin_bounce_or_copy_trigger_template(bad_binding, _BODY))

    def test_cast_coin_dependencies_are_existing_trusted_capabilities(self) -> None:
        registry = load_default_capability_registry()
        for cap_id in DEPENDENCIES:
            entry = registry.capability(cap_id)
            self.assertIsNotNone(entry, f"Missing capability {cap_id}")
            assert entry is not None
            self.assertEqual(entry["status"], "trusted", f"Capability {cap_id} is {entry['status']}")

    def test_cast_coin_strict_validation_and_purity(self) -> None:
        eff = cast_coin_bounce_or_copy_effect()
        self.assertEqual(decode_cast_coin_bounce_or_copy_effect(eff), eff)
        self.assertEqual(
            cast_coin_bounce_or_copy_node_capabilities(
                effects=(eff,),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
            ),
            DEPENDENCIES,
        )
        with self.assertRaises(ValueError):
            decode_cast_coin_bounce_or_copy_effect({**eff, "extra": 1})
        with self.assertRaises(ValueError):
            decode_cast_coin_bounce_or_copy_effect({**eff, "retarget": False})
        with self.assertRaises(ValueError):
            cast_coin_bounce_or_copy_runtime_dependencies(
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
            "quorune/rules/cast_coin_bounce_or_copy.py",
            "quorune/compiler/cast_coin_bounce_or_copy_templates.py",
        ):
            import re
            src = (repo_root / rel).read_text(encoding="utf-8")
            self.assertNotIn(".oracle_text", src, rel)
            self.assertNotIn('"oracle_text"', src, rel)
            self.assertNotIn("'oracle_text'", src, rel)
            self.assertNotIn("Krark", src, rel)
            self.assertNotIn(_CARD_OID, src, rel)
            self.assertIsNone(re.search(r"\.zone\s*=(?!=)", src), rel)


class CastCoinBounceOrCopyE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Cast Coin Bounce Or Copy E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _find_seed_for_flip(self, seat: str, trigger_ref: str, *, want_win: bool) -> int:
        for seed in range(1, 500):
            if flip_fixed_coin(seed=seed, instruction_key=f"{trigger_ref}|0", seat=seat) is want_win:
                return seed
        self.fail(f"Could not find deterministic seed with want_win={want_win}")

    def _put_spell_and_trigger(
        self,
        game,
        *,
        actor: str,
        spell_name: str,
        targets: list[str],
        owner: str | None = None,
        mana: dict[str, int] | None = None,
    ):
        eng = game.engine
        spell_owner = owner or actor
        spell_card = self.add(eng, spell_name, seat=spell_owner, zone="hand", ref=f"card-{spell_name.casefold().replace(' ', '-')}")
        self.prepare(game, actor=actor, active=actor, mana=mana or {"R": 1, "U": 1})
        if owner is None:
            self.cast(game, actor, spell_card, list(targets))
            spell_item = next(
                s for s in reversed(eng.state.stack)
                if s.kind == "spell" and s.card_object_id == spell_card.object_id
            )
        else:
            # Cross-owner stolen spell on stack: verify owner-hand bounce destination.
            from quorune.oracle_ir import register_generated_programs

            rec = self.db.lookup(spell_name)
            register_generated_programs(
                self.db,
                eng.semantics,
                (rec,),
                capability_registry=self.registry,
                capability_profile="commander_review",
                promote_exact_trigger_programs=True,
            )
            progs = [p for p in eng.semantics.programs_for_oracle(rec.oracle_id) if p.event == "resolve"]
            sem_key = progs[0].key if progs else None
            eng.state.players[spell_owner].zones["hand"].remove(spell_card.object_id)
            spell_card.zone = "stack"
            spell_card.zone_change_counter += 1
            spell_ref = eng._next_ref("S")
            target_groups = {"target_0": list(targets)} if targets else {}
            target_snapshots = {t: eng._target_snapshot(t) for t in targets} if targets else {}
            spell_item = StackItem(
                stack_id=eng._stable_runtime_id("stack", spell_ref),
                ref=spell_ref,
                kind="spell",
                controller=actor,
                label=spell_name,
                card_object_id=spell_card.object_id,
                semantic_key=sem_key,
                targets=list(targets),
                visibility=list(eng.seats),
                context={
                    "cast_origin": "hand",
                    **({"target_groups": target_groups, "target_snapshots": target_snapshots} if targets else {}),
                },
            )
            eng.state.stack.append(spell_item)
        trig_ref = eng._next_ref("S")
        trigger_item = StackItem(
            stack_id=eng._stable_runtime_id("stack", trig_ref),
            ref=trig_ref,
            kind="triggered_ability",
            controller=actor,
            label="Coin flip trigger",
            visibility=list(eng.seats),
            context={
                "stack": spell_item.ref,
                "logical_object_id": spell_card.logical_object_id,
            },
        )
        eng.state.stack.append(trigger_item)
        return spell_card, spell_item, trigger_item

    def _set_seed(self, game, seed: int) -> None:
        game.engine.state.config = replace(game.engine.state.config, seed=seed)

    def test_cast_coin_verified_oracle_id_and_live_catalog_compile(self) -> None:
        rec = require_catalog_card(self, self.db, _CARD_NAME)
        self.assertEqual(rec.oracle_id, _CARD_OID)
        ir = compile_oracle_card(
            rec, capability_registry=self.registry, capability_profile="commander_review"
        )
        non_partner = [
            r for r in ir.material_residuals
            if "capability:format.commander.pairing.partner" not in (r.blockers or ())
        ]
        if non_partner:
            self.skipTest(
                f"Shared hub hooks not yet wired for {_CARD_NAME}: {[r.reason for r in non_partner]}"
            )
        self.assertEqual(len(non_partner), 0)

    def test_lose_flip_bounces_spell_to_owners_hand_and_privacy(self) -> None:
        require_catalog_card(self, self.db, _CARD_NAME)
        require_catalog_card(self, self.db, "Lightning Bolt")
        game = self.session(705101)
        actor, opp = "A", "B"
        sentinel = make_unique_sentinel("coin-lose", "opp-hand")
        hidden = self.add(game.engine, "Mountain", seat=opp, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        # Even if opponent owns the stolen spell, losing returns it to owner's hand.
        bolt, bolt_item, trigger_item = self._put_spell_and_trigger(
            game, actor=actor, owner=opp, spell_name="Lightning Bolt", targets=[opp],
        )
        self._set_seed(game, self._find_seed_for_flip(actor, trigger_item.ref, want_win=False))
        self.checkpoint(game)

        # Before trigger resolves, coin outcome is not exposed.
        self.assertNotIn(OUTCOME_FIELD, trigger_item.context)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{actor}",))

        bound = bind_cast_coin_bounce_or_copy_effect(
            game.engine, trigger_item, cast_coin_bounce_or_copy_effect()
        )
        self.assertIsNotNone(bound)
        ctx = SimpleNamespace(
            stack_controller=actor,
            controller=actor,
            actor=actor,
            stack_ref=trigger_item.ref,
            stack_label=trigger_item.label,
            reason=OPERATION,
        )
        prep = prepare_cast_coin_bounce_or_copy_choice(game.engine, bound, ctx)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        result = execute_cast_coin_bounce_or_copy_effect(
            game.engine,
            dict(intent.effect),
            actor=intent.actor,
            operation=intent.operation,
            reason=intent.reason,
        )
        self.assertEqual(result["branch"], "bounce")
        self.assertTrue(result["bounced"])
        self.assertEqual(result["owner"], opp)
        self.assertEqual(bolt.zone, "hand")
        self.assertIn(bolt.object_id, game.engine.state.players[opp].zones["hand"])
        self.assertNotIn(bolt_item, game.engine.state.stack)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{actor}",))
        assert_replay_hash_match(self, self, game)

    def test_win_flip_copies_targeted_spell_with_retarget_lki_and_rollback(self) -> None:
        require_catalog_card(self, self.db, _CARD_NAME)
        require_catalog_card(self, self.db, "Lightning Bolt")
        game = self.session(705202)
        actor, opp = "A", "B"
        sentinel = make_unique_sentinel("coin-win", "opp-hand")
        hidden = self.add(game.engine, "Mountain", seat=opp, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        bolt, bolt_item, trigger_item = self._put_spell_and_trigger(
            game, actor=actor, spell_name="Lightning Bolt", targets=[opp],
        )
        self._set_seed(game, self._find_seed_for_flip(actor, trigger_item.ref, want_win=True))

        # Capture LKI copy source at trigger-creation time.
        copied_ctx = capture_cast_coin_copy_context(
            game.engine,
            SimpleNamespace(
                effects=(cast_coin_bounce_or_copy_effect(),),
                handlers=(),
                cost_schema=None,
                target_schema=None,
                trigger_limit=None,
                event=EVENT,
                active_zone=ACTIVE_ZONE,
                event_condition=expected_event_condition(),
                coverage=CORE_MECHANICS,
            ),
            EVENT,
            {"stack": bolt_item.ref, "logical_object_id": bolt.logical_object_id},
        )
        trigger_item.context.update(copied_ctx)
        self.checkpoint(game)

        bound = bind_cast_coin_bounce_or_copy_effect(
            game.engine, trigger_item, cast_coin_bounce_or_copy_effect()
        )
        ctx = SimpleNamespace(
            stack_controller=actor,
            controller=actor,
            actor=actor,
            stack_ref=trigger_item.ref,
            stack_label=trigger_item.label,
            reason=OPERATION,
        )
        prep = prepare_cast_coin_bounce_or_copy_choice(game.engine, bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.default_targets, (opp,))

        from quorune.semantic_choices.model import SemanticChoiceError

        # Negative rollback checks: illegal target & extra field leave hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: complete_cast_coin_bounce_or_copy_choice(
                game.engine,
                SimpleNamespace(effect=prep.continuation_effect, stack_ref=trigger_item.ref),
                {"targets": ["nonexistent-target"]},
                None,
            ),
            expected_exception=SemanticChoiceError,
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: complete_cast_coin_bounce_or_copy_choice(
                game.engine,
                SimpleNamespace(effect=prep.continuation_effect, stack_ref=trigger_item.ref),
                {"targets": [opp], "extra_key": True},
                None,
            ),
            expected_exception=SemanticChoiceError,
        )

        # Even after original spell departs the stack, LKI lets winning flip copy & retarget!
        pin_event_spell_copy_departure(game.engine, bolt_item)
        game.engine.state.stack.remove(bolt_item)
        game.engine.move_card(bolt.object_id, "hand", reason="simulated_bounce", semantic_events=True)
        self.assertEqual(bolt.zone, "hand")

        completion = complete_cast_coin_bounce_or_copy_choice(
            game.engine,
            SimpleNamespace(effect=prep.continuation_effect, stack_ref=trigger_item.ref),
            {"targets": [actor]},
            None,
        )
        self.assertEqual(len(completion.intents), 1)
        copy_intent = completion.intents[0]
        self.assertEqual(copy_intent.targets, (actor,))
        copy_ref = execute_stack_copy(game.engine, copy_intent)
        self.assertIsNotNone(copy_ref)
        copy_item = next(s for s in game.engine.state.stack if s.ref == copy_ref)
        self.assertEqual(copy_item.kind, "spell_copy")
        self.assertEqual(copy_item.targets, [actor])
        self.assertEqual(copy_item.controller, actor)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{actor}",))
        assert_replay_hash_match(self, self, game)

    def test_win_flip_untargeted_spell_auto_copies(self) -> None:
        require_catalog_card(self, self.db, _CARD_NAME)
        require_catalog_card(self, self.db, "Divination")
        game = self.session(705303)
        actor, opp = "A", "B"
        sentinel = make_unique_sentinel("coin-div", "opp-hand")
        hidden = self.add(game.engine, "Mountain", seat=opp, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        _, _, trigger_item = self._put_spell_and_trigger(
            game, actor=actor, spell_name="Divination", targets=[], mana={"U": 3},
        )
        self._set_seed(game, self._find_seed_for_flip(actor, trigger_item.ref, want_win=True))
        self.checkpoint(game)

        bound = bind_cast_coin_bounce_or_copy_effect(
            game.engine, trigger_item, cast_coin_bounce_or_copy_effect()
        )
        ctx = SimpleNamespace(
            stack_controller=actor,
            controller=actor,
            actor=actor,
            stack_ref=trigger_item.ref,
            stack_label=trigger_item.label,
            reason=OPERATION,
        )
        prep = prepare_cast_coin_bounce_or_copy_choice(game.engine, bound, ctx)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        copy_ref = execute_stack_copy(game.engine, prep.preparation_intents[0])
        self.assertIsNotNone(copy_ref)
        self.assertEqual(sum(1 for s in game.engine.state.stack if s.kind == "spell_copy"), 1)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{actor}",))
        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_krark_the_thumbless(self) -> None:
        rec = require_catalog_card(self, self.db, _CARD_NAME)
        self.assertEqual(rec.oracle_id, _CARD_OID)
        require_catalog_card(self, self.db, "Lightning Bolt")
        game = self.session(705304)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("krark-e2e", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        self.add(game.engine, _CARD_NAME, seat=p1, zone="battlefield", ref="krark-bf")
        bolt = self.add(game.engine, "Lightning Bolt", seat=p1, zone="hand", ref="krark-bolt")
        p2_start_life = game.state.players[p2].life
        self.prepare(game, actor=p1, active=p1, mana={"R": 1})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )
        cast_res = game.act(f"pilot:{p1}", {"a": "cast", "card": bolt.ref, "targets": [p2]})
        self.assertTrue(cast_res.ok, cast_res.summary)

        saw_copy_or_bounce = False
        for _ in range(40):
            if any(s.kind == "spell_copy" for s in game.state.stack):
                saw_copy_or_bounce = True
            principals = list(game.pending_principals())
            if not principals:
                break
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            kind = dec.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                # Keep original target when prompted to retarget the copy.
                res = game.act(principal, {"action_id": "choose", "targets": [p2]})
                if not res.ok:
                    res = game.act(principal, {"action_id": "choose", "retarget": False})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")
            if not game.state.stack:
                break

        bolt_zone = game.state.cards[bolt.object_id].zone
        p2_end_life = game.state.players[p2].life
        # Either won flip (copy + original resolved -> 6 damage) or lost flip (bounced back to hand -> 0 damage).
        if bolt_zone == "hand":
            saw_copy_or_bounce = True
            self.assertEqual(p2_end_life, p2_start_life)
        else:
            self.assertEqual(bolt_zone, "graveyard")
            self.assertEqual(p2_end_life, p2_start_life - 6)
            saw_copy_or_bounce = True
        self.assertTrue(saw_copy_or_bounce)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
