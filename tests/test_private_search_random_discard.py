from __future__ import annotations

"""Pinned Gamble detection and real private-search and cold-replay witnesses."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from common import ROOT, keep_all
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.library_order_model import SHUFFLE_OPERATION
from quorune.library_search_model import (
    PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY,
    PRIVATE_SEARCH_RANDOM_DISCARD_MECHANIC,
)
from quorune.model import GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.random_discard import RANDOM_DISCARD_OPERATION
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.search_random_discard import private_search_random_discard_runtime_dependencies
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database

ORACLE = "a54f0869-94c8-42af-9080-166efb9486a4"
TEMPLATE = "private-library-search-random-discard-v1"
OPERATIONS = ("search", RANDOM_DISCARD_OPERATION, SHUFFLE_OPERATION)
FIXTURE = ROOT / "tests/fixtures/private-search-random-discard-cards.json"
BASE_CARDS = ROOT / "tests/fixtures/bound-effect-program-cards.json"
OBSERVERS = ("pilot:B", "pilot:C", "pilot:D", "spectator")


class PrivateSearchRandomDiscardTests(InheritedNativeFixture, TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "gamble-fixture.sqlite3"
        build_fixture_database([BASE_CARDS, FIXTURE], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Gamble command witness",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def scene(self, seed, *, library=True, old_hand=True):
        game = CommanderSession.create(
            self.db,
            {seat: deepcopy(self.deck) for seat in "ABCD"},
            first_player="A",
            seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False),
        )
        keep_all(game)
        game.state.config.semantic_policy = "trusted_only"
        engine = game.engine
        for zone in ("hand", "library"):
            for oid in tuple(game.state.players["A"].zones[zone]):
                engine.move_card(oid, "outside", log=False, semantic_events=False)
        candidates = []
        if library:
            for ref, name in (
                ("gamble-earlier", "Generic Bound Mentor"),
                ("gamble-z-later", "Generic Bound Draw Loss"),
                ("gamble-unselected-neighbor", "Generic Bound Counter Adder"),
            ):
                card = self.add(engine, name, zone="library", ref=ref)
                card.known_to = []
                card.revealed_to = []
                candidates.append(card)
        existing = (
            self.add(engine, "Generic Bound Body", zone="hand", ref="gamble-middle")
            if old_hand else None
        )
        spell = self.add(engine, "Gamble", zone="hand", ref="gamble-normal-cast")
        self.prepare(game, actor="A", active="A", mana={"R": 1})
        self.checkpoint(game)
        return game, spell, candidates, existing

    def assert_compiled_program(self, game, spell):
        self.assert_closed(game, spell)
        program, = [
            row for row in game.engine.semantics.programs_for_oracle(spell.oracle_id)
            if row.key == f"{spell.oracle_id}:spell:front"
        ]
        self.assertEqual(TEMPLATE, program.provenance.get("template_id"))
        self.assertEqual(OPERATIONS, tuple(effect["op"] for effect in program.effects))
        self.assertIn(PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY, program.capability_dependencies)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        return program

    def cast_to_search(self, game, spell, candidates):
        self.assert_compiled_program(game, spell)
        action = self.action(game, "A", spell)
        self.assertIsNone(action.get("target_schema"))
        cast = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual("priority", game.state.pending_decision.kind)
        stack_ref, = [item.ref for item in game.state.stack if item.card_object_id == spell.object_id]
        pending = self.resolve(game)
        self.assertEqual(("semantic.search", ("A",)), (pending.kind, tuple(pending.actors)))
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        schema = ctx["legal_actions"][0]["choice_schema"]
        self.assertEqual({row.ref for row in candidates}, set(schema["legal_refs"]))
        self.assertEqual(int(bool(candidates)), schema["minimum"])
        self.assertFalse(schema["rules_may_fail_to_find"])
        self.assertEqual("hand", ctx["search_spec"]["destination"])
        self.assertFalse(ctx["search_spec"]["reveal"])
        self.assertFalse(ctx["search_spec"]["shuffle_after"])
        for actor in OBSERVERS:
            packet = game.packet(actor, full=True)
            self.assertIsNone(packet["decision"])
            self.assert_hidden(packet, candidates)
        return stack_ref

    def assert_hidden(self, packet, cards):
        rendered = json.dumps(packet)
        for card in cards:
            self.assertNotIn(card.ref, rendered)
            self.assertNotIn(card.printed_name, rendered)

    def assert_rejected(self, game, principal, response):
        before = authoritative_state_hash(game.state)
        commands = len(game.commands)
        result = game.act(principal, response)
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(commands, len(game.commands))

    @staticmethod
    def shuffles(game):
        return {seat: int(player.stats.get("shuffle_count", 0)) for seat, player in game.state.players.items()}

    def expected_discard(self, game, stack_ref, cards):
        population = sorted(card.object_id for card in cards)
        if not population:
            return None
        return Random(f"{game.state.config.seed}|{stack_ref}|1|random-discard|A").sample(population, 1)[0]

    def resolve_and_check_order(self, game, *, selected, discard, cards, library, start):
        before = self.shuffles(game)
        expected_library = [card.object_id for card in library if card is not selected]
        Random(f"{game.state.config.seed}|A|shuffle|{before['A'] + 1}").shuffle(expected_library)
        shuffle_inputs = []
        original_shuffle = ZoneTransitionOwner.shuffle_library

        def observe_shuffle(owner, player, **kwargs):
            shuffle_inputs.append((
                player,
                {card.object_id: owner.state.cards[card.object_id].zone for card in cards},
            ))
            return original_shuffle(owner, player, **kwargs)

        with patch.object(ZoneTransitionOwner, "shuffle_library", autospec=True, side_effect=observe_shuffle):
            result = game.act("pilot:A", {
                "action_id": "choose", "search_cards": [selected.ref] if selected else [],
            })
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
        destinations = {card.object_id: "graveyard" if card.object_id == discard else "hand" for card in cards}
        self.assertEqual([("A", destinations)], shuffle_inputs)
        self.assertEqual(destinations, {oid: game.state.cards[oid].zone for oid in destinations})
        self.assertEqual({**before, "A": before["A"] + 1}, self.shuffles(game))
        self.assertEqual(expected_library, game.state.players["A"].zones["library"])

        events = [event for event in game.state.events if event.event_id > start]
        search, = [event for event in events if event.code == "library.search"]
        shuffle, = [event for event in events if event.code == "library.shuffle"]
        self.assertEqual(("A", "A"), (search.actor, shuffle.actor))
        self.assertLess(search.event_id, shuffle.event_id)
        self.assertEqual(int(selected is not None), search.details["count"])
        self.assertFalse(search.details["revealed"])
        self.assertNotIn("objects", search.details)
        for principal in OBSERVERS:
            observer = game.packet(principal, full=True)
            self.assert_hidden(observer, [card for card in (*cards, *library) if card.object_id != discard])
            if discard is not None:
                self.assertIn(game.state.cards[discard].ref, json.dumps(observer))
        self.replay(game, load=True)

    def check_populated_search(self, seed, *, discard_found):
        game, spell, library, existing = self.scene(seed)
        stack_ref = self.cast_to_search(game, spell, library)
        self.assertLess(library[0].object_id, existing.object_id)
        self.assertLess(existing.object_id, library[1].object_id)
        chosen, = [
            card for card in library[:2]
            if (self.expected_discard(game, stack_ref, (existing, card)) == card.object_id) == discard_found
        ]
        loser = chosen.object_id if discard_found else existing.object_id
        self.assertEqual(loser, self.expected_discard(game, stack_ref, (existing, chosen)))
        game = self.replay(game, load=True)
        self.assertEqual("semantic.search", game.state.pending_decision.kind)
        self.assert_rejected(game, "pilot:B", {"action_id": "choose", "search_cards": [chosen.ref]})
        for invalid in ([], [existing.ref], [chosen.ref, chosen.ref]):
            self.assert_rejected(game, "pilot:A", {"action_id": "choose", "search_cards": invalid})
        start = game.state.event_sequence
        self.resolve_and_check_order(
            game, selected=chosen, discard=loser, cards=(existing, chosen), library=library, start=start,
        )

    def test_original_search_rejects_zero_and_can_discard_the_found_card(self):
        self.check_populated_search(701230901, discard_found=True)

    def test_original_search_keeps_the_found_card_private_when_old_hand_card_is_discarded(self):
        self.check_populated_search(701230909, discard_found=False)

    def test_original_empty_library_still_discards_then_shuffles(self):
        game, spell, library, existing = self.scene(701230903, library=False)
        stack_ref = self.cast_to_search(game, spell, library)
        self.assertEqual(existing.object_id, self.expected_discard(game, stack_ref, (existing,)))
        game = self.replay(game, load=True)
        self.resolve_and_check_order(
            game, selected=None, discard=existing.object_id, cards=(existing,), library=(),
            start=game.state.event_sequence,
        )

    def test_original_empty_library_and_hand_still_shuffle(self):
        game, spell, library, _ = self.scene(701230904, library=False, old_hand=False)
        self.cast_to_search(game, spell, library)
        self.resolve_and_check_order(
            game, selected=None, discard=None, cards=(), library=(), start=game.state.event_sequence,
        )

    def test_compiler_and_runtime_refuse_reordered_or_widened_recipe(self):
        record = self.db.by_oracle_id(ORACLE)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(TEMPLATE, node.template_id)
        self.assertEqual(OPERATIONS, tuple(effect["op"] for effect in node.effects))
        self.assertIsNone(node.target_schema)
        for alternative in (
            record.oracle_text.replace("discard a card at random, then shuffle", "then shuffle and discard a card at random"),
            record.oracle_text.replace("for a card", "for up to one card"),
            record.oracle_text.replace("discard a card at random", "discard a card"),
            record.oracle_text + " Draw a card.",
        ):
            mutated = compile_oracle_card(replace(record, oracle_text=alternative), capability_registry=self.registry)
            self.assertNotEqual("exact", mutated.status)
        with patch(
            "quorune.compiler.library_search_templates.private_search_random_discard_effect_template",
            return_value=None,
        ) as omitted:
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)
            omitted.assert_called()
        game, spell, _, _ = self.scene(701230905)
        program = self.assert_compiled_program(game, spell)
        search, discard, shuffle = program.effects
        self.assertIn(PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY, private_search_random_discard_runtime_dependencies(program))
        for effects in (
            (search, shuffle, discard), (search, discard),
            ({**search, "reveal": True}, discard, shuffle),
            ({**search, "shuffle_after": True}, discard, shuffle),
            (search, {**discard, "count": True}, shuffle),
        ):
            with self.assertRaises(ValueError):
                private_search_random_discard_runtime_dependencies(replace(program, effects=effects))
        with self.assertRaises(ValueError):
            private_search_random_discard_runtime_dependencies(replace(
                program, coverage=tuple(marker for marker in program.coverage if marker != PRIVATE_SEARCH_RANDOM_DISCARD_MECHANIC),
            ))


    def test_withheld_random_discard_authority_blocks_original_admission(self):
        from quorune.random_discard import RANDOM_DISCARD_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import DECLARATIONS_PATH, build_index, discover_tests

        value = json.loads(DEFAULT_CAPABILITY_REGISTRY.read_bytes())
        row = next(item for item in value["capabilities"] if item["id"] == RANDOM_DISCARD_CAPABILITY)
        row.update(status="blocked", blockers=["Withhold the existing seeded random-discard owner"])
        unavailable = CapabilityRegistry(value)
        index = build_index(
            registry_value=value,
            declaration_source=read_evidence_document(DECLARATIONS_PATH),
            discovered_test_ids=set(discover_tests(ROOT).values()),
        )
        unavailable.mark_evidence_verified(validate_capability_evidence_index(index, registry=unavailable))
        record = self.db.by_oracle_id(ORACLE)
        changed = compile_oracle_card(record, capability_registry=unavailable)
        self.assertNotEqual("exact", changed.status)
        blockers = [blocker for residual in changed.material_residuals for blocker in residual.blockers]
        self.assertTrue(any(f"status:{RANDOM_DISCARD_CAPABILITY}:blocked" in blocker for blocker in blockers), blockers)
        self.assertFalse(any("evidence_index:unverified" in blocker for blocker in blockers), blockers)
        self.assertEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)


class QualifiedRandomDiscardDamageTests(InheritedNativeFixture, TestCase):
    register_fixture_cards_on_add = False
    profile = "commander_review"
    captain = "Lamplit Expedition Steward"
    land = "Lamplit Commons"
    spell = "Lamplit Expedition Ledger"
    first = "Lamplit Clifftop Scout"
    second = "Lamplit Ridge Scout"
    unrelated = "Lamplit Shieldwright"
    old_match = "Lamplit Archive Scout"
    old_other = "Lamplit Innkeeper"
    capability = "resolution.effect.search_shuffle_random_discard_damage"
    spell_rules = (
        "Search your library for a creature card, reveal that card and put it into your hand, then shuffle. "
        "After that, discard one card at random. If you discarded a creature card this way, "
        "this spell deals 3 damage to each opponent."
    )

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = (
            (cls.captain, "Legendary Creature — Advisor", "", "2", "4"),
            (cls.land, "Basic Land — Plains", "", None, None),
            (cls.spell, "Sorcery", cls.spell_rules, None, None),
            (cls.first, "Creature — Scout", "", "2", "3"),
            (cls.second, "Creature — Scout", "", "1", "4"),
            (cls.unrelated, "Artifact", "", None, None),
            (cls.old_match, "Creature — Scout", "", "3", "4"),
            (cls.old_other, "Enchantment", "", None, None),
        )
        rows = [{
            "oracle_id": f"53eb1b22-5f18-4569-927a-0752a746122{index}",
            "name": name, "type_line": kind, "oracle_text": rules,
            "mana_cost": "" if name == cls.land else "{1}", "cmc": 0 if name == cls.land else 1,
            "layout": "normal", "colors": [], "color_identity": ["W"], "legalities": {"commander": "legal"},
            **({"power": power, "toughness": toughness} if power is not None else {}),
        } for index, (name, kind, rules, power, toughness) in enumerate(original)]
        source = folder / "lamplit-random-discard.json"
        source.write_text(json.dumps({"schema_version": 1, "cards": rows}), encoding="utf-8")
        database = folder / "lamplit-random-discard.sqlite3"
        build_fixture_database(source, database)
        cls.db = CardDatabase(database)
        from quorune.rules.capabilities import CapabilityRegistry

        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        if not any(row["id"] == cls.capability for row in raw["capabilities"]):
            donor = next(row for row in raw["capabilities"] if row["id"] == PRIVATE_SEARCH_RANDOM_DISCARD_CAPABILITY)
            raw["capabilities"].append({**donor, "id": cls.capability})
        cls.registry = CapabilityRegistry(raw)
        cls.registry.mark_evidence_verified("0" * 64)
        cls.deck = DeckDefinition("Original Lamplit fixture", [
            DeckEntry(cls.captain, 1, "commander"), DeckEntry(cls.land, 30),
        ], [cls.captain])

    def _scene(self, seed, *, library_names, old_name=None):
        game = self.session(seed)
        engine = game.engine
        for zone in ("hand", "library"):
            for object_id in tuple(game.state.players["A"].zones[zone]):
                engine.move_card(object_id, "outside", log=False, semantic_events=False)
        library = []
        for name, order in zip(library_names, ("a", "m", "z")):
            card = self.add(engine, name, zone="library", ref=f"lamplit-{order}-library")
            card.known_to.clear()
            card.revealed_to.clear()
            library.append(card)
        old = self.add(engine, old_name, zone="hand", ref="lamplit-n-existing-hand") if old_name else None
        spell = self.add(engine, self.spell, zone="hand", ref="lamplit-cast")
        self.prepare(game, mana={"C": 1})
        return game, spell, library, old

    def _assert_not_projected(self, game, cards):
        for observer in OBSERVERS:
            packet = json.dumps(game.packet(observer, full=True))
            for card in cards:
                self.assertTrue(card.ref not in packet, "unselected original reference appears in observer packet")
                self.assertTrue(card.printed_name not in packet, "unselected original name appears in observer packet")

    def _reject_change(self, game, principal, request):
        before = authoritative_state_hash(game.state)
        command_count = len(game.commands)
        self.assertFalse(game.act(principal, request).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(command_count, len(game.commands))

    def _program(self, game=None):
        from test_controller_creature_keyword_absence import register_card

        scoped, semantics = register_card(self.db, self.registry, self.spell)
        self.assertTrue(scoped["strict_capability_ready"], scoped["blockers"])
        card = self.db.lookup(self.spell, fuzzy=False)
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertIn(self.capability, program.capability_dependencies)
        if game is not None:
            game.engine.semantics.put(program)
            self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        return program

    def _open_search(self, game, spell, all_cards, legal_cards):
        self._program(game)
        self.checkpoint(game)
        self.cast(game, "A", spell)
        stack, = game.state.stack
        self.assertFalse(stack.targets)
        pending = self.resolve(game)
        self.assertEqual(("semantic.search", ["A"]), (pending.kind, pending.actors))
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        schema = context["legal_actions"][0]["choice_schema"]
        self.assertEqual({card.ref for card in legal_cards}, set(schema["legal_refs"]))
        self.assertTrue(schema["rules_may_fail_to_find"])
        self.assertEqual("hand", context["search_spec"]["destination"])
        self.assertTrue(context["search_spec"]["reveal"])
        self.assertTrue(context["search_spec"]["shuffle_after"])
        self.assertEqual({40}, {player.life for player in game.state.players.values()})
        for observer in OBSERVERS:
            self.assertIsNone(game.packet(observer, full=True)["decision"])
        self._assert_not_projected(game, all_cards)
        return stack.ref

    def _choose(self, game, card):
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [card.ref] if card else []})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def _expected_sample(self, game, stack_ref, hand):
        rng = Random(f"{game.state.config.seed}|{stack_ref}|1|random-discard|A")
        identities = sorted(card.object_id for card in hand)
        return rng.sample(identities, min(1, len(identities)))

    def _commit_with_observations(self, game, stack_ref, *, selected, old):
        import quorune.random_discard as random_owner

        observations = []
        sampled = random_owner.sample_identity_rows
        shuffled = ZoneTransitionOwner.shuffle_library

        def observe_shuffle(owner, seat, **options):
            observations.append(("shuffle", seat, tuple(sorted(owner.state.players[seat].zones["hand"]))))
            return shuffled(owner, seat, **options)

        def observe_sample(rows, count, **options):
            result = sampled(rows, count, **options)
            observations.append(("sample", options["instruction_key"],
                                 tuple(row["object_id"] for row in rows),
                                 tuple(row["object_id"] for row in result)))
            return result

        hand = tuple(card for card in (selected, old) if card is not None)
        hand_ids = tuple(sorted(card.object_id for card in hand))
        expected = tuple(self._expected_sample(game, stack_ref, hand))
        with (patch.object(ZoneTransitionOwner, "shuffle_library", new=observe_shuffle),
              patch.object(random_owner, "sample_identity_rows", side_effect=observe_sample)):
            self._choose(game, selected)
        self.assertEqual([("shuffle", "A", hand_ids), ("sample", stack_ref + "|1", hand_ids, expected)],
                         observations)
        return expected[0] if expected else None

    def _life(self, game):
        return tuple(game.state.players[seat].life for seat in "ABCD")

    def test_private_search_reveals_only_selection_and_samples_live_hand_once(self):
        game, spell, library, old = self._scene(
            22132601, library_names=[self.first, self.unrelated, self.second], old_name=self.old_other,
        )
        first, excluded, second = library
        self.assertLess(first.object_id, old.object_id)
        self.assertLess(old.object_id, second.object_id)
        stack_ref = self._open_search(game, spell, [*library, old], [first, second])
        for actor, refs in (("pilot:B", [first.ref]), ("pilot:A", [excluded.ref]),
                            ("pilot:A", [first.ref, second.ref])):
            self._reject_change(game, actor, {"action_id": "choose", "search_cards": refs})
        samples = {row.object_id: self._expected_sample(game, stack_ref, (old, row))[0] for row in (first, second)}
        self.assertEqual({True, False}, {sample == object_id for object_id, sample in samples.items()})
        for selected in (first, second):
            with self.subTest(found_is_sampled=samples[selected.object_id] == selected.object_id):
                fork = self.replay(game, load=True)
                sample = self._commit_with_observations(fork, stack_ref, selected=selected, old=old)
                self.assertEqual(samples[selected.object_id], sample)
                self.assertEqual("graveyard", fork.state.cards[sample].zone)
                matching = sample == selected.object_id
                self.assertEqual((40, 37, 37, 37) if matching else (40, 40, 40, 40), self._life(fork))
                self._assert_not_projected(fork, [row for row in library if row != selected])
                reveal, = [event for event in fork.state.events if event.code == "library.search"]
                self.assertTrue(reveal.details["revealed"])
                self.assertEqual([selected.ref], reveal.details["objects"])
                self.assertTrue({"A", "B", "C", "D"} <= set(reveal.visibility))
                self.replay(fork, load=True)

    def test_hidden_discard_destination_cannot_authorize_damage(self):
        from quorune import zone_transitions
        from quorune.replacement_effects import ReplacementClass, ReplacementEffect
        from quorune.self_graveyard_exile_model import RevealForOwnerLibraryShuffle
        from quorune.semantic_runtime import zone_replacements

        game, spell, library, old = self._scene(22132602, library_names=[self.unrelated], old_name=self.old_match)
        stack_ref = self._open_search(game, spell, [*library, old], [])
        public = self.replay(game, load=True)
        self.assertEqual(old.object_id, self._commit_with_observations(public, stack_ref, selected=None, old=old))
        self.assertEqual("graveyard", public.state.cards[old.object_id].zone)
        self.assertEqual((40, 37, 37, 37), self._life(public))
        self.replay(public, load=True)

        from quorune.semantic_runtime import random_discard as runtime

        followup = runtime.random_discard_damage_followup

        def omit_committed_match(observation):
            self.assertTrue(observation.seen)
            self.assertTrue(observation.matching)
            observation.matching = False
            return followup(observation)

        mutant = self.replay(game, load=True)
        with patch.object(runtime, "random_discard_damage_followup", side_effect=omit_committed_match):
            self.assertEqual(old.object_id, self._commit_with_observations(mutant, stack_ref, selected=None, old=old))
        self.assertEqual("graveyard", mutant.state.cards[old.object_id].zone)
        self.assertEqual((40, 40, 40, 40), self._life(mutant))

        replacements = tuple(ReplacementEffect(
            f"fixture:lamplit-discard-to-{destination}", f"fixture:lamplit-{destination}",
            "zone.change", ReplacementClass.OTHER,
            conditions={"object_ref": {"eq": old.ref}, "origin": {"eq": "hand"},
                        "destination": {"eq": "graveyard"}},
            operations=({"op": "set", "field": "destination", "value": destination},),
        ) for destination in ("library", "exile"))
        move_hidden, move_public = replacements
        move_revealed = ReplacementEffect(
            "fixture:lamplit-reveal-and-shuffle", "fixture:lamplit-revealed-library",
            "zone.change", ReplacementClass.OTHER, conditions=move_hidden.conditions,
            operations=(
                {"op": "set", "field": "destination", "value": "library"},
                RevealForOwnerLibraryShuffle(
                    old.object_id, old.logical_object_id, old.ref, old.owner, old.is_commander,
                ).to_dict(),
            ),
        )
        replacements = (*replacements, move_revealed)
        collect = zone_replacements.collect_zone_change_replacement_effects

        def with_destination_choices(host, **options):
            return (*collect(host, **options), *replacements)

        library_position = zone_transitions.replacement_library_position

        def place_at_hidden_bottom(prepared, position):
            if (prepared.object_id == old.object_id and prepared.origin == "hand"
                    and prepared.destination == "library"
                    and move_hidden.effect_id in prepared.event.applied_effects):
                return "bottom"
            return library_position(prepared, position)

        def with_only_hidden_destination(host, **options):
            return (*collect(host, **options), move_hidden)

        def assert_anonymous_hidden_commit(candidate):
            self.assertEqual("library", candidate.state.cards[old.object_id].zone)
            self.assertEqual((40, 40, 40, 40), self._life(candidate))
            applied, = [event for event in candidate.state.events if event.code == "replacement.apply"
                        and event.details.get("destination") == "library"]
            self.assertEqual({"replaced_destination": "graveyard", "destination": "library"},
                             applied.details)
            self._assert_not_projected(candidate, [*library, old])

        immediate = self.replay(game, load=True)
        with (patch.object(zone_replacements, "collect_zone_change_replacement_effects",
                           side_effect=with_only_hidden_destination),
              patch.object(zone_transitions, "replacement_library_position", side_effect=place_at_hidden_bottom)):
            self.assertEqual(old.object_id, self._commit_with_observations(immediate, stack_ref, selected=None, old=old))
            assert_anonymous_hidden_commit(immediate)
            self.replay(immediate, load=True)

        choosing = self.replay(game, load=True)
        with (patch.object(zone_replacements, "collect_zone_change_replacement_effects",
                           side_effect=with_destination_choices),
              patch.object(zone_transitions, "replacement_library_position", side_effect=place_at_hidden_bottom)):
            response = choosing.act("pilot:A", {"action_id": "choose", "search_cards": []})
            self.assertTrue(response.ok, response.summary)
            pending = choosing.state.pending_decision
            self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
            self.assertEqual("hand", choosing.state.cards[old.object_id].zone)
            self.assertEqual((40, 40, 40, 40), self._life(choosing))
            chooser = choosing.packet("pilot:A", full=True)["decision"]["ctx"]
            self.assertEqual({effect.effect_id for effect in replacements}, {row["id"] for row in chooser["options"]})
            for observer in OBSERVERS:
                self.assertIsNone(choosing.packet(observer, full=True)["decision"])
            self._assert_not_projected(choosing, [*library, old])
            self._reject_change(choosing, "pilot:B", {"action_id": "choose", "replacement": move_hidden.effect_id})

            for effect, destination, public, expected_life in (
                (move_hidden, "library", False, (40, 40, 40, 40)),
                (move_public, "exile", True, (40, 37, 37, 37)),
                (move_revealed, "library", True, (40, 37, 37, 37)),
            ):
                with self.subTest(replacement=effect.effect_id):
                    resumed = self.replay(choosing, load=True)
                    resolution = resumed.act("pilot:A", {"action_id": "choose", "replacement": effect.effect_id})
                    self.assertTrue(resolution.ok, resolution.summary)
                    self.assertIsNone(self.resolve(resumed))
                    self.assertEqual(destination, resumed.state.cards[old.object_id].zone)
                    self.assertEqual(expected_life, self._life(resumed))
                    self._assert_not_projected(resumed, library)
                    applied, = [event for event in resumed.state.events if event.code == "replacement.apply"
                                and event.details.get("destination") == destination]
                    if not public:
                        assert_anonymous_hidden_commit(resumed)
                    else:
                        self.assertEqual(old.ref, applied.details["object"])
                        if effect is move_public:
                            for observer in OBSERVERS:
                                packet = json.dumps(resumed.packet(observer, full=True))
                                self.assertTrue(old.ref in packet and old.printed_name in packet,
                                                "public exile absent from observer packet")
                    if effect is move_revealed:
                        reveal, = [event for event in resumed.state.events if event.code == "card.reveal"
                                   and event.details.get("object") == old.ref]
                        self.assertEqual(old.printed_name, reveal.details["card"])
                        self.assertTrue({"B", "C", "D", "spectator"} <= set(reveal.visibility))
                    self.replay(resumed, load=True)

    def test_no_match_and_empty_hand_still_shuffle_without_damage(self):
        game, spell, library, _ = self._scene(22132603, library_names=[self.unrelated])
        stack_ref = self._open_search(game, spell, library, [])
        self.assertEqual([], game.state.players["A"].zones["hand"])
        self.assertIsNone(self._commit_with_observations(game, stack_ref, selected=None, old=None))
        self.assertEqual((40, 40, 40, 40), self._life(game))
        self.assertEqual([library[0].object_id], game.state.players["A"].zones["library"])
        self._assert_not_projected(game, library)
        self.replay(game, load=True)

    def test_scoped_recipe_rejects_wrong_order_and_result(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replacement.immutable import thaw_value

        program = self._program()
        search, random = thaw_value(program.effects)
        self.assertEqual(("search", "discard_random_cards"), (search["op"], random["op"]))
        self.assertTrue(search["shuffle_after"])
        self.assertIn("committed_random_discard_damage", random)
        self.assertIsNone(program.target_schema)
        variants = [
            [random, search],
            [{**search, "shuffle_after": False}, random],
            [search, {**random, "count": 2}],
            [search, {**random, "committed_random_discard_damage": {
                **random["committed_random_discard_damage"], "schema_version": True,
            }}],
        ]
        for altered in variants:
            with self.subTest(effects=altered):
                binding = bind_semantic_program_runtime(
                    replace(program, effects=altered), capability_registry=self.registry, profile=self.profile,
                )
                self.assertFalse(binding["strict"])
