import type { JsonValue, ManaColor, ManaRetentionWindow, PublicManaLot } from "./generated/protocol";

export const MANA_COLOR_ORDER: readonly ManaColor[] = ["W", "U", "B", "R", "G", "C"];

export const MANA_COLOR_NAMES: Readonly<Record<ManaColor, string>> = {
  W: "white",
  U: "blue",
  B: "black",
  R: "red",
  G: "green",
  C: "colorless",
};

const RETENTION_ORDER: Readonly<Record<ManaRetentionWindow, number>> = {
  step: 0,
  end_of_combat: 1,
  end_of_turn: 2,
  indefinite: 3,
};

export const RETENTION_LABELS: Readonly<Record<ManaRetentionWindow, string>> = {
  step: "this step",
  end_of_combat: "until end of combat",
  end_of_turn: "until end of turn",
  indefinite: "persists across turns",
};

const VALID_RETENTIONS = new Set<ManaRetentionWindow>([
  "step",
  "end_of_combat",
  "end_of_turn",
  "indefinite",
]);

export interface ManaPoolBucket {
  color: ManaColor;
  amount: number;
  retention: ManaRetentionWindow;
  retentionLabel: string;
  restrictionLabel: string | null;
  snow: boolean;
  treasure: boolean;
}

export interface ManaPoolColorGroup {
  color: ManaColor;
  colorName: string;
  amount: number;
  buckets: readonly ManaPoolBucket[];
  hasRestriction: boolean;
  hasNonStepRetention: boolean;
  maxRetention: ManaRetentionWindow;
  needsIndicator: boolean;
  ariaLabel: string;
}

export interface SeatManaPoolSummary {
  seat: string;
  colors: readonly ManaPoolColorGroup[];
  hasIndicator: boolean;
  ariaLabel: string;
}

function asRecord(value: JsonValue | undefined): Record<string, JsonValue> {
  return value && !Array.isArray(value) && typeof value === "object" ? value : {};
}

function normalizeRetention(value: unknown): ManaRetentionWindow {
  return typeof value === "string" && VALID_RETENTIONS.has(value as ManaRetentionWindow)
    ? (value as ManaRetentionWindow)
    : "step";
}

