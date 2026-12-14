const pearl="#ffedc9";
export function enamel(glyph: string) {
  if (/^(flying|reach|vigilance)$/.test(glyph)) return "#ace9ff";
  if (/^(trample|infect|toxic)/.test(glyph)) return "#b7f293";
  if (/^(haste|menace|first-strike|double-strike|battle-cry)/.test(glyph)) return "#ffb282";
  if (/^(shroud|deathtouch|fear|shadow)/.test(glyph)) return "#e5c4ff";
  if (/^(hexproof|ward)/.test(glyph)) return "#77ffe3";
  return pearl;
}
