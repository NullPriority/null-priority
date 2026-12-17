"""Live ownership, paired exile, actual melded entry and physical departure."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.composition_characteristics import copiable_source_trigger_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.meld_model import MeldPairSpec, meld_pair_effects
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.meld_pair_shapes import DEPENDENCIES
from scripts.build_test_database import build_fixture_database


SOURCE = "Hanweir Battlements"
PARTNER = "Hanweir Garrison"
RESULT = "Hanweir, the Writhing Township"


class MeldDeclarationTests(unittest.TestCase):
    def test_all_printed_pairs_match_the_independent_rule_index(self):
        import hashlib
        from quorune.meld_model import _MELD_PAIRS

        index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf8"))
        self.assertEqual("524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                         index["source_sha256"])
        records = [r for r in index["rules"] if r["parent_rule_id"] == "713.2"]
        self.assertEqual(["713.2" + s for s in "abcdefg"], [r["rule_id"] for r in records])
        for record, ((left, right), result) in zip(records, _MELD_PAIRS, strict=True):
            with self.subTest(rule=record["rule_id"]):
                # Compare the complete declaration, including names containing "and".
                body = f"{left} and {right} meld to form {result}."
                self.assertEqual(record["text_sha256"], hashlib.sha256(body.encode()).hexdigest())
                for first, second in ((left, right), (right, left)):
                    pair = MeldPairSpec.from_names(first, second, result)
                    self.assertEqual(MeldPairSpec(first, second, result), pair)
                    self.assertEqual(pair, MeldPairSpec.from_dict(pair.to_dict()))
                    self.assertIsNone(MeldPairSpec.from_names(first, first, result))
                    for fronts, other in _MELD_PAIRS:
                        if other != result:
                            self.assertIsNone(MeldPairSpec.from_names(first, second, other))
                            for unrelated in fronts:
                                self.assertIsNone(MeldPairSpec.from_names(first, unrelated, result))


class MeldPairTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "hanweir-meld.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        from scripts.compact_ci_dependencies import read_card_fixture

        removal = {"schema_version": 1, "cards": [], "rulings": []}
        for filename, names in (
            ("state-qualified-zone-cards.json", {"Murder"}),
            ("apnap-composed-departures-cards.json", {"Rest in Peace", "Leyline of the Void"}),
            ("manifest-cards.json", {"Soul Summons"}),
            ("linked-return-entry-type-counters-cards.json", {"Otherworldly Journey", "Semester's End"}),
            ("activated-self-transform-cards.json", {
                "Bonded Herdbeast // Plated Kilnbeast", "Monica Rambeau // Photon, Living Light",
            }),
        ):
            payload = read_card_fixture(fixtures / filename)
            selected = [row for row in payload["cards"] if row["name"] in names]
            if {row["name"] for row in selected} != names:
                raise ValueError(f"Missing physical meld controls in {filename}")
            removal["cards"].extend(selected)
            ids = {row["oracle_id"] for row in selected}
            removal["rulings"].extend(row for row in payload.get("rulings", []) if row["oracle_id"] in ids)
        support = Path(cls.temporary.name) / "meld-removal-cards.json"
        support.write_text(json.dumps(removal), encoding="utf-8")
        build_fixture_database([fixtures / "hanweir-meld-cards.json",
                                fixtures / "next-personal-turn-protection-cards.json", support], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Hanweir physical meld", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def start(self, game, *cards):
        game.state.config.semantic_policy = "trusted_only"
        for card in cards:
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "R": 3})
        self.checkpoint(game)

    def offers(self, game, source):
        self.priority(game, "A")
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return {row["id"]: row for row in legal if row["id"].startswith(f"activate:{source.ref}:")}

    def activate_meld(self, game, source):
        offers = self.offers(game, source)
        action, = (row for name, row in offers.items() if name.endswith(":ab3"))
        accepted = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)

    def test_exact_pair_retains_colorless_mana_haste_and_requires_original_complete_grammar(self):
        card = self.db.lookup(SOURCE, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        mana, haste, meld = ir.faces[0].nodes
        self.assertEqual("activated-mana-fixed-output-v1", mana.template_id)
        self.assertEqual("fixed-target-characteristics-until-end-of-turn-v1", haste.template_id)
        self.assertIsNotNone(haste.target_schema)
        self.assertIsNone(meld.target_schema)
        self.assertTrue(meld.cost["tap_source"])
        self.assertEqual(meld_pair_effects(MeldPairSpec(SOURCE, PARTNER, RESULT)), tuple(meld.effects))
        self.assertTrue(set(DEPENDENCIES) <= set(meld.capability_dependencies))
        for old, new in (("both own and control", "control"), (PARTNER, "Grizzly Bears"), (RESULT, "Brisela, Voice of Nightmares")):
            with self.subTest(new=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review",
                ).status)
        for name in (PARTNER, RESULT):
            linked = self.db.lookup(name, fuzzy=False)
            self.assertEqual("exact", compile_oracle_card(linked, capability_registry=self.registry,
                                                         capability_profile="commander_review").status)

    def _resolved_pair(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, SOURCE)
        partner = self.add(game.engine, PARTNER)
        murder = self.add(game.engine, "Murder", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.start(game, source, partner, murder)
        self.assertEqual({"ab1", "ab2", "ab3"}, {key.rsplit(":", 1)[-1] for key in self.offers(game, source)})
        original = (source.logical_object_id, partner.logical_object_id)
        self.activate_meld(game, source)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual("battlefield", game.state.cards[partner.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        return game, source, partner, murder, original

    def _resolve_down(self, game, card, *, incarnation=None):
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.effect_runtime.face_up import apply_targeted_face_up
        from quorune.face_up_effect_model import source_face_down_instruction

        source = ResolutionEffectSource(
            "status-instruction", card.object_id, incarnation or card.logical_object_id, card.ref,
        )
        effect = {**source_face_down_instruction(), "card": card.ref, "_runtime_source": source.to_dict()}
        return apply_targeted_face_up(game.engine, effect, actor=card.controller,
                                      operation=effect["op"], reason="physical status")

    def _assert_unchanged_face(self, game, card):
        from copy import deepcopy

        before = authoritative_state_hash(game.state)
        values = deepcopy(game.engine._copyable_characteristics(card))
        data = deepcopy(game.engine._effective_card_data(card))
        self.assertEqual(card.ref, self._resolve_down(game, card))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(card.face_down)
        self.assertEqual(values, game.engine._copyable_characteristics(card))
        self.assertEqual(data, game.engine._effective_card_data(card))

    def test_status_uses_both_meld_fronts_and_physical_dfc_under_copy_history(self):
        from quorune.entry_results import begin_face_status_copy
        from quorune.replacement.face_status_copy import COPY_HISTORY_FIELD

        game = self.session(713_701)
        ordinary = "Isamaru, Hound of Konda"
        body = self.add(game.engine, ordinary, seat="B", ref="ordinary")
        printed = game.engine._copyable_characteristics(body)
        front = None
        for name in (SOURCE, PARTNER, "Bonded Herdbeast // Plated Kilnbeast",
                     "Monica Rambeau // Photon, Living Light"):
            with self.subTest(name=name):
                physical = self.add(game.engine, name)
                self._assert_unchanged_face(game, physical)
                if name == PARTNER:
                    front = game.engine._copyable_characteristics(physical)
                begin_face_status_copy(physical, printed)
                self.assertIn(COPY_HISTORY_FIELD, physical.annotations)
                self.assertEqual(ordinary, game.engine._copyable_characteristics(physical)["name"])
                self._assert_unchanged_face(game, physical)

        self.assertIsNotNone(front)
        begin_face_status_copy(body, front)
        self.assertEqual(PARTNER, game.engine._effective_card_data(body)["name"])
        old_timestamp = body.zone_timestamp
        old_hash = authoritative_state_hash(game.state)
        self.assertIsNone(self._resolve_down(game, body, incarnation="stale"))
        self.assertEqual(old_hash, authoritative_state_hash(game.state))
        self.assertEqual(body.ref, self._resolve_down(game, body))
        self.assertTrue(body.face_down)
        self.assertGreater(body.zone_timestamp, old_timestamp)
        self.assertNotIn(COPY_HISTORY_FIELD, body.annotations)
        self.assertEqual("", game.engine._copyable_characteristics(body)["name"])
        self.assertEqual("permanent.turn_face_down", game.state.events[-1].code)

    def test_meld_retains_its_pair_while_copying_an_ordinary_creature(self):
        from quorune.entry_results import expire_copy_scope, record_temporary_copy
        from quorune.replacement.face_status_copy import COPY_HISTORY_FIELD, CopyExpiry, current_copy_history
        from quorune.rules.temporary_self_copy import TemporaryPermanentCopySet

        game, source, partner, _, original = self._resolved_pair(713_702)
        combined = game.state.cards[source.object_id]
        self._assert_unchanged_face(game, combined)
        body = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="model")
        front = self.add(game.engine, PARTNER, seat="C", ref="front-control")
        # Use a normal physical card for the untracked recipient.
        other = self.add(game.engine, "Isamaru, Hound of Konda", seat="D", ref="plain-control")
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(ValueError, "effect timestamp"):
            record_temporary_copy(combined, game.engine._copyable_characteristics(body))
        self.assertEqual(before, authoritative_state_hash(game.state))
        stamp = game.state.timestamp_sequence
        scope = TemporaryPermanentCopySet.ALL_OTHER_CREATURES_NONLEGENDARY
        game.engine.apply_effect({**scope.to_effect(), "target": body.ref}, actor="B")
        self.assertEqual(stamp + 1, game.state.timestamp_sequence)
        self.assertEqual(stamp + 1, current_copy_history(combined).effective.timestamp)
        for control in (front, other):
            self.assertNotIn(COPY_HISTORY_FIELD, control.annotations)
            self.assertIn("copy_overrides_previous", control.annotations["until_end_of_turn"])
        self.assertEqual(body.printed_name, game.engine._effective_card_data(combined)["name"])
        before = authoritative_state_hash(game.state)
        self.assertIsNone(self._resolve_down(game, combined, incarnation=original[0]))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._assert_unchanged_face(game, combined)
        self.assertEqual((source.object_id, partner.object_id),
                         combined.permanent_composition.melded_face.component_ids)
        expire_copy_scope(combined, CopyExpiry.END_OF_TURN)
        self.assertNotIn(COPY_HISTORY_FIELD, combined.annotations)
        self.assertEqual(RESULT, game.engine._effective_card_data(combined)["name"])
        self._assert_unchanged_face(game, combined)
        # The single-recipient path rejoins the same timestamp owner.
        game.engine.apply_effect({"op": "copy_until_end_of_turn", "source": combined.ref,
                                  "target": body.ref}, actor="A")
        self.assertEqual(stamp + 2, current_copy_history(combined).effective.timestamp)
        self._assert_unchanged_face(game, combined)

    def test_meld_front_manifest_is_anonymous_through_paid_resolution_and_replay(self):
        from quorune.entry_copy import COPIABLE_ORACLE_FIELD
        from quorune.face_down_copy import ANONYMOUS_FACE_DOWN_SOURCE
        from quorune.manifest import is_manifested

        for name in (SOURCE, PARTNER):
            with self.subTest(name=name):
                game = self.session(713_703)
                game.state.config.semantic_policy = "trusted_only"
                spell = self.add(game.engine, "Soul Summons", zone="hand")
                hidden = self.add(game.engine, name, zone="library", ref="opaque-top")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 1, "W": 1})
                self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][-1])
                self.checkpoint(game)
                self.cast_for(game, "A", spell)
                self.assertIsNone(self.resolve(game))
                for current in (game, self.replay(game, load=True)):
                    card = current.state.cards[hidden.object_id]
                    self.assertTrue(is_manifested(card))
                    values = current.engine._copyable_characteristics(card)
                    self.assertEqual(("", "Creature", 0, 2, 2), (
                        values["name"], values["type_line"], values["mana_value"],
                        int(values["power"]), int(values["toughness"]),
                    ))
                    self.assertEqual(ANONYMOUS_FACE_DOWN_SOURCE, values[COPIABLE_ORACLE_FIELD])
                    self.assertEqual([], values["activated_abilities"])
                    self.assertFalse(values["keywords"])
                    for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                        packet = current.packet(principal, full=True)
                        row, = (row for row in packet["state"]["players"]["A"]["bf"] if row["id"] == card.ref)
                        self.assertEqual(1, row["fd"])
                        if principal == "pilot:A":
                            self.assertEqual(name, row["n"])
                        else:
                            self.assertEqual("?", row["n"])
                            self.assertNotIn("cid", row)
                            for private in (name, RESULT, card.oracle_id[:8]):
                                self.assertNotIn(private, str(packet))
                    before = authoritative_state_hash(current.state)
                    result = current.act("pilot:C", {"action_id": f"turn-face-up:{card.ref}:manifest"})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(current.state))

    def test_only_the_original_pair_can_supply_a_combined_face(self):
        from quorune.errors import GameRuleError
        from quorune.meld_entry import commit_meld_entry, prepare_meld_entry
        from quorune.meld_resolution import _find_original_meld_pair
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(713_104)
        engine = game.engine
        a = self.add(engine, SOURCE, zone="exile")
        b = self.add(engine, PARTNER, zone="exile")
        spec = MeldPairSpec(SOURCE, PARTNER, RESULT)
        journal = [{"object_id": c.object_id, "logical_object_id": c.logical_object_id} for c in (a, b)]

        def lookup(rows):
            return _find_original_meld_pair(engine, rows, "A", spec)

        before = authoritative_state_hash(game.state)
        self.assertEqual((a, b), lookup(journal))
        self.assertEqual((), lookup(journal[::-1]))
        for invalid in (journal[:1], journal * 2, [journal[0]] * 2, [journal[0], {}]):
            with self.assertRaises(GameRuleError):
                lookup(invalid)
        entry = prepare_meld_entry(engine, a, b, self.db.lookup(RESULT, fuzzy=False), actor="A")
        self.assertEqual(before, authoritative_state_hash(game.state))
        engine.move_card(b.object_id, "hand", log=False)
        self.assertEqual((), lookup(journal))
        engine.move_card(b.object_id, "exile", log=False)
        before = authoritative_state_hash(game.state)
        self.assertNotEqual(journal[1]["logical_object_id"], game.state.cards[b.object_id].logical_object_id)
        self.assertEqual((), lookup(journal))
        with self.assertRaises(GameRuleError):
            commit_meld_entry(ZoneTransitionOwner(engine), entry, reason="expired pair")
        self.assertEqual(before, authoritative_state_hash(game.state))
        for card in (a, b):
            current = game.state.cards[card.object_id]
            self.assertEqual("exile", current.zone)
            self.assertIsNone(current.permanent_composition)
            self.assertEqual(card.printed_name, engine._effective_card_data(current)["name"])

    def test_journey_tracks_both_meld_cards_and_ignores_a_reexiled_half(self):
        for stale in (False, True):
            with self.subTest(stale=stale):
                game, source, partner, _, _ = self._resolved_pair(713_803)
                spell = self.add(game.engine, "Otherworldly Journey", zone="hand")
                self.assert_closed(game, spell)
                game.state.players["A"].mana_pool.update({"C": 1, "W": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", spell, [source.ref])
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "cards": [partner.ref, source.ref]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertFalse(game.act("pilot:A", {**command, "cards": [partner.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                for original, expected, mv in ((source, SOURCE, 0), (partner, PARTNER, 3)):
                    card = game.state.cards[original.object_id]
                    self.assertEqual("exile", card.zone)
                    self.assertIsNone(card.permanent_composition)
                    data = game.engine._effective_card_data(card)
                    self.assertEqual((expected, mv), (data["name"], data["mana_value"]))
                    self.assertNotIn("Eldrazi", data["type_line"])
                if stale:
                    old = game.state.cards[partner.object_id].logical_object_id
                    game.engine.move_card(partner.object_id, "hand", log=False)
                    game.engine.move_card(partner.object_id, "exile", log=False)
                    self.assertNotEqual(old, game.state.cards[partner.object_id].logical_object_id)
                    # The two direct transitions begin a distinct replay checkpoint.
                    self.checkpoint(game)
                self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
                self.assertEqual(1, len(game.state.stack))
                self.assertIsNone(self.resolve(game))
                for original in (source, partner):
                    card = game.state.cards[original.object_id]
                    returns = original is source or not stale
                    self.assertEqual("battlefield" if returns else "exile", card.zone)
                    self.assertEqual(int(returns), card.counters.get("+1/+1", 0))
                    self.assertIsNone(card.permanent_composition)
                self.replay(game, load=True)

    def test_outside_and_nonbattlefield_fronts_never_supply_combined_values(self):
        game = self.session(713_505)
        for zone in ("outside", "library", "hand", "command", "graveyard", "exile"):
            for name, mv, kind in ((SOURCE, 0, "Land"), (PARTNER, 3, "Creature — Human Soldier")):
                with self.subTest(zone=zone, name=name):
                    card = self.add(game.engine, name, zone=zone, ref=f"front-{zone}-{mv}")
                    before = authoritative_state_hash(game.state)
                    for read in (game.engine._effective_card_data, game.engine._copyable_characteristics):
                        data = read(card)
                        self.assertEqual((name, mv, kind), (data["name"], data["mana_value"], data["type_line"]))
                        self.assertNotIn("trample", {k.casefold() for k in data["keywords"]})
                    self.assertEqual(before, authoritative_state_hash(game.state))

    def test_garrison_spell_and_entering_front_keep_their_own_values(self):
        game = self.session(713_506)
        card = self.add(game.engine, PARTNER, zone="hand")
        self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", card)
        for zone in ("stack", "battlefield"):
            if zone == "battlefield":
                self.assertIsNone(self.resolve(game))
            current = game.state.cards[card.object_id]
            self.assertEqual(zone, current.zone)
            data = game.engine._effective_card_data(current)
            self.assertEqual((PARTNER, 2, 3, 3), (
                data["name"], int(data["power"]), int(data["toughness"]), data["mana_value"],
            ))
            self.assertIsNone(current.permanent_composition)
            game = self.replay(game, load=True)

    def test_commander_zone_stack_and_control_are_distinct_during_paid_cast_and_theft(self):
        from quorune.commander import current_commander_objects

        game = self.session(903_304)
        leader, = current_commander_objects(game.state, "A")
        self.assertEqual("command", leader.zone)
        self.assertFalse(game.engine._controls_commander("A"))
        self.prepare(game, mana={"W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", leader)
        spell, = current_commander_objects(game.state, "A")
        self.assertEqual(("stack", leader.object_id), (spell.zone, spell.object_id))
        self.assertEqual(spell.object_id, game.state.stack[-1].card_object_id)
        self.assertFalse(game.engine._controls_commander("A"))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.assertTrue(game.engine._controls_commander("A"))
        game.engine.change_control(leader.object_id, "B")
        self.assertFalse(game.engine._controls_commander("A"))
        self.assertTrue(game.engine._controls_commander("B"))
        stolen, = current_commander_objects(game.state, "A")
        self.assertEqual((leader.object_id, "battlefield", "B"), (stolen.object_id, stolen.zone, stolen.controller))
        self.assertNotIn(stolen, current_commander_objects(game.state, "B"))
        stolen.counters["+1/+1"] = 2
        self.assertEqual(4, int(game.engine._effective_card_data(stolen)["power"]))

    def test_optional_target_is_one_meld_then_delayed_return_uses_both_front_types(self):
        for selected in (False, True):
            with self.subTest(selected=selected):
                game, source, partner, _, _ = self._resolved_pair(713_804)
                spell = self.add(game.engine, "Semester's End", zone="hand")
                self.assert_closed(game, spell)
                game.state.players["A"].mana_pool.update({"C": 3, "W": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", spell, [source.ref] if selected else [])
                pending = self.resolve(game)
                if not selected:
                    self.assertIsNone(pending)
                    self.assertIsNotNone(game.state.cards[source.object_id].permanent_composition)
                    self.assertNotIn(partner.object_id, game.state.cards)
                    self.replay(game, load=True)
                    continue
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                choice = {"action_id": "choose", "cards": [source.ref, partner.ref]}
                accepted = game.act("pilot:A", choice)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(game))
                for card in (source, partner):
                    self.assertEqual("exile", game.state.cards[card.object_id].zone)
                game = self.replay(game, load=True)
                self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
                self.assertEqual(1, len(game.state.stack))
                self.assertIsNone(self.resolve(game))
                for original, count in ((source, 0), (partner, 1)):
                    card = game.state.cards[original.object_id]
                    self.assertEqual("battlefield", card.zone)
                    self.assertEqual(count, card.counters.get("+1/+1", 0))
                    self.assertIsNone(card.permanent_composition)
                self.replay(game, load=True)

    def test_missing_physical_record_cannot_default_to_single_faced(self):
        from unittest.mock import patch
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(713_707)
        card = self.add(game.engine, PARTNER)
        before = authoritative_state_hash(game.state)
        with patch.object(game.engine.card_db, "by_oracle_id", side_effect=KeyError(card.oracle_id)):
            with self.assertRaisesRegex(GameRuleError, "Physical face definition"):
                ZoneTransitionOwner(game.engine).turn_face_down(card)
        self.assertFalse(card.face_down)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_stale_meld_replacement_rejected_before_any_physical_arrival(self):
        from quorune.composition_departure_batch import prepare_composition_departure_batch
        from quorune.composition_departure_commit import commit_prepared_composition_departures
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source, partner, _, _ = self._resolved_pair(71205016)
        owner = ZoneTransitionOwner(game.engine)
        batch = prepare_composition_departure_batch(
            owner, ((source.object_id, "graveyard"),), actor="B", reason="stale group",
        )
        orders = ((source.ref, partner.ref),)
        self.assertGreater(game.state.revision, 0)
        group, = batch.groups
        prior = replace(group.plan.prepared_replacement, state_revision=game.state.revision - 1)
        stale = replace(group, plan=replace(group.plan, prepared_replacement=prior))
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "replacement is stale"):
            commit_prepared_composition_departures(owner, replace(batch, groups=(stale,), orders=orders))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn(partner.object_id, game.state.cards)
        self.assertIsNotNone(game.state.cards[source.object_id].permanent_composition)

    def test_one_competing_replacement_redirects_the_entire_meld_before_exile_order(self):
        for index in (0, 1):
            with self.subTest(index=index):
                game, source, partner, murder, _ = self._resolved_pair(71205015)
                for name in ("Rest in Peace", "Leyline of the Void"):
                    self.assert_closed(game, self.add(game.engine, name, seat="B"))
                self.checkpoint(game)
                self.cast_for(game, "B", murder, [source.ref])
                pending = self.resolve(game)
                self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
                game = self.replay(game, load=True)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len(options))
                command = {"action_id": "choose", "replacement": options[index]["id"]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                chosen = game.act("pilot:A", command)
                self.assertTrue(chosen.ok, chosen.summary)
                pending = game.state.pending_decision
                self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
                self.assertIsNotNone(game.state.cards[source.object_id].permanent_composition)
                self.assertNotIn(partner.object_id, game.state.cards)
                game = self.replay(game, load=True)
                order = {"action_id": "choose", "cards": [partner.ref, source.ref]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", order).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                chosen = game.act("pilot:B", order)
                self.assertTrue(chosen.ok, chosen.summary)
                first, second = (game.state.cards[card.object_id] for card in (partner, source))
                self.assertEqual(("exile", "exile"), (first.zone, second.zone))
                self.assertLess(first.zone_timestamp, second.zone_timestamp)
                self.replay(game, load=True)

    def test_meld_exiler_controls_both_timestamps_and_only_original_exiles_return(self):
        from quorune.errors import GameRuleError
        from quorune.linked_exile_return import return_linked_exiled_objects
        from quorune.linked_exile_return_model import LinkedExileReturnSpec
        from quorune.zone_transitions import ZoneTransitionOwner

        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                game, source, partner, _, _ = self._resolved_pair(71205012)
                owner = ZoneTransitionOwner(game.engine)
                ids = (source.object_id, partner.object_id)
                order = ids[::-1] if reverse else ids

                def exile(chooser):
                    return owner.depart_composition(
                        source.object_id, "exile", physical_order=order, chooser=chooser,
                        actor="C", reason="one exiling instruction",
                    )

                before = authoritative_state_hash(game.state)
                for invalid in (None, "A", "B"):
                    with self.assertRaises(GameRuleError):
                        exile(invalid)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                moved = exile("C")
                self.assertEqual(order, tuple(card.object_id for card in moved))
                self.assertLess(moved[0].zone_timestamp, moved[1].zone_timestamp)
                self.assertEqual({"exile"}, {card.zone for card in moved})
                objects = [{"object_id": card.object_id, "ref": card.ref,
                            "logical_object_id": card.logical_object_id} for card in moved]
                if reverse:
                    game.engine.move_card(order[0], "hand", log=False)
                    game.engine.move_card(order[0], "exile", log=False)
                    self.assertNotEqual(objects[0]["logical_object_id"], game.state.cards[order[0]].logical_object_id)
                # Exercise the linked resolver boundary, including the delayed instruction's counter rider.
                spec = LinkedExileReturnSpec(timing="next_end_step", entry_counters=(("+1/+1", 1),))
                effect = {"op": "return_linked_exiled_objects", "objects": objects, "spec": spec.to_dict()}
                returned = return_linked_exiled_objects(
                    game.engine, effect, actor="C", operation=effect["op"], reason="one return instruction",
                )
                expected = order[1:] if reverse else order
                self.assertCountEqual([game.state.cards[oid].ref for oid in expected], returned)
                for oid in ids:
                    card = game.state.cards[oid]
                    self.assertEqual("battlefield" if oid in expected else "exile", card.zone)
                    self.assertEqual(int(oid in expected), card.counters.get("+1/+1", 0))

    def test_meld_owner_controls_bottom_order_and_observers_cannot_see_it(self):
        from quorune.composition_order_model import CompositionOrderChoiceRequired, CompositionOrderRequest
        from quorune.composition_ordering import (
            composition_resolution_actor, resolve_composition_departure, selected_composition_order,
        )
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source, partner, _, _ = self._resolved_pair(71205013)
        game.engine.change_control(source.object_id, "B")
        owner = ZoneTransitionOwner(game.engine)
        library = game.state.players["A"].zones["library"]
        previous = list(library)
        refs = (partner.ref, source.ref)

        def move(destination):
            return resolve_composition_departure(
                owner, source.object_id, destination, reason="put on bottom", position="bottom" if destination == "library" else "top",
            )

        before = authoritative_state_hash(game.state)
        with composition_resolution_actor("C"):
            with self.assertRaises(CompositionOrderChoiceRequired) as pending:
                move("library")
            request = CompositionOrderRequest.from_dict(pending.exception.request.to_dict())
            self.assertEqual("A", request.chooser)
            with self.assertRaises(ValueError):
                replace(request, chooser="B")
            with selected_composition_order(request, refs):
                with self.assertRaises(GameRuleError):
                    move("hand")
                self.assertEqual(before, authoritative_state_hash(game.state))
                move("library")
        self.assertEqual([partner.object_id, source.object_id, *previous], game.state.players["A"].zones["library"])
        for seat in ("B", "C", "D"):
            view = game.packet("pilot:" + seat, full=True)["state"]
            for ref in refs:
                self.assertNotIn(ref, str(view))
        event = next(event for event in reversed(game.state.events) if event.code == "composition.departure")
        self.assertFalse({"order", "objects"}.intersection(event.details))

    def test_meld_and_ordinary_departure_distinguish_two_permanents_from_three_cards(self):
        from quorune.composition_departure_batch import prepare_composition_departure_batch
        from quorune.composition_departure_commit import commit_prepared_composition_departures
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source, partner, _, _ = self._resolved_pair(71205014)
        ordinary = self.add(game.engine, "Plains", ref="other-land")
        owner = ZoneTransitionOwner(game.engine)
        history = game.state.turn_history
        history.arrival_history_version = history.graveyard_type_history_version = history.departure_history_version = 1
        start = len(history.events)
        batch = prepare_composition_departure_batch(
            owner, ((source.object_id, "graveyard"), (ordinary.object_id, "graveyard")),
            actor="C", reason="simultaneous departure",
        )
        order = (partner.ref, ordinary.ref, source.ref)
        moved = commit_prepared_composition_departures(owner, batch.with_orders((order,)))
        self.assertEqual(order, tuple(card.ref for card in moved))
        kinds = [event.kind for event in game.state.turn_history.events[start:]]
        self.assertEqual(1, kinds.count("creature_died"))
        self.assertEqual(2, kinds.count("permanent_left"))
        self.assertEqual(3, kinds.count("card_arrived_graveyard"))


    def test_temporary_set_copies_combined_face_without_meld_identity(self):
        from quorune.rules.temporary_self_copy import TemporaryPermanentCopySet
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source, _, _, _ = self._resolved_pair(7070802)
        engine = game.engine
        combined = game.state.cards[source.object_id]
        body = self.add(engine, "Isamaru, Hound of Konda", seat="B", ref="recipient")
        scope = TemporaryPermanentCopySet.ALL_OTHER_CREATURES_NONLEGENDARY
        effect = {**scope.to_effect(), "target": combined.ref}
        engine.apply_effect(effect, actor="A")
        values = body.annotations["copy_overrides"]
        self.assertEqual((RESULT, "7", "4"), (values["name"], values["power"], values["toughness"]))
        self.assertNotIn("Legendary", values["type_line"])
        self.assertIsNone(body.permanent_composition)
        self.assertIsNotNone(combined.permanent_composition)
        owner = ZoneTransitionOwner(engine)
        before = authoritative_state_hash(game.state)
        self.assertFalse(owner.turn_face_down(combined))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(owner.turn_face_down(body))
        self.assertTrue(body.face_down)

    def test_meld_copy_keeps_only_combined_values_after_original_departure(self):
        game, source, partner, murder, _ = self._resolved_pair(7078059)
        combined = game.state.cards[source.object_id]
        self.assertIsNotNone(combined.permanent_composition)
        # A different controller isolates copying from the legend rule.
        ref, = game.engine.create_token("B", name="", copy_of=combined.ref)
        result_id = self.db.lookup(RESULT, fuzzy=False).oracle_id

        def check_copy(session):
            token, = (c for c in session.state.cards.values() if c.ref == ref)
            self.assertIsNone(token.permanent_composition)
            self.assertEqual("battlefield", token.zone)
            data = session.engine._effective_card_data(token)
            self.assertEqual((RESULT, "7", "4", 0),
                             (data["name"], data["power"], data["toughness"], data["mana_value"]))
            self.assertEqual([], data["activated_abilities"])
            programs = copiable_source_trigger_programs(session.engine, data, "battlefield")
            self.assertEqual([result_id], [p.oracle_id for p in programs if p.event == "creature.attacks"])

        check_copy(game)
        self.checkpoint(game)
        self.cast_for(game, "B", murder, [combined.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [partner.ref, source.ref]})
        self.assertTrue(result.ok, result.summary)
        for card in (source, partner):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        check_copy(game)
        check_copy(self.replay(game, load=True))

    def test_real_pair_enters_as_one_combined_permanent_and_physical_cards_depart(self):
        game, source, partner, murder, original = self._resolved_pair(71205002)

        combined = game.state.cards[source.object_id]
        self.assertEqual("battlefield", combined.zone)
        self.assertNotIn(partner.object_id, game.state.cards)
        storage = combined.permanent_composition
        self.assertEqual((source.object_id, partner.object_id), storage.topology.physical_object_ids)
        self.assertEqual(0, storage.topology.mutation_count)
        self.assertEqual("exile", storage.parts[1].card_state["zone"])
        self.assertNotEqual(original[1], storage.parts[1].identity.logical_object_id)
        self.assertNotEqual(original[0], combined.logical_object_id)
        data = game.engine._effective_card_data(combined)
        self.assertEqual((RESULT, "7", "4", 3), (data["name"], data["power"], data["toughness"], data["mana_value"]))
        self.assertTrue({"trample", "haste"} <= {value.casefold() for value in data["keywords"]})
        self.assertEqual([], data["activated_abilities"])
        self.assertEqual(0, game.engine._copyable_characteristics(combined)["mana_value"])
        combined_record = self.db.lookup(RESULT, fuzzy=False)
        programs = copiable_source_trigger_programs(game.engine, data, "battlefield")
        self.assertIn((combined_record.oracle_id, "creature.attacks"),
                      {(program.oracle_id, program.event) for program in programs})
        game = self.replay(game, load=True)

        self.cast_for(game, "B", murder, [combined.ref])
        decision = self.resolve(game)
        self.assertEqual("semantic.choice", decision.kind)
        choice = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("composition_departure_order", choice["operation"])
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": [partner.ref, source.ref]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[partner.object_id].zone)
        self.assertIsNone(game.state.cards[source.object_id].permanent_composition)
        self.assertEqual((SOURCE, PARTNER), (game.state.cards[source.object_id].printed_name,
                                            game.state.cards[partner.object_id].printed_name))
        self.replay(game, load=True)

    def test_ordinary_paid_activation_rechecks_owner_and_control(self):
        for owner, controller in (("A", "B"), ("B", "A")):
            with self.subTest(owner=owner, controller=controller):
                game = self.session(71205004)
                source = self.add(game.engine, SOURCE)
                partner = self.add(game.engine, PARTNER, zone="hand", seat=owner)
                game.engine.move_card(partner.object_id, "battlefield", controller=controller, log=False)
                self.start(game, source, partner)
                self.activate_meld(game, source)
                self.assertIsNone(self.resolve(game))
                live = game.state.cards[source.object_id]
                self.assertEqual("battlefield", live.zone)
                self.assertTrue(live.tapped)
                self.assertIsNone(live.permanent_composition)
                self.assertEqual("battlefield", game.state.cards[partner.object_id].zone)
                self.replay(game, load=True)

    def test_chosen_copy_token_exiles_but_cannot_form_meld_pair(self):
        game = self.session(70142002)
        source = self.add(game.engine, SOURCE)
        partner = self.add(game.engine, PARTNER)
        self.assert_closed(game, partner)
        token_ref, = game.engine.create_token("A", name="", copy_of=partner.ref)
        self.start(game, source, partner)
        self.activate_meld(game, source)
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "objects": [source.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        chosen = game.act("pilot:A", {"action_id": "choose", "objects": [token_ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertIsNone(game.state.cards[source.object_id].permanent_composition)
        self.assertEqual("battlefield", game.state.cards[partner.object_id].zone)
        self.assertFalse(any(card.ref == token_ref and card.zone == "battlefield" for card in game.state.cards.values()))
        self.replay(game, load=True)
