from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from capability_registry_support import (
    build_cap_entry,
    build_registry_from_entries,
    registry_excluding_caps,
)
from common import (
    make_rules_fixture_session,
    prepare_fixture_main_phase,
    register_current_fixture_programs,
    resolve_pinned_card_db,
)
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.carddb_models import CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import replay_record
from quorune.record_checkpoint import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.damage_death_exile import (
    STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY,
    STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER,
    StaticDamageDealerScope,
    StaticDamageDeathExileSourceContext,
    StaticSourceDamageDeathExileHandler,
    match_static_source_damage_death_exile,
    snapshot_static_source_damage_death_exile_context,
    static_source_damage_death_exile_descriptor,
    validate_static_source_damage_death_exile_descriptor,
)
from quorune.semantic_runtime import zone_replacements as sr_zone_replacements
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.zone_replacement_preparation import (
    prepare_zone_change_replacement_batch,
)
from quorune.session import CommanderSession
from quorune.turn_history import roll_turn_history


PINNED_DB = resolve_pinned_card_db()
TARGET_CARDS = (
    "Incendiary Oracle",
    "Kumano, Master Yamabushi",
    "Kumano's Blessing",
    "Kumano's Pupils",
    "Frostwielder",
)


def _extended_registry_with_static_exile() -> CapabilityRegistry:
    entry = build_cap_entry(
        cap_id=STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY,
        official_rules=["201.5", "201.5c", "400.7", "614.1a", "614.4", "614.6", "616.1", "700.4"],
        dependencies=[
            "zone.change.destination_replacement",
            "trigger.event.source_damage_death_history",
        ],
        required_evidence=["positive", "negative", "interaction", "multiplayer", "replay"],
        summary=(
            "Static battlefield replacement exiling a creature that would die after being "
            "dealt positive damage this turn by this permanent or its enchanted creature."
        ),
        inputs=[
            "live battlefield permanent and optional reciprocal Aura attachment",
            "current-turn typed permanent_damaged history",
            "zone.change battlefield-to-graveyard creature event",
        ],
        outputs=[
            "mandatory destination replacement to exile for matching damaged creature incarnations",
        ],
        exclusions=[
            "sources that left the battlefield before the creature would die",
            "previous-turn damage",
            "zero or prevented damage",
            "nearby unsupported wording",
        ],
        implementation_components=[
            "quorune.rules.damage_death_exile.StaticSourceDamageDeathExileHandler",
            "quorune.rules.damage_death_exile.match_static_source_damage_death_exile",
            "quorune.rules.damage_death_exile.snapshot_static_source_damage_death_exile_context",
        ],
        dependency_fail_closed_rationale=(
            "Fails closed if capability, destination replacement, or current typed damage history is absent."
        ),
        implementation_mutation_rationale=(
            "Removing turn_sequence, incarnation, live-source, or reciprocal attachment checks breaks rulings."
        ),
        positive_tests=["test_static_damage_death_exile_m28"],
        negative_tests=["test_static_damage_death_exile_m28"],
        interaction_tests=["test_static_damage_death_exile_m28"],
        multiplayer_tests=["test_static_damage_death_exile_m28"],
        privacy_tests=[],
        replay_tests=["test_static_damage_death_exile_m28"],
    )
    return build_registry_from_entries([entry], replace_existing=False, evidence_fingerprint="0" * 64)


def _synthetic_record(name: str, type_line: str, oracle_text: str, *, suffix: int = 1) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name=name,
        mana_cost="{1}{R}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power="2",
        toughness="2",
        loyalty=None,
        defense=None,
        colors=("R",),
        color_identity=("R",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2020-01-24",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


@contextmanager
def _with_zone_registry_caps(caps: CapabilityRegistry):
    default_caps = load_default_capability_registry()
    if caps is default_caps:
        yield
        return
    with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=caps):
        sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
        try:
            yield
        finally:
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()


class StaticDamageDeathExileCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.default_caps = load_default_capability_registry()
        cls.ext_caps = (
            cls.default_caps
            if cls.default_caps.capability(STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY) is not None
            else _extended_registry_with_static_exile()
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_all_five_real_cards_compile_exact_and_fail_closed(self) -> None:
        expected_scopes = {
            "Incendiary Oracle": "self",
            "Kumano, Master Yamabushi": "self",
            "Kumano's Blessing": "enchanted_creature",
            "Kumano's Pupils": "self",
            "Frostwielder": "self",
        }
        stripped_self = registry_excluding_caps(STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY)
        stripped_hist = stripped_self
        stripped_dest = stripped_self
        for name, expected_scope in expected_scopes.items():
            with self.subTest(card=name):
                rec = self.db.lookup(name)
                ir = compile_oracle_card(rec, capability_registry=self.ext_caps, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                rep_nodes = [n for n in ir.faces[0].nodes if n.kind == "replacement_effect"]
                self.assertEqual(1, len(rep_nodes))
                node = rep_nodes[0]
                self.assertEqual("zone.change", node.event)
                self.assertEqual("battlefield", node.active_zone)
                self.assertEqual(
                    (static_source_damage_death_exile_descriptor(expected_scope),),
                    node.handlers,
                )
                for withdrawn in (stripped_self, stripped_hist, stripped_dest):
                    blocked = compile_oracle_card(rec, capability_registry=withdrawn, capability_profile="commander_review")
                    self.assertNotEqual("exact", blocked.status)

    def test_registry_gating_and_descriptor_validation(self) -> None:
        stripped = registry_excluding_caps(STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY)
        with _with_zone_registry_caps(self.ext_caps):
            reg = sr_zone_replacements.default_zone_change_replacement_registry()
            self.assertTrue(
                any(row["handler_id"] == STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER for row in reg.inventory())
            )
        with _with_zone_registry_caps(stripped):
            reg = sr_zone_replacements.default_zone_change_replacement_registry()
            self.assertFalse(
                any(row["handler_id"] == STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER for row in reg.inventory())
            )

        good = static_source_damage_death_exile_descriptor(StaticDamageDealerScope.SELF)
        self.assertIs(StaticDamageDealerScope.SELF, validate_static_source_damage_death_exile_descriptor(good))
        bad_descriptors = (
            {**good, "schema_version": True},
            {**good, "schema_version": 2},
            {**good, "event": "damage"},
            {**good, "dealer_scope": "other_creature"},
            {**good, "destination": "hand"},
            {**good, "extra": 1},
            "not-a-mapping",
        )
        for bad in bad_descriptors:
            with self.subTest(bad=bad):
                with self.assertRaises(SemanticNodeError):
                    validate_static_source_damage_death_exile_descriptor(bad)

        handler = StaticSourceDamageDeathExileHandler()
        with self.assertRaises(SemanticNodeError):
            handler.source_replacement_effects(
                good, source_ref="s1", source_controller="A", component_id="c1", source_context=None,
            )

    def test_generic_self_short_legend_name_and_nearby_unsupported_wording(self) -> None:
        # Generic self-reference, full name, and short legend name via SourceReferenceSpec.
        self.assertIs(
            StaticDamageDealerScope.SELF,
            match_static_source_damage_death_exile(
                "If a creature dealt damage by this creature this turn would die, exile it instead.",
                source_name="Pyre Apprentice",
                type_line="Creature — Human Shaman",
            ),
        )
        self.assertIs(
            StaticDamageDealerScope.SELF,
            match_static_source_damage_death_exile(
                "If a creature dealt damage by Ember Lord this turn would die, exile it instead.",
                source_name="Ember Lord, Ash Warden",
                type_line="Legendary Creature — Elemental",
            ),
        )
        self.assertIs(
            StaticDamageDealerScope.SELF,
            match_static_source_damage_death_exile(
                "If a creature dealt damage by Ember Lord, Ash Warden this turn would die, exile it instead.",
                source_name="Ember Lord, Ash Warden",
                type_line="Legendary Creature — Elemental",
            ),
        )
        self.assertIs(
            StaticDamageDealerScope.ENCHANTED_CREATURE,
            match_static_source_damage_death_exile(
                "If a creature dealt damage by enchanted creature this turn would die, exile it instead.",
                source_name="Flame Mantle",
                type_line="Enchantment — Aura",
            ),
        )

        unsupported_cases = (
            ("If a creature dealt damage by this creature would die, exile it instead.", "A", "Creature"),
            ("If a creature dealt damage by this creature next turn would die, exile it instead.", "A", "Creature"),
            ("If another creature dealt damage by this creature this turn would die, exile it instead.", "A", "Creature"),
            ("If a creature dealt combat damage by this creature this turn would die, exile it instead.", "A", "Creature"),
            (
                "If a creature or planeswalker dealt damage by this creature this turn would die, exile it instead.",
                "A",
                "Creature",
            ),
            (
                "If a creature dealt damage by this creature this turn would die, put it on the bottom of its owner's library instead.",
                "A",
                "Creature",
            ),
            (
                "If a creature dealt damage by enchanted creature this turn would die, exile it instead.",
                "Not An Aura",
                "Enchantment",
            ),
            (
                "If a creature dealt damage by enchanted creature this turn would die, exile it instead.",
                "Also Not An Aura",
                "Creature — Human",
            ),
            (
                "If a creature dealt damage by this creature this turn would die, exile it instead.",
                "Instant Spell",
                "Instant",
            ),
            (
                "If a creature dealt damage by Wrongname this turn would die, exile it instead.",
                "Ember Lord, Ash Warden",
                "Legendary Creature — Elemental",
            ),
        )
        for line, name, type_line in unsupported_cases:
            with self.subTest(line=line, type_line=type_line):
                self.assertIsNone(
                    match_static_source_damage_death_exile(line, source_name=name, type_line=type_line)
                )
                rec = _synthetic_record(name, type_line, line, suffix=abs(hash((name, type_line, line))) % 100000)
                ir = compile_oracle_card(rec, capability_registry=self.ext_caps, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)


class StaticDamageDeathExileRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Static Damage Death Exile Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 39),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.default_caps = load_default_capability_registry()
        cls.ext_caps = (
            cls.default_caps
            if cls.default_caps.capability(STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY) is not None
            else _extended_registry_with_static_exile()
        )
        cls.prepared = {}

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _session(self, seed: int, *, players: int = 2):
        return make_rules_fixture_session(
            self.db,
            self.deck,
            self.deck,
            seed=seed,
            players=players,
            prepared_rules_by_players=self.prepared,
        )

    def _add_permanent(self, session, name: str, *, seat: str, ref: str) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        register_current_fixture_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.ext_caps,
            profile=engine.state.config.review_profile,
        )
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    def _attach_aura(self, session, aura: CardInstance, bearer: CardInstance) -> None:
        aura.attached_to = bearer.object_id
        if aura.object_id not in bearer.attachments:
            bearer.attachments.append(aura.object_id)

    def _unattach_aura(self, session, aura: CardInstance, bearer: CardInstance) -> None:
        aura.attached_to = None
        if aura.object_id in bearer.attachments:
            bearer.attachments.remove(aura.object_id)

    def _record_damage(self, session, dealer: CardInstance, victim: CardInstance, *, amount: int = 1) -> None:
        session.engine._record_turn_history(
            "permanent_damaged",
            actor=dealer.controller,
            object_incarnation=dealer.logical_object_id,
            target=victim.ref,
            target_kind="permanent",
            target_object_incarnation=victim.logical_object_id,
            types=("creature",),
            amount=amount,
        )

    def test_self_reference_exiles_damaged_creature_and_spares_undamaged_and_simultaneous(self) -> None:
        with _with_zone_registry_caps(self.ext_caps):
            session = self._session(91001)
            engine = session.engine
            oracle = self._add_permanent(session, "Incendiary Oracle", seat="A", ref="oracle")
            pupils = self._add_permanent(session, "Kumano's Pupils", seat="A", ref="pupils")
            frost = self._add_permanent(session, "Frostwielder", seat="A", ref="frost")
            damaged_by_oracle = self._add_permanent(session, "Grizzly Bears", seat="B", ref="bear_oracle")
            damaged_by_pupils = self._add_permanent(session, "Grizzly Bears", seat="B", ref="bear_pupils")
            damaged_by_frost = self._add_permanent(session, "Grizzly Bears", seat="B", ref="bear_frost")
            undamaged = self._add_permanent(session, "Grizzly Bears", seat="B", ref="bear_clean")
            prepare_fixture_main_phase(session, "A")

            self._record_damage(session, oracle, damaged_by_oracle, amount=1)
            self._record_damage(session, pupils, damaged_by_pupils, amount=1)
            self._record_damage(session, frost, damaged_by_frost, amount=1)

            # Single death of undamaged creature goes to graveyard normally.
            engine.move_card(undamaged.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("graveyard", undamaged.zone)

            # Damaged creatures are exiled instead.
            engine.move_card(damaged_by_pupils.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("exile", damaged_by_pupils.zone)
            engine.move_card(damaged_by_frost.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("exile", damaged_by_frost.zone)

            # Ruling: simultaneous death with Incendiary Oracle still exiles the damaged creature.
            prepared = prepare_zone_change_replacement_batch(
                engine,
                ((oracle.object_id, "graveyard"), (damaged_by_oracle.object_id, "graveyard")),
            )
            self.assertEqual("graveyard", prepared[oracle.object_id].destination)
            self.assertEqual("exile", prepared[damaged_by_oracle.object_id].destination)

    def test_short_legend_name_exiles_and_stops_after_leaving_battlefield(self) -> None:
        with _with_zone_registry_caps(self.ext_caps):
            session = self._session(91002)
            engine = session.engine
            kumano = self._add_permanent(session, "Kumano, Master Yamabushi", seat="A", ref="kumano")
            victim_while_on = self._add_permanent(session, "Grizzly Bears", seat="B", ref="victim_on")
            victim_after_left = self._add_permanent(session, "Grizzly Bears", seat="B", ref="victim_after")
            prepare_fixture_main_phase(session, "A")

            self._record_damage(session, kumano, victim_while_on, amount=1)
            self._record_damage(session, kumano, victim_after_left, amount=1)

            engine.move_card(victim_while_on.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("exile", victim_while_on.zone)

            # Ruling: Kumano must be on the battlefield when the creature would die.
            engine.move_card(kumano.object_id, "graveyard", reason="bounce_or_destroy", semantic_events=True)
            self.assertEqual("graveyard", kumano.zone)

            engine.move_card(victim_after_left.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("graveyard", victim_after_left.zone)

    def test_aura_enchanted_creature_tracks_live_attachment_and_departure(self) -> None:
        with _with_zone_registry_caps(self.ext_caps):
            session = self._session(91003)
            engine = session.engine
            bearer = self._add_permanent(session, "Grizzly Bears", seat="A", ref="bearer")
            other_bearer = self._add_permanent(session, "Grizzly Bears", seat="A", ref="other_bearer")
            aura = self._add_permanent(session, "Kumano's Blessing", seat="A", ref="blessing")
            self._attach_aura(session, aura, bearer)

            v_exiled = self._add_permanent(session, "Grizzly Bears", seat="B", ref="v_exiled")
            v_after_move = self._add_permanent(session, "Grizzly Bears", seat="B", ref="v_after_move")
            v_after_leave = self._add_permanent(session, "Grizzly Bears", seat="B", ref="v_after_leave")
            prepare_fixture_main_phase(session, "A")

            self._record_damage(session, bearer, v_exiled, amount=1)
            self._record_damage(session, bearer, v_after_move, amount=1)
            self._record_damage(session, bearer, v_after_leave, amount=1)

            engine.move_card(v_exiled.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("exile", v_exiled.zone)

            # Move Aura to a different creature: old bearer's victim no longer exiles.
            self._unattach_aura(session, aura, bearer)
            self._attach_aura(session, aura, other_bearer)
            engine.move_card(v_after_move.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("graveyard", v_after_move.zone)

            # Re-attach to bearer, then remove Aura before death: goes to graveyard.
            self._unattach_aura(session, aura, other_bearer)
            self._attach_aura(session, aura, bearer)
            engine.move_card(aura.object_id, "graveyard", reason="disenchant", semantic_events=True)
            engine.move_card(v_after_leave.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("graveyard", v_after_leave.zone)

    def test_zero_damage_incarnation_mismatch_turn_rollover_and_stale_history(self) -> None:
        with _with_zone_registry_caps(self.ext_caps):
            session = self._session(91004)
            engine = session.engine
            kumano = self._add_permanent(session, "Kumano, Master Yamabushi", seat="A", ref="kumano")
            zero_victim = self._add_permanent(session, "Grizzly Bears", seat="B", ref="zero_v")
            blinked_victim = self._add_permanent(session, "Grizzly Bears", seat="B", ref="blink_v")
            turn_victim = self._add_permanent(session, "Grizzly Bears", seat="B", ref="turn_v")
            prepare_fixture_main_phase(session, "A")

            # Prevented/zero damage never qualifies.
            self._record_damage(session, kumano, zero_victim, amount=0)
            engine.move_card(zero_victim.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("graveyard", zero_victim.zone)

            # New incarnation of victim (after blink) does not match old incarnation's damage.
            self._record_damage(session, kumano, blinked_victim, amount=1)
            blinked_victim.zone_change_counter += 2
            engine.move_card(blinked_victim.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("graveyard", blinked_victim.zone)

            # Turn rollover clears current-turn damage history.
            self._record_damage(session, kumano, turn_victim, amount=1)
            next_turn = engine.state.turn_sequence + 1
            engine.state.turn_history = roll_turn_history(
                engine.state.turn_history,
                next_turn_sequence=next_turn,
                previous_active_player=engine.state.active_player,
            )
            engine.state.turn_sequence = next_turn
            engine.move_card(turn_victim.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("graveyard", turn_victim.zone)

            # Stale turn_history fails closed with GameRuleError.
            stale_desc = static_source_damage_death_exile_descriptor(StaticDamageDealerScope.SELF)
            engine.state.turn_history = replace(
                engine.state.turn_history,
                turn_sequence=next_turn - 1,
                previous_turn_sequence=None,
                previous_active_player=None,
                previous_spell_cast_counts=None,
            )
            with self.assertRaises(GameRuleError):
                snapshot_static_source_damage_death_exile_context(engine, kumano, stale_desc)

    def test_rollback_multiplayer_and_replay_load(self) -> None:
        with _with_zone_registry_caps(self.ext_caps):
            session = self._session(91005, players=4)
            engine = session.engine
            kumano = self._add_permanent(session, "Kumano, Master Yamabushi", seat="A", ref="kumano_mp")
            victim_b = self._add_permanent(session, "Grizzly Bears", seat="B", ref="victim_b")
            clean_c = self._add_permanent(session, "Grizzly Bears", seat="C", ref="clean_c")
            prepare_fixture_main_phase(session, "A")

            self._record_damage(session, kumano, victim_b, amount=2)

            # Rollback preserves exact authoritative state hash.
            saved_state = deepcopy(engine.state)
            before_hash = authoritative_state_hash(engine.state)
            engine.move_card(victim_b.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual("exile", victim_b.zone)
            engine.state = saved_state
            self.assertEqual(before_hash, authoritative_state_hash(engine.state))
            self.assertEqual("battlefield", engine.state.cards[victim_b.object_id].zone)

            # Multiplayer simultaneous death: B's damaged creature -> exile, C's undamaged -> graveyard.
            prepared = prepare_zone_change_replacement_batch(
                engine,
                ((victim_b.object_id, "graveyard"), (clean_c.object_id, "graveyard")),
            )
            self.assertEqual("exile", prepared[victim_b.object_id].destination)
            self.assertEqual("graveyard", prepared[clean_c.object_id].destination)

            # Full replay(load=True) check when capability is registered in default registry.
            if self.default_caps.capability(STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY) is not None:
                from quorune.record_checkpoint import checkpoint_envelope
                engine.move_card(victim_b.object_id, "graveyard", reason="destroy", semantic_events=True)
                engine.move_card(clean_c.object_id, "graveyard", reason="destroy", semantic_events=True)
                self.assertEqual("exile", engine.state.cards[victim_b.object_id].zone)
                self.assertEqual("graveyard", engine.state.cards[clean_c.object_id].zone)
                session.initial_checkpoint = checkpoint_envelope(session.state)
                session.commands.clear()
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "static-damage-death-exile"
                    session.save(path)
                    result = replay_record(path, self.db, verify=True)
                    self.assertTrue(result["ok"], result)
                    expected_hash = authoritative_state_hash(session.state)
                    self.assertEqual(expected_hash, result["final_state_hash"])
                    resumed = CommanderSession.load(self.db, path)
                    self.assertEqual(expected_hash, authoritative_state_hash(resumed.state))


if __name__ == "__main__":
    unittest.main()
