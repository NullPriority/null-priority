// Application-facing refinements over the generated JSON Schema bindings.

import type { QuoruneClientCommandEnvelopeV30 } from "./command-envelope";
import type { QuoruneProjectedDecisionPacketV30 } from "./decision-packet";

export type JsonPrimitive = string | number | boolean | null;
export type JsonValue = JsonPrimitive | JsonValue[] | { [key: string]: JsonValue };

export interface ChoiceForm {
  v: number;
  fields: Record<string, JsonValue>[];
  submit_label: string;
  variants?: Record<string, JsonValue>;
}

export type ManaColor = "W" | "U" | "B" | "R" | "G" | "C";
export type ManaBundle = Partial<Record<ManaColor, number>>;

export type ManaAbilityClass =
  | "pure_tap"
  | "filtered_tap"
  | "choice_tap"
  | "costed_other";

export interface ManaAbilityMetadata {
  cr_rule: "605.3a";
  kind: ManaAbilityClass;
  self_funding: boolean;
  spends_mana: boolean;
  reversible_if_unspent: boolean;
  has_side_effect: boolean;
  mana_cost?: ManaBundle;
  fixed_output: boolean;
}

export type ManaRetentionWindow = "step" | "end_of_combat" | "end_of_turn" | "indefinite";

export interface PublicManaLot {
  color: ManaColor;
  amount: number;
  retention: ManaRetentionWindow;
  snow?: boolean;
  treasure?: boolean;
  restriction_label?: string;
}

export type ManaUndoLockReason =
  | "spent_mana_cost"
  | "spent_on_other_ability"
  | "side_effect"
  | "triggered_ability"
  | "choice_made"
  | "info_leak"
  | "stabilized"
  | "priority_window_closed"
  | "restriction_or_special";

export interface ManaUndoChainEntry {
  source_ref: string;
  source_name: string;
  ability_id: string;
  bundle: ManaBundle;
  spent_bundle: ManaBundle;
  undoable: boolean;
  status: "reversible" | "blocked_by_later_step" | "locked";
  lock_reason?: ManaUndoLockReason;
  action_id?: string;
}

export interface ManaUndoState {
  chain: ManaUndoChainEntry[];
  locked: boolean;
  lock_reason?: ManaUndoLockReason;
  locked_by_ref?: string;
  undoable_depth: number;
}

export interface ManaPreviewStep {
  step_index: number;
  source_ref: string;
  source_name: string;
  ability_id: string;
  mana_tag: ManaAbilityMetadata;
  spends_pool: ManaBundle;
  produces: ManaBundle;
  life_cost: number;
  life_cost_kind?: "pay_life" | "damage";
  taps_source: boolean;
  consumes_source: boolean;
  triggers_mana_ability: boolean;
  breaks_undo_chain: boolean;
  breaks_undo_reason?: ManaUndoLockReason;
}

export interface ManaPreviewOptionalCost {
  id: string;
  kind: "extort" | "ward" | "tax" | "other";
  source_ref: string;
  label: string;
  mana_cost_text: string;
  payable: boolean;
  selected: boolean;
  requires_separate_trigger_resolution: boolean;
}

export interface ManaPreviewPlan {
  plan_id: string;
  label: string;
  steps: ManaPreviewStep[];
  pool_spent: ManaBundle;
  produced: ManaBundle;
  floating_after: ManaBundle;
  total_life_cost: number;
  tapped_count: number;
  consumed_count: number;
  is_default: boolean;
  requires_confirmation: boolean;
  optional_costs: ManaPreviewOptionalCost[];
}

export interface ManaPreviewRequest {
  protocol_version: "3.0";
  game_id: string;
  decision_id: string;
  action_id: string;
  capability: string;
  expected_view_revision: number;
  choices: Record<string, JsonValue>;
  optional_payments?: { id: string; enabled: boolean }[];
  preferred_sources?: string[];
  excluded_sources?: string[];
}

export interface ManaPreviewResponse {
  ok: boolean;
  code: "ok" | "stale_revision" | "unpayable" | "manual_required" | "unsupported";
  expected_view_revision: number;
  decision_id: string;
  action_id: string;
  plans: ManaPreviewPlan[];
  available_optional_costs: ManaPreviewOptionalCost[];
  reason?: string;
  native_quote?: {
    can_finish: boolean;
    fields: ChoiceForm["fields"];
    price?: { generic: string; colored: [number, number, number, number, number, number] };
    updates?: NativeQuoteDomainChange[];
  };
}

export type NativeQuoteDomainChange =
  | { name: string; state: "unchanged" | "inactive" }
  | { name: string; state: "constrained"; field: ChoiceForm["fields"][number] };

export interface LegalAction {
  id: string;
  action: string;
  kind?: string;
  label?: string;
  form?: ChoiceForm;
  mana_tag?: ManaAbilityMetadata;
  native_quote_dependencies?: Record<string, string[]>;
  [key: string]: JsonValue | ChoiceForm | ManaAbilityMetadata | undefined;
}

export interface Decision {
  id: string;
  kind: string;
  actor: string | null;
  cap: string;
  allow: string[];
  legal_actions: LegalAction[];
  sim: 0 | 1;
  ctx: Record<string, JsonValue>;
}

export interface PatchOperation {
  op: "add" | "remove" | "replace";
  path: string;
  value?: JsonValue;
}

export interface DecisionPacket
  extends QuoruneProjectedDecisionPacketV30 {
  state?: Record<string, JsonValue>;
  patch?: PatchOperation[];
  decision: Decision | null;
  defs?: Record<string, JsonValue>[];
  events?: Record<string, JsonValue>[];
}

export interface CommandEnvelope
  extends QuoruneClientCommandEnvelopeV30 {
  choices: Record<string, JsonValue>;
}

export interface CommandReceipt {
  ok: boolean;
  code: string;
  summary: string;
  game_id: string;
  command_id: string;
  decision_id: string;
  state_revision: number;
  state_changed: boolean;
  event_ids: number[];
  replayed: boolean;
}
