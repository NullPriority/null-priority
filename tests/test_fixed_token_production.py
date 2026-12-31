from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, make_session, load_fixture_decks
from common import minimal_card_record
from quorune.carddb import CardDatabase, CardRecord
from quorune.characteristic_evaluation import type_parts
from quorune.compiled_activated_abilities import compiled_activated_abilities
from quorune.compiler.token_templates import (
    fixed_token_creation_effect_template,
)
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.engine import TURN_STEPS
from quorune.creature_subtypes import CREATURE_SUBTYPES
from quorune.fixed_token_production import (
    AFTERLIFE_CAPABILITY_ID,
    FIXED_DELAYED_TOKEN_CAPABILITY_ID,
    FIXED_TOKEN_COPY_CAPABILITY_ID,
    INVESTIGATE_CAPABILITY_ID,
)
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import (
    compile_oracle_card,
    register_generated_programs,
)
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.token_creation_capability_shapes import (
    fixed_token_creation_node_capabilities,
)
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database
from fixture_db_support import build_fixture_card_database
from native_database_fixture import finish_native_database, native_database_teardown
from inherited_composition_fixture import InheritedNativeFixture
from engine_advance_support import keep_all_and_reset_priority, start_precombat_main


FIXTURE = ROOT / "tests" / "fixtures" / "fixed-token-production-cards.json"
REGISTRY = ROOT / "quorune" / "rules" / "capability-registry.json"


def focused_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "fixed-token-production.sqlite3", ('scryfall-exact-lists.json', FIXTURE))


def compiler_record(
    name: str,
    text: str,
    suffix: int,
    *,
    type_line: str = "Sorcery",
    keywords: tuple[str, ...] = (),
) -> CardRecord:
    return minimal_card_record(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name=name,
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        keywords=keywords,
    )


class FixedTokenProductionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.registry_value = read_capability_registry_document(REGISTRY)
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, players: int = 4) -> CommanderSession:
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        engine = keep_all_and_reset_priority(session, keep_all_fn=keep_all, clear_passes=True)
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        session.commands.clear()
        session.decisions.clear()
        records = tuple(
            self.db.lookup(name)
            for name in (
                "Inquiry Engine",
                "Afterlife Envoy",
                "Afterlife Pair",
                "Copy Formula",
                "Delayed Chrysalis",
                "Token Cache",
                "Restricted Prism",
                "Artifact Prism",
                "Changeling Armory",
                "Junk Harness",
                "Questioning Aura",
                "Junk Breakdown",
            )
        )
        register_generated_programs(
            self.db,
            engine.semantics,
            records,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_trigger_programs=True,
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        return session

    @staticmethod
    def add_card(
        session: CommanderSession,
        *,
        name: str,
        ref: str,
        owner: str,
        controller: str | None = None,
        zone: str = "battlefield",
    ) -> CardInstance:
        engine = session.engine
        record = engine.card_db.lookup(name)
        controller = controller or owner
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=controller,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            acquired_control_turn_count=-1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        zone_owner = controller if zone == "battlefield" else owner
        engine.state.players[zone_owner].zones[zone].append(card.object_id)
        return card

    @staticmethod
    def prepare_priority(session: CommanderSession, seat: str = "A") -> None:
        engine = session.engine
        start_precombat_main(engine, seat)
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine._grant_priority(seat)
        engine.pump()

    @staticmethod
    def pass_until_empty(session: CommanderSession, *, limit: int = 32) -> None:
        for _ in range(limit):
            if not session.state.stack and not session.state.pending_trigger_batches:
                return
            principals = session.pending_principals()
            if not principals:
                if session.state.priority_player is None:
                    session.engine._grant_priority(
                        session.state.active_player
                    )
                session.engine.pump()
                principals = session.pending_principals()
            if not principals:
                raise AssertionError(
                    "Token production resolution has no actor: "
                    f"stack={[(item.ref, item.semantic_key) for item in session.state.stack]!r}, "
                    f"batches={len(session.state.pending_trigger_batches)}, "
                    f"priority={session.state.priority_player!r}, "
                    f"decision={getattr(session.state.pending_decision, 'kind', None)!r}"
                )
            result = session.act(principals[0], {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Token production resolution did not converge")

    def compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def _cluster_game(self, seed, *, seat="A", zone="battlefield"):
        from common import resolve_pinned_card_db

        # Use the selected production catalog, not the older synthetic token deck.
        if "db" not in vars(self):
            finish_native_database(self, resolve_pinned_card_db(), deck_name="Death quantity")
            self.addCleanup(self.db.close)
        game = InheritedNativeFixture.session(self, seed)
        source = self.add(game.engine, "Tribble Cluster", seat=seat, zone=zone)
        self.assertEqual("1c1caf0f-9ee8-4eaa-b8e7-309ba9be9282", source.oracle_id)
        self.assert_closed(game, source)
        return game, source

    @staticmethod
    def _tribbles(game):
        return [c for c in game.state.cards.values()
                if c.zone == "battlefield" and c.is_token and c.printed_name == "Tribble Token"]

    def _begin_combat(self, game):
        self.until(game, lambda s: (s.state.phase, s.state.step) == ("combat", "beginning_combat")
                   and s.state.pending_decision.kind == "priority")

    def test_source_death_token_quantity_is_closed_and_requires_authority(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules import source_death_token_quantity as death
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        game, source = self._cluster_game(905100)
        record = self.db.by_oracle_id(source.oracle_id)
        self.assertEqual(("{2}{W}", "Creature — Tribble", "1", "1"),
                         (record.mana_cost, record.type_line, record.power, record.toughness))
        self.assertTrue(any("last existed on the battlefield" in r.comment for r in self.db.rulings(record)))
        ir = self.compile(record)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        combat, dies = ir.faces[0].nodes
        self.assertEqual(("fixed-counter-step-trigger-v1", death.TEMPLATE),
                         (combat.template_id, dies.template_id))
        self.assertTrue(combat.lowerable and dies.lowerable)
        self.assertEqual(record.oracle_text.splitlines()[1], dies.text)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertCountEqual(["step.begin", "creature.dies.self"], [p.event for p in programs])
        program, = (p for p in programs if p.event == "creature.dies.self")
        effect, = program.effects
        self.assertEqual("power", effect["quantity"]["characteristic"])
        self.assertIsNone(program.target_schema)
        self.assertEqual(set(death.DEPENDENCIES), set(death.runtime_dependencies(program)))
        with mock.patch("quorune.compiler.fixed_token_production_templates.dying_power_token_template",
                        return_value=None) as omitted:
            missing = self.compile(record)
        self.assertTrue(omitted.called)
        self.assertNotEqual("exact", missing.status)
        self.assertEqual(combat.template_id, missing.faces[0].nodes[0].template_id)
        self.assertTrue(missing.faces[0].nodes[0].exact)

        profile = "commander_review"
        evidence = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for cap in death.DEPENDENCIES:
            with self.subTest(withdrawn=cap):
                keep = [c for c in program.capability_dependencies if c != cap]
                detached = replace(program, capability_dependencies=keep,
                                   capability_closure=self.registry.closure(keep, profile=profile).to_dict())
                failed = bind_semantic_program_runtime(detached, capability_registry=self.registry, profile=profile)
                self.assertFalse(failed["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + cap, failed["blockers"])
                raw = deepcopy(self.registry_value)
                row = next(r for r in raw["capabilities"] if r["id"] == cap)
                row.update(status="blocked", blockers=["Source power token test"])
                registry = build_verified_capability_registry(
                    raw, declaration_source=evidence, discovered_test_ids=known)
                denied = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
                self.assertNotEqual("exact", denied.status)
                self.assertIn(f"status:{cap}:blocked", registry.closure(death.DEPENDENCIES, profile=profile).blockers)
        for change in (
            {"event": "permanent.leave.self"}, {"active_zone": "graveyard"},
            {"target_schema": {"count": 1}}, {"effects": [{**effect, "controller": "$opponent"}]},
            {"effects": [{**effect, "quantity": 1}]}, {"effects": [{**effect, death.FIELD: True}]},
            {"effects": [{**effect, "characteristics": {**effect["characteristics"], "ability_fragments": []}}]},
        ):
            with self.subTest(change=change):
                denied = bind_semantic_program_runtime(replace(program, **change),
                                                       capability_registry=self.registry, profile=profile)
                self.assertFalse(denied["strict"])
        for old, new in (("can't block", "can't attack"), ("this creature's power", "its toughness"),
                         ("create X", "target player creates X"), ("power.", "power. Then invent a rule.")):
            text = record.oracle_text.replace(old, new)
            changed = self.compile(compiler_record("Death Boundary", text, 905101, type_line="Creature — Rat"))
            self.assertNotEqual("exact", changed.status, text)
        ordinary = self.compile(compiler_record(
            "Restriction Token", "Create a 1/1 black Rat creature token with \"This token can't block.\"", 905102,
        ))
        self.assertEqual("exact", ordinary.status)

    def test_combat_counter_uses_current_controller_and_original_source(self):
        game, source = self._cluster_game(905110, zone="hand")
        scales = self.add(game.engine, "Hardened Scales")
        extra = self.add(game.engine, "Relentless Assault", zone="hand")
        foreign = self.add(game.engine, "Tribble Cluster", seat="B", ref="foreign-cluster")
        self.add(game.engine, "Grizzly Bears").acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, scales, extra, mana={"W": 1, "R": 2, "C": 4})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", extra)
        self.assertIsNone(self.resolve(game))
        for expected in (2, 4):
            self._begin_combat(game)
            self.assertEqual(1, self.trigger_count(game, source))
            self.assertEqual(0, self.trigger_count(game, foreign))
            self.assertFalse(game.state.stack[-1].targets)
            self.resolve_top(game)
            self.assertEqual(expected, game.state.cards[source.object_id].counters["+1/+1"])
            self.attack(game, [])
        self.replay(game)

        for spell, destination in (("Cloudshift", "battlefield"), ("Unsummon", "hand")):
            with self.subTest(response=spell):
                game, source = self._cluster_game(905111, seat="B")
                game.engine.change_control(source.object_id, "A", reason="Combat controller")
                answer = self.add(game.engine, spell, zone="hand")
                self.add(game.engine, "Plains" if spell == "Cloudshift" else "Island")
                scenario.prepare_checkpoint(self, game, answer)
                self._begin_combat(game)
                pending, = game.state.stack
                self.assertEqual(("A", source.object_id), (pending.controller, pending.source_object_id))
                old = source.logical_object_id
                self.cast(game, "A", answer, [source.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                moved = game.state.cards[source.object_id]
                self.assertNotEqual(old, moved.logical_object_id)
                self.assertEqual(destination, moved.zone)
                self.assertFalse(moved.counters)
                self.replay(game)

    def test_death_token_trigger_keeps_last_controller_and_actual_death(self):
        game, first = self._cluster_game(905120)
        other = self.add(game.engine, "Tribble Cluster", seat="B", ref="other-cluster")
        game.engine.change_control(first.object_id, "C", reason="Control before simultaneous deaths")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        stop = self.add(game.engine, "Stifle", zone="hand", seat="D")
        game.state.players["D"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, wrath, stop, mana={"C": 2, "W": 2})
        self.cast(game, "A", wrath)
        self.resolve_top(game)
        self.assertIn(first.object_id, game.state.players["A"].zones["graveyard"])
        self.assertIn(other.object_id, game.state.players["B"].zones["graveyard"])
        self.assertEqual([("B", other.object_id), ("C", first.object_id)],
                         [(a.controller, a.source_object_id) for a in game.state.stack])
        self.cast(game, "D", stop, [game.state.stack[0].ref])
        self.resolve_top(game)
        self.assertFalse(self._tribbles(game))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        token, = self._tribbles(game)
        self.assertEqual(("C", "C"), (token.owner, token.controller))
        self.replay(game)

        for name, mana, destination in (
            ("Unsummon", {"U": 1}, "hand"),
            ("Swords to Plowshares", {"W": 1}, "exile"),
            ("Murder", {"C": 1, "B": 2}, "exile"),
        ):
            with self.subTest(move=name):
                game, source = self._cluster_game(905121)
                if name == "Murder":
                    self.add(game.engine, "Rest in Peace")
                move = self.add(game.engine, name, zone="hand")
                scenario.prepare_checkpoint(self, game, move, mana=mana)
                self.cast(game, "A", move, [source.ref])
                self.resolve_top(game)
                self.assertEqual(destination, game.state.cards[source.object_id].zone)
                self.assertFalse(game.state.stack)
                self.assertFalse(self._tribbles(game))
                self.replay(game)

    def test_dying_source_power_fixes_one_token_batch_and_replays(self):
        from test_fixed_copy_type_exceptions import FixedCopyTypeExceptionRuntimeTests

        # A counter and a temporary pump both count. Cremate removes the
        # graveyard object while its mandatory trigger is still on the stack.
        game, source = self._cluster_game(905130)
        pump = self.add(game.engine, "Giant Growth", zone="hand")
        remove = self.add(game.engine, "Murder", seat="B", zone="hand")
        exile = self.add(game.engine, "Cremate", seat="C", zone="hand")
        for seat, lands in (("A", ("Forest",)), ("B", ("Swamp", "Swamp", "Island")), ("C", ("Swamp",))):
            for i, land in enumerate(lands):
                self.add(game.engine, land, seat=seat, ref=f"land-{seat}-{i}")
        scenario.prepare_checkpoint(self, game, pump, remove, exile)
        self._begin_combat(game)
        self.resolve_top(game)
        self.cast(game, "A", pump, [source.ref])
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(source.object_id, "power"))
        self.cast(game, "B", remove, [source.ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast(game, "C", exile, [game.state.cards[source.object_id].ref])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertFalse(self._tribbles(game))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(5, len(self._tribbles(game)))
        batch, = (event for event in game.state.events if event.code == "token.create")
        self.assertEqual(5, batch.details["base_quantity"])
        self.replay(game)

        for growth in (0, 1):
            with self.subTest(last_power=growth - 1):
                game, source = self._cluster_game(905131 + growth)
                shrink = self.add(game.engine, "Disfigure", zone="hand")
                self.add(game.engine, "Swamp")
                scenario.prepare_checkpoint(self, game, shrink)
                if growth:
                    self._begin_combat(game)
                    self.resolve_top(game)
                    self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
                self.cast(game, "A", shrink, [source.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(1, self.trigger_count(game, source))
                self.resolve_top(game)
                self.assertFalse(self._tribbles(game))
                self.assertFalse(any(e.code == "token.create" for e in game.state.events))
                self.replay(game)

        game, source = self._cluster_game(905133)
        clone = self.add(game.engine, "Clone", zone="hand")
        removal = self.add(game.engine, "Murder", zone="hand")
        scenario.prepare_checkpoint(self, game, clone, removal, mana={"U": 1, "C": 4, "B": 2})
        self.cast(game, "A", clone)
        game = FixedCopyTypeExceptionRuntimeTests.choose_copy(self, game, source)
        self.cast(game, "A", removal, [game.state.cards[clone.object_id].ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, clone))
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(1, len(self._tribbles(game)))
        self.replay(game)

    def test_fixed_tribble_tokens_cannot_block_and_keep_copiable_traits(self):
        from test_fixed_copy_type_exceptions import FixedCopyTypeExceptionRuntimeTests
        from runtime_assertion_support import advance_journey_until, assert_rejected_action_preserves_state_hash

        game, source = self._cluster_game(905140)
        removal = self.add(game.engine, "Murder", zone="hand")
        doubler = self.add(game.engine, "Anointed Procession")
        warden = self.add(game.engine, "Soul Warden", seat="D")
        clone = self.add(game.engine, "Clone", zone="hand")
        attacker = self.add(game.engine, "Grizzly Bears", seat="B", ref="attacker")
        attacker.acquired_control_turn_count = -1
        guard = self.add(game.engine, "Grizzly Bears", ref="ordinary-blocker")
        private = self.add(game.engine, "Island", seat="C", zone="hand", ref="unseen-land")
        scenario.prepare_checkpoint(self, game, removal, doubler, warden, clone, mana={"B": 2, "U": 1, "C": 4})
        self.cast(game, "A", removal, [source.ref])
        self.resolve_top(game)
        self.resolve_top(game)
        tokens = self._tribbles(game)
        self.assertEqual(2, len(tokens))
        batch, = (e for e in game.state.events if e.code == "token.create")
        self.assertEqual(1, batch.details["base_quantity"])
        for token in tokens:
            self.assertEqual(("A", "A"), (token.owner, token.controller))
            data = game.engine._effective_card_data(token)
            self.assertEqual(["W"], data["colors"])
            self.assertEqual(({"creature"}, {"tribble"}), tuple(map(set, type_parts(data["type_line"])[:2])))
            self.assertEqual([1, 1], [game.engine._numeric_stat(token.object_id, f) for f in ("power", "toughness")])
        self.until(game, lambda s: not s.state.stack and s.state.pending_decision.kind == "priority")
        self.assertEqual(42, game.state.players["D"].life)
        self.cast(game, "A", clone)
        game = FixedCopyTypeExceptionRuntimeTests.choose_copy(self, game, tokens[0])
        self.assertEqual("Tribble Token", game.engine.display_name(clone.object_id))
        self.assertEqual(43, game.state.players["D"].life)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))

        def reach(seat, kind):
            advance_journey_until(
                self, game, lambda s: s.state.active_player == seat and s.state.pending_decision.kind == kind,
                max_steps=256,
            )

        reach("B", "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "A"}})
        reach("B", "combat.blockers")
        for candidate in (*tokens, clone):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                "action_id": "block", "blocks": {candidate.ref: attacker.ref},
            })
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "block", "blocks": {guard.ref: attacker.ref},
        })
        reach("A", "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "attack", "attackers": {tokens[0].ref: "B"},
        })
        self.assertIn(tokens[0].object_id, game.state.combat.attackers)
        self.replay(game)

    def test_compiler_lowers_investigate_afterlife_and_extended_token_definitions(self):
        fixtures = (
            compiler_record("Investigate Spell", "Investigate.", 1116001, keywords=("Investigate",)),
            compiler_record("Investigate Batch", "Investigate three times.", 1116002, keywords=("Investigate",)),
            compiler_record("Investigate Trigger", "When this creature enters, investigate.", 1116003, type_line="Creature — Scout", keywords=("Investigate",)),
            compiler_record("Optional Investigate", "You may investigate.", 1116004, keywords=("Investigate",)),
            compiler_record(
                "Search then Investigate",
                "Search your library for a basic land card, put it onto the battlefield tapped, then shuffle. Investigate.",
                1116005,
                keywords=("Investigate",),
            ),
            compiler_record("Afterlife Pair", "Afterlife 1, afterlife 1", 2135001, type_line="Creature — Spirit", keywords=("Afterlife",)),
            compiler_record("Named Token", "Create a 1/1 colorless Sliver artifact creature token named Metallic Sliver.", 1110001),
            compiler_record("Legendary Token", "Create Voja, a legendary 2/2 green and white Wolf creature token.", 1110002),
            compiler_record("Postposed Colors", "Create an 8/8 Beast creature token that's red, green, and white.", 1110003),
            compiler_record("Thirteen Tokens", "Create thirteen tapped 2/2 black Zombie creature tokens.", 1110004),
            compiler_record("Infect Token", "Create two 1/1 green Phyrexian Insect creature tokens with infect.", 1110005),
            compiler_record("Landwalk Token", "Create three 1/1 red Goblin Scout creature tokens with mountainwalk.", 1110006),
            compiler_record("Changeling Token", "Create a 2/2 colorless Shapeshifter creature token with changeling.", 1110007),
            compiler_record("Restriction Token", "Create a 1/1 black Rat creature token with \"This token can't block.\"", 1110008),
            compiler_record("Powerstone Token", "Create a tapped Powerstone token.", 1110009),
            compiler_record("Junk Token", "Create a Junk token.", 1110010),
            compiler_record("Vibranium Token", "Create a tapped Vibranium token.", 1110011),
            compiler_record("Copy Token", "Create a token that's a copy of target creature.", 7070001),
            compiler_record("Delayed Token", "Create a 1/1 white Spirit creature token with flying at the beginning of the next end step.", 6037001),
            compiler_record("Restricted Powerstone Mana", "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.", 1066001, type_line="Artifact"),
            compiler_record("Restricted Artifact Mana", "{T}: Add one mana of any color. Spend this mana only to cast an artifact spell.", 1066002, type_line="Artifact"),
            compiler_record("Restricted Creature Mana", "{T}: Add one mana of any color. Spend this mana only to cast a creature spell.", 1066003, type_line="Artifact"),
        )
        compiled_by_name = {}
        for record in fixtures:
            with self.subTest(record=record.name):
                compiled = self.compile(record)
                compiled_by_name[record.name] = compiled
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                self.assertTrue(all(node.exact for face in compiled.faces for node in face.nodes))

        afterlife = compiled_by_name["Afterlife Pair"]
        nodes = [node for node in afterlife.faces[0].nodes if node.template_id == "afterlife-fixed-token-trigger-v1"]
        self.assertEqual(2, len(nodes))
        self.assertEqual(2, len({(node.span.start, node.span.end) for node in nodes}))
        self.assertTrue(all(node.event == "permanent.graveyard.self" for node in nodes))

        copy_node = compiled_by_name["Copy Token"].faces[0].nodes[0]
        self.assertEqual("$target.0", copy_node.effects[0]["copy_of"])
        self.assertEqual(["creature"], copy_node.target_schema["types_any"])
        self.assertIn(FIXED_TOKEN_COPY_CAPABILITY_ID, copy_node.capability_dependencies)

        for name, restriction in (
            ("Restricted Powerstone Mana", "nonartifact_spell_prohibited"),
            ("Restricted Artifact Mana", "artifact_spell_only"),
            ("Restricted Creature Mana", "creature_spell_only"),
        ):
            with self.subTest(restriction=restriction):
                node = compiled_by_name[name].faces[0].nodes[0]
                self.assertEqual(
                    "activated-mana-restricted-fixed-output-v1",
                    node.template_id,
                )
                self.assertEqual(
                    ("mana.activated.fixed_output", "mana.activated.restricted_fixed_output"),
                    node.capability_dependencies,
                )
                self.assertEqual(
                    restriction,
                    node.handlers[0]["ability"]["spend_restriction"],
                )

    def test_token_production_grammar_and_capability_mutants_fail_closed(self):
        promoted = self.compile(
            compiler_record(
                "Typed Token Production",
                "Create a 1/1 green Boar creature token with "
                '"When this token dies, create a Food token."',
                1110899,
            )
        )
        self.assertEqual("exact", promoted.status, promoted.material_residuals)
        self.assertIn(
            "token.creation.typed_ability_definition",
            {
                capability
                for face in promoted.faces
                for node in face.nodes
                for capability in node.capability_dependencies
            },
        )

        for index, text in enumerate((
            "Create a token that's a copy of target creature you control.",
            "Create a token that's a copy of target creature, except it has haste.",
        )):
            with self.subTest(promoted_copy=text):
                compiled = self.compile(compiler_record("Generic Promoted Copy", text, 1110897 + index))
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                self.assertIn(FIXED_TOKEN_COPY_CAPABILITY_ID, compiled.faces[0].nodes[0].capability_dependencies)

        unsupported = (
            "Investigate X times.",
            "Afterlife 0",
            "Afterlife X",
            "Create a token that's a copy of the chosen creature you control.",
            "Create a token that's a copy of this creature.",
            "Create a token that's a copy of target creature, except it has an unrepresented ability.",
            "Create an Unrepresented Role token attached to target creature.",
            "Create an Incubator token.",
            "Create a 1/1 blue Fish creature token with \"This token has hexproof.\"",
            "Create a 1/1 white Spirit creature token at the beginning of your next end step.",
        )
        role = self.compile(compiler_record('Generic Role Integration',
            'Create a Wicked Role token attached to target creature.', 365211002))
        self.assertEqual('exact', role.status, role.material_residuals)
        outer = next(node for node in role.faces[0].nodes if node.kind == 'spell_ability')
        self.assertEqual('create_role_token', outer.effects[0]['op'])
        self.assertEqual('Wicked', outer.effects[0]['name'])
        self.assertEqual('$target.0', outer.effects[0]['aura_target_ref'])
        self.assertEqual(['creature'], outer.target_schema['types_any'])
        self.assertNotIn('controller_relation', outer.target_schema)
        self.assertIn('token.creation.predefined_role', outer.capability_dependencies)
        attacking = self.compile(compiler_record('Generic Attacking Token Integration',
            'Create a 1/1 red Warrior creature token tapped and attacking.', 365211004))
        self.assertEqual('exact', attacking.status, attacking.material_residuals)
        attacking_node = next(node for node in attacking.faces[0].nodes if node.kind == 'spell_ability')
        self.assertEqual('choose_fixed_attacking_token_destinations', attacking_node.effects[0]['op'])
        self.assertIn('token.creation.fixed_attacking_definition', attacking_node.capability_dependencies)
        base = compiler_record("Unsupported Production", unsupported[0], 1110900)
        for index, text in enumerate(unsupported):
            with self.subTest(text=text):
                compiled = self.compile(
                    replace(base, oracle_id=f"00000000-0000-4000-8000-{1110900 + index:012d}", oracle_text=text)
                )
                self.assertNotEqual("exact", compiled.status)
                self.assertTrue(compiled.material_residuals)

        mutations = (
            (INVESTIGATE_CAPABILITY_ID, compiler_record("Blocked Investigate", "Investigate.", 1110950, keywords=("Investigate",))),
            (AFTERLIFE_CAPABILITY_ID, compiler_record("Blocked Afterlife", "Afterlife 1", 1110951, type_line="Creature — Spirit", keywords=("Afterlife",))),
            (FIXED_TOKEN_COPY_CAPABILITY_ID, compiler_record("Blocked Copy", "Create a token that's a copy of target creature.", 1110952)),
            (FIXED_DELAYED_TOKEN_CAPABILITY_ID, compiler_record("Blocked Delay", "Create a 1/1 white Spirit creature token at the beginning of the next end step.", 1110953)),
            ("mana.activated.restricted_fixed_output", compiler_record("Blocked Mana", "{T}: Add one mana of any color. Spend this mana only to cast a creature spell.", 1110954, type_line="Artifact")),
        )
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests
        declarations = read_evidence_document(ROOT / 'platform/capability-evidence-declarations.json')
        known_tests = set(discover_tests(ROOT).values())
        def verified_registry(value):
            registry = CapabilityRegistry(value)
            index = build_index(registry_value=value, declaration_source=declarations, discovered_test_ids=known_tests)
            registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
            return registry
        for capability_id, record in mutations:
            with self.subTest(capability=capability_id):
                value = deepcopy(self.registry_value)
                row = next(item for item in value["capabilities"] if item["id"] == capability_id)
                row["status"] = "blocked"
                row["blockers"] = ["focused token-production mutation"]
                registry = verified_registry(value)
                compiled = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", compiled.status)

        records_by_capability = dict(mutations)
        dependency_mutations = (
            (INVESTIGATE_CAPABILITY_ID, "token.creation.fixed_definition"),
            (INVESTIGATE_CAPABILITY_ID, "zone.draw.library_to_hand"),
            (AFTERLIFE_CAPABILITY_ID, "combat.block.flying"),
            (AFTERLIFE_CAPABILITY_ID, "token.creation.fixed_definition"),
            (
                AFTERLIFE_CAPABILITY_ID,
                "trigger.event.normalized_zone_change",
            ),
            (AFTERLIFE_CAPABILITY_ID, "trigger.placement.apnap"),
            (
                FIXED_TOKEN_COPY_CAPABILITY_ID,
                "target.revalidate_resolution",
            ),
            (
                FIXED_DELAYED_TOKEN_CAPABILITY_ID,
                "token.creation.fixed_definition",
            ),
            (
                FIXED_DELAYED_TOKEN_CAPABILITY_ID,
                "trigger.placement.apnap",
            ),
            (
                "mana.activated.restricted_fixed_output",
                "activation.tap_untap_cost.haste",
            ),
        )
        for capability_id, dependency_id in dependency_mutations:
            with self.subTest(
                capability=capability_id,
                dependency=dependency_id,
            ):
                value = deepcopy(self.registry_value)
                dependency = next(
                    item
                    for item in value["capabilities"]
                    if item["id"] == dependency_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = [
                    "focused token-production dependency mutation"
                ]
                registry = verified_registry(value)
                compiled = compile_oracle_card(
                    records_by_capability[capability_id],
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", compiled.status)
                self.assertTrue(
                    any(
                        dependency_id in blocker
                        for residual in compiled.material_residuals
                        for blocker in residual.blockers
                    )
                )

        with mock.patch("quorune.oracle_ir.fixed_token_creation_effect_template", return_value=None):
            self.assertNotEqual("exact", self.compile(compiler_record("Missing Investigate", "Investigate.", 1110990, keywords=("Investigate",))).status)
        with mock.patch("quorune.compiler.keyword_nodes.fixed_afterlife_keyword_node", return_value=None):
            self.assertNotEqual("exact", self.compile(compiler_record("Missing Afterlife", "Afterlife 1", 1110991, type_line="Creature — Spirit", keywords=("Afterlife",))).status)

        malformed_copy = {
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_of": "$source",
        }
        copy_template = fixed_token_creation_effect_template(
            "Create a token that's a copy of target creature."
        )
        self.assertIsNotNone(copy_template)
        self.assertEqual(
            (FIXED_TOKEN_COPY_CAPABILITY_ID,),
            fixed_token_creation_node_capabilities(
                effects=(copy_template.effect,),
                target_schema=copy_template.target_schema,
                mechanic_ids=set(copy_template.mechanics),
            ),
        )
        self.assertEqual(
            (),
            fixed_token_creation_node_capabilities(
                effects=(malformed_copy,),
                target_schema=copy_template.target_schema,
                mechanic_ids=set(copy_template.mechanics),
            ),
        )
        self.assertEqual(
            (),
            fixed_token_creation_node_capabilities(
                effects=(copy_template.effect,),
                target_schema=copy_template.target_schema,
                mechanic_ids={"cr-111-tokens"},
            ),
        )

        delayed_template = fixed_token_creation_effect_template(
            "Create a 1/1 white Spirit creature token at the beginning of "
            "the next end step."
        )
        self.assertIsNotNone(delayed_template)
        self.assertIn(
            FIXED_DELAYED_TOKEN_CAPABILITY_ID,
            fixed_token_creation_node_capabilities(
                effects=(delayed_template.effect,),
                target_schema=None,
                mechanic_ids=set(delayed_template.mechanics),
            ),
        )
        self.assertEqual(
            (),
            fixed_token_creation_node_capabilities(
                effects=(
                    {**dict(delayed_template.effect), "event": "step.end"},
                ),
                target_schema=None,
                mechanic_ids=set(delayed_template.mechanics),
            ),
        )

    def test_investigate_and_predefined_tokens_use_canonical_abilities(self):
        session = self.session(1116101, players=2)
        engine = session.engine
        inquiry = self.add_card(session, name="Inquiry Engine", ref="inquiry", owner="A")
        engine.state.players["A"].mana_pool["C"] = 4
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"activate:{inquiry.ref}:ab1"})
        self.pass_until_empty(session)
        clue = next(card for card in engine.state.cards.values() if card.is_token and card.printed_name == "Clue Token")
        [clue_ability] = compiled_activated_abilities(engine, clue)
        self.assertEqual("builtin:draw:1", clue_ability.builtin_semantic_key)

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "investigate-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

        cache = self.add_card(session, name="Token Cache", ref="cache", owner="A")
        programs = [program for program in engine.semantics.programs_for_oracle(cache.oracle_id) if program.effects]
        for program in programs:
            item = StackItem(stack_id=f"stack:{program.ability_id}", ref=f"S-{program.ability_id}", kind="triggered_ability", controller="A", label=program.label, source_object_id=cache.object_id, semantic_key=program.key, visibility=list(engine.seats), context={"source_logical_object_id": cache.logical_object_id})
            engine.state.stack.append(item)
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine._continue_resolution(stack_ref=item.ref, effects=[dict(effect) for effect in program.effects], destination=None, note=program.notes)
        created = {card.printed_name: card for card in engine.state.cards.values() if card.is_token}
        self.assertTrue({"Clue Token", "Powerstone Token", "Junk Token", "Vibranium Token"}.issubset(created))
        self.assertEqual(["Indestructible"], engine._effective_card_data(created["Vibranium Token"])["keywords"])

    def test_token_characteristic_fragments_use_shared_rules_owners(self):
        session = self.session(1116108, players=2)
        engine = session.engine
        ordinary_attacker = self.add_card(
            session,
            name="Creature Payment",
            ref="ordinary-attacker",
            owner="A",
        )
        ordinary_blocker = self.add_card(
            session,
            name="Creature Payment",
            ref="ordinary-blocker",
            owner="B",
        )
        definitions = (
            (
                "Create a 1/1 black Rat creature token with \"This token "
                "can't block.\"",
                "B",
            ),
            (
                "Create a 1/1 blue Fish creature token with \"This token "
                "can't be blocked.\"",
                "A",
            ),
            (
                "Create a 2/2 colorless Shapeshifter creature token with "
                "changeling.",
                "A",
            ),
        )
        created = {}
        for text, controller in definitions:
            template = fixed_token_creation_effect_template(text)
            self.assertIsNotNone(template)
            effect = {**dict(template.effect), "controller": controller}
            before = set(engine.state.cards)
            engine.apply_effect(effect, actor=controller)
            [token] = [
                card
                for object_id, card in engine.state.cards.items()
                if object_id not in before and card.is_token
            ]
            created[token.printed_name] = token

        self.assertFalse(
            engine._can_block(ordinary_attacker, created["Rat Token"])[0]
        )
        self.assertFalse(
            engine._can_block(created["Fish Token"], ordinary_blocker)[0]
        )
        current = engine._effective_card_data(created["Shapeshifter Token"])
        card_types, subtypes, _supertypes = type_parts(current["type_line"])
        self.assertIn("creature", card_types)
        self.assertEqual(CREATURE_SUBTYPES, frozenset(subtypes))

    def test_predefined_token_profiles_enforce_mana_and_impulse_rules(self):
        session = self.session(1116102, players=2)
        engine = session.engine
        engine.state.players["A"].mana_pool.update({"C": 1, "G": 1, "U": 1})
        engine._add_restricted_mana("A", "nonartifact_spell_prohibited", {"C": 1})
        engine._add_restricted_mana("A", "creature_spell_only", {"G": 1})
        engine._add_restricted_mana("A", "artifact_spell_only", {"U": 1})
        artifact = engine._spell_mana_spend_context("Artifact")
        creature = engine._spell_mana_spend_context("Creature — Test")
        nonartifact = engine._spell_mana_spend_context("Sorcery")
        self.assertEqual(3, len({artifact, creature, nonartifact}))
        self.assertEqual(0, engine._spendable_mana_pool("A", nonartifact)["C"])
        self.assertEqual(1, engine._spendable_mana_pool("A", artifact)["C"])
        self.assertEqual(1, engine._spendable_mana_pool("A", creature)["G"])
        self.assertEqual(0, engine._spendable_mana_pool("A", nonartifact)["G"])
        self.assertEqual(1, engine._spendable_mana_pool("A", artifact)["U"])
        self.assertEqual(0, engine._spendable_mana_pool("A", creature)["U"])
        engine._apply_mana_spend("A", {"C": 1}, artifact)
        self.assertEqual(0, engine.state.players["A"].mana_pool["C"])

        replay_session = self.session(1116106, players=2)
        replay_engine = replay_session.engine
        for text in ("Create a Powerstone token.", "Create a Junk token."):
            template = fixed_token_creation_effect_template(text)
            self.assertIsNotNone(template)
            effect = {**dict(template.effect), "controller": "A"}
            replay_engine.apply_effect(effect, actor="A")
        powerstone = next(
            card
            for card in replay_engine.state.cards.values()
            if card.is_token and card.printed_name == "Powerstone Token"
        )
        junk = next(
            card
            for card in replay_engine.state.cards.values()
            if card.is_token and card.printed_name == "Junk Token"
        )
        self.prepare_priority(replay_session)
        top = replay_engine.state.players["A"].zones["library"][-1]
        replay_session.initial_checkpoint = checkpoint_envelope(
            replay_engine.state
        )
        replay_session.commands.clear()
        replay_session.decisions.clear()

        result = scenario.accepted_action(self, replay_session.act,
            "pilot:A",
            {"action_id": f"activate:{powerstone.ref}:ab1"},
        )
        self.assertEqual(1, replay_engine.state.players["A"].mana_pool["C"])
        self.assertEqual(
            1,
            replay_engine.state.players["A"].stats["restricted_mana"]
            ["nonartifact_spell_prohibited"]["C"],
        )
        result = scenario.accepted_action(self, replay_session.act,
            "pilot:A",
            {"action_id": f"activate:{junk.ref}:ab1"},
        )
        self.pass_until_empty(replay_session)
        self.assertEqual("outside", junk.zone)
        self.assertEqual("exile", replay_engine.state.cards[top].zone)
        self.assertIn(
            "temporary_play_permission",
            replay_engine.state.cards[top].annotations,
        )
        expected_hash = authoritative_state_hash(replay_engine.state)
        replay = assert_saved_fixture_replay(self, replay_session, "predefined-token-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_compiled_restricted_mana_is_controller_scoped_and_replays(self):
        session = self.session(1116110)
        engine = session.engine
        creature_prism = self.add_card(
            session,
            name="Restricted Prism",
            ref="creature-prism",
            owner="A",
        )
        artifact_prism = self.add_card(
            session,
            name="Artifact Prism",
            ref="artifact-prism",
            owner="A",
        )
        self.prepare_priority(session)
        own_sources = {
            action.get("source")
            for action in engine._priority_action_hints("A")["actions"]
        }
        opposing_sources = {
            action.get("source")
            for action in engine._priority_action_hints("B")["actions"]
        }
        self.assertTrue(
            {creature_prism.ref, artifact_prism.ref}.issubset(own_sources)
        )
        self.assertFalse(
            {creature_prism.ref, artifact_prism.ref}
            .intersection(opposing_sources)
        )

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"activate:{creature_prism.ref}:ab1",
                "mana_output": {"G": 1},
            },
        )
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"activate:{artifact_prism.ref}:ab1",
                "mana_output": {"U": 1},
            },
        )
        self.assertEqual(1, engine.state.players["A"].mana_pool["G"])
        self.assertEqual(1, engine.state.players["A"].mana_pool["U"])
        restrictions = engine.state.players["A"].stats["restricted_mana"]
        self.assertEqual(1, restrictions["creature_spell_only"]["G"])
        self.assertEqual(1, restrictions["artifact_spell_only"]["U"])
        self.assertEqual(
            0,
            engine._spendable_mana_pool(
                "A",
                engine._spell_mana_spend_context("Sorcery"),
            )["G"],
        )

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "restricted-mana-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_afterlife_uses_previous_controller_and_permanent_graveyard_lki(self):
        session = self.session(1116103)
        engine = session.engine
        source = self.add_card(session, name="Afterlife Envoy", ref="afterlife", owner="A")
        engine.change_control(source.object_id, "B", reason="afterlife controller witness")
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="fixture:afterlife-noncreature",
                source_id="fixture:afterlife-noncreature",
                layer=Layer.TYPE,
                sublayer="4",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("set_types", ["Artifact"], field="card_types"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(ContinuousObjectIdentity(object_id=source.object_id, logical_object_id=source.logical_object_id),),
            ),
        )
        self.assertNotIn("creature", engine._type_parts(engine._effective_card_data(source)["type_line"])[0])
        engine.state.active_player = "A"
        engine.move_card(source.object_id, "graveyard", semantic_events=True, reason="noncreature Afterlife witness")
        engine._stabilize()
        self.assertEqual(1, len(engine.state.stack))
        item = engine.state.stack[-1]
        self.assertEqual("B", item.controller)
        self.assertEqual("permanent.graveyard", item.context["event"])
        engine._grant_priority("A")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.pass_until_empty(session)
        spirits = [card for card in engine.state.cards.values() if card.is_token and card.controller == "B" and card.printed_name == "Spirit Token"]
        self.assertEqual(2, len(spirits))
        self.assertTrue(all(engine._effective_card_data(card)["colors"] == ["W", "B"] for card in spirits))
        self.assertTrue(
            all(
                "Flying" in engine._effective_card_data(card)["keywords"]
                for card in spirits
            )
        )
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "afterlife-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_multiple_afterlife_instances_share_apnap_batch_and_replay(self):
        session = self.session(1116109)
        engine = session.engine
        single = self.add_card(
            session,
            name="Afterlife Envoy",
            ref="afterlife-single",
            owner="B",
        )
        pair = self.add_card(
            session,
            name="Afterlife Pair",
            ref="afterlife-pair",
            owner="C",
        )
        engine.state.active_player = "A"
        engine._move_cards_simultaneously(
            (
                (pair.object_id, "graveyard"),
                (single.object_id, "graveyard"),
            ),
            reason="simultaneous Afterlife fixture",
        )
        engine._grant_priority("A")

        decision = engine.state.pending_decision
        self.assertIsNotNone(
            decision,
            (
                f"stack={[(item.controller, item.label) for item in engine.state.stack]!r}, "
                f"batches={[batch.to_dict() for batch in engine.state.pending_trigger_batches]!r}"
            ),
        )
        self.assertEqual("trigger.order", decision.kind)
        self.assertEqual(["C"], decision.actors)
        self.assertEqual(["pilot:C"], session.pending_principals())
        projector = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projector._decision("pilot:C"))
        for seat in ("A", "B", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        refs = [
            row["id"]
            for row in decision.payload_by_actor["C"]["triggers"]
        ]
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = scenario.accepted_action(self, session.act,
            "pilot:C",
            {"action_id": "order", "triggers": list(reversed(refs))},
        )
        self.assertEqual(
            ["B", "C", "C"],
            [item.controller for item in engine.state.stack],
        )
        self.pass_until_empty(session)
        spirits = [
            card
            for card in engine.state.cards.values()
            if card.is_token and card.printed_name == "Spirit Token"
        ]
        self.assertEqual(2, sum(card.controller == "B" for card in spirits))
        self.assertEqual(2, sum(card.controller == "C" for card in spirits))

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "afterlife-apnap-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_copy_and_delayed_tokens_revalidate_and_replay(self):
        stale_session = self.session(1116104, players=2)
        stale_engine = stale_session.engine
        stale = self.add_card(
            stale_session,
            name="Creature Payment",
            ref="stale-copy-target",
            owner="A",
        )
        stale_spell = self.add_card(
            stale_session,
            name="Copy Formula",
            ref="stale-copy-spell",
            owner="A",
            zone="hand",
        )
        stale_engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_priority(stale_session)
        result = scenario.accepted_action(self, stale_session.act,
            "pilot:A",
            {
                "action_id": f"cast:{stale_spell.ref}",
                "targets": [stale.ref],
                "pay": "manual",
                "payment": {"C": 2, "U": 1},
            },
        )
        stale_engine.move_card(stale.object_id, "graveyard", semantic_events=True)
        stale_engine.move_card(
            stale.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
        )
        self.pass_until_empty(stale_session)
        self.assertFalse(
            any(card.is_token for card in stale_engine.state.cards.values())
        )

        session = self.session(1116107, players=2)
        engine = session.engine
        target = self.add_card(
            session,
            name="Creature Payment",
            ref="copy-target",
            owner="A",
        )
        spell = self.add_card(
            session,
            name="Copy Formula",
            ref="copy-spell",
            owner="A",
            zone="hand",
        )
        delayed = self.add_card(
            session,
            name="Delayed Chrysalis",
            ref="delayed",
            owner="A",
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1, "G": 1})
        self.prepare_priority(session)
        engine.state.phase = "postcombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(
            ("postcombat_main", "main")
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"cast:{spell.ref}",
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 2, "U": 1},
            },
        )
        self.pass_until_empty(session)
        copied = [
            card
            for card in engine.state.cards.values()
            if card.is_token and card.printed_name == "Creature Payment"
        ]
        self.assertEqual(1, len(copied))
        self.assertEqual("1", engine._effective_card_data(copied[0])["power"])

        engine.state.players["A"].mana_pool["G"] = 1
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"activate:{delayed.ref}:ab1"})
        self.pass_until_empty(session)
        self.assertEqual("graveyard", delayed.zone)
        self.assertTrue(any(trigger.active for trigger in engine.state.delayed_triggers))
        for _ in range(16):
            if any(
                card.is_token and card.printed_name == "Butterfly"
                for card in engine.state.cards.values()
            ):
                break
            principals = session.pending_principals()
            self.assertTrue(principals)
            result = scenario.accepted_action(self, session.act, principals[0], {"action_id": "pass"})
        self.assertTrue(any(card.is_token and card.printed_name == "Butterfly" for card in engine.state.cards.values()))

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "fixed-token-production-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_changeling_token_and_fixed_equip_compose_and_replay(self):
        session = self.session(1116111, players=2)
        engine = session.engine
        armory = self.add_card(
            session,
            name="Changeling Armory",
            ref="changeling-armory",
            owner="A",
            zone="hand",
        )
        start_precombat_main(engine)
        engine.state.phase_index = TURN_STEPS.index(
            ("precombat_main", "main")
        )
        engine.move_card(
            armory.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
            reason="Changeling Equipment interaction fixture",
        )
        engine._stabilize()
        self.pass_until_empty(session)
        token = next(
            card
            for card in engine.state.cards.values()
            if card.is_token and card.printed_name == "Shapeshifter Token"
        )
        engine.state.players["A"].mana_pool["C"] = 2
        self.prepare_priority(session)
        equip = next(
            ability
            for ability in compiled_activated_abilities(engine, armory)
            if ability.builtin_semantic_key == "builtin:equip"
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "A"
        engine._activate(
            "A",
            {
                "source": armory.ref,
                "ability": equip.ability_id,
                "targets": [token.ref],
            },
        )
        engine._grant_priority("A")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.pass_until_empty(session)
        self.assertEqual(token.object_id, armory.attached_to)
        current = engine._effective_card_data(token)
        self.assertEqual("2", current["power"])
        self.assertEqual("2", current["toughness"])
        self.assertEqual(
            CREATURE_SUBTYPES,
            frozenset(type_parts(current["type_line"])[1]),
        )

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "changeling-equip-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_junk_impulse_composes_with_equip_and_target_predicate(self):
        session = self.session(1116112, players=2)
        engine = session.engine
        creature = self.add_card(
            session,
            name="Creature Payment",
            ref="junk-equipped-creature",
            owner="A",
        )
        harness = self.add_card(
            session,
            name="Junk Harness",
            ref="junk-harness",
            owner="A",
            zone="hand",
        )
        breakdown = self.add_card(
            session,
            name="Junk Breakdown",
            ref="junk-breakdown",
            owner="A",
            zone="hand",
        )
        start_precombat_main(engine)
        engine.state.phase_index = TURN_STEPS.index(
            ("precombat_main", "main")
        )
        engine.move_card(
            harness.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
            reason="Junk Equipment interaction fixture",
        )
        engine._stabilize()
        self.pass_until_empty(session)
        first_junk = next(
            card
            for card in engine.state.cards.values()
            if card.is_token and card.printed_name == "Junk Token"
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        self.prepare_priority(session)
        equip = next(
            ability
            for ability in compiled_activated_abilities(engine, harness)
            if ability.builtin_semantic_key == "builtin:equip"
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "A"
        engine._activate(
            "A",
            {
                "source": harness.ref,
                "ability": equip.ability_id,
                "targets": [creature.ref],
            },
        )
        engine._grant_priority("A")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.pass_until_empty(session)
        self.assertEqual(creature.object_id, harness.attached_to)

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"cast:{breakdown.ref}",
                "targets": [harness.ref],
                "pay": "manual",
                "payment": {"C": 1, "R": 1},
            },
        )
        self.pass_until_empty(session)
        self.assertEqual("graveyard", harness.zone)
        self.assertIsNone(harness.attached_to)
        junks = [
            card
            for card in engine.state.cards.values()
            if card.is_token and card.printed_name == "Junk Token"
        ]
        self.assertEqual(2, len(junks))
        self.assertIn(first_junk, junks)
        top = engine.state.players["A"].zones["library"][-1]
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": f"activate:{first_junk.ref}:ab1"},
        )
        self.pass_until_empty(session)
        self.assertEqual("outside", first_junk.zone)
        self.assertEqual("exile", engine.state.cards[top].zone)
        self.assertIn(
            "temporary_play_permission",
            engine.state.cards[top].annotations,
        )

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "junk-equip-target-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_departed_aura_investigate_preserves_attachment_lki_and_draw(self):
        session = self.session(1116113, players=2)
        engine = session.engine
        target = self.add_card(
            session,
            name="Creature Payment",
            ref="questioned-creature",
            owner="B",
        )
        aura = self.add_card(
            session,
            name="Questioning Aura",
            ref="questioning-aura",
            owner="A",
            zone="hand",
        )
        start_precombat_main(engine)
        engine.state.phase_index = TURN_STEPS.index(
            ("precombat_main", "main")
        )
        engine.move_card(
            aura.object_id,
            "battlefield",
            controller="A",
            aura_target_ref=target.ref,
            semantic_events=True,
            reason="Investigate attachment-LKI fixture",
        )
        engine._stabilize()
        self.assertTrue(engine.state.stack)
        engine.move_card(
            aura.object_id,
            "graveyard",
            semantic_events=True,
            reason="depart before attachment trigger resolves",
        )
        engine._grant_priority("A")
        engine.pump()
        engine.state.players["A"].mana_pool["C"] = 2
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.pass_until_empty(session)
        self.assertTrue(target.tapped)
        clue = next(
            card
            for card in engine.state.cards.values()
            if card.is_token and card.printed_name == "Clue Token"
        )
        hand_before = len(engine.state.players["A"].zones["hand"])
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": f"activate:{clue.ref}:ab1"},
        )
        self.pass_until_empty(session)
        self.assertEqual("outside", clue.zone)
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["A"].zones["hand"]),
        )

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "aura-investigate-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_token_replacement_order_rollback_and_privacy(self):
        session = self.session(1116105)
        engine = session.engine
        for name in ("Stridehangar Automaton", "Worldwalker Helm"):
            source = next(card for card in engine.state.cards.values() if card.owner == "A" and card.printed_name == name)
            engine.move_card(source.object_id, "battlefield", controller="A")
        program = next(program for program in engine.semantics.programs_for_oracle(self.db.lookup("Inquiry Engine").oracle_id) if program.effects)
        effect = deepcopy(program.effects[0])
        effect["quantity"] = 3
        item = StackItem(stack_id="investigate-replacement", ref="S-investigate-replacement", kind="triggered_ability", controller="A", label=program.label, semantic_key=program.key, visibility=list(engine.seats))
        engine.state.stack.append(item)
        engine._continue_resolution(stack_ref=item.ref, effects=[effect], destination=None, note=program.notes)
        decision = engine.state.pending_decision
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(["A"], decision.actors)
        projector = StateProjector(self.db, engine.state)
        projected = projector._decision("pilot:A")
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        before = authoritative_state_hash(engine.state)
        rejected = engine.try_submit(token=engine.permissions.capability_for("pilot:A").token, principal="pilot:A", action="choose", payload={"replacement": "stale-choice"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = engine.submit(token=engine.permissions.capability_for("pilot:A").token, principal="pilot:A", action="choose", payload={"replacement": projected["ctx"]["options"][0]["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertGreaterEqual(len([card for card in engine.state.cards.values() if card.is_token]), 5)


if __name__ == "__main__":
    unittest.main()


from common import assert_saved_fixture_replay


class NamedThreeManaTokenTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Orchard of Warm Winds"
    GAIN = "Gather the Dusk"
    TOKEN = "Amber Vessel"
    MATERIAL = (
        'Whenever you gain life, create a colorless artifact token named Amber Vessel with '
        '"{T}, Sacrifice this token: Add three mana of any one color." This ability triggers only once each turn.'
    )

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        plains = "Generic Bound Plains"
        cards = [row for row in base["cards"] if row["name"] in {commander, plains}]

        def row(index, name, kind, text):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{922400 + index:012d}",
                    "name": name, "type_line": kind, "oracle_text": text, "mana_cost": "{W}", "cmc": 1,
                    "colors": ["W"], "color_identity": ["W"], "power": None, "toughness": None, "keywords": []}

        cards.extend((row(0, cls.SOURCE, "Enchantment", cls.MATERIAL),
                      row(1, cls.GAIN, "Instant", "You gain 1 life.")))
        fixture = folder / "original-named-fixed-mana-token.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "original-named-fixed-mana-token.sqlite3"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Independent named mana artifact", [
            DeckEntry(commander, 1, "commander"), DeckEntry(plains, 30),
        ], [commander])

    def test_exact_named_token_and_once_turn_trigger_reject_unowned_mana_wording(self):
        from quorune.fixed_token_production import NAMED_THREE_MANA_TOKEN_CAPABILITY, named_three_mana_token

        record = self.db.lookup(self.SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        report = compile_oracle_card(record, **options)
        self.assertEqual("exact", report.status, report.material_residuals)
        node, = report.faces[0].nodes
        self.assertEqual("life.gained", node.event)
        self.assertEqual({"schema_version": 1, "kind": "once_per_turn"}, dict(node.trigger_limit))
        self.assertIn(NAMED_THREE_MANA_TOKEN_CAPABILITY, node.capability_dependencies)
        self.assertEqual(named_three_mana_token(self.TOKEN), node.effects[0])
        with mock.patch("_quorune_rules_native.native_named_three_mana_token_name", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
        wrong = replace(record, oracle_text=self.MATERIAL.replace("any one color", "any combination of colors"))
        self.assertNotEqual("exact", compile_oracle_card(wrong, **options).status)

    def test_token_uses_exact_same_color_tap_sacrifice_and_one_trigger_per_turn(self):
        game = self.session(922400)
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            game.engine.move_card(object_id, "library", log=False)
        source = self.add(game.engine, self.SOURCE, ref="independent-named-mana-source")
        wise = self.add(game.engine, "Generic Bound Plains", ref="ordinary-white-mana-provider")
        first, second, late = [self.add(game.engine, self.GAIN, zone="hand", ref=f"life-batch-{index}")
                               for index in range(3)]
        for card in (source, wise, first):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"W": 2})

        def tokens(current):
            return [card for card in current.state.cards.values()
                    if card.is_token and card.printed_name == self.TOKEN and card.zone == "battlefield"]

        self.cast(game, "A", first)
        self.assertIsNone(self.resolve(game))
        token, = tokens(game)
        self.cast(game, "A", second)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([token.object_id], [row.object_id for row in tokens(game)])
        self.priority(game, "A")
        action = {"action_id": f"activate:{token.ref}:ab1"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**action, "mana_output": {"U": 2, "R": 1}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {**action, "mana_output": {"U": 3}})
        self.assertEqual(3, game.state.players["A"].mana_pool["U"])
        self.assertEqual([], game.state.stack)
        self.assertEqual([], tokens(game))
        self.until(game, lambda current: current.state.active_player == "B")
        self.cast(game, "A", late)
        self.assertIsNone(self.resolve(game))
        new_token, = tokens(game)
        self.assertNotEqual(token.object_id, new_token.object_id)
        self.replay(game, load=True)
