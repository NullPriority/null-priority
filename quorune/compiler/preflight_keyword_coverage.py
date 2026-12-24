from __future__ import annotations

"""A trusted printed keyword owner does not cover an unrelated static line."""

from .keyword_templates import keyword_mechanics


def static_lines_without_keyword_owners(lines,*,record,trusted_programs):
    covered={value for program in trusted_programs if program.trust_level=='trusted' and program.provenance.get('template_id')=='printed-keyword-list-v1'
        for value in program.coverage}
    result=[]
    for line in lines:
        mechanics=keyword_mechanics(line,record.keywords)
        if mechanics is not None and set(mechanics)<=covered:continue
        if mechanics==('increment',):
            from ..increment_model import CAPABILITY
            source_lines=record.oracle_text.splitlines()
            matches=[index+1 for index,text in enumerate(source_lines) if text.split(' (',1)[0].strip().casefold()==line.strip().casefold()]
            if any(program.trust_level=='trusted' and program.event=='spell.cast' and 'increment' in program.coverage
                    and CAPABILITY in program.capability_dependencies
                    and program.provenance.get('source_span',{}).get('line') in matches for program in trusted_programs):continue
        result.append(line)
    return result


def bound_mixed_keyword_lines(face, keywords, bound_clauses):
    """Reassemble split keyword lines only from distinct, strictly bound clauses."""
    from .repeated_keyword_event_nodes import mixed_numeric_keyword_parts

    offset = 0
    for number, raw in enumerate(face.oracle_text.splitlines(keepends=True), 1):
        line = raw.strip()
        start = offset + len(raw) - len(raw.lstrip())
        offset += len(raw)
        nodes = [node for node in face.nodes if node.span.line == number]
        if not any(":sibling:" in node.node_id for node in nodes):
            continue
        parsed = mixed_numeric_keyword_parts(line, keywords)
        if parsed is None or len(parsed[0]) != len(nodes):
            continue
        keys = set()
        for node, (text, left, right, event) in zip(nodes, parsed[0], strict=True):
            key = bound_clauses.get(node.node_id)
            if (not key or key in keys or not node.exact or not node.lowerable or node.residual_ids
                    or node.text != text or (node.span.start, node.span.end) != (start + left, start + right)):
                break
            if event is None:
                if (":sibling:" not in node.node_id or node.kind != "keyword_ability"
                        or node.template_id != "printed-keyword-list-v1"):
                    break
            elif (":numeric-instance:" not in node.node_id or node.kind != "triggered_ability"
                  or event.keyword not in node.mechanics):
                break
            keys.add(key)
        else:
            yield line
