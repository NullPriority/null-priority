const colorNames: Record<string, string> = {
  W: "white mana", U: "blue mana", B: "black mana", R: "red mana", G: "green mana", C: "colorless mana",
};
const otherSymbols: Record<string, [string, string]> = {
  T: ["tap", "tap"], Q: ["untap", "untap"], S: ["s", "snow mana"], E: ["energy", "energy"],
  X: ["x", "X mana"], Y: ["y", "Y mana"], Z: ["z", "Z mana"], "∞": ["infinity", "infinite mana"],
};
const hybrids = new Set(["WU", "WB", "UB", "UR", "BR", "BG", "RW", "RG", "GW", "GU"]);

export function glyphFor(code: string): [string, string] | undefined {
  const name = colorNames[code];
  if (name) return [code.toLowerCase(), name];
  if (otherSymbols[code]) return otherSymbols[code];
  if (/^(?:0|[1-9]|1\d|20|100|1000000)$/.test(code)) return [code, `${code} generic mana`];
  const [first, second, third, fourth] = code.split("/");
  if (!first || !second || fourth || third && third !== "P") return;
  if (/^[WUBRG]$/.test(first) && second === "P" && !third) {
    return [`${first.toLowerCase()}p`, `${colorNames[first]} or 2 life`];
  }
  if ((first === "2" || first === "C") && /^[WUBRG]$/.test(second) && !third) {
    return [`${first.toLowerCase()}${second.toLowerCase()}`, `${colorNames[first] ?? "2 generic mana"} or ${colorNames[second]}`];
  }
  const pair = hybrids.has(first + second) ? first + second : second + first;
  if (hybrids.has(pair)) {
    return [`${pair.toLowerCase()}${third ? "p" : ""}`, `${colorNames[first]} or ${colorNames[second]}${third ? " or 2 life" : ""}`];
  }
}

export function ManaText({ text, className = "" }: { text: string; className?: string }) {
  return <span className={`mana-text${className ? ` ${className}` : ""}`}>
    {text.split(/(\{[^{}]+\})/g).map((part, index) => {
      const glyph = part.startsWith("{") && part.endsWith("}") ? glyphFor(part.slice(1, -1).toUpperCase()) : undefined;
      if (!glyph) return part;
      return <i className={`ms ms-cost ms-${glyph[0]}`} role="img" aria-label={glyph[1]} key={index}>
        <span className="mana-symbol-source" aria-hidden="true">{part}</span>
      </i>;
    })}
  </span>;
}

export type LoyaltyCost = number | "-X" | "+X";

export function loyaltyRule(line: string): { cost: LoyaltyCost; text: string } | undefined {
  const match = /^([+−-]?)(0|[1-9]\d*|X):[ \t]*(.*)$/.exec(line);
  if (!match || (!match[1] && match[2] !== "0")) return;
  const sign = match[1] === "+" ? 1 : -1;
  return { cost: match[2] === "X" ? (sign === 1 ? "+X" : "-X") : Number(match[2]) * sign, text: match[3] };
}

export function LoyaltyIcon({ value, current = false }: { value: LoyaltyCost; current?: boolean }) {
  const negative = value === "-X" || typeof value === "number" && value < 0;
  const amount = typeof value === "number" ? Math.abs(value) : "X";
  const direction = current ? "start" : negative ? "down" : amount === 0 ? "zero" : "up";
  const label = current ? `${amount} loyalty` : negative ? `Minus ${amount} loyalty` : amount === 0 ? "Zero loyalty" : `Plus ${amount} loyalty`;
  const glyph = amount === "X" || amount <= 20 || amount === 25;
  return <span className="loyalty-icon" aria-label={label} role="img">
    <i aria-hidden="true" className={`ms ms-loyalty-${direction}${glyph ? " ms-loyalty-" + String(amount).toLowerCase() : ""}`} />
    {!glyph && <small aria-hidden="true">{amount}</small>}
  </span>;
}

export function OracleText({ text, loyalty, label = "Oracle text" }: { text: string; loyalty: boolean; label?: string }) {
  const paragraphs = text.split(/\r?\n| \/ /).map((line) => line.trim()).filter(Boolean);
  return <section className="oracle-rules" aria-label={label}>
    {paragraphs.map((line, index) => {
      const cost = loyalty ? loyaltyRule(line) : undefined;
      if (!cost) return <p key={index}><ManaText text={line} /></p>;
      return <p key={index} className="oracle-loyalty-ability">
        <LoyaltyIcon value={cost.cost} />
        <ManaText text={cost.text} />
      </p>;
    })}
  </section>;
}

export function spokenMana(text: string): string {
  return text.replace(/\{([^{}]+)\}/g, (symbol, code: string) => ` ${glyphFor(code.toUpperCase())?.[1] ?? symbol} `)
    .replace(/\s+/g, " ").trim();
}
