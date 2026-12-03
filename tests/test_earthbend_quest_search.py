from common import fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.compiler.program_generation import register_generated_programs
from quorune.earthbend_model import EARTHBEND_OPERATION
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.earthbend_shapes import earthbend_node_capabilities
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession, _state_projector
from quorune.target_land_type_model import FIXED_TARGET_LAND_TYPE_CAPABILITY, FIXED_TARGET_LAND_TYPE_VERSION
from quorune.target_source import TARGETING_SOURCE_CONTEXT
from scripts.build_test_database import build_fixture_database


class EarthbendQuestSearchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "earthbend-quest-search.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "earthbend-quest-search-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Earthbend and Landfall", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def verified_command(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def native_landfall(self, seed, *, counters, prevented=False, response=None):
        game = self.session(seed)
        engine = game.engine
        card = self.add(engine, "Earthbender Ascension")
        candidate = self.add(engine, "Generic Bound Body", ref="own-creature")
        self.add(engine, "Generic Bound Body", seat="C", ref="opposing-creature")
        land = self.add(engine, "Generic Bound Plains", zone="hand", ref="landfall-land")
        hidden = self.add(engine, "Unsummon", seat="D", zone="hand", ref="private-landfall-control")
        card.counters["quest"] = counters
        response_card = None
        if prevented:
            self.add(engine, "Solemnity", seat="B")
        if response == "remove":
            response_card = self.add(engine, "Vampire Hexmage", seat="B")
        if response == "destroy":
            response_card = self.add(engine, "Disenchant", seat="B", zone="hand")
            for i in range(2):
                self.add(engine, "Generic Bound Plains", seat="B", ref=f"disenchant-mana-{i}")
        self.prepare(game)
        self.assert_closed(game, card)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        play, = (row["id"] for row in actions if row.get("action") == "play_land" and row.get("card") == land.ref)
        self.verified_command(game, "A", {"action_id": play})
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertNotEqual("semantic.target", game.state.pending_decision.kind)
        self.resolve(game)
        return game, card, candidate, hidden, response_card

    def test_original_earthbend_precedes_private_tapped_land_search_and_landfall(self):
        game = self.session(641101)
        engine = game.engine
        card = self.add(engine, "Earthbender Ascension", zone="hand")
        land = self.add(engine, "Generic Bound Plains", ref="original-earthbend-land")
        hidden = self.add(engine, "Unsummon", seat="D", zone="hand", ref="unrelated-private-card")
        chosen_land_id = game.state.players["A"].zones["library"][0]
        chosen_land_ref = game.state.cards[chosen_land_id].ref
        self.assert_closed(game, card)
        self.prepare(game, mana={"G": 1, "C": 2})
        self.checkpoint(game)
        self.cast(game, "A", card)
        self.resolve_top(game)
        self.target(game, "A", (land.ref,))
        self.resolve(game)
        self.assertEqual(2, game.state.cards[land.object_id].counters["+1/+1"])
        self.assertEqual("library", game.state.cards[chosen_land_id].zone)
        self.assertNotIn(chosen_land_ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertEqual("semantic.search", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self.verified_command(game, "A", {"action_id": "choose", "search_cards": [chosen_land_ref]})
        self.assertEqual(("battlefield", True), (game.state.cards[chosen_land_id].zone, game.state.cards[chosen_land_id].tapped))
        self.resolve(game)
        self.assertEqual(1, game.state.cards[card.object_id].counters["quest"])
        self.replay(game, load=True)

    def test_original_lost_earthbend_target_skips_the_entire_search(self):
        game = self.session(641102)
        engine = game.engine
        card = self.add(engine, "Earthbender Ascension", zone="hand")
        land = self.add(engine, "Generic Bound Plains", ref="stale-earthbend-land")
        removal = self.add(engine, "Generous Gift", seat="B", zone="hand")
        for i in range(3):
            self.add(engine, "Generic Bound Plains", seat="B", ref=f"gift-mana-{i}")
        self.prepare(game, mana={"G": 1, "C": 2})
        self.checkpoint(game)
        self.cast(game, "A", card)
        self.resolve_top(game)
        self.target(game, "A", (land.ref,))
        size = len(game.state.players["A"].zones["library"])
        self.cast(game, "B", removal, (land.ref,))
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertEqual(size, len(game.state.players["A"].zones["library"]))
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.replay(game, load=True)

    def test_quest_source_requires_real_counter_and_threshold_before_target_choice(self):
        for index, (counters, prevented, expected) in enumerate(((2, False, 3), (4, True, 4))):
            with self.subTest(counters=counters, prevented=prevented):
                game, card, _, _, _ = self.native_landfall(641103 + index, counters=counters, prevented=prevented)
                self.assertFalse(game.state.stack)
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertEqual(expected, game.state.cards[card.object_id].counters["quest"])
                self.replay(game, load=True)

    def test_quest_reflexive_rechecks_live_or_final_original_source_count(self):
        for index, response in enumerate((None, "remove", "destroy")):
            with self.subTest(response=response):
                game, card, creature, hidden, responder = self.native_landfall(641110 + index, counters=3, response=response)
                self.assertEqual(4, game.state.cards[card.object_id].counters["quest"])
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                frozen = authoritative_state_hash(game.state)
                illegal = game.act("pilot:A", {"action_id": "choose", "targets": ["opposing-creature"]})
                self.assertFalse(illegal.ok, illegal.summary)
                self.assertEqual(frozen, authoritative_state_hash(game.state))
                self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
                game = self.replay(game, load=True)
                self.target(game, "A", (creature.ref,))
                reflexive = game.state.stack[-1]
                self.assertEqual(card.logical_object_id, reflexive.context[TARGETING_SOURCE_CONTEXT]["logical_object_id"])
                if response == "remove":
                    self.priority(game, "B")
                    options = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    activation, = (option for option in options if option["id"].startswith(f"activate:{responder.ref}:"))
                    self.verified_command(game, "B", {"action_id": activation["id"], "targets": [card.ref], "pay": "auto"})
                if response == "destroy":
                    self.cast(game, "B", responder, (card.ref,))
                self.resolve(game)
                receiver = game.state.cards[creature.object_id]
                self.assertEqual(int(response != "remove"), receiver.counters.get("+1/+1", 0))
                self.assertEqual(response != "remove", "trample" in game.engine._combat_keywords(receiver))
                if response == "destroy":
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.replay(game, load=True)

    def test_original_compiler_requires_earthbend_search_order_and_reflexive_threshold(self):
        card = self.db.lookup("Earthbender Ascension", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **profile).status)
        for before, after in (("battlefield tapped", "battlefield untapped"), ("four or more", "three or more")):
            with self.subTest(edited=before):
                altered = replace(card, oracle_text=card.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(altered, **profile).material_residuals)


_ORIGINAL_LAND_LAYER_PROFILE = "commander_review"
_ORIGINAL_LAND_LAYER_COMPOUND = "Bend the Brine Kiln"
_ORIGINAL_LAND_LAYER_LAND = "Ochre Vent"
_ORIGINAL_LAND_LAYER_OTHER_LAND = "Cliffside Cistern"
_ORIGINAL_LAND_LAYER_REMOVE = "Untie the Workshop"
_ORIGINAL_LAND_LAYER_CHAPTER = "Journal of Anchor Bearings"
_ORIGINAL_LAND_LAYER_COMPOUND_TEXT = "You earthbend 2. That land becomes an Island in addition to its other types."
_ORIGINAL_LAND_LAYER_PAY = {"U": 1, "C": 1}


class OriginalLandLayerCompositionTests(unittest.TestCase):
    def test_original_fixed_animation_adds_basic_type_to_the_same_land_incarnation(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            registry = load_default_capability_registry()
            with self._original_database(root) as db:
                self._verify_compiler(db, registry)
                self._verify_native(root, db, registry)

    @staticmethod
    def _original_database(root):
        definitions = [
            (_ORIGINAL_LAND_LAYER_COMPOUND, "Sorcery", _ORIGINAL_LAND_LAYER_COMPOUND_TEXT, "{1}{U}", 2),
            (_ORIGINAL_LAND_LAYER_LAND, "Land — Mountain", "", "", 0),
            (_ORIGINAL_LAND_LAYER_OTHER_LAND, "Land — Plains", "", "", 0),
            (_ORIGINAL_LAND_LAYER_REMOVE, "Instant", "Destroy target creature.", "{0}", 0),
            (_ORIGINAL_LAND_LAYER_CHAPTER, "Enchantment — Saga", "I — You gain 2 life.\nII, III — " + _ORIGINAL_LAND_LAYER_COMPOUND_TEXT, "{3}", 3),
        ]
        cards = [
            {"oracle_id": f"9f80a5e2-84d1-4537-9572-a110dfaf{index:04d}", "name": name,
             "type_line": types, "oracle_text": body, "layout": "normal", "mana_cost": cost, "cmc": amount,
             "legalities": {"commander": "legal"}}
            for index, (name, types, body, cost, amount) in enumerate(definitions, 1)
        ]
        fixture = root / "original-fixture.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}, indent=2) + "\n", encoding="utf-8")
        database = root / "original-fixture.sqlite3"
        build_fixture_database(fixture, database)
        return CardDatabase(database)

    @staticmethod
    def _verify_compiler(db, registry):
        printed = {name: fixture_card_named(db, name) for name in (_ORIGINAL_LAND_LAYER_COMPOUND, _ORIGINAL_LAND_LAYER_REMOVE, _ORIGINAL_LAND_LAYER_CHAPTER)}
        irs = {name: compile_oracle_card(record, capability_registry=registry, capability_profile=_ORIGINAL_LAND_LAYER_PROFILE)
               for name, record in printed.items()}
        for name, ir in irs.items():
            assert ir.status == "exact", (name, ir.material_residuals)
            owned = compile_card_program(db, printed[name], capability_registry=registry,
                                         capability_profile=_ORIGINAL_LAND_LAYER_PROFILE, trust_level="trusted")
            strict = bind_card_program_runtime(owned, capability_registry=registry, profile=_ORIGINAL_LAND_LAYER_PROFILE)
            assert strict["strict_capability_ready"], (name, strict["blockers"])
        node, = [node for face in irs[_ORIGINAL_LAND_LAYER_COMPOUND].faces for node in face.nodes if len(node.effects) == 2]
        effects = thaw_value(node.effects)
        schema = thaw_value(node.target_schema)
        assert effects[0] == {"op": EARTHBEND_OPERATION, "target": "$target.0", "amount": 2}
        assert effects[1]["card"] == "$target.0" and effects[1]["schema_version"] == FIXED_TARGET_LAND_TYPE_VERSION
        assert effects[1]["characteristics"] == {"basic_type": "island", "controller_relation": "you",
                                                "duration": "zone_object", "retain_other_land_types": True}
        assert schema["controller_relation"] == "you" and schema["types_any"] == ["land"] and schema["count"] == 1
        owners = earthbend_node_capabilities(effects=effects, target_schema=schema, mechanic_ids=node.mechanics)
        assert {"keyword_action.earthbend", FIXED_TARGET_LAND_TYPE_CAPABILITY, "target.revalidate_resolution"} <= set(owners)
        leaf = effects[1]
        characteristics = leaf["characteristics"]
        for name, mutations in {
            "different_target": (effects[0], {**leaf, "card": "$target.1"}),
            "wrong_duration": (effects[0], {**leaf, "characteristics": {**characteristics, "duration": "until_end_of_turn"}}),
            "replace_subtype": (effects[0], {**leaf, "characteristics": {**characteristics, "retain_other_land_types": False}}),
            "non_fixed_quantity": ({**effects[0], "amount": True}, leaf),
            "reversed_effect_order": (leaf, effects[0]),
        }.items():
            assert not earthbend_node_capabilities(effects=mutations, target_schema=schema, mechanic_ids=node.mechanics), name
        standalone = replace(printed[_ORIGINAL_LAND_LAYER_COMPOUND], oracle_text="Earthbend 2.")
        old = compile_oracle_card(standalone, capability_registry=registry, capability_profile=_ORIGINAL_LAND_LAYER_PROFILE)
        assert old.status == "exact", old.material_residuals

    @staticmethod
    def _verify_native(root, db, registry):
        semantics = SemanticRegistry(include_builtin_packs=False)
        names = (_ORIGINAL_LAND_LAYER_COMPOUND, _ORIGINAL_LAND_LAYER_REMOVE)
        register_generated_programs(
            db, semantics, tuple(fixture_card_named(db, name) for name in names), trust_level="provisional",
            capability_registry=registry, capability_profile=_ORIGINAL_LAND_LAYER_PROFILE, promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        seats = ["A", "B"]
        state = GameState(
            game_id="original-brine-kiln", config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={}, commander_oracle_ids={},
            turn_order=seats, turn_sequence=8, last_normal_turn_player="A", active_player="A",
            current_turn=TurnEntry("kiln-eight", "A", False), started=True, phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")),
        )
        engine = CommanderEngine(db, state, semantics)

        fixture_cards = {record.name: record for record in db.iter_cards()}

        def add(name, ref, owner, zone):
            record = fixture_cards[name]
            card = CardInstance(
                object_id=ref + ":object", ref=ref, oracle_id=record.oracle_id, printed_name=record.name,
                owner=owner, controller=owner, zone=zone, zone_timestamp=engine._next_zone_timestamp(),
                acquired_control_turn_count=-1, known_to=list(seats) if zone == "battlefield" else [owner],
                revealed_to=list(seats) if zone == "battlefield" else [],
            )
            state.cards[card.object_id] = card
            state.players[owner].zones[zone].append(card.object_id)
            return card

        spell = add(_ORIGINAL_LAND_LAYER_COMPOUND, "compound-spell", "A", "hand")
        removal = add(_ORIGINAL_LAND_LAYER_REMOVE, "native-departure", "B", "hand")
        chosen = add(_ORIGINAL_LAND_LAYER_LAND, "land-to-animate", "A", "battlefield")
        other_owned = add(_ORIGINAL_LAND_LAYER_OTHER_LAND, "different-own-land", "A", "battlefield")
        foreign = add(_ORIGINAL_LAND_LAYER_OTHER_LAND, "illegal-foreign-land", "B", "battlefield")
        previous_incarnation = chosen.logical_object_id
        state.players["A"].mana_pool.update(_ORIGINAL_LAND_LAYER_PAY)
        engine._grant_priority("A")
        engine.pump()
        session = CommanderSession(db, engine, _state_projector(db, engine), initial_checkpoint=checkpoint_envelope(state))

        def act(seat, payload):
            result = session.act("pilot:" + seat, payload)
            assert result.ok, (seat, payload, result.summary)

        def get_offer(spell, seat):
            actions = session.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
            return next(row["id"] for row in actions if row.get("card") == spell.ref)

        def pass_until(predicate):
            for _ in range(18):
                if predicate():
                    return
                pending = engine.state.pending_decision
                assert pending is not None and pending.kind == "priority", pending
                act(session.pending_principals()[0].removeprefix("pilot:"), {"action_id": "pass"})
            raise AssertionError("Native priority failed to reach scoped resolution")

        def read_live(card):
            return engine.state.cards[card.object_id]

        def traits(card):
            live = read_live(card)
            face = engine._effective_card_data(live)
            types, subtypes, _ = engine._type_parts(face["type_line"])
            return {value.casefold() for value in types}, {value.casefold() for value in subtypes}

        offer = get_offer(spell, "A")
        invalid = {"action_id": offer, "pay": "auto", "targets": [foreign.ref]}
        original_hash = authoritative_state_hash(engine.state)
        result = session.act("pilot:A", invalid)
        assert not result.ok and authoritative_state_hash(engine.state) == original_hash, result.summary
        act("A", {"action_id": offer, "pay": "auto", "targets": [chosen.ref]})
        assert not any(engine.state.players["A"].mana_pool.values())
        pass_until(lambda: not engine.state.stack)
        grown = read_live(chosen)
        assert grown.zone == "battlefield" and grown.logical_object_id == previous_incarnation
        result = traits(chosen)
        assert result == ({"land", "creature"}, {"mountain", "island"}), result
        assert grown.counters.get("+1/+1") == 2
        assert tuple(engine._numeric_stat(grown.object_id, key) for key in ("power", "toughness")) == (2, 2)
        for unaffected in (other_owned, foreign):
            assert traits(unaffected) == ({"land"}, {"plains"}) and not read_live(unaffected).counters
        pending = root / "animated-record"
        session.save(pending, include_review=False)
        staged_replay = replay_record(pending, db, verify=True)
        assert staged_replay["ok"] and staged_replay["final_state_hash"] == authoritative_state_hash(engine.state)

        pass_until(lambda: session.pending_principals() == ["pilot:B"])
        offer = get_offer(removal, "B")
        act("B", {"action_id": offer, "pay": "auto", "targets": [chosen.ref]})
        pass_until(lambda: not engine.state.stack and read_live(chosen).logical_object_id != previous_incarnation)
        after = read_live(chosen)
        assert after.zone == "battlefield" and after.tapped and not after.counters, (after.zone, after.tapped, after.counters)
        assert traits(chosen) == ({"land"}, {"mountain"})
        final = root / "completed-record"
        session.save(final, include_review=False)
        replay = replay_record(final, db, verify=True)
        assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(engine.state)
        assert not json.loads((final / "semantics.json").read_bytes())["include_builtin_packs"]


_HAND_QUERY_SPELL = "Mend the Copper Shoal"
_HAND_QUERY_SAGA = "Survey Under Quiet Skies"
_HAND_QUERY_RESPONSE = "Vent the Knot"
_HAND_QUERY_BLINK = "Release a Trapped Glint"
_HAND_QUERY_LAND = "Hammerwater Vent"
_HAND_QUERY_OTHER = "Juniper Spillway"
_HAND_QUERY_PRIVATE = ("Folded Meridian", "Trawl Marker")
_HAND_QUERY_BODY = "You earthbend X, where X is the number of cards in your hand. That land becomes an Island in addition to its other types."


class OriginalHandCountLandLayerTests(unittest.TestCase):
    def test_original_hand_count_is_private_live_and_bound_to_the_announced_land(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            registry = load_default_capability_registry()
            with self._database(root) as db:
                semantics = self._verify_compiler(db, registry)
                for stale in (False, True):
                    with self.subTest(stale=stale):
                        self._native_case(root, db, semantics, stale=stale)

    @staticmethod
    def _database(root):
        definitions = (
            (_HAND_QUERY_SPELL, "Sorcery", _HAND_QUERY_BODY, "{1}{U}", 2),
            (_HAND_QUERY_SAGA, "Enchantment — Saga", "I — You gain 1 life.\nII, III — " + _HAND_QUERY_BODY, "{3}", 3),
            (_HAND_QUERY_RESPONSE, "Instant", "You gain 1 life.", "{0}", 0),
            (_HAND_QUERY_BLINK, "Instant", "Exile target artifact, then return it to the battlefield under its owner's control.", "{0}", 0),
            (_HAND_QUERY_LAND, "Artifact Land — Mountain", "", "", 0),
            (_HAND_QUERY_OTHER, "Land — Plains", "", "", 0),
            *[(name, "Artifact", "", "{2}", 2) for name in _HAND_QUERY_PRIVATE],
        )
        cards = [
            {"oracle_id": f"9bf95b30-493c-4563-9f3e-2b4e761c{index:04d}", "name": name,
             "type_line": types, "oracle_text": body, "layout": "normal", "mana_cost": cost, "cmc": amount,
             "legalities": {"commander": "legal"}}
            for index, (name, types, body, cost, amount) in enumerate(definitions, 1)
        ]
        fixture = root / "original-hand-count-fixture.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
        database = root / "original-hand-count.sqlite3"
        build_fixture_database(fixture, database)
        return CardDatabase(database)

    def _verify_compiler(self, db, registry):
        profile = "commander_review"
        names = (_HAND_QUERY_SPELL, _HAND_QUERY_SAGA, _HAND_QUERY_RESPONSE, _HAND_QUERY_BLINK)
        cards = tuple(fixture_card_named(db, name) for name in names)
        for record in cards:
            ir = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            owned = compile_card_program(db, record, capability_registry=registry, capability_profile=profile, trust_level="trusted")
            verdict = bind_card_program_runtime(owned, capability_registry=registry, profile=profile)
            self.assertTrue(verdict["strict_capability_ready"], verdict["blockers"])
        ir = compile_oracle_card(cards[0], capability_registry=registry, capability_profile=profile)
        node, = [node for face in ir.faces for node in face.nodes if len(node.effects) == 2]
        animation, addition = thaw_value(node.effects)
        schema = thaw_value(node.target_schema)
        amount = animation["amount"]
        quantity = amount["quantity"]
        query = quantity["query"]
        self.assertEqual("controller_zone", quantity["scope"])
        self.assertEqual(["hand"], query["zones"])
        self.assertEqual(1, amount["coefficient"])
        self.assertTrue(all(not value for key, value in query.items() if key != "zones"))
        self.assertEqual(("$target.0", "$target.0"), (animation["target"], addition["card"]))
        self.assertEqual("zone_object", addition["characteristics"]["duration"])
        self.assertTrue(addition["characteristics"]["retain_other_land_types"])
        self.assertIn("quantity_expression.public_query_effect_amount", node.capability_dependencies)
        invalid = (
            ({**animation, "amount": {**amount, "coefficient": 2}}, addition),
            ({**animation, "amount": {**amount, "quantity": {**quantity, "query": {**query, "zones": ["battlefield"]}}}}, addition),
            ({**animation, "amount": {**amount, "quantity": {**quantity, "query": {**query, "types_all": ["land"]}}}}, addition),
            ({**animation, "amount": {**amount, "quantity": {**quantity, "scope": "opponent_zones"}}}, addition),
            (animation, {**addition, "card": "$target.1"}),
            (animation, {**addition, "characteristics": {**addition["characteristics"], "duration": "until_end_of_turn"}}),
        )
        for effects in invalid:
            self.assertEqual((), earthbend_node_capabilities(effects=effects, target_schema=schema, mechanic_ids=node.mechanics))
        for body in (_HAND_QUERY_BODY.replace("cards in your hand", "lands you control"),
                     _HAND_QUERY_BODY.replace("the number", "twice the number")):
            record = replace(cards[0], oracle_text=body)
            blocked = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
            self.assertNotEqual("exact", blocked.status)
        semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            db, semantics, cards, trust_level="provisional", capability_registry=registry, capability_profile=profile,
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        return semantics

    def _native_case(self, root, db, semantics, *, stale):
        seats = ["A", "B"]
        label = "stale" if stale else "current"
        state = GameState(
            game_id="original-hand-land-" + label, config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={}, commander_oracle_ids={},
            turn_order=seats, turn_sequence=10, last_normal_turn_player="A", active_player="A",
            current_turn=TurnEntry("shoal-ten", "A", False), started=True,
            phase="precombat_main", step="main", phase_index=TURN_STEPS.index(("precombat_main", "main")),
        )
        engine = CommanderEngine(db, state, semantics)

        fixture_cards = {record.name: record for record in db.iter_cards()}

        def add(name, ref, owner, zone):
            printed = fixture_cards[name]
            card = CardInstance(
                object_id=ref + ":object", ref=ref, oracle_id=printed.oracle_id, printed_name=printed.name,
                owner=owner, controller=owner, zone=zone, zone_timestamp=engine._next_zone_timestamp(),
                acquired_control_turn_count=-1, known_to=seats[:] if zone == "battlefield" else [owner],
                revealed_to=seats[:] if zone == "battlefield" else [],
            )
            state.cards[card.object_id] = card
            state.players[owner].zones[zone].append(card.object_id)
            return card

        spell = add(_HAND_QUERY_SPELL, "hand-quantity-spell", "A", "hand")
        response = add(_HAND_QUERY_RESPONSE, "hand-size-response", "A", "hand")
        hidden = [add(name, f"private-sample-{index}", "A", "hand") for index, name in enumerate(_HAND_QUERY_PRIVATE)]
        blink = add(_HAND_QUERY_BLINK, "stale-target-response", "B", "hand")
        land = add(_HAND_QUERY_LAND, "original-land-target", "A", "battlefield")
        foreign = add(_HAND_QUERY_OTHER, "foreign-land-target", "B", "battlefield")
        old_incarnation = land.logical_object_id
        state.players["A"].mana_pool.update({"C": 1, "U": 1})
        engine._grant_priority("A")
        engine.pump()
        session = CommanderSession(db, engine, _state_projector(db, engine), initial_checkpoint=checkpoint_envelope(state))

        def act(seat, payload):
            result = session.act("pilot:" + seat, payload)
            self.assertTrue(result.ok, result.summary)

        def pass_until(predicate):
            for _ in range(20):
                if predicate():
                    return
                self.assertEqual("priority", engine.state.pending_decision.kind)
                act(session.pending_principals()[0].removeprefix("pilot:"), {"action_id": "pass"})
            self.fail("Original land scenario did not reach the expected priority boundary")

        def cast_action(card, seat):
            rows = session.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
            return next(row["id"] for row in rows if row.get("card") == card.ref)

        def assert_private():
            foreign_packet = json.dumps(session.packet("pilot:B", full=True))
            public_events = json.dumps([event.details for event in engine.state.events], default=str)
            for card in hidden:
                for secret in (card.ref, card.object_id, card.printed_name, card.oracle_id):
                    self.assertNotIn(secret, foreign_packet)
                    self.assertNotIn(secret, public_events)

        action = cast_action(spell, "A")
        live_hash = authoritative_state_hash(engine.state)
        denied = session.act("pilot:A", {"action_id": action, "pay": "auto", "targets": [foreign.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(live_hash, authoritative_state_hash(engine.state))
        act("A", {"action_id": action, "pay": "auto", "targets": [land.ref]})
        self.assertEqual(3, len(engine.state.players["A"].zones["hand"]))
        self.assertFalse(any(engine.state.players["A"].mana_pool.values()))
        assert_private()

        if stale:
            pass_until(lambda: session.pending_principals() == ["pilot:B"])
            act("B", {"action_id": cast_action(blink, "B"), "pay": "auto", "targets": [land.ref]})
            pass_until(lambda: len(engine.state.stack) == 1)
            replacement = engine.state.cards[land.object_id]
            self.assertEqual(("battlefield", land.ref), (replacement.zone, replacement.ref))
            self.assertNotEqual(old_incarnation, replacement.logical_object_id)
        else:
            pass_until(lambda: session.pending_principals() == ["pilot:A"])
            act("A", {"action_id": cast_action(response, "A"), "pay": "auto"})
            pass_until(lambda: len(engine.state.stack) == 1)
            self.assertEqual(2, len(engine.state.players["A"].zones["hand"]))

        pass_until(lambda: not engine.state.stack)
        result = engine.state.cards[land.object_id]
        types, subtypes, _ = engine._type_parts(engine._effective_card_data(result)["type_line"])
        if stale:
            self.assertNotIn("creature", types)
            self.assertEqual({"mountain"}, set(subtypes))
            self.assertFalse(result.counters)
            self.assertFalse(engine.state.delayed_triggers)
        else:
            self.assertEqual(old_incarnation, result.logical_object_id)
            self.assertEqual({"creature", "artifact", "land"}, set(types))
            self.assertEqual({"mountain", "island"}, set(subtypes))
            self.assertEqual(2, result.counters.get("+1/+1"))
            self.assertEqual({"power": 2, "toughness": 2},
                             {field: engine._numeric_stat(result.object_id, field) for field in ("power", "toughness")})
        self.assertFalse(engine.state.cards[foreign.object_id].counters)
        assert_private()
        tape = root / ("original-hand-count-" + label + "-record")
        session.save(tape, include_review=False)
        replay = replay_record(tape, db, verify=True)
        self.assertTrue(replay["ok"])
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])
        self.assertFalse(json.loads((tape / "semantics.json").read_bytes())["include_builtin_packs"])
