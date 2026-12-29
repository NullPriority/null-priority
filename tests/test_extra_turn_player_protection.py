"""Focused tests for neutral cast-entry extra turn plus protection from that opponent."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import ROOT, packet_without_decision_capability
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_bound_native_database
from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict
from quorune.compiler.extra_turn_player_protection_templates import (
    cast_entry_extra_turn_player_protection_template,
    extra_turn_player_protection_effect_template,
    extra_turn_player_protection_trigger_template,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    expire_next_turn_continuous_effects,
)
from quorune.damage import _protection_prevention_effects
from quorune.damage_values import DamageProposal
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.protection import (
    ProtectionSource,
    ProtectionVerdict,
    protection_verdict,
    protection_verdict_for_damage,
)
from quorune.record import authoritative_state_hash
from quorune.rules import extra_turn_player_protection as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_snapshots import recipient_snapshot, source_snapshot
from quorune.rules.entry_cast_information import (
    SOURCE_ENTRY_CAST_INFORMATION_FIELD,
    source_entry_cast_value,
)
from quorune.source_entry_cast_information import (
    CastSpellReceipt,
    EntryCastInformation,
    SOURCE_ENTRY_CAST_CAPABILITY,
    SOURCE_ENTRY_CAST_COVERAGE,
    SOURCE_ENTRY_CAST_HAND_MECHANIC,
    SOURCE_ENTRY_CAST_MECHANIC,
    source_entry_cast_condition,
)
from quorune.target_protection_engine_adapter import (
    TargetProtectionVerdict,
    target_protection_verdict_for_row,
)
from quorune.target_source import TargetingSource
from scripts.build_test_database import build_fixture_database


EXACT_BODY = (
    "target opponent takes an extra turn after this one. "
    "Until your next turn, you and planeswalkers you control gain protection from that player."
)
EXACT_BODY_WITH_REMINDER = (
    EXACT_BODY
    + " (You and planeswalkers you control can't be targeted, dealt damage, or enchanted "
    "by anything controlled by that player.)"
)


class ExtraTurnPlayerProtectionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        cards = [
            row
            for row in base["cards"]
            if row["name"] in {"Generic Bound Commander", "Generic Bound Plains"}
        ]

        def row(
            index: int,
            name: str,
            type_line: str,
            mana_cost: str,
            cmc: int,
            text: str = "",
            *,
            power: str | None = None,
            toughness: str | None = None,
            loyalty: str | None = None,
            colors: list[str] | None = None,
            keywords: list[str] | None = None,
        ) -> dict:
            item = {
                **base["cards"][0],
                "oracle_id": f"00000000-0000-4000-8000-{981000 + index:012d}",
                "name": name,
                "type_line": type_line,
                "mana_cost": mana_cost,
                "cmc": cmc,
                "oracle_text": text,
                "power": power,
                "toughness": toughness,
                "colors": list(colors or []),
                "color_identity": list(colors or []),
                "keywords": list(keywords or []),
            }
            if loyalty is not None:
                item["loyalty"] = loyalty
            return item

        cards.extend(
            [
                row(
                    1,
                    "Temporal Elemental",
                    "Creature — Elemental",
                    "{2}{U}{U}",
                    4,
                    "Flying\nWhen this creature enters, if you cast it, " + EXACT_BODY_WITH_REMINDER,
                    power="5",
                    toughness="5",
                    colors=["U"],
                    keywords=["Flying"],
                ),
                row(
                    2,
                    "Early Ally Planeswalker",
                    "Legendary Planeswalker — Ally",
                    "{2}{W}",
                    3,
                    "",
                    loyalty="4",
                    colors=["W"],
                ),
                row(
                    3,
                    "Late Ally Planeswalker",
                    "Legendary Planeswalker — Ally",
                    "{2}{W}",
                    3,
                    "",
                    loyalty="3",
                    colors=["W"],
                ),
                row(
                    4,
                    "Phased Ally Planeswalker",
                    "Legendary Planeswalker — Ally",
                    "{2}{W}",
                    3,
                    "",
                    loyalty="5",
                    colors=["W"],
                ),
                row(
                    5,
                    "Red Bolt Probe",
                    "Instant",
                    "{R}",
                    1,
                    "Red Bolt Probe deals 3 damage to any target.",
                    colors=["R"],
                ),
                row(
                    6,
                    "Attacking Beast Probe",
                    "Creature — Beast",
                    "{2}{G}",
                    3,
                    "",
                    power="4",
                    toughness="4",
                    colors=["G"],
                ),
                row(
                    7,
                    "Player Aura Probe",
                    "Enchantment — Aura",
                    "{1}{B}",
                    2,
                    "Enchant player",
                    colors=["B"],
                    keywords=["Enchant"],
                ),
                row(
                    8,
                    "Private Hand Sentinel",
                    "Artifact",
                    "{1}",
                    1,
                    "",
                ),
            ]
        )
        fixture = folder / "extra-turn-player-protection.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "extra-turn-player-protection.sqlite3"
        build_fixture_database([fixture], database)
        cls.registry = load_default_capability_registry()
        finish_bound_native_database(cls, database, deck_name="Extra turn player protection")

    def _entry_cast_context(
        self,
        card,
        *,
        caster: str | None,
        origin: str = "hand",
        targets: tuple[str, ...] = ("B",),
        currently_resolving: bool = True,
        targets_revalidated: bool = True,
    ) -> dict:
        source_id = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        receipt = (
            CastSpellReceipt(
                caster=caster,
                origin=origin,
                origin_owner=caster,
                stack_ref="S:cast",
                stack_logical_object_id=f"{card.object_id}@0",
            )
            if caster is not None
            else None
        )
        info = EntryCastInformation(source=source_id, cast=receipt)
        return {
            "event": "permanent.enter",
            "card_object_identity": card.logical_object_id,
            "source_logical_object_id": card.logical_object_id,
            "currently_resolving": currently_resolving,
            "targets_revalidated": targets_revalidated,
            "targets": list(targets),
            SOURCE_ENTRY_CAST_INFORMATION_FIELD: info.to_dict(),
        }

    def _push_trigger_item(
        self,
        game,
        card,
        *,
        controller: str = "A",
        targets: tuple[str, ...] = ("B",),
        caster: str | None = "A",
        currently_resolving: bool = True,
        targets_revalidated: bool = True,
    ):
        ref = game.engine._next_ref("S")
        item = StackItem(
            stack_id=ref,
            ref=ref,
            kind="triggered_ability",
            controller=controller,
            source_object_id=card.object_id,
            label="Extra turn and protection from opponent",
            targets=list(targets),
            context=self._entry_cast_context(
                card,
                caster=caster,
                targets=targets,
                currently_resolving=currently_resolving,
                targets_revalidated=targets_revalidated,
            ),
        )
        game.state.stack.append(item)
        return item

    def _materialized_effect(self, item, *, actor: str = "A", from_player: str = "B") -> dict:
        return {
            **owner.protection_from_player_effect(),
            "player": actor,
            "from_player": from_player,
            "source": item.ref,
            "_runtime_source": {
                "stack_ref": item.ref,
                "object_id": item.source_object_id,
                "logical_object_id": item.context["source_logical_object_id"],
                "card_ref": None,
            },
        }

    def _damage_source(self, game, card, *, controller: str):
        return source_snapshot(
            game.engine,
            card.ref,
            controller=controller,
            source_card=card,
        )

    def _make_program(self, **overrides):
        base = {
            "event": "permanent.enter.self",
            "active_zone": "battlefield",
            "event_condition": source_entry_cast_condition(),
            "effects": owner.extra_turn_player_protection_effects(),
            "target_schema": owner.opponent_target_schema(),
            "coverage": (
                "intervening_condition",
                SOURCE_ENTRY_CAST_COVERAGE,
                SOURCE_ENTRY_CAST_MECHANIC,
                "fixed-extra-turn-after-current",
                owner.MECHANIC,
                "cr-115-targets",
            ),
            "capability_dependencies": owner.DEPENDENCIES,
            "handlers": (),
            "cost_schema": None,
            "trigger_limit": None,
            "destination": None,
        }
        base.update(overrides)
        return SimpleNamespace(**base)

    def test_compiler_template_matches_exact_and_rejects_nearby_wordings(self) -> None:
        compiled = extra_turn_player_protection_effect_template(EXACT_BODY)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, owner.extra_turn_player_protection_effects())
        self.assertEqual(target_schema, owner.opponent_target_schema())
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn(SOURCE_ENTRY_CAST_MECHANIC, mechanics)
        self.assertIn("fixed-extra-turn-after-current", mechanics)
        self.assertIn("cr-115-targets", mechanics)

        # Reminder text stripped cleanly and guard wrapper matches unrestricted cast only
        self.assertEqual(extra_turn_player_protection_effect_template(EXACT_BODY_WITH_REMINDER), compiled)
        guarded = cast_entry_extra_turn_player_protection_template(EXACT_BODY_WITH_REMINDER, origin=None)
        self.assertEqual(guarded, (*compiled, source_entry_cast_condition()))
        self.assertIsNone(cast_entry_extra_turn_player_protection_template(EXACT_BODY, origin="hand"))

        # Trigger binding wrapper enforces exact event, zone, and cast condition
        valid_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
            event_condition=source_entry_cast_condition(),
        )
        self.assertEqual(extra_turn_player_protection_trigger_template(valid_binding, EXACT_BODY), compiled)
        for bad_binding in (
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter"),
                active_zone="battlefield",
                event_condition=source_entry_cast_condition(),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter.self"),
                active_zone="graveyard",
                event_condition=source_entry_cast_condition(),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter.self"),
                active_zone="battlefield",
                event_condition=None,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter.self"),
                active_zone="battlefield",
                event_condition=source_entry_cast_condition(origin="hand"),
            ),
        ):
            self.assertIsNone(extra_turn_player_protection_trigger_template(bad_binding, EXACT_BODY))

        # Nearby altered wordings must all fail closed
        for bad_text in (
            "",
            EXACT_BODY.replace("target opponent", "target player"),
            EXACT_BODY.replace("target opponent takes", "you take"),
            EXACT_BODY.replace("planeswalkers you control", "creatures you control"),
            EXACT_BODY.replace("you and planeswalkers you control", "you"),
            EXACT_BODY.replace("protection from that player", "protection from everything"),
            EXACT_BODY.replace("Until your next turn", "Until end of turn"),
            EXACT_BODY.rstrip("."),
            EXACT_BODY + " Draw a card.",
            EXACT_BODY.replace("an extra turn", "two extra turns"),
        ):
            with self.subTest(bad_text=bad_text):
                self.assertIsNone(extra_turn_player_protection_effect_template(bad_text))

        # Program and node capability validation fail closed on mutations
        self.assertEqual(
            owner.extra_turn_player_protection_runtime_dependencies(self._make_program()),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "resolve"},
            {"active_zone": "stack"},
            {"event_condition": None},
            {"event_condition": source_entry_cast_condition(origin="hand")},
            {"handlers": ({"handler_id": "activation.catalog.pinned.v1"},)},
            {"cost_schema": {"mana": "{U}"}},
            {"trigger_limit": 1},
            {"destination": "exile"},
            {"target_schema": {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}},
            {"target_schema": {"zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": True}},
            {"effects": (owner.extra_turn_effect(), {**owner.protection_from_player_effect(), "schema_version": 1.0})},
            {"effects": (owner.extra_turn_effect(), {**owner.protection_from_player_effect(), "schema_version": True})},
            {"effects": (owner.extra_turn_effect(), {**owner.protection_from_player_effect(), "include_controlled_planeswalkers": False})},
            {"effects": (owner.extra_turn_effect(),)},
            {"coverage": (SOURCE_ENTRY_CAST_MECHANIC, SOURCE_ENTRY_CAST_HAND_MECHANIC, owner.MECHANIC, "fixed-extra-turn-after-current", "cr-115-targets", "intervening_condition", SOURCE_ENTRY_CAST_COVERAGE)},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                owner.extra_turn_player_protection_runtime_dependencies(self._make_program(**mutation))

    def test_cast_entry_grants_extra_turn_and_protection_and_skips_noncast_entry(self) -> None:
        game = self.session(981001)
        creature = self.add(game.engine, "Temporal Elemental", seat="A", zone="battlefield")
        early_pw = self.add(game.engine, "Early Ally Planeswalker", seat="A", zone="battlefield")
        phased_pw = self.add(game.engine, "Phased Ally Planeswalker", seat="A", zone="battlefield")
        phased_pw.phased_out = True
        late_pw = self.add(game.engine, "Late Ally Planeswalker", seat="A", zone="hand")
        bolt_b = self.add(game.engine, "Red Bolt Probe", seat="B", zone="hand", ref="bolt-b")
        bolt_c = self.add(game.engine, "Red Bolt Probe", seat="C", zone="hand", ref="bolt-c")
        beast_b = self.add(game.engine, "Attacking Beast Probe", seat="B", zone="battlefield", ref="beast-b")
        aura_b = self.add(game.engine, "Player Aura Probe", seat="B", zone="hand", ref="aura-b")

        hash_before = authoritative_state_hash(game.state)
        trigger_item = self._push_trigger_item(game, creature, controller="A", targets=("B",), caster="A")
        effect = self._materialized_effect(trigger_item, actor="A", from_player="B")

        # Execute extra turn + protection via the neutral owner
        turn_entry = game.engine.schedule_extra_turn("B", source=trigger_item.ref)
        result = owner.apply_protection_from_player_until_next_turn(
            game.engine,
            effect,
            actor="A",
            operation=owner.PROTECTION_OPERATION,
            reason="cast-entry trigger",
        )
        hash_after = authoritative_state_hash(game.state)
        self.assertNotEqual(hash_before, hash_after)

        # Extra turn for B is queued immediately after the current turn
        self.assertEqual(game.state.extra_turns[0].player, "B")
        self.assertEqual(game.state.extra_turns[0].turn_id, turn_entry.turn_id)

        # CR 611.2c: only live non-phased-out planeswalkers at resolution are locked
        self.assertEqual(result.locked_planeswalker_refs, (early_pw.ref,))
        self.assertNotIn(phased_pw.ref, result.locked_planeswalker_refs)

        # Move late planeswalker onto battlefield after resolution — must NOT gain protection
        game.state.players["A"].zones["hand"].remove(late_pw.object_id)
        game.state.players["A"].zones["battlefield"].append(late_pw.object_id)
        late_pw.zone = "battlefield"

        # Expected typed fragment matches ProtectionSpec(PLAYER, "B", schema_version=4)
        expected_fragment = ability_fragment_to_dict(
            ProtectionSpec(ProtectionQualityKind.PLAYER, "B", schema_version=4)
        )
        self.assertEqual(owner.player_protection_from_players_fragments(game.engine, "A"), (expected_fragment,))

        # Damage from B is blocked for BOTH player A and early_pw, but NOT for late_pw
        src_b = self._damage_source(game, bolt_b, controller="B")
        src_c = self._damage_source(game, bolt_c, controller="C")
        self.assertIs(
            owner.protection_from_player_damage_verdict_for_player(game.engine, "A", src_b),
            ProtectionVerdict.BLOCKED,
        )
        self.assertIs(
            owner.protection_from_player_damage_verdict_for_player(game.engine, "A", src_c),
            ProtectionVerdict.ALLOWED,
        )
        early_data = game.engine._effective_card_data(early_pw)
        late_data = game.engine._effective_card_data(late_pw)
        self.assertIs(
            protection_verdict_for_damage(early_data, src_b),
            ProtectionVerdict.BLOCKED,
        )
        self.assertIs(
            protection_verdict_for_damage(early_data, src_c),
            ProtectionVerdict.ALLOWED,
        )
        self.assertIs(
            protection_verdict_for_damage(late_data, src_b),
            ProtectionVerdict.ALLOWED,
        )

        # Damage prevention replacement pipeline natively prevents B's damage to early_pw
        pw_recipient = recipient_snapshot(game.engine, early_pw.ref, actor="B")
        proposal_b_pw = DamageProposal(
            proposal_id="D:b-to-pw",
            source=src_b,
            recipient=pw_recipient,
            amount=3,
            combat=True,
            reason="combat damage",
        )
        prevented = _protection_prevention_effects(game.engine, (proposal_b_pw,))
        self.assertEqual(len(prevented), 1)
        proposal_c_pw = DamageProposal(
            proposal_id="D:c-to-pw",
            source=src_c,
            recipient=pw_recipient,
            amount=3,
            combat=False,
            reason="spell damage",
        )
        self.assertEqual(len(_protection_prevention_effects(game.engine, (proposal_c_pw,))), 0)

        # Targeting / enchanting by B is blocked on both A and early_pw, allowed for C
        aura_source_b = ProtectionSource.from_characteristics(game.engine._effective_card_data(aura_b))
        self.assertIs(
            owner.protection_from_player_verdict_for_player(game.engine, "A", aura_source_b, source_player="B"),
            ProtectionVerdict.BLOCKED,
        )
        self.assertIs(
            owner.protection_from_player_verdict_for_player(game.engine, "A", aura_source_b, source_player="C"),
            ProtectionVerdict.ALLOWED,
        )
        pw_row = {
            "category": "permanent",
            "zone": "battlefield",
            "ref": early_pw.ref,
            "controller": "A",
            "card": early_pw,
        }
        beast_b_data = game.engine._effective_card_data(beast_b)
        beast_b_src = ProtectionSource.from_characteristics(beast_b_data)
        bolt_c_data = game.engine._effective_card_data(bolt_c)
        bolt_c_src = ProtectionSource.from_characteristics(bolt_c_data)
        self.assertIs(
            target_protection_verdict_for_row(
                game.engine,
                row=pw_row,
                acting_controller="B",
                acting_source=TargetingSource.from_characteristics(
                    "ability", beast_b_data, controller="B", protection_source=beast_b_src
                ),
                source_ref=beast_b.ref,
            ),
            TargetProtectionVerdict.PROTECTION,
        )
        self.assertIs(
            target_protection_verdict_for_row(
                game.engine,
                row=pw_row,
                acting_controller="C",
                acting_source=TargetingSource.from_characteristics(
                    "spell", bolt_c_data, controller="C", protection_source=bolt_c_src
                ),
                source_ref=bolt_c.ref,
            ),
            TargetProtectionVerdict.ALLOWED,
        )

        # Protection does NOT stop B's creature from attacking — only damage is prevented
        self.assertEqual(beast_b.zone, "battlefield")
        self.assertEqual(early_pw.zone, "battlefield")

        # Protection persists across opponent B's turn, expires on controller A's next turn
        expire_next_turn_continuous_effects(game.state, "B")
        self.assertEqual(owner.player_protection_from_players_fragments(game.engine, "A"), (expected_fragment,))
        self.assertIs(
            protection_verdict_for_damage(game.engine._effective_card_data(early_pw), src_b),
            ProtectionVerdict.BLOCKED,
        )
        expire_next_turn_continuous_effects(game.state, "A")
        self.assertTrue(owner.expire_player_protection_from_players(game.state, "A"))
        self.assertFalse(owner.expire_player_protection_from_players(game.state, "A"))
        self.assertEqual(owner.player_protection_from_players_fragments(game.engine, "A"), ())
        self.assertIs(
            protection_verdict_for_damage(game.engine._effective_card_data(early_pw), src_b),
            ProtectionVerdict.ALLOWED,
        )

        # Negative: blinked / non-cast entry has source_entry_cast_value == False and is rejected with rollback
        blink_item = self._push_trigger_item(game, creature, controller="A", targets=("B",), caster=None)
        hash_before_blink = authoritative_state_hash(game.state)
        self.assertFalse(
            source_entry_cast_value(
                game.engine,
                blink_item.context,
                controller="A",
                source=ContinuousObjectIdentity(creature.object_id, creature.logical_object_id),
            )
        )
        blink_effect = self._materialized_effect(blink_item, actor="A", from_player="B")
        with self.assertRaises(GameRuleError):
            owner.apply_protection_from_player_until_next_turn(
                game.engine,
                blink_effect,
                actor="A",
                operation=owner.PROTECTION_OPERATION,
                reason="blinked entry",
            )
        self.assertEqual(authoritative_state_hash(game.state), hash_before_blink)

    def test_multiplayer_overlapping_grants_privacy_and_replay_roundtrip(self) -> None:
        game = self.session(981002)
        creature = self.add(game.engine, "Temporal Elemental", seat="A", zone="battlefield")
        pw = self.add(game.engine, "Early Ally Planeswalker", seat="A", zone="battlefield")
        secret_hand = self.add(game.engine, "Private Hand Sentinel", seat="A", zone="hand", ref="sentinel-a-hand")
        bolt_b = self.add(game.engine, "Red Bolt Probe", seat="B", zone="hand", ref="bolt-b-mp")
        bolt_c = self.add(game.engine, "Red Bolt Probe", seat="C", zone="hand", ref="bolt-c-mp")
        bolt_d = self.add(game.engine, "Red Bolt Probe", seat="D", zone="hand", ref="bolt-d-mp")

        # Two sequential grants: A protected from B and C, still vulnerable to D
        src_ref_1 = ResolutionEffectSource(
            stack_ref="S:mp-1",
            object_id=creature.object_id,
            logical_object_id=creature.logical_object_id,
        )
        src_ref_2 = ResolutionEffectSource(
            stack_ref="S:mp-2",
            object_id=creature.object_id,
            logical_object_id=creature.logical_object_id,
        )
        res_b = owner.apply_extra_turn_and_player_protection(
            game.engine, actor="A", target_opponent="B", source=src_ref_1, reason="grant-b"
        )
        res_c = owner.apply_extra_turn_and_player_protection(
            game.engine, actor="A", target_opponent="C", source=src_ref_2, reason="grant-c"
        )
        self.assertLess(res_b.protection.timestamp, res_c.protection.timestamp)
        self.assertEqual([t.player for t in game.state.extra_turns[:2]], ["C", "B"])

        # B and C blocked, D allowed
        self.assertIs(
            owner.protection_from_player_damage_verdict_for_player(
                game.engine, "A", self._damage_source(game, bolt_b, controller="B")
            ),
            ProtectionVerdict.BLOCKED,
        )
        self.assertIs(
            owner.protection_from_player_damage_verdict_for_player(
                game.engine, "A", self._damage_source(game, bolt_c, controller="C")
            ),
            ProtectionVerdict.BLOCKED,
        )
        self.assertIs(
            owner.protection_from_player_damage_verdict_for_player(
                game.engine, "A", self._damage_source(game, bolt_d, controller="D")
            ),
            ProtectionVerdict.ALLOWED,
        )
        pw_data = game.engine._effective_card_data(pw)
        self.assertIs(
            protection_verdict(pw_data, ProtectionSource.from_characteristics(game.engine._effective_card_data(bolt_b)), source_player="B"),
            ProtectionVerdict.BLOCKED,
        )
        self.assertIs(
            protection_verdict(pw_data, ProtectionSource.from_characteristics(game.engine._effective_card_data(bolt_c)), source_player="C"),
            ProtectionVerdict.BLOCKED,
        )
        self.assertIs(
            protection_verdict(pw_data, ProtectionSource.from_characteristics(game.engine._effective_card_data(bolt_d)), source_player="D"),
            ProtectionVerdict.ALLOWED,
        )

        # Privacy: public log, opponent packet, and spectator packet do not leak A's private hand sentinel
        prot_logs = [e for e in game.state.events if e.code == "player.protection"]
        self.assertGreaterEqual(len(prot_logs), 2)
        for event in prot_logs:
            self.assertNotIn(secret_hand.printed_name, json.dumps(event.details, sort_keys=True))
            self.assertNotIn(secret_hand.ref, json.dumps(event.details, sort_keys=True))
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(
                packet_without_decision_capability(game.packet(principal, full=True)),
                sort_keys=True,
            )
            self.assertNotIn(secret_hand.printed_name, packet_text)
            self.assertNotIn(secret_hand.ref, packet_text)

        # Rollback / replay determinism: authoritative_state_hash roundtrips via replay(load=True)
        expected_hash = authoritative_state_hash(game.state)
        self.checkpoint(game)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_validation_mutations_and_departed_turn_expiry(self) -> None:
        game = self.session(981003)
        creature = self.add(game.engine, "Temporal Elemental", seat="A", zone="battlefield")
        pw = self.add(game.engine, "Early Ally Planeswalker", seat="A", zone="battlefield")

        # Non-opponent (self) rejected
        with self.assertRaises(GameRuleError):
            owner.apply_extra_turn_and_player_protection(
                game.engine,
                actor="A",
                target_opponent="A",
                source=ResolutionEffectSource(
                    stack_ref="S:self",
                    object_id=creature.object_id,
                    logical_object_id=creature.logical_object_id,
                ),
            )

        # Resolution validator rejects unrevalidated / mismatched / non-resolving frames
        bad_not_resolving = self._push_trigger_item(
            game, creature, controller="A", targets=("B",), caster="A", currently_resolving=False
        )
        with self.assertRaises(ValueError):
            owner.validate_resolving_extra_turn_player_protection(
                game.engine, self._materialized_effect(bad_not_resolving), actor="A"
            )
        bad_unrevalidated = self._push_trigger_item(
            game, creature, controller="A", targets=("B",), caster="A", targets_revalidated=False
        )
        with self.assertRaises(ValueError):
            owner.validate_resolving_extra_turn_player_protection(
                game.engine, self._materialized_effect(bad_unrevalidated), actor="A"
            )
        bad_target_mismatch = self._push_trigger_item(
            game, creature, controller="A", targets=("C",), caster="A"
        )
        with self.assertRaises(ValueError):
            owner.validate_resolving_extra_turn_player_protection(
                game.engine, self._materialized_effect(bad_target_mismatch, from_player="B"), actor="A"
            )

        # Malformed stats fail closed
        for bad_stats in (
            {owner.PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY: ["B"]},
            {owner.PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY: {"": 1}},
            {owner.PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY: {"B": True}},
            {owner.PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY: {"B": -1}},
        ):
            game.state.players["A"].stats = dict(bad_stats)
            with self.subTest(bad_stats=bad_stats), self.assertRaises(ValueError):
                owner.player_protection_from_players_entries(game.engine, "A")
        game.state.players["A"].stats.pop(owner.PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY, None)

        # Departed-turn expiry (CR 800.4m) clears continuous effect on planeswalker
        owner.grant_protection_from_player_until_next_turn(
            game.engine,
            actor="A",
            from_player="B",
            source=ResolutionEffectSource(
                stack_ref="S:dep",
                object_id=creature.object_id,
                logical_object_id=creature.logical_object_id,
            ),
        )
        self.assertTrue(game.state.continuous_effects)
        expire_next_turn_continuous_effects(game.state, "A", departed_turn=True)
        owner.expire_player_protection_from_players(game.state, "A")
        self.assertFalse(game.state.continuous_effects)
        self.assertEqual(owner.player_protection_from_players_fragments(game.engine, "A"), ())
        self.assertEqual(pw.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