export function sanitizePublicRestrictionLabel(value: unknown): string | null {
  if (value == null) return null;
  if (typeof value !== "string") return "Restricted mana";
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (
    trimmed.startsWith("mana-") ||
    /[|[\]{}'"]/.test(trimmed) ||
    /\bsource_ref\b/i.test(trimmed)
  ) {
    return "Restricted mana";
  }
  return trimmed;
}

function bucketSummaryText(bucket: ManaPoolBucket): string {
  const parts: string[] = [String(bucket.amount)];
  const traits: string[] = [];
  if (bucket.snow) traits.push("snow");
  if (bucket.treasure) traits.push("treasure");
  const rule = bucket.restrictionLabel ?? "unrestricted";
  if (traits.length) {
    parts.push(`${rule}, ${traits.join(", ")}`);
  } else {
    parts.push(rule);
  }
  parts.push(bucket.retentionLabel);
  return `${parts[0]} ${parts[1]}, ${parts[2]}`;
}

function bucketKey(
  retention: ManaRetentionWindow,
  restrictionLabel: string | null,
  snow: boolean,
  treasure: boolean,
): string {
  return `${retention}\x00${restrictionLabel ?? ""}\x00${snow ? 1 : 0}\x00${treasure ? 1 : 0}`;
}

export function buildSeatManaPoolSummary(
  seat: string,
  pool: JsonValue | undefined,
  detail?: readonly PublicManaLot[],
): SeatManaPoolSummary | null {
  const values = asRecord(pool);
  const lots = Array.isArray(detail) ? detail : [];
  const colors: ManaPoolColorGroup[] = [];

  for (const color of MANA_COLOR_ORDER) {
    const rawAmount = Number(values[color] ?? 0);
    if (!Number.isFinite(rawAmount) || rawAmount <= 0) continue;
    const amount = Math.floor(rawAmount);
    if (amount <= 0) continue;

    const grouped = new Map<string, ManaPoolBucket>();
    let detailedTotal = 0;

    for (const lot of lots) {
      if (!lot || lot.color !== color) continue;
      const rawLotAmount = Number(lot.amount ?? 0);
      if (!Number.isFinite(rawLotAmount) || rawLotAmount <= 0) continue;
      const lotAmount = Math.floor(rawLotAmount);
      if (lotAmount <= 0) continue;
      const retention = normalizeRetention(lot.retention);
      const restrictionLabel = sanitizePublicRestrictionLabel(lot.restriction_label);
      const snow = Boolean(lot.snow);
      const treasure = Boolean(lot.treasure);
      const key = bucketKey(retention, restrictionLabel, snow, treasure);
      const existing = grouped.get(key);
      if (existing) {
        existing.amount += lotAmount;
      } else {
        grouped.set(key, {
          color,
          amount: lotAmount,
          retention,
          retentionLabel: RETENTION_LABELS[retention],
          restrictionLabel,
          snow,
          treasure,
        });
      }
      detailedTotal += lotAmount;
    }

    if (detailedTotal < amount) {
      const remainder = amount - detailedTotal;
      const key = bucketKey("step", null, false, false);
      const existing = grouped.get(key);
      if (existing) {
        existing.amount += remainder;
      } else {
        grouped.set(key, {
          color,
          amount: remainder,
          retention: "step",
          retentionLabel: RETENTION_LABELS.step,
          restrictionLabel: null,
          snow: false,
          treasure: false,
        });
      }
    }

    const buckets = Array.from(grouped.values()).sort((a, b) => {
      const retentionDiff = RETENTION_ORDER[a.retention] - RETENTION_ORDER[b.retention];
      if (retentionDiff !== 0) return retentionDiff;
      const aRestricted = a.restrictionLabel ? 1 : 0;
      const bRestricted = b.restrictionLabel ? 1 : 0;
      if (aRestricted !== bRestricted) return aRestricted - bRestricted;
      const labelDiff = (a.restrictionLabel ?? "").localeCompare(b.restrictionLabel ?? "");
      if (labelDiff !== 0) return labelDiff;
      const snowDiff = Number(a.snow) - Number(b.snow);
      if (snowDiff !== 0) return snowDiff;
      return Number(a.treasure) - Number(b.treasure);
    });

    const hasRestriction = buckets.some((bucket) => bucket.restrictionLabel !== null);
    let maxRetention: ManaRetentionWindow = "step";
    for (const bucket of buckets) {
      if (RETENTION_ORDER[bucket.retention] > RETENTION_ORDER[maxRetention]) {
        maxRetention = bucket.retention;
      }
    }
    const hasNonStepRetention = maxRetention !== "step";
    const needsIndicator = hasRestriction || hasNonStepRetention;
    const colorName = MANA_COLOR_NAMES[color];
    const hasNonPlainBucket =
      buckets.length > 1 || needsIndicator || buckets.some((b) => b.snow || b.treasure);

    const ariaLabel = hasNonPlainBucket
      ? `${amount} ${colorName} mana: ${buckets.map(bucketSummaryText).join("; ")}`
      : `${amount} ${colorName} mana`;

    colors.push({
      color,
      colorName,
      amount,
      buckets,
      hasRestriction,
      hasNonStepRetention,
      maxRetention,
      needsIndicator,
      ariaLabel,
    });
  }

  if (!colors.length) return null;

  const hasIndicator = colors.some((group) => group.needsIndicator);
  const summaryText = colors.map((group) => `${group.amount} ${group.colorName}`).join(", ");
  return {
    seat,
    colors,
    hasIndicator,
    ariaLabel: `Seat ${seat} mana pool: ${summaryText}`,
  };
}
