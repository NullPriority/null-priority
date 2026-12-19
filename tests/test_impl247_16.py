"""CR 111.5, 111.11 and 111.12 at the token creation transaction boundary."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune import token_creation as creation
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.copied_flip_faces import current_flipped_status
from quorune.token_copy_recipes import TokenCopyRecipeError, TokenCopyRecipeSpec
from quorune.token_copy_references import COPY_REFERENCE_CONTEXT, _snapshot
from quorune.token_copy_runtime import enchantment_copy_available
from scripts.build_test_database import build_fixture_database


class TokenEligibilityTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "token-eligibility.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/graveyard-target-token-copy-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Token eligibility", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_illegal_snapshot_never_reaches_multipliers_or_group_assignment(self):
        game = self.session(2471601)
        engine = game.engine
        self.add(engine, "Doubling Season")
        source = self.add(engine, "Thought Scour", zone="graveyard")
        snapshot = creation.token_copy_snapshot(engine, source)
        model = dict(copy_of=source.ref, copy_snapshot=snapshot, copy_source_zone="graveyard")
        before = deepcopy(game.state.to_dict())
        with patch.object(creation, "_token_replacement_effects", side_effect=AssertionError("illegal event")):
            preview = creation.preview_token_creation(
                engine, "A", name="", quantity=2, attacking_groups=("B", "C"), **model,
            )
            self.assertEqual(((), ()), (preview.specs, preview.journal))
            self.assertEqual([], engine.create_token("A", name="", **model))
            grouped = creation.create_grouped_tokens(engine, "A", groups=("B", "C"), **model)
            self.assertEqual(((), ()), (grouped.refs, grouped.grouped_refs))
            self.assertEqual([], creation.create_distributed_tokens(
                engine, ("A", "B"), token={"name": "", "quantity": 1, "characteristics": {}},
                stack_ref="S1", reason="copy", copy_of=source.ref, copy_snapshot=snapshot,
            ))
            with self.assertRaisesRegex(creation.TokenCreationError, "snapshot fields"):
                creation.create_grouped_tokens(engine, "A", groups=("B",), **{
                    **model, "copy_snapshot": {**snapshot, "unexpected": "private"},
                })
        self.assertEqual(before, game.state.to_dict())
        valid = creation.create_grouped_tokens(engine, "A", groups=("B", "C"), name="Runeclaw Bear")
        self.assertEqual(("T1", "T2", "T3", "T4"), valid.refs)
        self.assertCountEqual(("B", "B", "C", "C"), [group for _, group in valid.grouped_refs])
        self.assertEqual(valid.refs, tuple(ref for ref, _ in valid.grouped_refs))

    def test_optional_copy_does_not_project_a_forbidden_model(self):
        game = self.session(2471606)
        engine = game.engine
        model = self.add(engine, "Thought Scour", zone="graveyard")
        retained = _snapshot(engine, model)
        item = SimpleNamespace(context={COPY_REFERENCE_CONTEXT: {"event_object": retained}})
        effect = {"copy_spec": TokenCopyRecipeSpec("event_object").to_dict()}
        before = deepcopy(game.state.to_dict())
        with patch("quorune.token_copy_runtime.apply_copy_exception", side_effect=AssertionError("projection")):
            self.assertFalse(enchantment_copy_available(engine, item, "A", effect))
        self.assertEqual(before, game.state.to_dict())

    def test_mixed_fixed_batch_only_doubles_the_permitted_kindred_member(self):
        game = self.session(2471602)
        engine = game.engine
        self.add(engine, "Doubling Season")
        batch = [
            {"name": label, "quantity": 1, "characteristics": {"type_line": "Kindred " + label}}
            for label in ("Instant", "Artifact", "Sorcery")
        ]
        with patch.object(creation, "_token_replacement_effects", wraps=creation._token_replacement_effects) as effects:
            result = creation.create_token_batch(engine, "A", tokens=batch)
        self.assertEqual(["T1", "T2"], result)
        self.assertEqual({"kindred", "artifact"}, effects.call_args.args[2])
        for ref in result:
            card = engine._resolve_object("A", ref, zones={"battlefield"})
            self.assertEqual("Artifact", card.printed_name)
            self.assertTrue(card.is_token)
        before = deepcopy(game.state.to_dict())
        self.assertEqual([], creation.create_token_batch(engine, "A", tokens=batch[::2]))
        self.assertEqual(before, game.state.to_dict())

    def test_predefined_and_explicit_names_do_not_import_oracle_values(self):
        engine = self.session(2471603).engine
        with patch("quorune.token_creation_identity.lookup_runtime_alias", side_effect=AssertionError("alias")):
            preview = creation.preview_token_creation(engine, "A", name="Clue", quantity=1, attacking_groups=())
            spec, = preview.specs
            self.assertEqual("Clue Token", spec["name"])
            self.assertEqual("Token Artifact — Clue", spec["characteristics"]["type_line"])
            clue_ref, = engine.create_token("A", name="Clue")
            literal_ref, = engine.create_token("A", name="Runeclaw Bear", characteristics={
                "type_line": "Token Creature — Elf", "power": "1", "toughness": "1",
            })
        bare_ref, = engine.create_token("A", name="Runeclaw Bear")
        clue, literal, bare = (engine._resolve_object("A", ref, zones={"battlefield"})
                               for ref in (clue_ref, literal_ref, bare_ref))
        self.assertEqual(spec["name"], clue.printed_name)
        self.assertTrue(clue.annotations["token_characteristics"]["activated_abilities"])
        self.assertNotEqual(literal.oracle_id, bare.oracle_id)
        self.assertEqual(self.db.lookup("Runeclaw Bear").oracle_id, bare.oracle_id)
        self.assertEqual((1, 2), tuple(engine._numeric_stat(card.object_id, "power") for card in (literal, bare)))

    def test_legacy_bare_name_does_not_synthesize_a_current_profile(self):
        engine = self.session(2471607).engine
        engine.state.predefined_token_name_version = None
        with patch("quorune.token_creation_identity.lookup_runtime_alias", return_value=None) as lookup:
            preview = creation.preview_token_creation(engine, "A", name="Clue", quantity=1, attacking_groups=())
        lookup.assert_called_once_with(engine.card_db, "Clue")
        spec, = preview.specs
        self.assertEqual(("Clue", {}), (spec["name"], spec["characteristics"]))

    def test_native_absence_corruption_and_retained_snapshot_are_distinct(self):
        game = self.session(2471604)
        engine = game.engine
        source = self.add(engine, "Feldon of the Third Path")
        model = self.add(engine, "Runeclaw Bear", zone="graveyard")
        program, = engine.semantics.programs_for_oracle(source.oracle_id)
        effect, = program.effects
        target = {"object_id": model.object_id, "zone": model.zone, "zone_change_counter": model.zone_change_counter}
        item = SimpleNamespace(controller="A", targets=[model.ref], context={"target_snapshots": {model.ref: target}})
        self.assertTrue(enchantment_copy_available(engine, item, "A", effect))
        engine.move_card(model.object_id, "hand", log=False)
        before = deepcopy(game.state.to_dict())
        self.assertFalse(enchantment_copy_available(engine, item, "A", effect))
        for ref in ("", "  ", False):
            with self.assertRaisesRegex(creation.TokenCreationError, "source reference"):
                creation.create_tokens(engine, "A", name="Runeclaw Bear", copy_of=ref, quantity=1)
        item.targets = []
        with self.assertRaisesRegex(TokenCopyRecipeError, "original target slot"):
            enchantment_copy_available(engine, item, "A", effect)
        self.assertEqual(before, game.state.to_dict())

        retained = _snapshot(engine, source)
        item.context = {COPY_REFERENCE_CONTEXT: {"event_object": retained}}
        engine.move_card(source.object_id, "hand", log=False)
        occurrence = {"copy_spec": TokenCopyRecipeSpec("event_object").to_dict()}
        before = deepcopy(game.state.to_dict())
        self.assertTrue(enchantment_copy_available(engine, item, "A", occurrence))
        self.assertEqual(before, game.state.to_dict())
        ref, = engine.create_token("A", name="", copy_of=retained["ref"], copy_snapshot=retained["snapshot"])
        token = engine._resolve_object("A", ref, zones={"battlefield"})
        self.assertEqual(source.oracle_id, token.oracle_id)

    def test_copy_status_uses_entry_flags_and_round_trips(self):
        game = self.session(2471605)
        engine = game.engine
        model = self.add(engine, "Runeclaw Bear")
        model.tapped = True
        refs = [engine.create_token("B", name="", copy_of=model.ref, tapped=value)[0] for value in (False, True)]
        self.prepare(game, mana={})
        self.checkpoint(game)
        for session in (game, self.replay(game, load=True)):
            for ref, tapped in zip(refs, (False, True), strict=True):
                card = session.engine._resolve_object("B", ref, zones={"battlefield"})
                self.assertEqual(("B", "B"), (card.owner, card.controller))
                self.assertEqual((tapped, False, False, False), (
                    card.tapped, current_flipped_status(session.engine, card), card.face_down, card.phased_out,
                ))
            self.assertTrue(session.state.cards[model.object_id].tapped)
