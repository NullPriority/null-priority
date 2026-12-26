"""Stage B real CommanderEngine E2E tests for P2 Batch 3 ``p2-sb-69``
(``p2-b3-09``).

Covers 2 cards:
1. Guff Rewrites History (``7ff7af5f-e4e3-40af-8882-756564bfa479``, CMM, ``{2}{R}``)
   - Choose one nonenchantment, nonland permanent per player (skipping players with
     no eligible permanent; excluding enchantments and lands).
   - Shuffle those permanents into their owners' libraries.
   - Each player who controlled one of those permanents exiles cards from the top
     of their library until they exile a nonland card, puts the rest on the bottom
     in a random order.
   - Each affected player may cast the nonland card they exiled without paying its
     mana cost (or decline).
2. Harsh Mercy (``dcd65c9b-4aaa-42af-869f-de179ae57c9f``, CMM, ``{2}{W}``)
   - Each active player chooses a canonical CR 205.3m creature type in APNAP order.
   - Destroys all creatures that aren't of a type chosen this way.
   - Chosen creature types survive; regeneration shields are ignored
     (``regeneration_prohibited=True``).
   - Rejects invalid creature type strings.
"""

from __future__ import annotations

from stack_item_support import push_engine_spell


from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import attach_fixture_db_deck
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.damage_removal_04_runtime import (
    GUFF_REWRITES_HISTORY_HANDLER_ID,
    GUFF_REWRITES_HISTORY_NAME,
    GUFF_REWRITES_HISTORY_OP,
    GUFF_REWRITES_HISTORY_ORACLE_ID,
    GUFF_REWRITES_HISTORY_TEMPLATE_ID,
    HARSH_MERCY_CAPABILITY,
    HARSH_MERCY_EVENT,
    HARSH_MERCY_HANDLER_ID,
    HARSH_MERCY_NAME,
    HARSH_MERCY_OP,
    HARSH_MERCY_ORACLE_ID,
    HARSH_MERCY_TEMPLATE_ID,
    P2_B3_09_OPS,
)
from quorune.session import CommanderSession
from tests.capability_registry_support import integrated_registry as _integrated_registry
from runtime_assertion_support import find_program_key as _shared_find_program_key
from tests.engine_card_fixture_support import attach_engine_record_card
from tests.session_fixture_support import build_predicate_promoted_session

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_69.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"

_TARGET_ORACLE_IDS = (
    GUFF_REWRITES_HISTORY_ORACLE_ID,
    HARSH_MERCY_ORACLE_ID,
)

# Real catalog oracle IDs verified against cards.sqlite3
_SOL_RING = "6ad8011d-3471-4369-9d68-b264cc027487"
_ARCANE_SIGNET = "0bc7f093-bef0-4f1a-852c-4b75ebf54838"
_MIND_STONE = "c97361b5-af16-4a7b-af85-a429dbaf4ad2"
_LIGHTNING_BOLT = "4457ed35-7c10-48c8-9776-456485fdf070"
_GOBLIN_GUIDE = "51d9564b-44fc-4de1-9119-09d7b4089378"
_LLANOWAR_ELVES = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
_GRIZZLY_BEARS = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_RHYSTIC_STUDY = "53236dd7-845a-444c-96d5-f41ed7325d8f"
_MOUNTAIN = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
_PLAINS = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
_FOREST = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
_ISLAND = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
_DRUDGE_SKELETONS = "c180ed02-07f4-4538-9bea-8c249234a8e2"
_ELITE_VANGUARD = "b3b9a87d-cb95-435c-90b6-037406cab32e"


def _is_sb69_program(prog) -> bool:
    return any(
        hasattr(eff, "get") and eff.get("op") in P2_B3_09_OPS
        for eff in (getattr(prog, "effects", ()) or ())
    )


