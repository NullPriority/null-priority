import unittest
from dataclasses import replace

from quorune.compiler.entry_designation_templates import (
    ENTRY_DESIGNATION_HANDLER_ID, CHOSEN_COLOR_DEFINITION_TEMPLATE,
    scope_entry_designation_faces, CHOSEN_COLOR_TARGET_PREDICATE,
)
from quorune.compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan


class LinkedFamilies(unittest.TestCase):
    def node(self, key, text, template=None, kind=None):
        handlers = () if not kind else ({"handler_id": ENTRY_DESIGNATION_HANDLER_ID,
                                        "designation": kind},)
        return OracleNode(key, "static_ability", text, SourceSpan(0, len(text), 1),
                          "battlefield", "static", True, True, template, handlers=handlers)

    def scope(self, *nodes):
        face = OracleFaceIR("f", "Sample", "", nodes, ())
        return scope_entry_designation_faces((face,))[0]

    def test_shared_color_writer(self):
        writer = self.node("w", "Choose a color.", kind="color")
        reader = self.node("r", "This creature is the chosen color.", CHOSEN_COLOR_DEFINITION_TEMPLATE)
        target = replace(self.node("t", "Destroy target permanent of the chosen color."),
                         target_schema={"predicate": CHOSEN_COLOR_TARGET_PREDICATE})
        self.assertTrue(self.scope(writer, reader, target).exact)
        for failed in ((writer, reader, replace(target, lowerable=False)),
                       (writer, replace(reader, exact=False), target)):
            self.assertFalse(any(n.lowerable for n in self.scope(*failed).nodes))

    def test_temur_is_local(self):
        writer = self.node("w", "As this enchantment enters, choose Temur or Sultai.",
                           kind="temur_sultai_faction")
        branch = self.node("a", "Temur — A", "faction-temur-cast-target-mill-v1")
        other = self.node("b", "Sultai — B", "faction-sultai-graveyard-land-v1")
        self.assertTrue(self.scope(writer, branch, other).exact)
        failed = self.scope(writer, replace(branch, template_id="entry-faction-temur-v1"), other)
        self.assertFalse(any(n.lowerable for n in failed.nodes))
