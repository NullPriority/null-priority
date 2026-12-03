from __future__ import annotations

from common import fixture_card_named

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.program_generation import register_generated_programs
from quorune.compiler.public_quantity_mana import public_quantity_mana_template
from quorune.compiler.public_quantity_mana_effects import public_quantity_mana_effect_template
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.public_characteristic_aggregate_model import (
    OTHER_CREATURE_MAXIMUM_CAPABILITY,
    PublicCharacteristicAggregateSpec,
)
from quorune.public_quantity_mana_model import validate_dynamic_mana_output
from quorune.public_quantity_mana_runtime import public_quantity_mana_amount
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.public_quantity_mana import PublicQuantityActivatedManaHandler
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
SOURCE = "Furnace Canopy Surveyor"
ALLY = "Stonecutting Petrel"
HIGH_ALLY = "Moon Quarry Kestrel"
OPPONENT = "Otherbank Colossus"
BUFF = "Raise the Scaffold"
MANA_TEXT = "Add X mana of any one color, where X is the greatest power among other creatures you control."


class SourceExcludingMaximumManaTests(unittest.TestCase):
    def make_database(self, folder):
        cards = [
            ("774c72a8-9e8a-41aa-9ec1-b670eda06718", SOURCE, "Creature — Artificer", "{T}: " + MANA_TEXT, 11, 8),
            ("db8ba858-29ca-4f69-a7f5-647813aca8b0", ALLY, "Creature — Bird", "", 3, 4),
            ("812f7632-1820-4004-b846-5f5359dbb329", HIGH_ALLY, "Creature — Bird", "", 5, 4),
            ("9096243f-2f55-4cfe-9d9e-f37581fc6e17", OPPONENT, "Creature — Giant", "", 17, 7),
            ("debb2b1e-0d9d-4292-9bed-ef18408bb9ec", BUFF, "Sorcery",
             "Target creature gets +4/+0 until end of turn.", None, None),
        ]
        rows = []
        for oracle_id, name, type_line, text, power, toughness in cards:
            row = {
                "oracle_id": oracle_id, "name": name, "type_line": type_line, "oracle_text": text,
                "mana_cost": "{0}", "cmc": 0, "layout": "normal", "legalities": {"commander": "legal"},
            }
            if power is not None:
                row.update(power=str(power), toughness=str(toughness))
            rows.append(row)
        fixture = folder / "original.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": rows, "rulings": []}), encoding="utf-8")
        destination = folder / "original.sqlite3"
        build_fixture_database(fixture, destination)
        return CardDatabase(destination)

    def run_native_case(self, database, semantics, record, *, eligible):
        seats = ["A", "B"]
        state = GameState(
            game_id=record.name, config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={},
            commander_oracle_ids={}, turn_order=seats, turn_sequence=8, last_normal_turn_player="A",
            active_player="A", current_turn=TurnEntry("canopy-eight", "A", False), started=True,
            phase="precombat_main", step="main",
        )
        engine = CommanderEngine(database, state, semantics)

        fixture_cards = {record.name: record for record in database.iter_cards()}

        def add(name, ref, *, owner="A", zone="battlefield"):
            printed = fixture_cards[name]
            card = CardInstance(
                object_id=ref + ":physical", ref=ref, oracle_id=printed.oracle_id, printed_name=printed.name,
                owner=owner, controller=owner, zone=zone, acquired_control_turn_count=-1,
                zone_timestamp=engine._next_zone_timestamp(), known_to=seats if zone == "battlefield" else [owner],
                revealed_to=seats if zone == "battlefield" else [],
            )
            state.cards[card.object_id] = card
            state.players[owner].zones[zone].append(card.object_id)
            return card

        source = add(SOURCE, "surveyor")
        add(OPPONENT, "giant", owner="B")
        if eligible:
            smaller = add(ALLY, "petrel")
            add(HIGH_ALLY, "kestrel")
            buff = add(BUFF, "scaffold", zone="hand")
        engine._grant_priority("A")
        engine.pump()
        session = CommanderSession(
            database, engine, StateProjector(database, state), initial_checkpoint=checkpoint_envelope(state),
        )

        def actions():
            return session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

        def mana_offer(amount):
            offer, = (row for row in actions() if row["id"].startswith(f"activate:{source.ref}:"))
            output = offer["choice_schema"]["mana_output"]
            self.assertEqual({"tap": 1}, offer["cost_summary"])
            self.assertTrue(offer["mana_ability"])
            self.assertIs(output["single_color"], True)
            self.assertEqual(set("WUBRG"), set(output["allowed_colors"]))
            self.assertEqual(amount, output["total"])
            return offer["id"]

        mana_offer(5 if eligible else 0)
        if eligible:
            cast = next(row["id"] for row in actions() if row.get("card") == buff.ref)
            result = session.act("pilot:A", {"action_id": cast, "pay": "auto", "targets": [smaller.ref]})
            self.assertTrue(result.ok, result.summary)
            for _ in range(8):
                if not engine.state.stack:
                    break
                result = session.act(session.pending_principals()[0], {"action_id": "pass"})
                self.assertTrue(result.ok, result.summary)
            self.assertFalse(engine.state.stack)
            self.assertEqual(7, engine._numeric_stat(smaller.object_id, "power"))

        expected = 7 if eligible else 0
        denials = (
            (("B", {"U": 7}), ("A", {"U": 4, "G": 3}), ("A", {"U": 5}), ("A", {"C": 7}))
            if eligible else (("B", {}), ("A", {"U": 1}))
        )
        before = authoritative_state_hash(engine.state)
        for principal, output in denials:
            result = session.act("pilot:" + principal, {"action_id": mana_offer(expected), "mana_output": output})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertFalse(engine.state.cards[source.object_id].tapped)
        selection = {"mana_output": {"U": 7}} if eligible else {"mana_choice": "G"}
        result = session.act("pilot:A", {"action_id": mana_offer(expected), **selection})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(engine.state.cards[source.object_id].tapped)
        self.assertFalse(engine.state.stack)
        pool = {color: amount for color, amount in engine.state.players["A"].mana_pool.items() if amount}
        self.assertEqual({"U": 7} if eligible else {}, pool)
        session.save(record, include_review=False)
        replay = replay_record(record, database, verify=True)
        self.assertTrue(replay["ok"])
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_other_creature_maximum_mana_native_replays_current_controlled_set(self):
        with TemporaryDirectory() as temporary, self.make_database(Path(temporary)) as database:
            capabilities = load_default_capability_registry()
            semantics = SemanticRegistry(include_builtin_packs=False)
            register_generated_programs(
                database, semantics, tuple(database.iter_cards()), trust_level="provisional",
                capability_registry=capabilities, capability_profile=PROFILE, promote_exact_runtime_handlers=True,
                promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
                promote_exact_capability_declarations=True,
            )
            self.run_native_case(database, semantics, Path(temporary) / "changing", eligible=True)
            self.run_native_case(database, semantics, Path(temporary) / "empty", eligible=False)

    def test_other_creature_maximum_mana_rejects_forged_scope_and_withheld_authority(self):
        capability = OTHER_CREATURE_MAXIMUM_CAPABILITY
        registry = load_default_capability_registry()
        with TemporaryDirectory() as temporary, self.make_database(Path(temporary)) as database:
            record = fixture_card_named(database, SOURCE)
            node, = compile_oracle_card(record, capability_registry=registry, capability_profile=PROFILE).faces[0].nodes
            self.assertTrue(node.exact)
            ability, = compile_card_program(
                database, record, capability_registry=registry, capability_profile=PROFILE, trust_level="trusted",
            ).abilities
            bound = bind_semantic_program_runtime(ability, capability_registry=registry, profile=PROFILE)
            self.assertTrue(bound["strict"], bound)
            remaining = tuple(value for value in ability.capability_dependencies if value != capability)
            self.assertIn("mana.production.public_quantity", remaining)
            withheld = replace(ability, capability_dependencies=remaining,
                               capability_closure=registry.closure(remaining, profile=PROFILE).to_dict())
            denied = bind_semantic_program_runtime(withheld, capability_registry=registry, profile=PROFILE)
            self.assertFalse(denied["strict"], denied)
            self.assertTrue(any(capability in blocker for blocker in denied["blockers"]), denied)
            handler, = node.handlers

        descriptor = thaw_value(handler)
        verifier = PublicQuantityActivatedManaHandler()
        spec = verifier.validate(descriptor)
        self.assertEqual((9, 5), (spec.output.schema_version, spec.output.amount.schema_version))
        mutations = (
            ("costs", "tap_source", False), ("costs", "life_payment", 1),
            ("costs", "exile_source_from_hand", True), ("output", "schema_version", 1),
            ("output", "selection", "combination"), ("output", "restriction", "creature_spell_only"),
            ("amount", "characteristic", "mana_value"), ("amount", "reduction", "sum"),
        )
        for section, field, value in mutations:
            with self.subTest(section=section, field=field):
                altered = deepcopy(descriptor)
                branch = altered["ability"]["output"]["amount"] if section == "amount" else altered["ability"][section]
                branch[field] = value
                with self.assertRaises((ValueError, SemanticNodeError)):
                    verifier.validate(altered)
        with self.assertRaises((ValueError, SemanticNodeError)):
            validate_dynamic_mana_output(replace(spec.to_activated_ability(), tap_source=False))
        self.assertIsNone(public_quantity_mana_template(MANA_TEXT, source_name=SOURCE))
        self.assertIsNone(public_quantity_mana_effect_template(MANA_TEXT, source_name=SOURCE))
        legacy = PublicCharacteristicAggregateSpec(
            "mana_value", "sum", "source_controller", ObjectQuerySpec(zones=("battlefield",)), schema_version=3,
        )
        self.assertTrue(legacy.excludes_source)
        self.assertNotIn(capability, legacy.capability_dependencies)

    def test_other_creature_maximum_mana_excludes_only_the_supplied_incarnation(self):
        output = public_quantity_mana_template(MANA_TEXT, source_name=SOURCE, allow_source_excluding_maximum=True)
        self.assertIsNotNone(output)

        def card(ref, controller, power):
            return CardInstance(
                object_id=ref, ref=ref, oracle_id="synthetic:" + ref, printed_name=ref, owner=controller,
                controller=controller, zone="battlefield", annotations={"power": str(power)},
            )

        def effective(subject):
            return {"type_line": "Creature — Scout", "power": subject.annotations["power"], "toughness": "3"}

        def host(*cards):
            return SimpleNamespace(
                state=SimpleNamespace(players={"A": object(), "B": object()}, cards={card.object_id: card for card in cards}),
                _effective_card_data=effective, _type_parts=type_parts,
            )

        source, ally, opponent = card("source", "A", 12), card("ally", "A", 4), card("opponent", "B", 17)
        self.assertEqual(4, public_quantity_mana_amount(host(source, ally, opponent), "A", source, output))
        self.assertEqual(0, public_quantity_mana_amount(host(source, opponent), "A", source, output))
        new_incarnation = replace(source, zone_change_counter=source.zone_change_counter + 1)
        self.assertEqual(12, public_quantity_mana_amount(host(new_incarnation, ally, opponent), "A", source, output))
