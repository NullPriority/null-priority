import unittest
from dataclasses import replace

from quorune.compiler.entry_designation_templates import (
    ENTRY_DESIGNATION_HANDLER_ID, CHOSEN_COLOR_DEFINITION_TEMPLATE,
    scope_entry_designation_faces,
)
from quorune.compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan


class EntryLinks(unittest.TestCase):
    def node(self, key, text, template=None, kind=None):
        handlers = () if not kind else ({"handler_id": ENTRY_DESIGNATION_HANDLER_ID,
                                        "designation": kind},)
        return OracleNode(key, "static_ability", text, SourceSpan(0, len(text), 1),
                          "battlefield", "static", True, True, template, handlers=handlers)

    def scope(self, *nodes):
        face = OracleFaceIR("f", "Sample", "", nodes, ())
        return scope_entry_designation_faces((face,))[0]

    def test_color_requires_live_pair(self):
        writer = self.node("w", "Choose a color.", kind="color")
        reader = self.node("r", "This creature is the chosen color.",
                           CHOSEN_COLOR_DEFINITION_TEMPLATE)
        self.assertTrue(self.scope(writer, reader).exact)
        failed = self.scope(replace(writer, lowerable=False), reader)
        self.assertFalse(any(n.lowerable for n in failed.nodes))

    def test_anchor_ownership(self):
        writer = self.node("w", "As this enchantment enters, choose Brotherhood or Enclave.",
                           kind="faction")
        a = self.node("a", "Brotherhood — A", "entry-faction-brotherhood-v1")
        b = self.node("b", "Enclave — B", "entry-faction-enclave-v1")
        self.assertTrue(self.scope(writer, a, b).exact)
        for nodes in ((a, b), (writer, replace(a, template_id=b.template_id), b),
                      (writer, a, replace(b, lowerable=False))):
            failed = self.scope(*nodes)
            self.assertFalse(any(n.lowerable for n in failed.nodes))
            self.assertEqual(failed, self.scope(*nodes))
