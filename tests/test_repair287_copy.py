from types import SimpleNamespace
from unittest import TestCase

from quorune.copy_value_types import validate_copy_fields
from quorune.errors import GameRuleError
from quorune.rules.cast_source_spell_copy import fixed_cast_copy_receivers
from quorune.selection.copy_targets import TargetChange, prepare_copy_targets
from quorune.selection.targeting import TargetSelectionOwnerMixin


class CopyTests(TestCase):
    def test_retained_and_fixed(self):
        lookups = []

        class Host(TargetSelectionOwnerMixin):
            state = SimpleNamespace(cards={}, players=list("ABC"), stack=[])
            _validate_semantic_targets = TargetSelectionOwnerMixin._validate_semantic_targets.__wrapped__

            def _target_snapshot(self, ref):
                return {"ref": ref}

            def _target_candidates(self, controller, group, **kwargs):
                lookups.append((controller, group.group_id))
                return ["soldier"] if group.group_id == "y" else ["soldier", "partial"]

        host = Host()
        schema = {"groups": [{"id": k, "zones": ["battlefield"], "count": 1} for k in "xy"]}
        groups = {"x": ["a"], "y": ["b"]}
        snapshots = {ref: {"ref": ref} for ref in "ab"}
        spell = SimpleNamespace(targets=list("ab"), modes=(), context={
            "target_groups": groups, "target_snapshots": snapshots,
        })

        def assign(change, values):
            return prepare_copy_targets(
                host, actor="B", schema=schema, modes=(), source_ref=None,
                original_targets=spell.targets, original_groups=groups, original_snapshots=snapshots,
                submitted=values, change=change, record_optimization=False,
            )

        self.assertEqual(assign(TargetChange.ANY, ["partial", {"retain": 1}]).targets, ("partial", "b"))
        self.assertEqual(lookups, [("B", "x")])
        with self.assertRaises(GameRuleError):
            assign(TargetChange.ALL, ["partial", {"retain": 1}])
        self.assertEqual(assign(TargetChange.ALL, ["partial", "soldier"]).targets, ("partial", "soldier"))
        for _ in range(2):
            lookups.clear()
            options = fixed_cast_copy_receivers(
                host, spell, schema, ["partial", "soldier", "soldier"], actor="B", acting_source=None,
            )
            self.assertEqual(list(options), ["soldier"])
            self.assertEqual(options["soldier"].targets, ("soldier", "soldier"))
            self.assertEqual(lookups, [("B", "x"), ("B", "y")] * 2)
        self.assertEqual(spell.targets, ["a", "b"])

    def test_exception_replay(self):
        from quorune.defined_token_faces import (
            DEFINED_TOKEN_FACES_FIELD, DEFINED_TOKEN_ACTIVE_FACE_FIELD,
            DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD, incubator_definition,
        )
        from quorune.token_copy_recipes import TokenCopyExceptionSpec

        pair = incubator_definition()
        values = {DEFINED_TOKEN_FACES_FIELD: pair.to_dict(),
                  DEFINED_TOKEN_ACTIVE_FACE_FIELD: pair.back.name,
                  DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD: [TokenCopyExceptionSpec(remove_legendary=True).to_dict()]}
        validate_copy_fields(values)
        for malformed in ({}, [None], "bad"):
            values[DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD] = malformed
            with self.assertRaises(ValueError):
                validate_copy_fields(values)

    def test_note_reload(self):
        from quorune.rules.named_card_copy import GraveyardNote
        from quorune.rules.linked_graveyard_aura import LINK_ANNOTATION

        raw = {"original": {"object_id": "id", "logical_object_id": "id@2", "ref": "r"},
               "oracle_id": "o", "owner": "A",
               "values": {"name": "Original", "type_line": "Sorcery"}}
        note = GraveyardNote.from_dict(raw)
        self.assertEqual(note.to_dict(), raw)
        for extra in ({"type_line": "Creature"}, {LINK_ANNOTATION: "other"}):
            with self.assertRaises(ValueError):
                GraveyardNote.from_dict({**raw, "values": {**raw["values"], **extra}})
