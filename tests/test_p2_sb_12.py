"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-12`` (``p2-b1-17``, ``attachment.equip``).

Covers:
1. Nuka-Nuke Launcher (7fb88a5d-9b72-4da9-ade4-d09cadd7e1cb, PIP)
   - Node 0: Equipped creature gets +3/+0 and has intimidate.
   - Node 1: Whenever equipped creature attacks, until the end of defending player's
     next turn, that player gets two rad counters whenever they cast a spell
     (CR 122.1 / 508.1 / 603.7 / 725.1; Scryfall 2024-03-08).
   - Node 2: Equip {3}
2. Pre-War Formalwear (c5782f70-05c6-4df9-812d-7ecbe2dbaaff, PIP)
   - Node 0: When this Equipment enters, return target creature card with mana value 3
     or less from your graveyard to the battlefield and attach this Equipment to it
     (CR 301.5 / 603.2 / 608.2b / 701.3b; Scryfall 2024-03-08).
   - Node 1: Equipped creature gets +2/+2 and has vigilance.
   - Node 2: Equip {3}
3. T-45 Power Armor (370aced9-d8bc-4abe-b648-4c62b5aee5ba, PIP)
   - Node 0: When this Equipment enters, you get {E}{E}.
   - Node 1: Equipped creature gets +3/+3 and doesn't untap during its controller's untap step.
   - Node 2: At the beginning of your upkeep, you may pay {E}. If you do, untap equipped
     creature, then put your choice of a menace, trample, or lifelink counter on it
     (CR 107.14 / 122.1b / 503.1 / 603.2 / 608.2f; Scryfall 2024-03-08).
   - Node 3: Equip {3}
