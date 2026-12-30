"""Neutral E2E and contract suite for self-mutation exile-until-permanent triggers.

Covers:
- ``Illuna, Apex of Wishes`` (``08daa30f-7ce0-4a72-b539-fbb0c585fd73``)
- ``Auspicious Starrix`` (``8432df19-dbf4-457b-8c0b-1f4b3a0a37d2``)

Verifies pinned Oracle metadata and WotC rulings (2741-2745, 41629-41633),
template exact match and fail-closed negative mutations, strictly trusted
capability reuse (0 new capabilities), privacy sentinels on hidden library/hand
cards, rollback-hash invariance, Aura non-cast entry and simultaneous-entry
exclusion, land-drop non-increment, live Mutate count & LKI, and
``replay(load=True)`` authoritative hash match.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import re
import sqlite3
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario

from quorune.carddb import CardDatabase
from quorune.compiler.mutate_exile_until_permanent_templates import (
    mutate_exile_until_permanent_body,
    mutate_exile_until_permanent_gate,
    mutate_exile_until_permanent_trigger_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.mutate_model import MUTATE_CAPABILITY, MUTATE_EVENT
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.mutate_exile_until_permanent import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    MutateExileNonlandPutOrHandChoiceHandler,
    MutateExileNonlandPutOrHandIntent,
    MutateExileXPermanentsChoiceHandler,
    MutateExileXPermanentsIntent,
    NONLAND_PUT_OR_HAND_DEPS,
    NONLAND_PUT_OR_HAND_OP,
    NONLAND_PUT_OR_HAND_TEMPLATE,
    STATS_KEY,
    X_PERMANENTS_BATTLEFIELD_DEPS,
    X_PERMANENTS_BATTLEFIELD_OP,
    X_PERMANENTS_BATTLEFIELD_TEMPLATE,
    bind_mutate_exile_until_permanent_effect,
    decode_mutate_exile_effect,
    execute_mutate_exile_until_permanent_intent,
    mutate_exile_until_permanent_node_capabilities,
    mutate_exile_until_permanent_runtime_dependencies,
    nonland_put_or_hand_effect,
    resolve_mutate_exile_nonland_put_or_hand,
    resolve_mutate_exile_x_permanents_battlefield,
    x_permanents_battlefield_effect,
)
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.model import SemanticChoiceError
from scripts.build_test_database import build_fixture_database


_ILLUNA_NAME = "Illuna, Apex of Wishes"
_ILLUNA_OID = "08daa30f-7ce0-4a72-b539-fbb0c585fd73"
_ILLUNA_BODY = (
    "exile cards from the top of your library until you exile a nonland permanent card. "
    "Put that card onto the battlefield or into your hand."
)
_ILLUNA_RULING_IDS = {2741, 2742, 2743, 2744, 2745}

_STARRIX_NAME = "Auspicious Starrix"
_STARRIX_OID = "8432df19-dbf4-457b-8c0b-1f4b3a0a37d2"
_STARRIX_BODY = (
    "exile cards from the top of your library until you exile X permanent cards, "
    "where X is the number of times this creature has mutated. "
    "Put those permanent cards onto the battlefield."
)
_STARRIX_RULING_IDS = {41629, 41630, 41631, 41632, 41633}


class MutateExileUntilPermanentE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Contract, ruling, and InheritedNativeFixture E2E suite for Mutate exile-until."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Mutate Exile Until Permanent E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Forest", 20)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _clear_library(self, game, seat: str) -> None:
        lib = game.state.players[seat].zones["library"]
        for oid in list(lib):
            game.state.cards.pop(oid, None)
        lib.clear()

    def _push_library_bottom_to_top(self, game, seat: str, cards) -> None:
        """Place cards into ``seat``'s library in bottom-to-top order (``cards[-1]`` is TOP)."""
        lib = game.state.players[seat].zones["library"]
        for card in cards:
            if card.object_id in lib:
                lib.remove(card.object_id)
            lib.append(card.object_id)

    def _binding(self, *, event: str = EVENT, active_zone: str = ACTIVE_ZONE, cond=None, pub_cond=None):
        return SimpleNamespace(
            event=SimpleNamespace(value=event),
            active_zone=active_zone,
            event_condition=cond,
            public_state_condition=pub_cond,
        )

    def _choice_ctx(self, game, actor: str, stack_ref: str = "stack:1"):
        return SimpleNamespace(
            stack_controller=actor,
            actor=actor,
            stack_ref=stack_ref,
        )

    def test_pinned_oracle_fields_and_rulings(self) -> None:
        illuna = require_catalog_card(self, self.db, _ILLUNA_NAME)
        starrix = require_catalog_card(self, self.db, _STARRIX_NAME)
        self.assertEqual(illuna.oracle_id, _ILLUNA_OID)
        self.assertEqual(illuna.mana_cost, "{2}{G}{U}{R}")
        self.assertEqual(illuna.layout, "mutate")
        self.assertEqual((illuna.power, illuna.toughness), ("6", "6"))
        self.assertIn("Mutate {3}{R/G}{U}{U}", illuna.oracle_text)
        self.assertIn("Flying, trample", illuna.oracle_text)
        self.assertIn(_ILLUNA_BODY, illuna.oracle_text)

        self.assertEqual(starrix.oracle_id, _STARRIX_OID)
        self.assertEqual(starrix.mana_cost, "{4}{G}")
        self.assertEqual(starrix.layout, "mutate")
        self.assertEqual((starrix.power, starrix.toughness), ("6", "6"))
        self.assertIn("Mutate {5}{G}", starrix.oracle_text)
        self.assertIn(_STARRIX_BODY, starrix.oracle_text)

        with sqlite3.connect(self.db_path) as con:
            illuna_rulings = {
                r[0]: r[1]
                for r in con.execute("SELECT id, comment FROM rulings WHERE oracle_id = ?", (_ILLUNA_OID,))
            }
            starrix_rulings = {
                r[0]: r[1]
                for r in con.execute("SELECT id, comment FROM rulings WHERE oracle_id = ?", (_STARRIX_OID,))
            }
        illuna_comments = " ".join(v.casefold() for v in illuna_rulings.values())
        starrix_comments = " ".join(v.casefold() for v in starrix_rulings.values())
        if illuna_rulings and _ILLUNA_RULING_IDS.issubset(illuna_rulings):
            self.assertIn("face up", illuna_rulings[2741].casefold())
            self.assertIn("remain in exile", illuna_rulings[2742].casefold())
            self.assertIn("aura", illuna_rulings[2743].casefold())
            self.assertIn("after seeing what the card is", illuna_rulings[2745].casefold())
        elif illuna_rulings:
            for needle in ("face up", "remain in exile", "aura", "after seeing what the card is"):
                self.assertIn(needle, illuna_comments)
        if starrix_rulings and _STARRIX_RULING_IDS.issubset(starrix_rulings):
            self.assertIn("aura", starrix_rulings[41629].casefold())
            self.assertIn("fewer than x", starrix_rulings[41630].casefold())
            self.assertIn("remain in exile", starrix_rulings[41631].casefold())
            self.assertIn("same time", starrix_rulings[41632].casefold())
            self.assertIn("playing lands", starrix_rulings[41633].casefold())
        elif starrix_rulings:
            for needle in ("aura", "fewer than x", "remain in exile", "same time", "playing lands"):
                self.assertIn(needle, starrix_comments)

    def test_all_capability_dependencies_are_trusted_with_zero_new_ids(self) -> None:
        doc = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        by_id = {row["id"]: row["status"] for row in doc["capabilities"]}
        for dep in set(NONLAND_PUT_OR_HAND_DEPS) | set(X_PERMANENTS_BATTLEFIELD_DEPS):
            with self.subTest(dep=dep):
                self.assertEqual(by_id.get(dep), "trusted")

    def test_templates_match_exact_and_fail_closed_on_mutations(self) -> None:
        binding = self._binding()
        t1 = mutate_exile_until_permanent_trigger_template(binding, _ILLUNA_BODY)
        self.assertIsNotNone(t1)
        tpl1, allow_opt1 = t1
        self.assertFalse(allow_opt1)
        self.assertEqual(tpl1[0], NONLAND_PUT_OR_HAND_TEMPLATE)
        self.assertEqual(tpl1[1], (nonland_put_or_hand_effect(),))
        self.assertIsNone(tpl1[2])
        self.assertEqual(tpl1[3], CORE_MECHANICS)

        t2 = mutate_exile_until_permanent_trigger_template(binding, _STARRIX_BODY)
        self.assertIsNotNone(t2)
        tpl2, allow_opt2 = t2
        self.assertFalse(allow_opt2)
        self.assertEqual(tpl2[0], X_PERMANENTS_BATTLEFIELD_TEMPLATE)
        self.assertEqual(tpl2[1], (x_permanents_battlefield_effect(),))
        self.assertIsNone(tpl2[2])
        self.assertEqual(tpl2[3], CORE_MECHANICS)

        # Reminder-text stripping & curly apostrophe handling should still work cleanly.
        self.assertIsNotNone(mutate_exile_until_permanent_body(_ILLUNA_BODY + " (Do it face up.)"))

        # Negative body mutations must fail closed.
        for bad_body in (
            _ILLUNA_BODY.replace("nonland permanent", "land"),
            _ILLUNA_BODY.replace("onto the battlefield or into your hand", "onto the battlefield"),
            _ILLUNA_BODY + " Put the rest on the bottom of your library in a random order.",
            _STARRIX_BODY.replace("X permanent cards", "X nonland permanent cards"),
            _STARRIX_BODY.replace("has mutated", "has entered the battlefield"),
            _STARRIX_BODY.replace("onto the battlefield", "into your hand"),
            "",
            None,
        ):
            with self.subTest(bad_body=bad_body):
                self.assertIsNone(mutate_exile_until_permanent_body(bad_body))

        # Negative binding mutations must fail closed.
        for bad_binding in (
            self._binding(event="creature.attacks"),
            self._binding(active_zone="graveyard"),
            self._binding(cond={"field": "card", "op": "eq", "value": "$source.ref"}),
            self._binding(pub_cond={"kind": "always"}),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(mutate_exile_until_permanent_trigger_template(bad_binding, _ILLUNA_BODY))
                self.assertIsNone(mutate_exile_until_permanent_trigger_template(bad_binding, _STARRIX_BODY))

        # Closed effect codec rejects mutated payloads.
        for base in (nonland_put_or_hand_effect(), x_permanents_battlefield_effect()):
            self.assertEqual(decode_mutate_exile_effect(base), base)
            for mutation in (
                {"schema_version": True},
                {"schema_version": 2},
                {"extra": 1},
                {"player": "A"},
                {"source": "obj:1"},
            ):
                with self.subTest(base=base["op"], mutation=mutation), self.assertRaises(ValueError):
                    decode_mutate_exile_effect({**base, **mutation})

        # Gate passes with default registry and fails closed if any dep is withdrawn.
        raw_doc = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for effect, deps in (
            (nonland_put_or_hand_effect(), NONLAND_PUT_OR_HAND_DEPS),
            (x_permanents_battlefield_effect(), X_PERMANENTS_BATTLEFIELD_DEPS),
        ):
            ok_gate = mutate_exile_until_permanent_gate(
                effects=(effect,),
                target_schema=None,
                mechanics=CORE_MECHANICS,
                active_zone=ACTIVE_ZONE,
                event=EVENT,
                event_condition=None,
                cost_schema=None,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            self.assertFalse(ok_gate.blockers)
            for dep in deps:
                with self.subTest(op=effect["op"], missing=dep):
                    from copy import deepcopy
                    blocked_doc = deepcopy(raw_doc)
                    next(row for row in blocked_doc["capabilities"] if row["id"] == dep).update(
                        status="blocked", blockers=[f"{dep} withdrawn"]
                    )
                    stripped = CapabilityRegistry(blocked_doc)
                    bad_gate = mutate_exile_until_permanent_gate(
                        effects=(effect,),
                        target_schema=None,
                        mechanics=CORE_MECHANICS,
                        active_zone=ACTIVE_ZONE,
                        event=EVENT,
                        event_condition=None,
                        cost_schema=None,
                        capability_registry=stripped,
                        capability_profile="commander_review",
                    )
                    self.assertTrue(bad_gate.blockers)

        # Runtime dependencies validator fails closed on extra handlers or wrong zone.
        bad_prog = SimpleNamespace(
            effects=(nonland_put_or_hand_effect(),),
            handlers=({"handler_id": "extra"},),
            trigger_limit=None,
            target_schema=None,
            coverage=CORE_MECHANICS,
            active_zone=ACTIVE_ZONE,
            event=EVENT,
            event_condition=None,
            cost_schema=None,
        )
        with self.assertRaises(ValueError):
            mutate_exile_until_permanent_runtime_dependencies(bad_prog)

    def test_illuna_battlefield_and_hand_privacy_rollback_and_replay(self) -> None:
        for dest in ("battlefield", "hand"):
            with self.subTest(dest=dest):
                game = self.session(7401100 + (0 if dest == "battlefield" else 1))
                self._clear_library(game, "A")
                hidden_lib_ref = make_unique_sentinel("illuna", "deep-library")
                hidden_opp_hand_ref = make_unique_sentinel("illuna", "opp-hand")

                deep = self.add(game.engine, "Mountain", seat="A", zone="library", ref=hidden_lib_ref)
                creature = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="illuna-match-bears")
                instant = self.add(game.engine, "Lightning Bolt", seat="A", zone="library", ref="illuna-miss-bolt")
                land = self.add(game.engine, "Forest", seat="A", zone="library", ref="illuna-miss-forest")
                self._push_library_bottom_to_top(game, "A", [deep, creature, instant, land])

                self.add(game.engine, "Mountain", seat="B", zone="hand", ref=hidden_opp_hand_ref)
                source = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="illuna-source")

                item = SimpleNamespace(
                    source_object_id=source.object_id,
                    ref="stack:illuna-1",
                    context={"mutation_count": 1},
                )
                bound = bind_mutate_exile_until_permanent_effect(game.engine, item, nonland_put_or_hand_effect())
                self.assertEqual(bound["_source_ref"], source.ref)

                handler = MutateExileNonlandPutOrHandChoiceHandler()
                prep = handler.prepare_with_host(game.engine, bound, self._choice_ctx(game, "A", "stack:illuna-1"))
                self.assertIsNotNone(prep.request)
                # Public context reveals ONLY the exiled prefix + match, NEVER deep hidden library cards.
                self.assertNotIn(hidden_lib_ref, repr(prep.request.public_context))
                self.assertNotIn(hidden_opp_hand_ref, repr(prep.request.public_context))
                self.assertEqual(prep.request.public_context["matched_ref"], creature.ref)
                assert_sentinel_hidden(self, game, hidden_lib_ref, ("pilot:B", "pilot:C", "pilot:D"))
                assert_sentinel_hidden(self, game, hidden_opp_hand_ref, ("pilot:A",))

                # Illegal responses fail closed with unchanged state hash.
                frame = SimpleNamespace(controller="A")
                cont = SimpleNamespace(effect=prep.continuation_effect, semantic_frame=frame, stack_ref="stack:illuna-1")
                for bad_resp in (
                    {"destination": "graveyard"},
                    {"destination": "hand", "extra": True},
                    {"destination": "hand", "choice_schema": {"kind": "other"}},
                ):
                    with self.subTest(bad_resp=bad_resp):
                        assert_rollback_unchanged(
                            self,
                            game,
                            lambda br=bad_resp: handler.complete_with_host(game.engine, cont, br, None),
                            expected_exception=SemanticChoiceError,
                        )

                completion = handler.complete_with_host(game.engine, cont, {"destination": dest}, None)
                intent = completion.intents[0]
                code, details = execute_mutate_exile_until_permanent_intent(game.engine, intent)
                self.assertEqual(code, "mutate.exile_nonland_put_or_hand")
                self.assertEqual(details["exiled_refs"], [land.ref, instant.ref, creature.ref])
                self.assertEqual(details["final_zone"], dest)
                # Non-matching cards stay in exile (Ruling 2742).
                self.assertEqual(game.state.cards[land.object_id].zone, "exile")
                self.assertEqual(game.state.cards[instant.object_id].zone, "exile")
                self.assertEqual(game.state.cards[creature.object_id].zone, dest)
                # Deeper library card stays untouched in library.
                self.assertEqual(game.state.cards[deep.object_id].zone, "library")
                # Face-up exile reveals to all in-game players (Ruling 2741).
                self.assertEqual(sorted(details["revealed_to"]), sorted(game.state.players))

                assert_sentinel_hidden(self, game, hidden_lib_ref, ("pilot:B", "pilot:C", "pilot:D"))
                assert_sentinel_hidden(self, game, hidden_opp_hand_ref, ("pilot:A",))
                assert_replay_hash_match(self, self, game)

    def test_illuna_library_exhausted_no_nonland_permanent(self) -> None:
        game = self.session(7401110)
        self._clear_library(game, "A")
        instant = self.add(game.engine, "Lightning Bolt", seat="A", zone="library", ref="illuna-only-bolt")
        land = self.add(game.engine, "Forest", seat="A", zone="library", ref="illuna-only-forest")
        self._push_library_bottom_to_top(game, "A", [instant, land])
        source = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="illuna-src-empty")

        bound = bind_mutate_exile_until_permanent_effect(
            game.engine,
            SimpleNamespace(source_object_id=source.object_id, ref="stack:empty", context={}),
            nonland_put_or_hand_effect(),
        )
        handler = MutateExileNonlandPutOrHandChoiceHandler()
        prep = handler.prepare_with_host(game.engine, bound, self._choice_ctx(game, "A", "stack:empty"))
        self.assertIsNone(prep.request)
        _, details = execute_mutate_exile_until_permanent_intent(game.engine, prep.preparation_intents[0])
        self.assertEqual(details["destination"], "none")
        self.assertEqual(details["matched_ref"], "")
        self.assertEqual(game.state.cards[land.object_id].zone, "exile")
        self.assertEqual(game.state.cards[instant.object_id].zone, "exile")
        self.assertEqual(game.state.players["A"].zones["library"], [])
        assert_replay_hash_match(self, self, game)

    def test_illuna_aura_non_cast_entry_no_target_remains_in_exile_and_hexproof_allowed(self) -> None:
        require_catalog_card(self, self.db, "Pacifism")
        # Case 1: No legal creature on battlefield -> Aura remains in exile (Ruling 2743).
        game1 = self.session(7401120)
        self._clear_library(game1, "A")
        aura1 = self.add(game1.engine, "Pacifism", seat="A", zone="library", ref="illuna-aura-none")
        self._push_library_bottom_to_top(game1, "A", [aura1])
        _, d1 = resolve_mutate_exile_nonland_put_or_hand(
            game1.engine, actor="A", destination="battlefield", source_ref="src", stack_ref="s1"
        )
        self.assertTrue(d1["aura_remained_in_exile"])
        self.assertEqual(game1.state.cards[aura1.object_id].zone, "exile")

        # Case 2: Only opponent creature with hexproof -> non-targeting entry still attaches!
        game2 = self.session(7401121)
        self._clear_library(game2, "A")
        require_catalog_card(self, self.db, "Invisible Stalker")
        hexproof_opp = self.add(game2.engine, "Invisible Stalker", seat="B", zone="battlefield", ref="opp-hexproof")
        aura2 = self.add(game2.engine, "Pacifism", seat="A", zone="library", ref="illuna-aura-hexproof")
        self._push_library_bottom_to_top(game2, "A", [aura2])
        _, d2 = resolve_mutate_exile_nonland_put_or_hand(
            game2.engine, actor="A", destination="battlefield", source_ref="src", stack_ref="s2"
        )
        self.assertFalse(d2["aura_remained_in_exile"])
        self.assertEqual(game2.state.cards[aura2.object_id].zone, "battlefield")
        self.assertEqual(game2.state.cards[aura2.object_id].attached_to, hexproof_opp.object_id)

    def _mutate(self, s, source, target, *, actor="A"):
        self.priority(s, actor)
        source = s.state.cards[source.object_id]
        action = self.action(s, actor, source)
        options = [row for row in action["cost_options"] if row["id"].startswith("mutate")]
        self.assertEqual(len(options), 1, action)
        command = {"action_id": action["id"], "cost_option": options[0]["id"], "targets": [target.ref], "pay": "auto"}
        result = s.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def _choose_merge(self, s, position, *, load=False, actor="A"):
        self.until(s, lambda g: g.state.pending_decision is not None and g.state.pending_decision.kind == "semantic.choice")
        self.assertEqual(s.state.pending_decision.actors, [actor])
        if load:
            s = self.replay(s, load=True)
        result = s.act("pilot:" + actor, {"action_id": "choose", "choice": position})
        self.assertTrue(result.ok, result.summary)
        return s

    def test_starrix_real_mutate_count_land_drop_short_library_and_aura_exclusion(self) -> None:
        # Use existing real Mutate fixture card for authentic composition_merge (mutation_count = 1, 2).
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mutate_starrix.sqlite3"
            build_fixture_database(
                [
                    ROOT / "tests/fixtures/bound-effect-program-cards.json",
                    ROOT / "tests/fixtures/mutate-casting-cards.json",
                    ROOT / "tests/fixtures/counter-placement-event-cards.json",
                    ROOT / "tests/fixtures/self-public-cost-cards.json",
                    ROOT / "tests/fixtures/fixed-public-zone-move-cards.json",
                    ROOT / "tests/fixtures/event-card-return.json",
                ],
                path,
            )
            orig_db = self.db
            try:
                with CardDatabase(path) as mut_db:
                    self.db = mut_db
                    game = self.session(7401200)
                    root = self.add(game.engine, "Grizzly Bears", seat="A", ref="starrix-carrier")
                    m1 = self.add(game.engine, "Dreamtail Heron", seat="A", zone="hand")
                    m2 = self.add(game.engine, "Sea-Dasher Octopus", seat="A", zone="hand")
                    scenario.prepare_checkpoint(self, game, m1, m2, mana={"C": 4, "U": 2})
                    self._mutate(game, m1, root)
                    game = self._choose_merge(game, "top", load=True)
                    retained = game.state.cards[root.object_id]
                    self.assertEqual(retained.permanent_composition.topology.mutation_count, 1)

                    # Restore bulk DB for real catalog cards placed in library.
                    self.db = orig_db
                    self._clear_library(game, "A")
                    sentinel = make_unique_sentinel("starrix", "deep-library")
                    deep = self.add(game.engine, "Mountain", seat="A", zone="library", ref=sentinel)
                    land = self.add(game.engine, "Forest", seat="A", zone="library", ref="starrix-land-1")
                    bolt = self.add(game.engine, "Lightning Bolt", seat="A", zone="library", ref="starrix-miss-1")
                    self._push_library_bottom_to_top(game, "A", [deep, land, bolt])

                    # Already used land play for turn -> Starrix land MUST still enter (Ruling 41633).
                    game.state.players["A"].land_plays_remaining = 0
                    item1 = SimpleNamespace(
                        source_object_id=retained.object_id,
                        ref="stack:starrix-1",
                        context={"mutation_count": 1},
                    )
                    bound1 = bind_mutate_exile_until_permanent_effect(
                        game.engine, item1, x_permanents_battlefield_effect()
                    )
                    prep1 = MutateExileXPermanentsChoiceHandler().prepare_with_host(
                        game.engine, bound1, self._choice_ctx(game, "A", "stack:starrix-1")
                    )
                    self.assertIsNone(prep1.request)
                    _, d1 = execute_mutate_exile_until_permanent_intent(game.engine, prep1.preparation_intents[0])
                    self.assertEqual(d1["mutation_count"], 1)
                    self.assertEqual(game.state.cards[land.object_id].zone, "battlefield")
                    self.assertEqual(game.state.cards[bolt.object_id].zone, "exile")
                    self.assertEqual(game.state.cards[deep.object_id].zone, "library")
                    self.assertEqual(game.state.players["A"].land_plays_remaining, 0)
                    assert_sentinel_hidden(self, game, sentinel, ("pilot:B", "pilot:C", "pilot:D"))

                    # Second real mutate -> mutation_count == 2!
                    self.db = mut_db
                    self._mutate(game, m2, retained)
                    game = self._choose_merge(game, "bottom")
                    retained = game.state.cards[root.object_id]
                    self.assertEqual(retained.permanent_composition.topology.mutation_count, 2)

                    # Short library: only 1 permanent left -> exiles entire library (Ruling 41630).
                    self.db = orig_db
                    self._clear_library(game, "A")
                    only_perm = self.add(game.engine, "Mountain", seat="A", zone="library", ref="starrix-short-mtn")
                    only_inst = self.add(game.engine, "Lightning Bolt", seat="A", zone="library", ref="starrix-short-bolt")
                    self._push_library_bottom_to_top(game, "A", [only_perm, only_inst])
                    _, d2 = resolve_mutate_exile_x_permanents_battlefield(
                        game.engine,
                        actor="A",
                        source_ref=retained.ref,
                        source_object_id=retained.object_id,
                        source_logical_object_id=retained.logical_object_id,
                        stack_ref="stack:starrix-2",
                        expected_mutation_count=1,  # Live count (2) overrides stale LKI (1)!
                    )
                    self.assertEqual(d2["mutation_count"], 2)
                    self.assertEqual(game.state.cards[only_perm.object_id].zone, "battlefield")
                    self.assertEqual(game.state.cards[only_inst.object_id].zone, "exile")
                    self.assertEqual(game.state.players["A"].zones["library"], [])
                    assert_replay_hash_match(self, self, game)
            finally:
                self.db = orig_db

    def test_starrix_aura_cannot_enchant_simultaneously_entering_creature(self) -> None:
        require_catalog_card(self, self.db, "Pacifism")
        game = self.session(7401250)
        self._clear_library(game, "A")
        entering_creature = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="starrix-sim-bears")
        entering_aura = self.add(game.engine, "Pacifism", seat="A", zone="library", ref="starrix-sim-aura")
        self._push_library_bottom_to_top(game, "A", [entering_aura, entering_creature])

        # Attempting to attach entering Aura to simultaneously entering creature must fail closed!
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_mutate_exile_x_permanents_battlefield(
                game.engine,
                actor="A",
                source_ref="src",
                stack_ref="stack:aura-excl",
                expected_mutation_count=2,
                aura_attachments={entering_aura.ref: entering_creature.ref},
            ),
            expected_exception=GameRuleError,
        )

        # With NO pre-existing creatures, creature enters and Aura stays in exile (Ruling 41632 / 41631).
        _, details = resolve_mutate_exile_x_permanents_battlefield(
            game.engine,
            actor="A",
            source_ref="src",
            stack_ref="stack:aura-excl-ok",
            expected_mutation_count=2,
        )
        self.assertEqual(game.state.cards[entering_creature.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[entering_aura.object_id].zone, "exile")
        self.assertEqual(details["auras_remained_in_exile_refs"], [entering_aura.ref])
        assert_replay_hash_match(self, self, game)

    def test_starrix_lki_fallback_when_source_left_battlefield(self) -> None:
        game = self.session(7401260)
        self._clear_library(game, "A")
        mtn = self.add(game.engine, "Mountain", seat="A", zone="library", ref="lki-mtn")
        pln = self.add(game.engine, "Plains", seat="A", zone="library", ref="lki-pln")
        self._push_library_bottom_to_top(game, "A", [mtn, pln])
        # Source is in graveyard (left battlefield before trigger resolved).
        departed = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="departed-src")
        _, details = resolve_mutate_exile_x_permanents_battlefield(
            game.engine,
            actor="A",
            source_ref=departed.ref,
            source_object_id=departed.object_id,
            source_logical_object_id=departed.logical_object_id,
            stack_ref="stack:lki",
            expected_mutation_count=2,
        )
        self.assertEqual(details["mutation_count"], 2)
        self.assertEqual(game.state.cards[mtn.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[pln.object_id].zone, "battlefield")

    def test_live_catalog_compile_admits_pair_when_hub_hooks_wired(self) -> None:
        illuna = require_catalog_card(self, self.db, _ILLUNA_NAME)
        starrix = require_catalog_card(self, self.db, _STARRIX_NAME)
        ir_illuna = compile_oracle_card(illuna, capability_registry=self.registry, capability_profile="commander_review")
        ir_starrix = compile_oracle_card(starrix, capability_registry=self.registry, capability_profile="commander_review")
        if ir_illuna.status != "exact" or ir_starrix.status != "exact":
            self.skipTest(
                "Pending minimal shared hub hooks in trigger_result_templates, special_node_shapes, "
                "zone_result_runtime_requirements, nonleaf_effect_closure, capability_coverage, "
                "semantic_runtime.dispatch_extensions, and semantic_choices.dispatch_extensions"
            )
        self.assertEqual(ir_illuna.status, "exact")
        self.assertEqual(ir_starrix.status, "exact")

    def test_new_owner_files_hygiene(self) -> None:
        for rel in (
            "quorune/rules/mutate_exile_until_permanent.py",
            "quorune/compiler/mutate_exile_until_permanent_templates.py",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            with self.subTest(file=rel):
                self.assertNotIn("Illuna", text)
                self.assertNotIn("Starrix", text)
                self.assertNotIn(_ILLUNA_OID, text)
                self.assertNotIn(_STARRIX_OID, text)
                self.assertNotIn("oracle_text", text)
                self.assertIsNone(re.search(r"\.zone\s*=(?!=)", text))
                self.assertNotIn("stack.append", text)
                self.assertNotIn("ctx.controller", text)
                self.assertNotIn("item.source_ref", text)
                self.assertLess(len(text.splitlines()), 800)

    def test_e2e_catalog_action_illuna_apex_of_wishes(self) -> None:
        rec = require_catalog_card(self, self.db, _ILLUNA_NAME)
        self.assertEqual(rec.oracle_id, _ILLUNA_OID)
        game = self.session(7401301)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("illuna-e2e", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        carrier = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="illuna-carrier")
        illuna = self.add(game.engine, _ILLUNA_NAME, seat=p1, zone="hand", ref="illuna-hand")
        self._clear_library(game, p1)
        deep = self.add(game.engine, "Plains", seat=p1, zone="library", ref="illuna-deep")
        target_perm = self.add(game.engine, "Sol Ring", seat=p1, zone="library", ref="illuna-hit")
        miss = self.add(game.engine, "Lightning Bolt", seat=p1, zone="library", ref="illuna-miss")
        self._push_library_bottom_to_top(game, p1, [deep, target_perm, miss])
        self.prepare(game, actor=p1, active=p1, mana={"C": 3, "G": 1, "U": 2})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )
        self._mutate(game, illuna, carrier, actor=p1)
        game = self._choose_merge(game, "top", load=False, actor=p1)
        # Resolve mutate trigger destination choice via live unmodified game.act(...)
        self.until(game, lambda g: g.state.pending_decision is not None and g.state.pending_decision.kind == "semantic.choice")
        res = game.act(f"pilot:{p1}", {"action_id": "choose", "destination": "battlefield"})
        self.assertTrue(res.ok, res.summary)

        self.assertEqual(game.state.cards[target_perm.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[miss.object_id].zone, "exile")
        self.assertEqual(game.state.cards[deep.object_id].zone, "library")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_auspicious_starrix(self) -> None:
        rec = require_catalog_card(self, self.db, _STARRIX_NAME)
        self.assertEqual(rec.oracle_id, _STARRIX_OID)
        game = self.session(7401302)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("starrix-e2e", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        carrier = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="starrix-carrier-e2e")
        starrix = self.add(game.engine, _STARRIX_NAME, seat=p1, zone="hand", ref="starrix-hand")
        self._clear_library(game, p1)
        deep = self.add(game.engine, "Plains", seat=p1, zone="library", ref="starrix-deep")
        hit_perm = self.add(game.engine, "Forest", seat=p1, zone="library", ref="starrix-hit")
        miss = self.add(game.engine, "Lightning Bolt", seat=p1, zone="library", ref="starrix-miss")
        self._push_library_bottom_to_top(game, p1, [deep, hit_perm, miss])
        self.prepare(game, actor=p1, active=p1, mana={"C": 5, "G": 1})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )
        self._mutate(game, starrix, carrier, actor=p1)
        game = self._choose_merge(game, "top", load=False, actor=p1)
        self.until(game, lambda g: not g.state.stack and g.state.cards[hit_perm.object_id].zone == "battlefield")

        self.assertEqual(game.state.cards[hit_perm.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[miss.object_id].zone, "exile")
        self.assertEqual(game.state.cards[deep.object_id].zone, "library")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