def _build_session(db: CardDatabase, *, seed: int = 69) -> tuple[CommanderSession, CapabilityRegistry]:
    default_reg = load_default_capability_registry()
    trusted_reg = _integrated_registry()

    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    session = build_predicate_promoted_session(
        db,
        records,
        deck_name="P2 SB69 Test",
        seed=seed,
        capability_registry=default_reg,
        promote_predicate=_is_sb69_program,
        opening_mode="first_action",
    )
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    position: str = "top",
    controller: str | None = None,
) -> CardInstance:
    return attach_engine_record_card(
        engine,
        record,
        controller or seat,
        zone,
        seq_attr="_p2_sb69_seq",
        id_format="sb69obj{seq:08d}",
        ref_suffix_mode="id_suffix6",
        owner=seat,
        ref=ref,
        library_to_top=(position != "bottom"),
        zone_seat_is_controller_on_bf=True,
    )


def _find_program_key(engine: CommanderEngine, oracle_id: str, op: str) -> str:
    return _shared_find_program_key(
        engine, oracle_id, op,
        error_template="No compiled semantic program for {oracle_id} with op={op}",
    )


def _push_spell(
    engine: CommanderEngine,
    card: CardInstance,
    semantic_key: str,
    *,
    label: str,
    context: dict | None = None,
) -> StackItem:
    return push_engine_spell(
        engine,
        controller=card.owner,
        label=label,
        card_object_id=card.object_id,
        source_object_id=card.object_id,
        semantic_key=semantic_key,
        context=context,
        close_decision=True,
    )


