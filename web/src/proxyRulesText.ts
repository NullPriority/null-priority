function namePattern(name: string): string {
  return name.split(/['’]/).map(part => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("['’]");
}

export function proxyRulesText(rules: string, canonicalName: string, displayName?: string | null): string {
  const title = displayName?.trim();
  if (!title || title === canonicalName || /[{}]/.test(title) || !canonicalName) return rules;

  const shortName = canonicalName.split(",", 1)[0];
  const names = [namePattern(canonicalName)];
  if (shortName !== canonicalName) names.push(namePattern(shortName) + "(?!,\\s*\\p{Lu})");
  const word = "[\\p{L}\\p{M}\\p{N}_]";
  const references = new RegExp("(?<!" + word + ")(?:" + names.join("|") + ")(?!" + word + ")", "gu");

  return rules.replace(references, (name, index: number) => {
    const context = rules.slice(0, index);
    // Explicit names in a rule still identify the actual Magic card.
    return /\b(?:named|name is)\s+["“]?$/iu.test(context) ? name : title;
  });
}
