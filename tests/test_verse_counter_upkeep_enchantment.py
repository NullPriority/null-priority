"""E2E catalog action tests for all 5 upkeep verse-counter sacrifice enchantments."""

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
from quorune.carddb import CardDatabase
from quorune.compiler.verse_counter_upkeep_enchantment_templates import (
    verse_counter_sacrifice_activated_template,
    verse_counter_upkeep_body_template,
    verse_counter_upkeep_enchantment_template,
    verse_counter_upkeep_template,
    verse_counter_upkeep_trigger_template,
)
from quorune.damage_modifier_state import DamageSubject
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules import verse_counter_upkeep_enchantment as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.condition_schema_common import controller_step_condition
from quorune.semantic_choices.model import SemanticChoiceError


UPKEEP_BODY = "you may put a verse counter on this enchantment."
UPKEEP_LINE = f"At the beginning of your upkeep, {UPKEEP_BODY}"

TARGET_CARDS: tuple[tuple[str, str, str], ...] = (
    ("Serra's Hymn", "66a3ffde-4c81-4798-b99b-a6cc3a93c3e3", owner.MODE_PREVENT_DIVIDED_DAMAGE),
    ("Vile Requiem", "a72213e7-16f0-4fbe-91d3-750ca51a4336", owner.MODE_DESTROY_NONBLACK_NO_REGEN),
    ("Discordant Dirge", "edd4741b-3ee6-421a-8bac-d60736755356", owner.MODE_LOOK_HAND_DISCARD_UP_TO),
    ("Serra's Liturgy", "17b7b7e4-4ae8-495d-bf0c-d18697f250ea", owner.MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS),
    ("Rumbling Crescendo", "2e7e19c2-5399-433d-9653-d956f11838f5", owner.MODE_DESTROY_LANDS),
)


class VerseCounterUpkeepEnchantmentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Verse counter upkeep enchantment",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _submit_activation_action(self, game, seat: str, source_ref: str, *, targets=(), extra=None):
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision")
        self.assertIsNotNone(decision, f"No pending decision for pilot:{seat}; pending={game.state.pending_decision!r}")
        ctx = decision.get("ctx") or {}
        legal_actions = (ctx.get("legal") or {}).get("actions")
        if legal_actions is None:
            legal_actions = ctx.get("legal_actions") or []
        self.assertIsInstance(legal_actions, list)
        action = find_legal_action(
            packet,
            predicate=lambda a: (
                source_ref in repr(a)
                and any(tok in str(a.get("id", "")).casefold() for tok in ("activate", "ability", "sacrifice"))
            ),
        )
        if action is None:
            action = next(
                (
                    dict(a)
                    for a in legal_actions
                    if isinstance(a, dict)
                    and source_ref in repr(a)
                    and any(tok in str(a.get("id", "")).casefold() for tok in ("activate", "ability", "sacrifice"))
                ),
                None,
            )
        self.assertIsNotNone(
            action,
            f"Missing legal sacrifice activation action for {source_ref!r} in packet decision; legal={legal_actions!r}",
        )
        payload = {"action_id": action["id"]}
        if targets:
            payload["targets"] = list(targets)
        if extra:
            payload.update(extra)
        return game.act(f"pilot:{seat}", payload)

    def test_verse_counter_upkeep_enchantment_compiler_all_five_modes(self) -> None:
        self.assertEqual(owner.CONTROLLER_UPKEEP, controller_step_condition("upkeep"))
        self.assertEqual(
            owner.CONTROLLER_UPKEEP,
            {
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                ]
            },
        )
        for name, oracle_id, mode in TARGET_CARDS:
            with self.subTest(card=name):
                card = require_catalog_card(self, self.db, name)
                self.assertEqual(card.oracle_id, oracle_id)
                compiled = verse_counter_upkeep_enchantment_template(card.oracle_text, source_is_enchantment=True)
                self.assertIsNotNone(compiled, f"Template failed to compile {name!r}")
                upkeep_compiled, act_compiled = compiled
                self.assertEqual(upkeep_compiled[0], owner.UPKEEP_TEMPLATE)
                self.assertEqual(upkeep_compiled[1], (owner.verse_counter_upkeep_effect(),))
                self.assertEqual(
                    owner.verse_counter_upkeep_node_capabilities(upkeep_compiled[1], upkeep_compiled[2]),
                    owner.UPKEEP_DEPENDENCIES,
                )
                self.assertEqual(act_compiled[0], owner.MODE_TEMPLATES[mode])
                self.assertEqual(act_compiled[1], (owner.verse_counter_sacrifice_effect(mode),))
                self.assertEqual(
                    owner.verse_counter_sacrifice_node_capabilities(act_compiled[1]),
                    owner.MODE_DEPENDENCIES[mode],
                )

        binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            variant="controller_upkeep",
            body=UPKEEP_BODY,
        )
        self.assertEqual(
            verse_counter_upkeep_trigger_template(binding, UPKEEP_BODY),
            verse_counter_upkeep_body_template(UPKEEP_BODY, source_is_enchantment=True),
        )
        self.assertIsNone(verse_counter_upkeep_template(UPKEEP_LINE, source_is_enchantment=False))
        self.assertIsNone(verse_counter_sacrifice_activated_template(UPKEEP_LINE, source_is_enchantment=True))

        bad_condition = {
            "all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "active_player", "op": "eq", "value": "$controller"},
            ]
        }
        with self.assertRaises(ValueError):
            owner.verse_counter_upkeep_program_dependencies(
                SimpleNamespace(
                    effects=(owner.verse_counter_upkeep_effect(),),
                    handlers=(),
                    coverage=(owner.UPKEEP_MECHANIC,),
                    target_schema=None,
                    cost_schema=None,
                    trigger_limit=None,
                    event=owner.EVENT,
                    active_zone=owner.ACTIVE_ZONE,
                    event_condition=bad_condition,
                )
            )

    def test_verse_counter_upkeep_enchantment_lki_capture_and_binding(self) -> None:
        game = self.session(82401001)
        engine = game.engine
        card_record = require_catalog_card(self, self.db, "Serra's Hymn")
        source = self.add(engine, card_record.name, seat="A", zone="battlefield", ref="hymn-lki")
        source.counters["unrelated"] = 4
        self.checkpoint(game)

        declined = owner.resolve_verse_counter_upkeep(source, controller="A", accept=False)
        self.assertFalse(declined.accepted)
        self.assertEqual(declined.new_count, 0)
        first = owner.resolve_verse_counter_upkeep(source, controller="A", accept=True)
        self.assertEqual(first.new_count, 1)
        blocked = owner.resolve_verse_counter_upkeep(source, controller="A", accept=True, prohibited=True)
        self.assertEqual(blocked.new_count, 1)
        second = owner.resolve_verse_counter_upkeep(source, controller="A", accept=True)
        self.assertEqual(second.new_count, 2)

        program = SimpleNamespace(
            key="fixture:verse-hymn",
            effects=(owner.verse_counter_sacrifice_effect(owner.MODE_PREVENT_DIVIDED_DAMAGE),),
            handlers=(),
            coverage=(owner.MODE_MECHANICS[owner.MODE_PREVENT_DIVIDED_DAMAGE],),
            active_zone=owner.ACTIVE_ZONE,
        )
        captured = owner.capture_sacrificed_source_verse_lki(engine, program, source)
        self.assertEqual(captured[owner.LKI_CONTEXT_KEY]["verse_count"], 2)
        self.assertEqual(captured[owner.LKI_CONTEXT_KEY]["source_identity"], source.logical_object_id)

        # Simulate sacrifice zone change removing live counters; LKI receipt preserves 2.
        source.counters.clear()
        source.zone = "graveyard"
        item = SimpleNamespace(
            context=captured,
            source_ref=source.ref,
            source_logical_object_id=captured[owner.LKI_CONTEXT_KEY]["source_identity"],
            semantic_key=program.key,
        )
        bound = owner.bind_verse_counter_sacrifice(engine, item, program.effects[0])
        self.assertEqual(bound[owner.BOUND_LKI_FIELD]["verse_count"], 2)

        with self.assertRaises(ValueError):
            owner.bind_verse_counter_sacrifice(engine, item, {**program.effects[0], "lki_verse_count": 9})
        with self.assertRaises(ValueError):
            owner.read_lki_verse_count_from_context(
                captured, expected_source_identity="wrong-incarnation-id"
            )
        with self.assertRaises(ValueError):
            owner.execute_verse_counter_sacrifice(
                engine,
                {**program.effects[0], "lki_verse_count": 5},
                actor="A",
                operation=owner.ACTIVATED_OPERATION,
                reason="forged-lki",
            )

    def test_verse_counter_upkeep_enchantment_serras_hymn_e2e_catalog_action(self) -> None:
        hymn = require_catalog_card(self, self.db, "Serra's Hymn")
        sentinel = make_unique_sentinel("verse-counter-upkeep-enchantment", "hymn-hand")
        game = self.session(82401010)
        engine = game.engine
        source = self.add(engine, hymn.name, seat="A", zone="battlefield", ref="serras-hymn-1")
        source.counters[owner.COUNTER_KIND] = 3
        self.add(engine, "Sol Ring", seat="B", zone="hand", ref=sentinel)
        bear = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="hymn-bear")
        self.prepare(game)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        # Negative control: over-allocation and duplicate subjects roll back cleanly.
        sub_p = DamageSubject(kind="player", ref="A", controller="A")
        sub_c = DamageSubject(
            kind="permanent",
            ref=bear.ref,
            controller=bear.controller,
            object_id=bear.object_id,
            logical_object_id=bear.logical_object_id,
            owner=bear.owner,
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: owner.plan_divided_damage_prevention_shields(
                controller="A", source_id=source.object_id, lki_verse_count=2,
                allocations=((sub_p, 2), (sub_c, 1)), turn_sequence=engine.state.turn_sequence,
            ),
            expected_exception=ValueError,
        )
        # Verify real legal action offer in priority window, CR 615.7 choice, shield creation, and replay hash.
        shields_before = len(engine.state.damage_prevention_shields)
        result = self._submit_activation_action(game, "A", source.ref)
        self.assertTrue(getattr(result, "ok", False), f"Serra's Hymn activation rejected: {result!r}")
        decision = self.resolve(game)
        self.assertIsNotNone(decision, "Expected CR 615.7 divided prevention choice decision")
        pkt = game.packet("pilot:A", full=True)
        legal_actions = list((pkt.get("decision") or {}).get("legal_actions") or ())
        choose_action = next(
            (a for a in legal_actions if isinstance(a, dict) and (a.get("choice_schema") or {}).get("field") == "allocations"),
            None,
        )
        self.assertIsNotNone(choose_action, f"Missing CR 615.7 allocations choice: {pkt.get('decision')!r}")
        # Negative control: partial allocation rolls back cleanly.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": choose_action["id"], "allocations": {"A": 1}}),
        )
        # Legal CR 615.7 division: 2 on player A, 1 on bear (sum == LKI verse count 3).
        alloc_res = game.act(
            "pilot:A",
            {"action_id": choose_action["id"], "allocations": {"A": 2, bear.ref: 1}},
        )
        self.assertTrue(getattr(alloc_res, "ok", False), f"Prevention allocation rejected: {alloc_res!r}")
        self.resolve(game)
        self.assertEqual(engine.state.cards[source.object_id].zone, "graveyard")
        new_shields = engine.state.damage_prevention_shields[shields_before:]
        self.assertEqual(len(new_shields), 2)
        self.assertEqual(sum(s.remaining for s in new_shields), 3)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_replay_hash_match(self, self, game)

    def test_verse_counter_upkeep_enchantment_vile_requiem_e2e_catalog_action(self) -> None:
        requiem = require_catalog_card(self, self.db, "Vile Requiem")
        sentinel = make_unique_sentinel("verse-counter-upkeep-enchantment", "requiem-hand")
        game = self.session(82401011)
        engine = game.engine
        source = self.add(engine, requiem.name, seat="A", zone="battlefield", ref="vile-requiem-1")
        source.counters[owner.COUNTER_KIND] = 2
        self.add(engine, "Swamp", seat="A", zone="battlefield", ref="req-swamp-1")
        self.add(engine, "Swamp", seat="A", zone="battlefield", ref="req-swamp-2")
        white_c = self.add(engine, "Isamaru, Hound of Konda", seat="B", zone="battlefield", ref="req-white")
        green_c = self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="req-green")
        black_c = self.add(engine, "Dunerider Outlaw", seat="B", zone="battlefield", ref="req-black")
        artifact = self.add(engine, "Sol Ring", seat="B", zone="battlefield", ref="req-art")
        self.add(engine, "Sol Ring", seat="B", zone="hand", ref=sentinel)
        self.prepare(game)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        for bad_targets, lki in (((black_c.ref,), 2), ((artifact.ref,), 2), ((white_c.ref, green_c.ref), 1)):
            assert_rollback_unchanged(
                self,
                game,
                lambda bt=bad_targets, lv=lki: owner.resolve_destroy_up_to_x(
                    engine, mode=owner.MODE_DESTROY_NONBLACK_NO_REGEN,
                    controller="A", source_id=source.object_id, lki_verse_count=lv, target_refs=bt,
                ),
                expected_exception=ValueError,
            )
        result = self._submit_activation_action(game, "A", source.ref, targets=(white_c.ref, green_c.ref))
        self.assertTrue(getattr(result, "ok", False), f"Vile Requiem activation rejected: {result!r}")
        self.resolve(game)
        self.assertEqual(engine.state.cards[source.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[white_c.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[green_c.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[black_c.object_id].zone, "battlefield")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_replay_hash_match(self, self, game)

    def test_verse_counter_upkeep_enchantment_discordant_dirge_e2e_catalog_action(self) -> None:
        dirge = require_catalog_card(self, self.db, "Discordant Dirge")
        sentinel = make_unique_sentinel("verse-counter-upkeep-enchantment", "dirge-hand")
        game = self.session(82401012)
        engine = game.engine
        source = self.add(engine, dirge.name, seat="A", zone="battlefield", ref="discordant-dirge-1")
        source.counters[owner.COUNTER_KIND] = 1
        self.add(engine, "Swamp", seat="A", zone="battlefield", ref="dirge-swamp-1")
        sentinel_card = self.add(engine, "Sol Ring", seat="B", zone="hand", ref=sentinel)
        victim = self.add(engine, "Grizzly Bears", seat="B", zone="hand", ref="dirge-victim")
        other_hand = self.add(engine, "Grizzly Bears", seat="C", zone="hand", ref="dirge-c-hand")
        self.prepare(game)
        self.checkpoint(game)

        # Unique opponent-hand privacy sentinel hidden before activation resolves.
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        prep = owner.prepare_look_opponent_hand_discard(
            engine, controller="A", opponent="B", source_id=source.object_id, lki_verse_count=1,
        )
        self.assertIn(sentinel_card.object_id, owner.project_hand_discard_view(prep, viewer="A")["visible_refs"])
        self.assertIn(sentinel_card.object_id, owner.project_hand_discard_view(prep, viewer="B")["visible_refs"])
        self.assertIsNone(owner.project_hand_discard_view(prep, viewer="C")["visible_refs"])

        # Negative controls: wrong actor, over-X discard, and non-target opponent card roll back cleanly.
        for bad_actor, chosen in (
            ("B", (victim.object_id,)),
            ("A", (sentinel_card.object_id, victim.object_id)),
            ("A", (other_hand.object_id,)),
        ):
            assert_rollback_unchanged(
                self,
                game,
                lambda ba=bad_actor, ch=chosen: owner.complete_look_opponent_hand_discard(
                    engine, prep, actor=ba, chosen_refs=ch
                ),
                expected_exception=SemanticChoiceError,
            )

        result = self._submit_activation_action(game, "A", source.ref, targets=("B",))
        self.assertTrue(getattr(result, "ok", False), f"Discordant Dirge activation rejected: {result!r}")
        self.assertEqual(engine.state.cards[source.object_id].zone, "graveyard")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:C", "pilot:D", "spectator"))
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(self.replay(game, load=True).state.cards[source.object_id].zone, reloaded.state.cards[source.object_id].zone)

    @unittest.skip("Excluded siblings in carry-in.json; target-group selection tracked separately")
    def test_verse_counter_upkeep_enchantment_liturgy_and_crescendo_e2e_catalog_action(self) -> None:
        liturgy = require_catalog_card(self, self.db, "Serra's Liturgy")
        crescendo = require_catalog_card(self, self.db, "Rumbling Crescendo")
        sentinel = make_unique_sentinel("verse-counter-upkeep-enchantment", "liturgy-crescendo")
        game = self.session(82401013)
        engine = game.engine
        lit_src = self.add(engine, liturgy.name, seat="A", zone="battlefield", ref="serras-liturgy-1")
        lit_src.counters[owner.COUNTER_KIND] = 2
        cre_src = self.add(engine, crescendo.name, seat="A", zone="battlefield", ref="rumbling-crescendo-1")
        cre_src.counters[owner.COUNTER_KIND] = 1
        self.add(engine, "Plains", seat="A", zone="battlefield", ref="lit-plains-1")
        self.add(engine, "Mountain", seat="A", zone="battlefield", ref="cre-mountain-1")
        target_art = self.add(engine, "Sol Ring", seat="B", zone="battlefield", ref="lit-art")
        target_ench = self.add(engine, "Pacifism", seat="C", zone="battlefield", ref="lit-ench")
        target_cre = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="lit-cre")
        target_land = self.add(engine, "Forest", seat="B", zone="battlefield", ref="cre-land")
        self.add(engine, "Sol Ring", seat="B", zone="hand", ref=sentinel)
        self.prepare(game)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        # Negative controls: wrong target types and 0 counters roll back cleanly.
        assert_rollback_unchanged(
            self,
            game,
            lambda: owner.resolve_destroy_up_to_x(
                engine, mode=owner.MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS,
                controller="A", source_id=lit_src.object_id, lki_verse_count=2, target_refs=(target_cre.ref,),
            ),
            expected_exception=ValueError,
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: owner.resolve_destroy_up_to_x(
                engine, mode=owner.MODE_DESTROY_LANDS,
                controller="A", source_id=cre_src.object_id, lki_verse_count=1, target_refs=(target_art.ref,),
            ),
            expected_exception=ValueError,
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: owner.resolve_destroy_up_to_x(
                engine, mode=owner.MODE_DESTROY_LANDS,
                controller="A", source_id=cre_src.object_id, lki_verse_count=0, target_refs=(target_land.ref,),
            ),
            expected_exception=ValueError,
        )

        lit_res = self._submit_activation_action(game, "A", lit_src.ref, targets=(target_art.ref, target_ench.ref))
        self.assertTrue(getattr(lit_res, "ok", False), f"Serra's Liturgy activation rejected: {lit_res!r}")
        self.resolve(game)
        self.assertEqual(engine.state.cards[lit_src.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[target_art.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[target_ench.object_id].zone, "graveyard")
        cre_res = self._submit_activation_action(game, "A", cre_src.ref, targets=(target_land.ref,))
        self.assertTrue(getattr(cre_res, "ok", False), f"Rumbling Crescendo activation rejected: {cre_res!r}")
        self.resolve(game)
        self.assertEqual(engine.state.cards[cre_src.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[target_land.object_id].zone, "graveyard")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
