export const DEFAULT_SYSTEM_COLORS = {
  main: "#14262b", accent: "#edc88b", active: "#edc88b",
  inactive: "#172c32", hover: "#28454f", focus: "#96dafa",
};

export type SystemColors = typeof DEFAULT_SYSTEM_COLORS;
export const colorRoles = Object.keys(DEFAULT_SYSTEM_COLORS) as (keyof SystemColors)[];

export function parseSystemColors(input: unknown): SystemColors {
  const result = { ...DEFAULT_SYSTEM_COLORS };
  if (input && typeof input === "object") {
    for (const role of colorRoles) {
      const value = (input as Record<string, unknown>)[role];
      if (typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value)) result[role] = value.toLowerCase();
    }
  }
  return result;
}

function channels(color: string) {
  return [1, 3, 5].map(start => parseInt(color.slice(start, start + 2), 16));
}

function luminance(color: string) {
  const [r, g, b] = channels(color).map(channel => {
    const value = channel / 255;
    return value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4;
  });
  return .2126 * r + .7152 * g + .0722 * b;
}

// Preserve the hue of an extreme selection while keeping the existing dark UI legible.
function tone(color: string, light: boolean) {
  const source = channels(color);
  for (let step = 0; step <= 20; step++) {
    const next = "#" + source.map(channel =>
      Math.round(channel + ((light ? 255 : 0) - channel) * step / 20).toString(16).padStart(2, "0")).join("");
    if (light ? luminance(next) >= .55 : luminance(next) <= .035) return next;
  }
  return color;
}

function foreground(color: string) {
  return luminance(color) > .179 ? "#000000" : "#ffffff";
}

export function systemColorStyle(colors: SystemColors) {
  return {
    "--surface": tone(colors.main, false),
    "--accent": tone(colors.accent, true),
    "--button-active": colors.active,
    "--button-active-ink": foreground(colors.active),
    "--button-inactive": colors.inactive,
    "--button-inactive-ink": foreground(colors.inactive),
    "--button-hover": colors.hover,
    "--button-hover-ink": foreground(colors.hover),
    "--focus": tone(colors.focus, true),
  };
}

// Portaled dialogs and menus are siblings of the app. Clear the palette on account change.
export function applySystemColors(colors: SystemColors) {
  const style = document.documentElement.style;
  const entries = Object.entries(systemColorStyle(colors));
  for (const [name, value] of entries) style.setProperty(name, value);
  return () => {
    for (const [name] of entries) style.removeProperty(name);
  };
}
