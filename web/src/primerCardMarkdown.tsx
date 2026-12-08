import type { Link, Root } from "mdast";
import type { Parent } from "unist";
import type { Components } from "react-markdown";
import { CardReference, splitCardReferences } from "./DeckCardReference";

// Rewrite text leaves after Markdown parsing, leaving code and ordinary links alone.
export function remarkCardReferences() {
  function walk(parent: Parent) {
    for (let index = 0; index < parent.children.length; index++) {
      const node = parent.children[index];
      if (node.type === "link" || node.type === "linkReference") continue;
      if ("children" in node) {
        walk(node as Parent);
        continue;
      }
      if (node.type !== "text" || !("value" in node) || typeof node.value !== "string" || !node.value.includes("[[")) continue;
      const parts = splitCardReferences(node.value);
      if (!parts.some(({ name }) => name)) continue;
      const children = parts.map(({ name, text }) => {
        if (!name) return { type: "text", value: text };
        const link: Link = {
          type: "link",
          url: "/api/v1/cards/reference?" + new URLSearchParams({ name }),
          children: [{ type: "text", value: name }],
          data: { hProperties: { "data-deck-card-reference": name } },
        };
        return link;
      });
      parent.children.splice(index, 1, ...children);
      index += children.length - 1;
    }
  }
  return (tree: Root) => { walk(tree); };
}

export const cardReferenceMarkdown: Components = {
  a({ node, children, ...properties }) {
    const name = node?.properties["data-deck-card-reference"];
    return typeof name === "string" ? <CardReference name={name} /> : <a {...properties}>{children}</a>;
  },
};