class P2Sb69MetadataAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_guff_rewrites_history_compiles_with_spec_p2_sb_69(self) -> None:
        rec = self.db.by_oracle_id(GUFF_REWRITES_HISTORY_ORACLE_ID)
        compiled = compile_oracle_card(
            rec,
            capability_registry=_integrated_registry(),
            capability_profile="commander_review",
        )
        matched = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.template_id == GUFF_REWRITES_HISTORY_TEMPLATE_ID
        ]
        self.assertEqual(len(matched), 1)
        node = matched[0]
        self.assertEqual(node.kind, "spell_ability")
        self.assertEqual(node.effects[0]["op"], GUFF_REWRITES_HISTORY_OP)

    def test_harsh_mercy_compiles_with_spec_p2_sb_69(self) -> None:
        rec = self.db.by_oracle_id(HARSH_MERCY_ORACLE_ID)
        compiled = compile_oracle_card(
            rec,
            capability_registry=_integrated_registry(),
            capability_profile="commander_review",
        )
        matched = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.template_id == HARSH_MERCY_TEMPLATE_ID
        ]
        self.assertEqual(len(matched), 1)
        node = matched[0]
        self.assertEqual(node.kind, "spell_ability")
        self.assertEqual(node.effects[0]["op"], HARSH_MERCY_OP)

    def test_choice_handlers_registered_p2_sb_69(self) -> None:
        reg = default_semantic_choice_registry()
        guff_handler = reg.handler_for_operation(GUFF_REWRITES_HISTORY_OP)
        hm_handler = reg.handler_for_operation(HARSH_MERCY_OP)
        self.assertIsNotNone(guff_handler)
        self.assertIsNotNone(hm_handler)
        self.assertEqual(guff_handler.handler_id, GUFF_REWRITES_HISTORY_HANDLER_ID)
        self.assertEqual(hm_handler.handler_id, HARSH_MERCY_HANDLER_ID)

    def test_cap_fragment_validates_against_repo_indices_p2_sb_69(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_69.json not present on CI")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        known_rules = {r["rule_id"] for r in rule_index["rules"]}
        default_reg = load_default_capability_registry()
        for cap in frag["capabilities"]:
            self.assertEqual(cap["status"], "trusted")
            for rule_id in cap["rules"]:
                self.assertIn(rule_id, known_rules)
            self.assertIsNone(default_reg.capability(cap["id"]))


class P2Sb69HarshMercyE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        attach_fixture_db_deck(
            cls, resolve_pinned_card_db(), "Creature type choices",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _mercy_game(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, HARSH_MERCY_NAME, zone="hand")
        self.assert_closed(game, spell)
        return game, spell

    def _choose(self, game, seat, subtype, prior, *, private=None):
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual(["pilot:" + seat], game.pending_principals())
        ctx = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
        self.assertEqual(seat, ctx["choosing_player"])
        self.assertEqual(prior, ctx["chosen_types"])
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            if private is not None and viewer != "pilot:D":
                self.assertNotIn(private.ref, json.dumps(packet))
                self.assertNotIn(private.object_id, json.dumps(packet))
            if viewer != "pilot:" + seat:
                self.assertFalse((packet.get("decision") or {}).get("cap"))
        command = {"action_id": "choose", "choice": subtype}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + ("A" if seat != "A" else "B"), command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, {**command, "choice": "not-a-type"})
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def test_type_choice_registered_spell(self):
        from test_controller_creature_keyword_absence import register_card

        record = self.db.by_oracle_id(HARSH_MERCY_ORACLE_ID)
        self.assertEqual((HARSH_MERCY_NAME, "{2}{W}", "Sorcery"), (record.name, record.mana_cost, record.type_line))
        self.assertEqual("Each player chooses a creature type. Destroy all creatures that aren't of a type "
                         "chosen this way. They can't be regenerated.", record.oracle_text)
        self.assertFalse(self.db.rulings(record))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        face, = ir.faces
        node, = face.nodes
        self.assertEqual(HARSH_MERCY_TEMPLATE_ID, node.template_id)
        self.assertEqual(record.oracle_text, node.text)
        self.assertEqual((0, len(record.oracle_text), 1), (node.span.start, node.span.end, node.span.line))
        for wrong in (record.oracle_text.replace("Each player chooses", "Choose"),
                      record.oracle_text.split(" They can't")[0], record.oracle_text + " Draw a card."):
            with self.subTest(text=wrong):
                neighbor = compile_oracle_card(replace(record, oracle_text=wrong),
                                               capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotIn(HARSH_MERCY_TEMPLATE_ID, {n.template_id for f in neighbor.faces for n in f.nodes})
        binding, semantics = register_card(self.db, self.registry, HARSH_MERCY_NAME)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual("capability_closed", binding["trust_basis"])
        program, = semantics.programs_for_oracle(HARSH_MERCY_ORACLE_ID)
        self.assertEqual(("spell:front", "resolve", "stack"), (program.ability_id, program.event, program.active_zone))
        self.assertIsNone(program.target_schema)
        self.assertIsNone(program.cost_schema)
        self.assertFalse(program.handlers)
        self.assertEqual(("front", "graveyard"), (program.provenance["face_id"], program.destination))
        self.assertEqual([{"op": HARSH_MERCY_OP, "player": "$controller", "p2_b3_09_version": 1}],
                         list(program.effects))
        self.assertLessEqual({HARSH_MERCY_CAPABILITY, "permanent.destroy.fixed_set",
                              "permanent.destroy.regeneration_prohibition"}, set(program.capability_dependencies))

        # All players still choose with no creatures present. A named type need not exist in play.
        game, spell = self._mercy_game(6900401)
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "W": 1})
        action = self.action(game, "A", spell)
        self.assertFalse(action.get("target_schema"))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": action["id"], "pay": "auto", "targets": ["B"]},
        )
        self.cast_for(game, "A", spell)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual([], game.state.stack[-1].targets)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        prior = {}
        for seat in "ABCD":
            self._choose(game, seat, "goblin", prior)
            prior[seat] = "goblin"
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        event, = [row for row in game.state.events if row.code == HARSH_MERCY_EVENT]
        self.assertEqual(prior, event.details["chosen_types"])
        self.assertFalse(event.details["destroyed_refs"])
        self.replay(game, load=True)

    def test_type_choice_response_and_replay(self):
        from quorune.record import authoritative_state_hash

        game, spell = self._mercy_game(6900402)
        flash = self.add(game.engine, "Vedalken Orrery")
        troll = self.add(game.engine, "Troll Ascetic", seat="B")
        phase = self.add(game.engine, "Reality Ripple", zone="hand", seat="C")
        drake = self.add(game.engine, "Wind Drake", seat="C")
        private = self.add(game.engine, "Memnite", zone="hand", seat="D", ref="mercy-private-hand")
        soldier = self.add(game.engine, "Elite Vanguard", seat="B")
        elf = self.add(game.engine, "Llanowar Elves", seat="D")
        changeling = self.add(game.engine, "Universal Automaton", seat="C")
        artifact = self.add(game.engine, "Sol Ring")
        myr = self.add(game.engine, "Darksteel Myr", seat="D")
        bear = self.add(game.engine, "Grizzly Bears")
        shield = self.add(game.engine, "Grizzly Bears", seat="B", ref="mercy-shield")
        shield.counters["shield"] = 1
        for support in (flash, troll, phase):
            self.assert_closed(game, support)
        self.prepare(game, actor="A", active="B", mana={"C": 2, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "G": 1})
        game.state.players["C"].mana_pool.update({"C": 1, "U": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{troll.ref}:")]
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": offer["id"], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[troll.object_id].regeneration_shields)
        self.cast_for(game, "C", phase, [drake.ref])
        self.resolve_top(game)
        self.assertTrue(game.state.cards[drake.object_id].phased_out)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        prior = {}
        for seat, subtype in (("B", "soldier"), ("C", "soldier"), ("D", "druid")):
            self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
            self._choose(game, seat, subtype, prior, private=private)
            prior[seat] = subtype
            if seat == "C":
                game = self.replay(game, load=True)

        # Omit only the regeneration prohibition on the actual issued destruction set.
        omitted = self.replay(game, load=True)
        restored = self.replay(game, load=True)

        def finish(session):
            self._choose(session, "A", "sliver", prior, private=private)
            self.assertIsNone(self.resolve(session))
            return session.state.cards[troll.object_id]

        self.assertEqual("graveyard", finish(game).zone)
        live_owner = type(omitted.engine).destroy_permanent_set_intent
        reached = []

        def allow_regeneration(host, intent):
            reached.append((intent.regeneration_prohibited, tuple(intent.spec.query.excluded_subtypes)))
            return live_owner(host, replace(intent, regeneration_prohibited=False))

        with patch.object(type(omitted.engine), "destroy_permanent_set_intent", allow_regeneration):
            survivor = finish(omitted)
        self.assertEqual([(True, ("druid", "sliver", "soldier"))], reached)
        self.assertEqual(("battlefield", True, 0), (survivor.zone, survivor.tapped, survivor.regeneration_shields))
        self.assertEqual("graveyard", omitted.state.cards[bear.object_id].zone)
        self.assertEqual("graveyard", finish(restored).zone)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        for kept in (soldier, elf, changeling, artifact, myr, shield, drake, flash):
            self.assertEqual("battlefield", restored.state.cards[kept.object_id].zone)
        self.assertTrue(restored.state.cards[drake.object_id].phased_out)
        self.assertNotIn("shield", restored.state.cards[shield.object_id].counters)
        self.assertEqual("graveyard", restored.state.cards[bear.object_id].zone)
        event, = [row for row in restored.state.events if row.code == HARSH_MERCY_EVENT]
        self.assertEqual({**prior, "A": "sliver"}, event.details["chosen_types"])
        self.assertCountEqual([troll.ref, bear.ref, shield.ref, myr.ref], event.details["destroyed_refs"])
        batch, = [row for row in restored.state.events if row.code == "effect.permanent.destroy_set"]
        self.assertEqual((4, 2), (batch.details["affected_count"], batch.details["destroyed_count"]))
        self.assertEqual("A", restored.state.cards[spell.object_id].owner)
        turn = restored.state.turn_sequence
        self.until(restored, lambda current: current.state.turn_sequence > turn)
        self.replay(restored, load=True)

    def test_type_choice_scope_and_withdrawal(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.library_search_control import CONTROL_FIELD
        from quorune.record import authoritative_state_hash
        from quorune.rules.closed_effect_program_shapes import direct_resolution_spell_dependencies
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_choices.registry import describe_choice_passthrough

        game, spell = self._mercy_game(6900403)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        effect, = program.effects
        required = {HARSH_MERCY_CAPABILITY, "permanent.destroy.fixed_set", "permanent.destroy.regeneration_prohibition"}
        self.assertEqual(required, set(direct_resolution_spell_dependencies(program)))
        self.assertEqual(("generated_oracle_ir", "spell_resolution", "p2-b3-09", "cr-101-4", "cr-205-3m",
                          "cr-608-2c", "cr-701-8", "cr-701-19"), tuple(program.coverage))

        def trusted(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=self.registry,
                                                 profile="commander_review")["strict"]

        self.assertTrue(trusted(program))
        before = authoritative_state_hash(game.state)
        for cap in sorted(required):
            with self.subTest(withdrawn=cap):
                self.assert_shared_capability_required(spell.oracle_id, cap)
                deps = [key for key in program.capability_dependencies if key != cap]
                changed = replace(program, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                self.assertFalse(trusted(changed))
        for changes in ({"effects": [dict(effect, p2_b3_09_version=True)]},
                        {"effects": [dict(effect, p2_b3_09_version=1.0)]},
                        {"effects": [dict(effect, player="B")]},
                        {"effects": [dict(effect, _chosen_types=[["A", "elf"]])]},
                        {"effects": [effect, effect]}, {"target_schema": {"count": 1, "categories": ["player"]}},
                        {"effects": [dict(effect, op=GUFF_REWRITES_HISTORY_OP)]},
                        {"provenance": {**program.provenance, "template_id": GUFF_REWRITES_HISTORY_TEMPLATE_ID}},
                        {"destination": "hand"},
                        {"event": "activate", "active_zone": "battlefield"}):
            with self.subTest(mutation=changes):
                invalid = replace(program, **changes)
                with self.assertRaises(ValueError):
                    direct_resolution_spell_dependencies(invalid)
                self.assertFalse(trusted(invalid))

        # The component registry rejects the substituted choice handler
        # during construction, before the independent spell proof runs.
        from quorune.semantic_runtime.context import SemanticNodeError

        forged = [{"handler_id": HARSH_MERCY_HANDLER_ID}]
        with self.assertRaisesRegex(SemanticNodeError, "Unknown runtime handler ID"):
            replace(program, handlers=forged)
        # Also exercise the post-construction guards on a detached program.
        invalid = replace(program)
        invalid.handlers = forged
        with self.assertRaises(ValueError):
            direct_resolution_spell_dependencies(invalid)
        self.assertFalse(trusted(invalid))
        self.assertFalse(program.handlers)
        self.assertTrue(trusted(program))

        choices = default_semantic_choice_registry()
        handler = choices.handler_for_operation(HARSH_MERCY_OP)
        self.assertTrue(handler.requires_round_responder)
        self.assertEqual({"handler_id": HARSH_MERCY_HANDLER_ID, "operation": HARSH_MERCY_OP, "schema_version": 1,
                          "capability_dependencies": ["permanent.destroy.fixed_set", "permanent.destroy.regeneration_prohibition"]},
                         describe_choice_passthrough(handler))
        self.assertEqual(("p2_b3_09_version", "player", "_caster", "_stack_ref", "_order", "_chosen_types"),
                         handler.continuation_fields)
        self.assertEqual(("prompt", "choosing_player", "chosen_types"), handler.projected_fields)
        self.assertEqual((), handler.private_data)
        self.assertEqual(("HarshMercyDestroyIntent",), handler.mutation_path)
        lookup = type(choices).handler_for_operation

        def altered_handler(registry, operation):
            if operation != HARSH_MERCY_OP:
                return lookup(registry, operation)
            if mutation is None:
                raise SemanticChoiceError("Missing round handler")
            return replace(handler, **mutation)

        for mutation in (None, {"schema_version": 2}, {"requires_round_responder": False},
                         {"capability_dependencies": ("permanent.destroy.fixed_set",)}):
            with self.subTest(handler=mutation):
                with patch.object(type(choices), "handler_for_operation", altered_handler):
                    self.assertFalse(trusted(program))
                    self.assertFalse(trusted(replace(program)))
                self.assertTrue(trusted(program))
        self.assertEqual(before, authoritative_state_hash(game.state))

        # A genuine pending continuation cannot change chooser, stack or completed prefix.
        victim = self.add(game.engine, "Grizzly Bears", seat="C")
        redirect = self.add(game.engine, "Rest in Peace", seat="D")
        scenario.prepare_checkpoint(self, game, redirect, mana={"C": 2, "W": 1})
        self.cast_for(game, "A", spell)
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        original = {k: v for k, v in pending.continuation.items() if k != CONTROL_FIELD}
        owner, saved = choices.decode_continuation(original)
        query = game.engine._semantic_choice_query(
            "A", effect=saved.effect, stack_item=game.state.stack[-1],
        )
        state = authoritative_state_hash(game.state)
        for fields in ({"_order": ["B", "A", "C", "D"]}, {"_order": ["A", "A", "C", "D"]},
                       {"_chosen_types": [["B", "elf"]]}, {"_chosen_types": [["A", "elf"], ["A", "elf"]]},
                       {"_stack_ref": "old-spell"}, {"_caster": "D"}, {"player": "D"}):
            with self.subTest(fields=fields), self.assertRaises(SemanticChoiceError):
                owner.complete(replace(saved, effect={**saved.effect, **fields}), {"choice": "elf"}, query)
        self.assertEqual(state, authoritative_state_hash(game.state))
        prior = {}
        for seat in "ABCD":
            self._choose(game, seat, "elf", prior)
            prior[seat] = "elf"
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[victim.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[redirect.object_id].zone)
        self.replay(game, load=True)

        game, spell = self._mercy_game(6900404)
        counter = self.add(game.engine, "Counterspell", seat="C", zone="hand")
        untouched = self.add(game.engine, "Grizzly Bears", seat="B")
        self.prepare(game, mana={"C": 2, "W": 1})
        game.state.players["C"].mana_pool.update({"U": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        self.cast_for(game, "C", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[untouched.object_id].zone)
        self.assertFalse(any(row.code in {HARSH_MERCY_EVENT, "effect.permanent.destroy_set"} for row in game.state.events))
        self.replay(game, load=True)

    def test_harsh_mercy_destroys_nonchosen_and_ignores_regeneration_p2_sb_69(self) -> None:
        session, _ = _build_session(self.db, seed=101)
        engine = session.engine

        goblin = _attach_card(engine, self.db.by_oracle_id(_GOBLIN_GUIDE), "A", "battlefield")
        elf = _attach_card(engine, self.db.by_oracle_id(_LLANOWAR_ELVES), "B", "battlefield")
        bear = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS), "C", "battlefield")
        skeleton = _attach_card(engine, self.db.by_oracle_id(_DRUDGE_SKELETONS), "D", "battlefield")
        skeleton.regeneration_shields = 1

        spell_card = _attach_card(engine, self.db.by_oracle_id(HARSH_MERCY_ORACLE_ID), "A", "stack")
        sem_key = _find_program_key(engine, HARSH_MERCY_ORACLE_ID, HARSH_MERCY_OP)
        _push_spell(engine, spell_card, sem_key, label=HARSH_MERCY_NAME)

        engine._prepare_stack_resolution()
        choices = {"A": "goblin", "B": "elf", "C": "goblin", "D": "elf"}
        seen_order: list[str] = []
        for _ in range(8):
            dec = session.state.pending_decision
            if dec is None or dec.kind == "priority":
                break
            actor = next(iter(dec.payload_by_actor))
            seen_order.append(actor)
            pkt = StateProjector(engine.card_db, engine.state).packet(
                f"pilot:{actor}", ProjectionCursor()
            )
            self.assertIn(actor, pkt["state"]["players"])
            res = session.act(f"pilot:{actor}", {"action_id": "choose", "choice": choices[actor]})
            self.assertTrue(res.ok, res.summary)

        self.assertEqual(seen_order, ["A", "B", "C", "D"])
        self.assertEqual(goblin.zone, "battlefield")
        self.assertEqual(elf.zone, "battlefield")
        self.assertEqual(bear.zone, "graveyard")
        self.assertEqual(skeleton.zone, "graveyard")

    def test_harsh_mercy_rejects_invalid_creature_type_p2_sb_69(self) -> None:
        session, _ = _build_session(self.db, seed=102)
        engine = session.engine

        spell_card = _attach_card(engine, self.db.by_oracle_id(HARSH_MERCY_ORACLE_ID), "A", "stack")
        sem_key = _find_program_key(engine, HARSH_MERCY_ORACLE_ID, HARSH_MERCY_OP)
        _push_spell(engine, spell_card, sem_key, label=HARSH_MERCY_NAME)

        engine._prepare_stack_resolution()
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        actor = next(iter(dec.payload_by_actor))
        res = session.act(f"pilot:{actor}", {"action_id": "choose", "choice": "not-a-creature-type"})
        self.assertFalse(res.ok)


class P2Sb69GuffRewritesHistoryE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_guff_shuffles_nonenchantment_nonland_exiles_until_nonland_and_offers_free_cast_p2_sb_69(
        self,
    ) -> None:
        session, _ = _build_session(self.db, seed=201)
        engine = session.engine

        # Player A has Sol Ring (eligible) and Rhystic Study (enchantment, excluded).
        sol_a = _attach_card(engine, self.db.by_oracle_id(_SOL_RING), "A", "battlefield")
        rhystic_a = _attach_card(engine, self.db.by_oracle_id(_RHYSTIC_STUDY), "A", "battlefield")
        # Player B has Arcane Signet (eligible) and Mountain (land, excluded).
        signet_b = _attach_card(engine, self.db.by_oracle_id(_ARCANE_SIGNET), "B", "battlefield")
        mtn_b = _attach_card(engine, self.db.by_oracle_id(_MOUNTAIN), "B", "battlefield")
        # Players C and D have only lands -> skipped.
        _attach_card(engine, self.db.by_oracle_id(_PLAINS), "C", "battlefield")
        _attach_card(engine, self.db.by_oracle_id(_FOREST), "D", "battlefield")

        # Put a known nonland on top of A's library (after shuffle, any nonland could hit,
        # so ensure libraries have nonlands at top or are small/predictable).
        # Clear A and B libraries so exile-until-nonland deterministically hits our card.
        for seat in ("A", "B"):
            for oid in list(engine.state.players[seat].zones["library"]):
                engine.state.cards.pop(oid, None)
            engine.state.players[seat].zones["library"].clear()
        _attach_card(engine, self.db.by_oracle_id(_MIND_STONE), "A", "library")
        _attach_card(engine, self.db.by_oracle_id(_LIGHTNING_BOLT), "B", "library")

        spell_card = _attach_card(
            engine, self.db.by_oracle_id(GUFF_REWRITES_HISTORY_ORACLE_ID), "A", "stack"
        )
        sem_key = _find_program_key(engine, GUFF_REWRITES_HISTORY_ORACLE_ID, GUFF_REWRITES_HISTORY_OP)
        _push_spell(engine, spell_card, sem_key, label=GUFF_REWRITES_HISTORY_NAME)

        engine._prepare_stack_resolution()
        target_prompts: list[tuple[str, list[str]]] = []
        cast_prompts: list[str] = []
        for _ in range(12):
            dec = session.state.pending_decision
            if dec is None or dec.kind == "priority":
                break
            actor = next(iter(dec.payload_by_actor))
            payload = dec.payload_by_actor[actor]
            actions = payload.get("legal_actions", [])
            choice_schema = actions[0].get("choice_schema", {}) if actions else {}
            pub_ctx = payload.get("public_context") or {}
            phase = pub_ctx.get("phase") or payload.get("phase")
            if phase == "choose_targets" or "target_player" in pub_ctx or "target_player" in payload:
                target_player = pub_ctx.get("target_player") or payload.get("target_player")
                target_prompts.append((actor, [target_player]))
                pick = sol_a.ref if target_player == "A" else signet_b.ref
                res = session.act(f"pilot:{actor}", {"action_id": "choose", "cards": [pick]})
                self.assertTrue(res.ok, res.summary)
            else:
                cast_prompts.append(actor)
                # Decline free casts to verify exile state cleanly.
                res = session.act(f"pilot:{actor}", {"action_id": "choose", "choice": "decline"})
                self.assertTrue(res.ok, res.summary)

        # Enchantment and land must remain untouched on the battlefield.
        self.assertEqual(rhystic_a.zone, "battlefield")
        self.assertEqual(mtn_b.zone, "battlefield")
        # Sol Ring and Arcane Signet were shuffled into libraries (and possibly exiled as top nonland).
        self.assertNotEqual(sol_a.zone, "battlefield")
        self.assertNotEqual(signet_b.zone, "battlefield")
        # Only A and B had eligible targets.
        self.assertEqual(len(target_prompts), 2)
        self.assertEqual(target_prompts[0][0], "A")
        self.assertEqual(target_prompts[1][0], "A")
        # Both A and B should have been offered their exiled nonland card.
        self.assertEqual(cast_prompts, ["A", "B"])

    def test_guff_excludes_enchantments_and_lands_from_legal_options_p2_sb_69(self) -> None:
        session, _ = _build_session(self.db, seed=202)
        engine = session.engine

        sol_a = _attach_card(engine, self.db.by_oracle_id(_SOL_RING), "A", "battlefield")
        rhystic_a = _attach_card(engine, self.db.by_oracle_id(_RHYSTIC_STUDY), "A", "battlefield")
        island_a = _attach_card(engine, self.db.by_oracle_id(_ISLAND), "A", "battlefield")

        spell_card = _attach_card(
            engine, self.db.by_oracle_id(GUFF_REWRITES_HISTORY_ORACLE_ID), "A", "stack"
        )
        sem_key = _find_program_key(engine, GUFF_REWRITES_HISTORY_ORACLE_ID, GUFF_REWRITES_HISTORY_OP)
        _push_spell(engine, spell_card, sem_key, label=GUFF_REWRITES_HISTORY_NAME)

        engine._prepare_stack_resolution()
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        # Trying to choose the enchantment or land must be rejected.
        bad_ench = session.act("pilot:A", {"action_id": "choose", "cards": [rhystic_a.ref]})
        self.assertFalse(bad_ench.ok)
        bad_land = session.act("pilot:A", {"action_id": "choose", "cards": [island_a.ref]})
        self.assertFalse(bad_land.ok)
        # Choosing Sol Ring succeeds.
        good = session.act("pilot:A", {"action_id": "choose", "cards": [sol_a.ref]})
        self.assertTrue(good.ok, good.summary)
        self.assertEqual(engine.state.cards[rhystic_a.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[island_a.object_id].zone, "battlefield")
        self.assertNotEqual(engine.state.cards[sol_a.object_id].zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
