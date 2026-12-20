---
title: "Declarative P2 wire spec schema (v1)"
status: "current"
authoritative_source: "quorune/compiler/p2_wire_specs/__init__.py"
verified: "2026-12-19"
audience: "contributors and coding agents"
maintenance: "hand-maintained"
---

# Declarative P2 Wire Spec Schema (v1)

Files matching `quorune/compiler/p2_wire_specs/*.json` are auto-discovered in
deterministic sorted stem order by `discover_p2_face_handlers()` in
`quorune/compiler/p2_face_registry.py`.

All validation is strictly **fail-closed**: unknown keys, missing required
fields, invalid types, empty `capability_deps`, invalid regex patterns, and any
duplicate `handler_id`, `card_name`, or `face_name` (including collisions with
Python `p2_wire_*.py` modules) raise `ValueError`.

## Top-level object

| Key | Required | Type | Notes |
| --- | --- | --- | --- |
| `schema_version` | yes | int | Must be `1` (booleans rejected). |
| `handlers` | yes | array | Non-empty list of handler objects. |

## Handler object

| Key | Required | Type | Default | Notes |
| --- | --- | --- | --- | --- |
| `handler_id` | yes | string | — | Globally unique across all spec files. |
| `card_name` | yes | string | — | Globally unique; must not collide with Python handlers. |
| `face_name` | yes | string | — | Globally unique; must not collide with Python handlers. |
| `nodes` | yes | array | — | Non-empty list of node spec objects. |
| `expected_node_count` | no | int >= 1 | `null` | When set, face is skipped unless `len(face.nodes)` matches. |
| `require_siblings_exact` | no | bool | `false` | When `true`, skip face if any unmatched sibling node is non-exact or carries residuals. |
| `require_all_specs_matched` | no | bool | `true` | When `true`, skip face unless every node spec matches a distinct residual node. |
| `source` | no | string | `p2_wire_specs.<stem>:<handler_id>` | Source label for diagnostics and collision errors. |

## Node spec object

| Key | Required | Type | Default | Notes |
| --- | --- | --- | --- | --- |
| `match` | yes | object | — | At least one matcher key required (all supplied keys must match). |
| `kind` | yes | string | — | Output `OracleNode.kind`. |
| `active_zone` | yes | string | — | Output `OracleNode.active_zone`. |
| `template_id` | yes | string | — | Output `OracleNode.template_id`. |
| `effects` | yes | array | — | List of effect mapping objects (may be `[]` when runtime lowering is expressed via `handlers` / `template_id`; key is still required and must be a JSON array of objects). |
| `capability_deps` | yes | array | — | Non-empty list of capability ID strings (fail-closed gate). |
| `reason` | yes | string | — | Residual reason emitted when gated capabilities are missing/untrusted. |
| `event` | no | string \| null | `null` | Output `OracleNode.event`. |
| `mechanics` | no | array | `[]` | Output `OracleNode.mechanics`. |
| `lowerable` | no | bool | `false` | Defaults to `false`; never silently `true`. |
| `node_index` | no | int >= 0 | `null` | Optional positional node index constraint. |
| `node_id` | no | string | `null` | Optional exact `node.node_id` constraint. |
| `expected_event` | no | string | `null` | Optional incoming `node.event` equality constraint. |
| `event_condition` | no | object \| null | `null` | Output `OracleNode.event_condition`. |
| `target_schema` | no | object \| null | `null` | Output `OracleNode.target_schema`. |
| `cost` | no | object \| null | `null` | Output `OracleNode.cost`. |
| `handlers` | no | array | `[]` | Output `OracleNode.handlers`. |
| `trigger_limit` | no | object \| null | `null` | Output `OracleNode.trigger_limit`. |
| `runtime_coverage` | no | array | `[]` | Output `OracleNode.runtime_coverage`. |
| `linked_static_paragraph` | no | string \| null | `null` | Output `OracleNode.linked_static_paragraph`. |
| `preserve_fields` | no | array | `[]` | Incoming `OracleNode` field names kept when spec leaves them unset. Allowed: `active_zone`, `cost`, `event`, `event_condition`, `handlers`, `kind`, `linked_static_paragraph`, `mechanics`, `runtime_coverage`, `target_schema`, `trigger_limit`. |

## `match` object keys

| Key | Semantics |
| --- | --- |
| `equals` | Normalized equality against `material_line_for(node.text)` or raw `node.text`. |
| `exact_material` | Normalized equality strictly against `material_line_for(node.text)`. |
| `startswith` | Normalized prefix check against `material_line_for(node.text)`. |
| `contains` | Normalized substring check against `material_line_for(node.text)`. |
| `regex` | Case-insensitive `re.search` against `material_line_for(node.text)` (compiled during load). |

Already-exact nodes (`node.exact and not node.residual_ids`) are always skipped
and preserved untouched identically to Python `p2_wire_*.py` handlers.

## Minimal example

```json
{
  "schema_version": 1,
  "handlers": [
    {
      "handler_id": "sa-81-example-card",
      "card_name": "Example Card",
      "face_name": "Example Card",
      "expected_node_count": 2,
      "require_siblings_exact": true,
      "nodes": [
        {
          "match": {
            "startswith": "Whenever Example Card attacks"
          },
          "node_index": 1,
          "kind": "triggered_ability",
          "active_zone": "battlefield",
          "event": "creature.attacks",
          "template_id": "p2-sa-81-example-card-v1",
          "effects": [
            {
              "op": "p2_sa_81_example_card_attack",
              "p2_sa_81_version": 1
            }
          ],
          "mechanics": [
            "p2-sa-81-example-card",
            "cr-508-1"
          ],
          "capability_deps": [
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap"
          ],
          "lowerable": false,
          "reason": "Example Card requires trusted attack-trigger capabilities."
        }
      ]
    }
  ]
}
```