"""

from __future__ import annotations

from tests import p2_session_fixture as p2_session

from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from common import DB_PATH
from tests.common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import scenario_protocol_fixture as scenario

from quorune.attachments import attach_objects, current_attached_object_ref
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.tokens_counters_09_runtime import (
    NUKA_NUKE_ARM_HANDLER_ID,
    NUKA_NUKE_ARM_OP,
    NUKA_NUKE_ARM_TEMPLATE_ID,
    NUKA_NUKE_CAPABILITY,
    NUKA_NUKE_GRANT_HANDLER_ID,
    NUKA_NUKE_NAME,
    NUKA_NUKE_ORACLE_ID,
    NUKA_NUKE_RUNTIME_DEPS,
    NUKA_RAD_WATCH_FIELD,
    PRE_WAR_CAPABILITY,
    PRE_WAR_ETB_HANDLER_ID,
    PRE_WAR_ETB_OP,
    PRE_WAR_ETB_TEMPLATE_ID,
    PRE_WAR_NAME,
    PRE_WAR_ORACLE_ID,
    PRE_WAR_RUNTIME_DEPS,
    T45_CAPABILITY,
    T45_NAME,
    T45_ORACLE_ID,
    T45_RUNTIME_DEPS,
    T45_UPKEEP_HANDLER_ID,
    T45_UPKEEP_OP,
    T45_UPKEEP_TEMPLATE_ID,
    expire_nuka_nuke_rad_triggers,
    nuka_rad_watch_matches,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import TriggerProcessingOwner
from session_fixture_support import (
    pass_until_choice_or_clear as _pass_until_choice_or_clear,
    create_uniform_commander_session,
    register_and_promote_records,
)
from tests.engine_card_fixture_support import attach_engine_record_card

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_12.json"

_TARGET_ORACLE_IDS = (
    NUKA_NUKE_ORACLE_ID,
    PRE_WAR_ORACLE_ID,
    T45_ORACLE_ID,
)

_ABILITY_IDS_BY_ORACLE = {
    NUKA_NUKE_ORACLE_ID: "trigger:front:n2",
    PRE_WAR_ORACLE_ID: "trigger:front:n1",
    T45_ORACLE_ID: "trigger:front:n3",
}


def _formalwear_probe_registry() -> CapabilityRegistry:
    """Keep the historical Formalwear-only probe isolated from registered Equipment."""
    from capability_registry_support import extend_registry_with_templates

    registry = load_default_capability_registry()
    if registry.capability(PRE_WAR_CAPABILITY) is not None:
        return registry
    return extend_registry_with_templates(
        _REGISTRY_PATH,
        [(PRE_WAR_CAPABILITY, "token.creation.fixed_definition",
          {"dependencies": list(PRE_WAR_RUNTIME_DEPS), "status": "trusted", "blockers": []})],
        deep_copy=True,
    )


def _build_session(
    db: CardDatabase,
    seed: int,
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    formalwear: bool = False,
) -> tuple[CommanderSession, CapabilityRegistry]:
    cap_reg = _formalwear_probe_registry() if formalwear else load_default_capability_registry()
    oracle_ids = (PRE_WAR_ORACLE_ID,) if formalwear else (NUKA_NUKE_ORACLE_ID, T45_ORACLE_ID)
    records = [db.by_oracle_id(oid) for oid in oracle_ids]

    def _provenance(prog, _closure):
        provenance = dict(prog.provenance or {})
        provenance.setdefault("source_oracle_hash", "test")
        provenance.setdefault("source_rulings_hash", "test")
        provenance.setdefault("authored_by", "p2-sb-12")
        provenance.setdefault("review_status", "tested")
        return provenance

    sem, target_keys = register_and_promote_records(
        db,
        records,
        capability_registry=cap_reg,
        promote_predicate=lambda _prog: True,
        promote_provenance_updater=_provenance,
        promote_default_tests=["tests.test_p2_sb_12"],
        preserve_none_closure=True,
    )
    session = create_uniform_commander_session(
        db,
        deck_name="P2 SB12 Test",
        seats=seats,
        seed=seed,
        semantics=sem,
        trust_keys=target_keys,
    )
    return session, cap_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    tapped: bool = False,
) -> CardInstance:
    return attach_engine_record_card(
        engine,
        record,
        seat,
        zone,
        seq_attr="_p2_sb12_seq",
        id_format="sb12-obj-{seq:06d}",
        ref=ref,
        tapped=tapped,
    )


def _move_card_zone_raw(engine: CommanderEngine, card: CardInstance, destination: str) -> None:
    owner_zones = engine.state.players[card.owner].zones
    old_zone = card.zone
    if old_zone in owner_zones and card.object_id in owner_zones[old_zone]:
        owner_zones[old_zone].remove(card.object_id)
    card.zone = destination
    if destination in owner_zones and card.object_id not in owner_zones[destination]:
        owner_zones[destination].append(card.object_id)


def _equip_onto(engine: CommanderEngine, equipment: CardInstance, creature: CardInstance) -> None:
    attach_objects(
        engine.state.cards,
        equipment,
        creature,
        source_timestamp=engine._next_zone_timestamp(),
        players=engine.state.players,
    )


def _push_trigger_item(
    engine: CommanderEngine,
    *,
    source: CardInstance,
    controller: str,
    event: str,
    effect: dict,
    label: str,
    targets: list[str] | None = None,
    extra_context: dict | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    ctx = {
        "event": event,
        "source_logical_object_id": source.logical_object_id,
        "dynamic_effects": [effect],
    }
    if extra_context:
        ctx.update(extra_context)
    if effect["op"] in (NUKA_NUKE_ARM_OP, T45_UPKEEP_OP):
        from quorune.rules.trigger_source_information import trigger_attachment_context

        program, = [p for p in engine.semantics.programs_for_oracle(source.oracle_id) if p.event == event]
        ctx.update(trigger_attachment_context(engine.state.cards, source, program))
    return StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=label,
        source_object_id=source.object_id,
        targets=list(targets or ()),
        context=ctx,
    )


def _resolve_item_via_session(session: CommanderSession, item: StackItem):
    engine = session.engine
    engine.state.stack.append(item)
    engine._grant_priority(engine.state.active_player)
    return _pass_until_choice_or_clear(session)


def _rad(engine: CommanderEngine, seat: str) -> int:
    return int(engine.state.players[seat].counters.get("rad", 0))


def _spell_cast_context(caster: str, card: CardInstance, stack_ref: str) -> dict:
    from quorune.rules.spell_cast_events import SpellCastEvent

    return SpellCastEvent(
        card_ref=card.ref,
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        controller=caster,
        origin="hand",
        stack_ref=stack_ref,
        types=("instant",),
        colors=("W",),
    ).to_context()


class P2Sb12WiringAndCompileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_compile_oracle_card_wires_all_three_cards_with_zero_fallbacks(self) -> None:
        production = load_default_capability_registry()
        formalwear = _formalwear_probe_registry()
        sem = SemanticRegistry()
        expected = {
            NUKA_NUKE_ORACLE_ID: (1, NUKA_NUKE_ARM_TEMPLATE_ID, NUKA_NUKE_CAPABILITY),
            PRE_WAR_ORACLE_ID: (0, PRE_WAR_ETB_TEMPLATE_ID, PRE_WAR_CAPABILITY),
            T45_ORACLE_ID: (2, T45_UPKEEP_TEMPLATE_ID, T45_CAPABILITY),
        }
        self.assertEqual(set(_TARGET_ORACLE_IDS), set(expected))
        for oid, (node_index, template_id, cap_id) in expected.items():
            cap_reg = formalwear if oid == PRE_WAR_ORACLE_ID else production
            record = self.db.by_oracle_id(oid)
            compiled = compile_oracle_card(
                record,
                capability_registry=cap_reg,
                capability_profile="commander_review",
            )
            node = compiled.faces[0].nodes[node_index]
            self.assertTrue(node.lowerable, f"{record.name} node {node_index} must be lowerable")
            self.assertEqual(node.template_id, template_id)
            self.assertIn(cap_id, node.capability_dependencies)
            self.assertTrue(node.exact, (record.name, node.residual_ids))
            register_generated_programs(
                self.db, sem, [record], trust_level="provisional",
                capability_registry=cap_reg, capability_profile="commander_review",
            )

        handler_reg = default_semantic_handler_registry()
        handler_ids = {row["handler_id"] for row in handler_reg.inventory()}
        self.assertIn(NUKA_NUKE_ARM_HANDLER_ID, handler_ids)
        self.assertIn(NUKA_NUKE_GRANT_HANDLER_ID, handler_ids)
        self.assertIn(PRE_WAR_ETB_HANDLER_ID, handler_ids)

        choice_reg = default_semantic_choice_registry()
        self.assertIn(T45_UPKEEP_OP, choice_reg.operations)
        self.assertEqual(
            choice_reg.handler_for_operation(T45_UPKEEP_OP).handler_id,
            T45_UPKEEP_HANDLER_ID,
        )

        for oid, ability_id in _ABILITY_IDS_BY_ORACLE.items():
            cap_reg = formalwear if oid == PRE_WAR_ORACLE_ID else production
            matching = [p for p in sem.programs_for_oracle(oid) if p.ability_id == ability_id]
            self.assertEqual(len(matching), 1, f"Expected 1 generated program for {oid}:{ability_id}")
            prog = matching[0]
            if any(isinstance(e, dict) and e.get("op") == T45_UPKEEP_OP for e in prog.effects):
                self.assertIn(T45_UPKEEP_OP, choice_reg.operations)
            else:
                bound = bind_semantic_program_runtime(
                    prog,
                    capability_registry=cap_reg,
                    profile="commander_review",
                )
                self.assertIsNotNone(bound)

    def test_cap_fragment_schema_and_evidence_complete(self) -> None:
        if not _FRAGMENT_PATH.is_file():
            self.skipTest(f"Cap fragment absent (gitignored local/): {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["bundle"], "p2-sb-12")
        cap_reg = read_capability_registry_document(_REGISTRY_PATH)
        status_by_id = {c["id"]: c["status"] for c in cap_reg["capabilities"]}
        cap_ids = {c["id"] for c in data["capabilities"]}
        self.assertEqual(cap_ids, {NUKA_NUKE_CAPABILITY, PRE_WAR_CAPABILITY, T45_CAPABILITY})
        for cap in data["capabilities"]:
            for dep in cap["dependencies"]:
                self.assertEqual(status_by_id.get(dep), "trusted", f"Dependency {dep} must be trusted")
            for field in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                refs = cap[field]
                self.assertTrue(refs, f"{cap['id']}.{field} must be non-empty")
                for ref in refs:
                    _, cls_name, method_name = ref.rsplit(".", 2)
                    cls = globals()[cls_name]
                    self.assertTrue(hasattr(cls, method_name), f"Missing test method {ref}")


class _RegisteredEquipment(InheritedNativeFixture):
    """Exercise normal registration separately from the historical three-card probes."""

    tearDownClass = native_database_teardown(temporary_attribute=None)

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Equipment", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def act_ok(self, game, seat, **command):
        return scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def deny(self, game, seat, **command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def actions(self, game, seat="A"):
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def equip_command(self, game, source, target):
        self.priority(game, "A")
        offer, = [row for row in self.actions(game) if row["id"].startswith("activate:" + source.ref + ":")]
        return {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}

    def equip(self, game, source, target):
        self.act_ok(game, "A", **self.equip_command(game, source, target))
        self.resolve_top(game)
        self.assertEqual(target.object_id, game.state.cards[source.object_id].attached_to)

    def stats(self, game, creature):
        return tuple(game.engine._numeric_stat(creature.object_id, key) for key in ("power", "toughness"))

    def keywords(self, game, creature):
        return {str(k).casefold() for k in game.engine._combat_keywords(game.state.cards[creature.object_id])}

    def check_source(self, oracle_id, capability, dependencies, lines, sibling):
        from quorune.rules import attachment_action_capability_shapes as owner

        card = self.db.by_oracle_id(oracle_id)
        ir = self.assert_shared_capability_required(oracle_id, capability)
        self.assert_shared_capability_required(oracle_id, sibling)
        self.assert_shared_capability_required(oracle_id, dependencies[0])
        self.assertEqual(lines, len(ir.faces[0].nodes))
        for node in ir.faces[0].nodes:
            self.assertTrue(node.exact and node.lowerable)
            self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
        trigger, = [n for n in ir.faces[0].nodes if capability in n.capability_dependencies]
        self.assertTrue(set(dependencies) <= set(trigger.capability_closure))
        self.assertIn("current_ability_fragment_required", trigger.runtime_coverage)
        self.assertNotIn("intervening_condition", trigger.runtime_coverage)
        game = self.session(120090 + lines)
        source = (self.add(game.engine, "Nuka-Nuke Launcher") if capability == NUKA_NUKE_CAPABILITY
                  else self.add(game.engine, "T-45 Power Armor"))
        self.assert_closed(game, source)
        program, = [p for p in game.engine.semantics.programs_for_oracle(oracle_id)
                    if capability in p.capability_dependencies]
        self.assertEqual(_ABILITY_IDS_BY_ORACLE[oracle_id], program.ability_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))

        def bind(value):
            return bind_semantic_program_runtime(value, capability_registry=self.registry,
                                                 profile="commander_review")

        self.assertTrue(bind(program)["strict"])
        effect, = program.effects
        keep = tuple(key for key in program.capability_dependencies if key != capability)
        missing = replace(program, capability_dependencies=keep,
                          capability_closure=self.registry.closure(keep, profile="commander_review").to_dict())
        self.assertIn("capability:undeclared_runtime_dependency:" + capability, bind(missing)["blockers"])
        wrong = ({**effect, "rad_amount": 1} if capability == NUKA_NUKE_CAPABILITY
                 else {**effect, "energy": 0})
        for malformed in (
            replace(program, event_condition=None),
            replace(program, coverage=[*program.coverage, "intervening_condition"]),
            replace(program, coverage=[x for x in program.coverage if x != "current_ability_fragment_required"]),
            replace(program, effects=[wrong]),
            replace(program, effects=[{**effect, "p2_b1_17_version": True}]),
            replace(program, effects=[{**effect, "equipped": {"kind": "source_attachment"}}]),
            replace(program, effects=[effect, effect]),
        ):
            with self.subTest(changed=malformed):
                self.assertFalse(bind(malformed)["strict"])
        self.assertIn(capability, owner.equipped_trigger_dependencies(program))
        return game, source


class P2Sb12NukaNukeLauncherEngineTests(_RegisteredEquipment, unittest.TestCase):
    def launch(self, seed, *, owner="A", copies=1):
        game = self.session(seed)
        attacker = self.add(game.engine, "Grizzly Bears", ref="armed")
        attacker.acquired_control_turn_count = -1
        sources = [self.add(game.engine, "Nuka-Nuke Launcher", seat=owner, ref=f"launcher-{i}")
                   for i in range(copies)]
        for source in sources:
            _equip_onto(game.engine, source, attacker)
            self.assert_closed(game, source)
        return game, attacker, sources

    def watches(self, game):
        return [d for d in game.state.delayed_triggers if d.active and NUKA_RAD_WATCH_FIELD in d.condition]

    def discard_at_cleanup(self, game, seat):
        self.until(game, lambda g: g.state.pending_decision.kind == "cleanup.discard")
        self.assertEqual(["pilot:" + seat], game.pending_principals())
        choice = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
        count = choice["count"]
        self.assertGreater(count, 0)
        cards = [row["id"] for row in choice["hand"][:count]]
        self.act_ok(game, seat, action_id="discard", cards=cards)
        self.assertEqual(len(choice["hand"]) - count, len(game.state.players[seat].zones["hand"]))

    def test_registered_launcher_equip_stats_and_intimidate(self):
        game = self.session(120050)
        source = self.add(game.engine, "Nuka-Nuke Launcher", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", ref="first")
        carrier = self.add(game.engine, "Grizzly Bears", ref="last")
        carrier.acquired_control_turn_count = -1
        green = self.add(game.engine, "Grizzly Bears", ref="green-block", seat="B")
        artifact = self.add(game.engine, "Memnite", seat="B")
        white = self.add(game.engine, "Savannah Lions", seat="B")
        moon = self.add(game.engine, "Moonlace", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game, source, moon, mana={"C": 8})
        self.cast(game, "A", source)
        self.resolve_top(game)
        command = self.equip_command(game, source, first)
        self.deny(game, "B", **command)
        self.deny(game, "A", **{**command, "targets": [green.ref]})
        self.deny(game, "A", **{**command, "pay": {"C": 2}})
        self.equip(game, source, first)
        self.assertEqual((5, 2), self.stats(game, first))
        self.assertIn("intimidate", self.keywords(game, first))
        self.equip(game, source, carrier)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual((2, 2), self.stats(game, first))
        self.assertNotIn("intimidate", self.keywords(game, first))
        self.assertEqual((5, 2), self.stats(game, carrier))
        self.attack(game, [(carrier, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.deny(game, "A", **command)
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        for blocker in (green, artifact):
            self.assertIn(carrier.ref, legal[blocker.ref])
        self.assertNotIn(carrier.ref, legal.get(white.ref, ()))
        self.deny(game, "B", action_id="block", blocks={white.ref: carrier.ref})
        self.act_ok(game, "B", action_id="block", blocks={green.ref: carrier.ref})
        self.cast(game, "B", moon, [green.ref])
        # B is the watched defender. The cast trigger resolves before Moonlace.
        spell, grant = game.state.stack
        self.assertEqual(moon.object_id, spell.card_object_id)
        self.assertEqual((source.object_id, "B"), (grant.source_object_id, grant.context["watched_cast_controller"]))
        self.resolve_top(game)
        self.assertEqual(2, _rad(game.engine, "B"))
        self.assertEqual(spell.ref, game.state.stack[-1].ref)
        self.assertEqual(["G"], game.engine._target_snapshot(green.ref)["colors"])
        self.resolve_top(game)
        self.assertFalse(game.engine._target_snapshot(green.ref)["colors"])
        self.assertEqual([green.object_id], game.state.combat.blockers[carrier.object_id])
        self.replay(game, load=True)

        game, carrier, (source,) = self.launch(120051)
        suppress = self.add(game.engine, "Song of the Dryads", zone="hand")
        scenario.prepare_checkpoint(self, game, suppress, mana={"G": 1, "C": 2})
        self.cast(game, "A", suppress, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), self.stats(game, carrier))
        self.assertNotIn("intimidate", self.keywords(game, carrier))
        self.attack(game, [(carrier, "B")])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertFalse(self.watches(game))
        self.replay(game, load=True)

    def test_registered_launcher_attack_and_defender_incarnation(self):
        for index, kind in enumerate(("player", "planeswalker", "battle")):
            with self.subTest(defender=kind):
                game, attacker, (source,) = self.launch(120060 + index, owner="D")
                other = self.add(game.engine, "Llanowar Elves")
                other.acquired_control_turn_count = -1
                target = "B"
                if kind == "planeswalker":
                    target, = game.engine.create_token("B", name="Walker", characteristics={
                        "type_line": "Token Planeswalker — Test", "loyalty": "5",
                    })
                elif kind == "battle":
                    target, = game.engine.create_token("C", name="Siege", battle_protector="B",
                                                     characteristics={"type_line": "Token Battle — Siege", "defense": "5"})
                remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                for i in range(2):
                    self.add(game.engine, "Plains", seat="B", ref=f"remove-{i}")
                scenario.prepare_checkpoint(self, game, remove)
                self.attack(game, [(attacker, target), (other, "C")])
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual("D", game.state.stack[-1].controller)
                self.assertFalse(self.watches(game))
                identity = game.state.cards[source.object_id].logical_object_id
                self.cast(game, "B", remove, [source.ref])
                self.resolve_top(game)
                self.assertEqual((2, 2), self.stats(game, attacker))
                self.assertIsNone(self.resolve(game))
                watch, = self.watches(game)
                self.assertEqual(("D", "B", identity), (
                    watch.controller, watch.condition["watched_player"], watch.source_logical_object_id))
                self.replay(game, load=True)

        for blink in (False, True):
            with self.subTest(blink_after_reselection=blink):
                game, attacker, (source,) = self.launch(120063 + int(blink))
                sign = self.add(game.engine, "Misleading Signpost", seat="B", zone="hand")
                flicker = self.add(game.engine, "Cloudshift", zone="hand")
                self.add(game.engine, "Plains")
                for i in range(3):
                    self.add(game.engine, "Island", seat="B", ref=f"sign-{i}")
                scenario.prepare_checkpoint(self, game, sign, flicker)
                self.attack(game, [(attacker, "B")])
                self.cast(game, "B", sign)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                self.act_ok(game, "B", action_id="choose", targets=[attacker.ref])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.act_ok(game, "B", action_id="choose", choice="C")
                self.assertEqual("C", game.state.combat.attackers[attacker.object_id])
                if blink:
                    self.cast(game, "A", flicker, [attacker.ref])
                    self.resolve_top(game)
                    self.assertIsNone(game.state.cards[source.object_id].attached_to)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                watch, = self.watches(game)
                self.assertEqual("C", watch.condition["watched_player"])
                self.replay(game, load=True)

    def test_registered_launcher_cast_watch_order_and_expiry(self):
        from quorune.flashback import FLASHBACK_CAST_OPTION_ID

        game, attacker, sources = self.launch(120070, copies=2)
        early = self.add(game.engine, "Shock", seat="B", zone="hand", ref="early-shock")
        late = self.add(game.engine, "Shock", seat="B", zone="hand", ref="late-shock")
        other = self.add(game.engine, "Shock", seat="D", zone="hand", ref="other-shock")
        counter = self.add(game.engine, "Counterspell", seat="C", zone="hand")
        flashback = self.add(game.engine, "Think Twice", seat="B", zone="graveyard")
        for i in range(2):
            self.add(game.engine, "Mountain", seat="B", ref=f"shock-{i}")
            self.add(game.engine, "Island", seat="C", ref=f"counter-{i}")
        for i in range(3):
            self.add(game.engine, "Island", seat="B", ref=f"flashback-{i}")
        self.add(game.engine, "Mountain", seat="D")
        scenario.prepare_checkpoint(self, game, early, counter, flashback)
        self.attack(game, [(attacker, "B")])
        self.assertEqual([1, 1], [self.trigger_count(game, s) for s in sources])
        self.cast(game, "B", early, ["C"])
        self.resolve_top(game)
        self.assertFalse(self.watches(game))
        self.assertEqual(0, _rad(game.engine, "B"))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self.watches(game)))
        self.assertNotIn(late.ref, json.dumps(game.packet("pilot:C", full=True)))
        self.cast(game, "D", other, ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, _rad(game.engine, "D"))
        self.cast(game, "B", late, ["C"])
        self.order_watches(game)
        spell, first, second = game.state.stack
        self.assertEqual(("triggered_ability", "triggered_ability"), (first.kind, second.kind))
        self.assertEqual(0, _rad(game.engine, "B"))
        self.cast(game, "C", counter, [spell.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[late.object_id].zone)
        game = self.replay(game, load=True)
        for count in (2, 4):
            self.resolve_top(game)
            self.assertEqual(count, _rad(game.engine, "B"))
        self.priority(game, "B")
        cast, = [row for row in self.actions(game, "B") if row.get("card") == flashback.ref]
        self.act_ok(game, "B", action_id=cast["id"], cost_option=FLASHBACK_CAST_OPTION_ID, pay="auto")
        self.order_watches(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(8, _rad(game.engine, "B"))
        self.assertEqual("exile", game.state.cards[flashback.object_id].zone)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "end_step")
        self.assertEqual(2, len(self.watches(game)))
        self.discard_at_cleanup(game, "B")
        self.until(game, lambda g: g.state.active_player == "C" and g.state.step == "upkeep")
        self.assertFalse(self.watches(game))
        self.replay(game, load=True)

        game, attacker, _ = self.launch(120071)
        original = self.add(game.engine, "Revitalize", seat="C", zone="hand")
        copier = self.add(game.engine, "Twincast", seat="B", zone="hand")
        for i in range(2):
            self.add(game.engine, "Plains", seat="C", ref=f"spell-{i}")
            self.add(game.engine, "Island", seat="B", ref=f"copy-{i}")
        scenario.prepare_checkpoint(self, game, original, copier)
        self.attack(game, [(attacker, "B")])
        self.assertIsNone(self.resolve(game))
        self.cast(game, "C", original)
        self.cast(game, "B", copier, [game.state.stack[-1].ref])
        self.resolve_top(game)
        self.assertEqual(2, _rad(game.engine, "B"))
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, _rad(game.engine, "B"))
        self.replay(game, load=True)

        for counter_arm in (False, True):
            with self.subTest(counter_arm=counter_arm):
                game, attacker, _ = self.launch(120078 + int(counter_arm))
                stifle = self.add(game.engine, "Stifle", seat="C", zone="hand")
                self.add(game.engine, "Island", seat="C")
                if not counter_arm:
                    self.assert_closed(game, self.add(game.engine, "Solemnity", seat="D"))
                shock = self.add(game.engine, "Shock", seat="B", zone="hand")
                self.add(game.engine, "Mountain", seat="B")
                scenario.prepare_checkpoint(self, game, stifle, shock)
                self.attack(game, [(attacker, "B")])
                if counter_arm:
                    self.cast(game, "C", stifle, [game.state.stack[-1].ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0 if counter_arm else 1, len(self.watches(game)))
                self.cast(game, "B", shock, ["D"])
                self.assertEqual(1 if counter_arm else 2, len(game.state.stack))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0, _rad(game.engine, "B"))
                self.replay(game, load=True)

    def order_watches(self, game):
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        refs = [r["id"] for r in rows]
        self.assertEqual(2, len(set(refs)))
        self.deny(game, "B", action_id="order", triggers=refs)
        self.act_ok(game, "A", action_id="order", triggers=refs[::-1])

    def test_registered_launcher_team_clock_and_rad_resolution(self):
        from quorune.rad_counter_model import RAD_EFFECT_FIELD
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
        from test_rad_counters import RadCounterTests

        game, attacker, _ = self.launch(120072)
        game.engine.schedule_extra_turn("B", source="first-extra")
        game.engine.schedule_extra_turn("C", source="intervening-extra")
        game.engine.schedule_extra_turn("B", source="skip-this-extra")
        game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.TURN))
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, "B")])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.active_player == "C" and g.state.step == "upkeep")
        self.assertEqual(1, len(self.watches(game)))
        self.discard_at_cleanup(game, "C")
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "end_step")
        self.assertEqual(1, len(self.watches(game)))
        self.discard_at_cleanup(game, "B")
        self.until(game, lambda g: g.state.step == "upkeep")
        self.assertFalse(self.watches(game))
        self.replay(game, load=True)

        # Apply the same watch to a shared turn whose anchor is the teammate.
        game, attacker, _ = self.launch(120073)
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, "C")])
        self.assertIsNone(self.resolve(game))
        team = self.replay(game, load=True)
        team.state.config = replace(team.state.config, format_name="two_headed_giant",
                                    giant_teams=dict(zip("ABCD", "xyyx")))
        expire_nuka_nuke_rad_triggers(team.engine, active_player="B")
        self.assertEqual(1, len(self.watches(team)))
        team.state.turn_sequence += 1
        expire_nuka_nuke_rad_triggers(team.engine, active_player="B")
        self.assertFalse(self.watches(team))

        team = self.session(120074)
        team.state.config = replace(team.state.config, format_name="two_headed_giant",
                                    giant_teams=dict(zip("ABCD", "xyyx")))
        for seat in "ABD":
            RadCounterTests.set_rad(team, 1, seat)
        team.engine._grant_priority("A")
        team.engine.pump()
        self.checkpoint(team)
        self.until(team, lambda g: g.state.phase == "precombat_main")
        radiation = [i for i in team.state.stack if RAD_EFFECT_FIELD in i.context]
        self.assertCountEqual(["A", "D"], [i.controller for i in radiation])
        self.assertTrue(all(i.source_object_id is None and not i.targets for i in radiation))

        for index, (amount, nonlands) in enumerate(((4, 0), (4, 2))):
            with self.subTest(short_library=nonlands):
                game = self.session(120075 + index)
                for oid in tuple(game.state.players["A"].zones["library"]):
                    game.engine.move_card(oid, "hand", reason="Set up short library", log=False)
                for i in range(nonlands):
                    hidden = self.add(game.engine, "Grizzly Bears", zone="library", ref=f"hidden-mill-{i}")
                    hidden.known_to = hidden.revealed_to = []
                self.add(game.engine, "Plains", zone="library", ref="normal-draw")
                observer = self.add(game.engine, "The Wise Mothman")
                self.assert_closed(game, observer)
                RadCounterTests.set_rad(game, amount)
                game.engine._grant_priority("A")
                game.engine.pump()
                self.checkpoint(game)
                self.until(game, lambda g: g.state.phase == "precombat_main")
                self.assertNotIn("hidden-mill-", json.dumps(game.packet("pilot:B", full=True)))
                item, = game.state.stack
                self.assertIn(RAD_EFFECT_FIELD, item.context)
                self.assertEqual(("A", None), (item.controller, item.source_object_id))
                pending = self.resolve(game)
                if nonlands:
                    self.assertEqual("semantic.target", pending.kind)
                    self.act_ok(game, "A", action_id="choose", targets=[])
                self.assertIsNone(self.resolve(game))
                self.assertEqual((40 - nonlands, amount - nonlands),
                                 (game.state.players["A"].life, _rad(game.engine, "A")))
                self.assertEqual(nonlands, len(game.state.players["A"].zones["graveyard"]))
                self.replay(game, load=True)

        game = self.session(120107)
        RadCounterTests.set_rad(game, 1)
        game.state.players["A"].energy = 1
        self.add(game.engine, "Leyline of the Void", seat="D")
        progress = self.add(game.engine, "Steady Progress", zone="hand")
        for i in range(3):
            self.add(game.engine, "Island", ref=f"progress-{i}")
        top = [self.add(game.engine, "Grizzly Bears", zone="library", ref=f"nonland-{i}") for i in range(4)]
        for card in top:
            card.known_to = card.revealed_to = []
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        self.until(game, lambda g: g.state.phase == "precombat_main")
        self.cast(game, "A", progress)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.deny(game, "B", action_id="choose", objects=["A"])
        self.act_ok(game, "A", action_id="choose", objects=["A"])
        self.assertEqual((2, 2), (_rad(game.engine, "A"), game.state.players["A"].energy))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((38, 0), (game.state.players["A"].life, _rad(game.engine, "A")))
        self.assertEqual(2, sum(game.state.cards[card.object_id].zone == "exile" for card in top))
        self.replay(game, load=True)

    def test_registered_launcher_source_and_authority_controls(self):
        from unittest.mock import patch
        from quorune.semantic_runtime import tokens_counters_09_runtime as runtime

        self.check_source(NUKA_NUKE_ORACLE_ID, NUKA_NUKE_CAPABILITY, NUKA_NUKE_RUNTIME_DEPS, 3,
                          "combat.block.intimidate")

        def witness():
            game, attacker, _ = self.launch(120077)
            cast = self.add(game.engine, "Shock", zone="hand", seat="B")
            self.add(game.engine, "Mountain", seat="B")
            scenario.prepare_checkpoint(self, game, cast)
            self.attack(game, [(attacker, "B")])
            self.assertIsNone(self.resolve(game))
            self.cast(game, "B", cast, ["C"])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(2, _rad(game.engine, "B"), "the delayed trigger must grant two rad counters")

        witness()
        for name in ("execute_nuka_nuke_arm_intent", "execute_nuka_nuke_grant_intent"):
            with patch.object(runtime, name, return_value=None) as omitted:
                with self.assertRaisesRegex(AssertionError, "must grant two rad"):
                    witness()
                omitted.assert_called_once()
        witness()

    def test_nuka_nuke_arms_delayed_rad_watch_and_triggers_on_multiple_casts(self) -> None:
        session, _ = _build_session(self.db, seed=1201)
        engine = session.engine
        launcher_rec = self.db.by_oracle_id(NUKA_NUKE_ORACLE_ID)
        bear_rec = self.db.lookup("Grizzly Bears")
        spell_rec = self.db.lookup("Swords to Plowshares")

        launcher = _attach_card(engine, launcher_rec, "A", "battlefield")
        attacker = _attach_card(engine, bear_rec, "A", "battlefield")
        _equip_onto(engine, launcher, attacker)
        spell1 = _attach_card(engine, spell_rec, "B", "hand")
        spell2 = _attach_card(engine, spell_rec, "B", "hand")

        arm_item = _push_trigger_item(
            engine,
            source=launcher,
            controller="A",
            event="creature.attacks",
            effect={"op": NUKA_NUKE_ARM_OP, "p2_b1_17_version": 1, "rad_amount": 2},
            label=NUKA_NUKE_NAME,
            extra_context={"card": attacker.ref, "object_id": attacker.object_id, "defending_player": "B"},
        )
        self.assertIsNone(_resolve_item_via_session(session, arm_item))

        watches = [t for t in engine.state.delayed_triggers if t.condition.get(NUKA_RAD_WATCH_FIELD) == 1]
        self.assertEqual(len(watches), 1)
        watch = watches[0]
        self.assertEqual(watch.condition["watched_player"], "B")
        self.assertFalse(watch.once)

        owner = TriggerProcessingOwner(engine)
        for idx, sp in enumerate((spell1, spell2), start=1):
            ctx = _spell_cast_context("B", sp, f"S-cast-{idx}")
            self.assertTrue(nuka_rad_watch_matches(watch, ctx))
            delayed_item = owner.materialize_delayed_trigger(watch, event_context=ctx)
            self.assertIsNone(_resolve_item_via_session(session, delayed_item))

        self.assertEqual(_rad(engine, "B"), 4)
        self.assertEqual(_rad(engine, "A"), 0)
        self.assertTrue(watch.active)
        self.assertIsInstance(authoritative_state_hash(engine.state), str)

    def test_nuka_nuke_ignores_other_players_and_expires_after_defending_next_turn(self) -> None:
        session, _ = _build_session(self.db, seed=1202)
        engine = session.engine
        launcher = _attach_card(engine, self.db.by_oracle_id(NUKA_NUKE_ORACLE_ID), "A", "battlefield")
        attacker = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        _equip_onto(engine, launcher, attacker)
        c_spell = _attach_card(engine, self.db.lookup("Swords to Plowshares"), "C", "hand")
        b_spell = _attach_card(engine, self.db.lookup("Swords to Plowshares"), "B", "hand")

        arm_item = _push_trigger_item(
            engine,
            source=launcher,
            controller="A",
            event="creature.attacks",
            effect={"op": NUKA_NUKE_ARM_OP, "p2_b1_17_version": 1, "rad_amount": 2},
            label=NUKA_NUKE_NAME,
            extra_context={"card": attacker.ref, "object_id": attacker.object_id, "defending_player": "B"},
        )
        self.assertIsNone(_resolve_item_via_session(session, arm_item))
        watch = next(t for t in engine.state.delayed_triggers if t.condition.get(NUKA_RAD_WATCH_FIELD) == 1)

        # Other player casting does not match.
        self.assertFalse(nuka_rad_watch_matches(watch, _spell_cast_context("C", c_spell, "S-c-1")))
        # Cleanup on the turn it was armed does not expire it.
        expire_nuka_nuke_rad_triggers(engine, active_player="B")
        self.assertTrue(watch.active)
        # Advance to B's next turn and clean up -> expires!
        engine.state.turn_sequence += 1
        expire_nuka_nuke_rad_triggers(engine, active_player="B")
        self.assertFalse(watch.active)
        self.assertEqual(_rad(engine, "B"), 0)
        self.assertEqual(
            TriggerProcessingOwner(engine).matching_delayed_triggers(
                "spell.cast",
                _spell_cast_context("B", b_spell, "S-b-late"),
            ),
            [],
        )

    def test_nuka_nuke_grants_intimidate_and_plus3_plus0(self) -> None:
        session, _ = _build_session(self.db, seed=1203)
        engine = session.engine
        launcher = _attach_card(engine, self.db.by_oracle_id(NUKA_NUKE_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        _equip_onto(engine, launcher, bear)
        eff = engine._effective_card_data(bear)
        self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 5)
        self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 2)
        keywords = {str(k).casefold() for k in eff.get("keywords", ())}
        self.assertIn("intimidate", keywords)

    def test_nuka_nuke_multiplayer_expires_only_on_defending_seat_next_turn(self) -> None:
        game, attacker, (launcher,) = self.launch(1204)
        other = self.add(game.engine, "Shock", seat="B", zone="hand", ref="intervening-spell")
        self.add(game.engine, "Mountain", seat="B", ref="intervening-mountain")
        spell = self.add(game.engine, "Shock", seat="C", zone="hand", ref="defender-spell")
        self.add(game.engine, "Mountain", seat="C", ref="defender-mountain")
        scenario.prepare_checkpoint(self, game, other, spell)
        self.attack(game, [(attacker, "C")])
        self.assertEqual(1, self.trigger_count(game, launcher))
        self.assertIsNone(self.resolve(game))
        watch, = self.watches(game)
        self.assertEqual("C", watch.condition["watched_player"])

        # B is the next player, but only C defended this attack.
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "end_step")
        self.cast(game, "B", other, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 0), (_rad(game.engine, "B"), _rad(game.engine, "C")))
        self.discard_at_cleanup(game, "B")
        self.until(game, lambda g: g.state.active_player == "C" and g.state.step == "upkeep")
        watch, = self.watches(game)
        self.assertTrue(nuka_rad_watch_matches(watch, _spell_cast_context("C", spell, "S-c-after-b")))
        game = self.replay(game, load=True)
        self.until(game, lambda g: g.state.active_player == "C" and g.state.step == "end_step")
        self.assertEqual(1, len(self.watches(game)))
        self.cast(game, "C", spell, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 2), (_rad(game.engine, "B"), _rad(game.engine, "C")))
        self.assertEqual(1, len(self.watches(game)))
        self.discard_at_cleanup(game, "C")
        self.until(game, lambda g: g.state.active_player == "D" and g.state.step == "upkeep")
        self.assertFalse(self.watches(game))
        self.replay(game, load=True)


class P2Sb12PreWarFormalwearEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_pre_war_formalwear_reanimates_mv3_creature_and_attaches(self) -> None:
        session, _ = _build_session(self.db, seed=1211, formalwear=True)
        engine = session.engine
        formalwear = _attach_card(engine, self.db.by_oracle_id(PRE_WAR_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "graveyard")

        etb_item = _push_trigger_item(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[bear.ref],
        )
        self.assertIsNone(_resolve_item_via_session(session, etb_item))

        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.controller, "A")
        self.assertEqual(current_attached_object_ref(engine.state.cards, formalwear), bear.ref)
        self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 4)
        keywords = {str(k).casefold() for k in engine._effective_card_data(bear).get("keywords", ())}
        self.assertIn("vigilance", keywords)
        self.assertIsInstance(authoritative_state_hash(engine.state), str)

    def test_pre_war_formalwear_rejects_mv4_and_revalidates_missing_target(self) -> None:
        session, _ = _build_session(self.db, seed=1212, formalwear=True)
        engine = session.engine
        formalwear = _attach_card(engine, self.db.by_oracle_id(PRE_WAR_ORACLE_ID), "A", "battlefield")
        mv4 = _attach_card(engine, self.db.lookup("Hill Giant"), "A", "graveyard")
        opp_bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "B", "graveyard")

        # MV 4 rejected on resolution revalidation.
        etb_mv4 = _push_trigger_item(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[mv4.ref],
        )
        self.assertIsNone(_resolve_item_via_session(session, etb_mv4))
        self.assertEqual(mv4.zone, "graveyard")
        self.assertIsNone(current_attached_object_ref(engine.state.cards, formalwear))

        # Opponent graveyard card rejected.
        etb_opp = _push_trigger_item(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[opp_bear.ref],
        )
        self.assertIsNone(_resolve_item_via_session(session, etb_opp))
        self.assertEqual(opp_bear.zone, "graveyard")
        self.assertIsNone(current_attached_object_ref(engine.state.cards, formalwear))

    def test_pre_war_formalwear_remains_unattached_when_source_left_or_not_creature(self) -> None:
        session, _ = _build_session(self.db, seed=1213, formalwear=True)
        engine = session.engine
        formalwear = _attach_card(engine, self.db.by_oracle_id(PRE_WAR_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "graveyard")

        # Simulate Pre-War Formalwear leaving the battlefield before its ETB trigger resolves.
        etb_item = _push_trigger_item(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[bear.ref],
        )
        _move_card_zone_raw(engine, formalwear, "graveyard")
        self.assertIsNone(_resolve_item_via_session(session, etb_item))

        self.assertEqual(bear.zone, "battlefield")
        self.assertIsNone(current_attached_object_ref(engine.state.cards, formalwear))


class P2Sb12T45PowerArmorEngineTests(_RegisteredEquipment, unittest.TestCase):
    def worn(self, seed, *, controller="A", attached=True, energy=1):
        game = self.session(seed)
        armor = self.add(game.engine, "T-45 Power Armor")
        carrier = self.add(game.engine, "Grizzly Bears", seat=controller)
        carrier.tapped = True
        if attached:
            _equip_onto(game.engine, armor, carrier)
        game.state.players["A"].energy = energy
        self.assert_closed(game, armor)
        return game, armor, carrier

    def upkeep(self, game, source):
        self.enter_owner_upkeep(game)
        self.assertEqual(1, self.trigger_count(game, source))
        item, = game.state.stack
        self.assertFalse(item.targets)
        self.assertEqual(("A", "step.begin", "upkeep"), (item.controller, item.context["event"], item.context["step"]))

    def offer(self, game):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])

    def test_registered_armor_entry_energy_and_equip(self):
        game = self.session(120080)
        armor = self.add(game.engine, "T-45 Power Armor", zone="hand")
        carrier = self.add(game.engine, "Grizzly Bears")
        second = self.add(game.engine, "Memnite", zone="hand")
        foreign = self.add(game.engine, "Llanowar Elves", seat="B")
        destroy = self.add(game.engine, "Swords to Plowshares", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"W": 1})
        scenario.prepare_checkpoint(self, game, armor, destroy, mana={"C": 8})
        self.cast(game, "A", armor)
        self.assertEqual(0, game.state.players["A"].energy)
        self.resolve_top(game)
        item, = game.state.stack
        self.assertEqual(armor.object_id, item.source_object_id)
        self.assertFalse(item.targets)
        self.resolve_top(game)
        self.assertEqual(2, game.state.players["A"].energy)
        self.cast(game, "A", second)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players["A"].energy)
        command = self.equip_command(game, armor, carrier)
        self.deny(game, "B", **command)
        self.deny(game, "A", **{**command, "targets": [foreign.ref]})
        self.deny(game, "A", **{**command, "pay": {"C": 1, "E": 2}})
        self.equip(game, armor, carrier)
        self.assertEqual((5, 5), self.stats(game, carrier))
        self.act_ok(game, "A", **self.equip_command(game, armor, second))
        self.cast(game, "B", destroy, [second.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[second.object_id].zone)
        self.assertEqual(carrier.object_id, game.state.cards[armor.object_id].attached_to)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual(2, game.state.players["A"].energy)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertEqual(2, game.state.players["A"].energy)
        self.assertEqual(0, self.trigger_count(game, armor))
        self.replay(game, load=True)

        game = self.session(120108)
        armor = self.add(game.engine, "T-45 Power Armor", zone="hand")
        change = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 3, "R": 2})
        scenario.prepare_checkpoint(self, game, armor, change, mana={"C": 2})
        self.cast(game, "A", armor)
        self.resolve_top(game)
        self.cast(game, "B", change, [armor.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[armor.object_id].controller)
        self.assertEqual(1, self.trigger_count(game, armor))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 0), tuple(game.state.players[seat].energy for seat in "AB"))
        self.replay(game, load=True)

    def test_registered_armor_untap_step_and_moving_attachment(self):
        game, armor, first = self.worn(120081)
        last = self.add(game.engine, "Grizzly Bears", ref="second-wearer")
        last.tapped = True
        remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
        scenario.prepare_checkpoint(self, game, remove, mana={"C": 3})
        self.equip(game, armor, last)
        self.assertEqual(((2, 2), (5, 5)), (self.stats(game, first), self.stats(game, last)))
        self.cast(game, "B", remove, [armor.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), self.stats(game, last))
        self.replay(game, load=True)

        game, armor, wearer = self.worn(120082, controller="B")
        manual = self.add(game.engine, "Twiddle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game, manual)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertTrue(game.state.cards[wearer.object_id].tapped)
        self.assertEqual(0, self.trigger_count(game, armor))
        self.cast(game, "B", manual, [wearer.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.act_ok(game, "B", action_id="choose", choice="untap")
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[wearer.object_id].tapped)
        self.assertEqual(1, game.state.players["A"].energy)
        self.replay(game, load=True)

    def test_registered_armor_payment_and_all_keyword_counters(self):
        for index, (option, energy, tapped, stunned) in enumerate((
            ("menace", 2, True, False), ("trample", 1, False, False),
            ("lifelink", 1, True, True), ("decline", 1, True, False), (None, 0, True, False),
        )):
            with self.subTest(choice=option):
                game, armor, carrier = self.worn(120083 + index, energy=energy)
                private = self.add(game.engine, "Disenchant", zone="hand", ref="private-payment")
                carrier.tapped = tapped
                if option == "menace":
                    carrier.counters["menace"] = 1
                if stunned:
                    carrier.counters["stun"] = 1
                self.upkeep(game, armor)
                self.assertEqual(tapped, game.state.cards[carrier.object_id].tapped)
                if option is not None:
                    self.offer(game)
                    self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
                    self.deny(game, "B", action_id="choose", choice=option)
                    self.deny(game, "A", action_id="choose", choice="flying")
                    game = self.replay(game, load=True)
                    self.act_ok(game, "A", action_id="choose", choice=option)
                    self.assertFalse(game.state.stack)
                    self.deny(game, "A", action_id="choose", choice=option)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[carrier.object_id]
                paid = option not in (None, "decline")
                self.assertEqual(energy - int(paid), game.state.players["A"].energy)
                self.assertEqual(stunned or (tapped and not paid), current.tapped)
                self.assertEqual(0, current.counters.get("stun", 0))
                if paid:
                    self.assertEqual(2 if option == "menace" else 1, current.counters[option])
                    self.assertIn(option, self.keywords(game, current))
                else:
                    self.assertFalse(current.counters)
                self.replay(game, load=True)

        game, armor, carrier = self.worn(120088, attached=False)
        self.upkeep(game, armor)
        self.offer(game)
        self.act_ok(game, "A", action_id="choose", choice="menace")
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertFalse(game.state.cards[carrier.object_id].counters)
        self.replay(game, load=True)

    def test_registered_armor_recipient_lki_replacement_and_rollback(self):
        for index, departure in enumerate(("stay", "destroy", "blink", "lose-recipient")):
            with self.subTest(original=departure):
                game, armor, first = self.worn(120100 + index)
                last = self.add(game.engine, "Grizzly Bears", ref="last-carrier", seat="B")
                last.tapped = True
                theft = self.add(game.engine, "Magnetic Theft", seat="B", zone="hand")
                removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                shift = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
                self.add(game.engine, "Mountain", seat="B")
                for i in range(3):
                    self.add(game.engine, "Plains", seat="B", ref=f"reply-{i}")
                    island = self.add(game.engine, "Island", ref=f"flicker-{i}")
                self.upkeep(game, armor)
                self.priority(game, "B")
                self.act_ok(game, "B", action_id=f"cast:{theft.ref}", pay="auto",
                            targets={"target_0": [armor.ref], "target_1": [last.ref]})
                self.resolve_top(game)
                self.assertEqual(last.object_id, game.state.cards[armor.object_id].attached_to)
                if departure in ("destroy", "lose-recipient"):
                    self.cast(game, "B", removal, [armor.ref])
                    self.resolve_top(game)
                    if departure == "lose-recipient":
                        self.cast(game, "B", shift, [last.ref])
                        self.resolve_top(game)
                elif departure == "blink":
                    original = game.state.cards[armor.object_id].logical_object_id
                    self.cast(game, "A", flicker, [armor.ref, island.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(original, game.state.cards[armor.object_id].logical_object_id)
                    self.resolve_top(game)
                    self.assertEqual(3, game.state.players["A"].energy)
                game = self.replay(game, load=True)
                self.offer(game)
                self.act_ok(game, "A", action_id="choose", choice="trample")
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2 if departure == "blink" else 0, game.state.players["A"].energy)
                self.assertFalse(game.state.cards[first.object_id].counters)
                current = game.state.cards[last.object_id]
                self.assertFalse(current.tapped)
                self.assertEqual(int(departure != "lose-recipient"), current.counters.get("trample", 0))
                self.replay(game, load=True)

        game, armor, wearer = self.worn(120104)
        self.add(game.engine, "Doubling Season")
        self.add(game.engine, "Vorinclex, Monstrous Raider")
        self.upkeep(game, armor)
        self.offer(game)
        self.act_ok(game, "A", action_id="choose", choice="lifelink")
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertFalse(game.state.cards[wearer.object_id].tapped)
        self.assertFalse(game.state.cards[wearer.object_id].counters)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.deny(game, "C", action_id="choose", replacement=options[0]["id"])
        self.deny(game, "A", action_id="choose", replacement="stale")
        self.act_ok(game, "A", action_id="choose", replacement=options[0]["id"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertEqual({"lifelink": 4}, game.state.cards[wearer.object_id].counters)
        self.replay(game, load=True)

        game, armor, wearer = self.worn(120105)
        self.add(game.engine, "Solemnity", seat="C")
        self.upkeep(game, armor)
        self.offer(game)
        self.act_ok(game, "A", action_id="choose", choice="trample")
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertFalse(game.state.cards[wearer.object_id].tapped)
        self.assertFalse(game.state.cards[wearer.object_id].counters)
        self.replay(game, load=True)

    def test_registered_armor_source_and_authority_controls(self):
        from unittest.mock import patch
        from quorune.semantic_runtime import tokens_counters_09_runtime as runtime

        self.check_source(T45_ORACLE_ID, T45_CAPABILITY, T45_RUNTIME_DEPS, 4,
                          "untap.permission.attached_static_restraint")

        def witness():
            game, armor, wearer = self.worn(120106)
            self.upkeep(game, armor)
            self.offer(game)
            self.act_ok(game, "A", action_id="choose", choice="menace")
            self.assertEqual(0, game.state.players["A"].energy, "upkeep payment must be consumed")
            self.assertFalse(game.state.cards[wearer.object_id].tapped)
            self.assertEqual(1, game.state.cards[wearer.object_id].counters["menace"])

        witness()
        with patch.object(runtime, "execute_t45_upkeep_intent", return_value=None) as omitted:
            with self.assertRaisesRegex(AssertionError, "upkeep payment"):
                witness()
            omitted.assert_called_once()
        witness()

    def test_t45_pays_one_energy_untaps_and_places_chosen_keyword_counter(self) -> None:
        session, _ = _build_session(self.db, seed=1221)
        engine = session.engine
        armor = _attach_card(engine, self.db.by_oracle_id(T45_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", tapped=True)
        _equip_onto(engine, armor, bear)
        engine.state.players["A"].energy = 2

        self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 5)
        self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 5)

        upkeep_item = _push_trigger_item(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        dec = _resolve_item_via_session(session, upkeep_item)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        res = session.act(session.pending_principals()[0], {"action_id": "choose", "choice": "lifelink"})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))

        self.assertEqual(engine.state.players["A"].energy, 1)
        self.assertFalse(bear.tapped)
        self.assertEqual(bear.counters.get("lifelink"), 1)
        keywords = {str(k).casefold() for k in engine._effective_card_data(bear).get("keywords", ())}
        self.assertIn("lifelink", keywords)
        self.assertIsInstance(authoritative_state_hash(engine.state), str)

    def test_t45_decline_and_zero_energy_autocontinue(self) -> None:
        session, _ = _build_session(self.db, seed=1222)
        engine = session.engine
        armor = _attach_card(engine, self.db.by_oracle_id(T45_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", tapped=True)
        _equip_onto(engine, armor, bear)

        # 0 energy -> auto-continues without prompting.
        engine.state.players["A"].energy = 0
        item0 = _push_trigger_item(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        self.assertIsNone(_resolve_item_via_session(session, item0))
        self.assertTrue(bear.tapped)
        self.assertEqual(bear.counters.get("menace", 0), 0)

        # 2 energy + decline -> spends 0, stays tapped, no counter.
        engine.state.players["A"].energy = 2
        item1 = _push_trigger_item(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        dec1 = _resolve_item_via_session(session, item1)
        self.assertIsNotNone(dec1)
        self.assertEqual(dec1.kind, "semantic.choice")
        res1 = session.act(session.pending_principals()[0], {"action_id": "choose", "choice": "decline"})
        self.assertTrue(res1.ok, res1.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))
        self.assertEqual(engine.state.players["A"].energy, 2)
        self.assertTrue(bear.tapped)
        self.assertEqual(bear.counters.get("menace", 0), 0)

    def test_t45_allows_redundant_keyword_counter_and_single_payment_per_upkeep(self) -> None:
        session, _ = _build_session(self.db, seed=1223)
        engine = session.engine
        armor = _attach_card(engine, self.db.by_oracle_id(T45_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", tapped=True)
        _equip_onto(engine, armor, bear)
        bear.counters["menace"] = 1
        engine.state.players["A"].energy = 3

        upkeep_item = _push_trigger_item(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        dec = _resolve_item_via_session(session, upkeep_item)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        res = session.act(session.pending_principals()[0], {"action_id": "choose", "choice": "menace"})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))

        # Exactly 1 energy spent (not multiplied!), redundant menace counter added.
        self.assertEqual(engine.state.players["A"].energy, 2)
        self.assertFalse(bear.tapped)
        self.assertEqual(bear.counters.get("menace"), 2)


if __name__ == "__main__":
    unittest.main()
