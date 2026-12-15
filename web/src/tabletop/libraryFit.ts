// Dedicate the available width to real columns. The visible result
// rectangle already excludes the header, preview, filters and footer.
export function fitLibrary(
  total: number,
  width: number,
  height: number,
  gap: number,
  font: number,
  mode: "cards" | "list",
) {
  const compact = width < 420;
  if (mode === "list") {
    const maxColumns = Math.max(1, Math.floor((width + gap) / (Math.max(125, font * 10.25) + gap)));
    const desired = compact && height >= 240 ? Math.max(44, font * 3.2) : Math.max(34, font * 2.62);
    return { columns: maxColumns, height: Math.ceil(desired) };
  }
  const label = 2.35 * font + 8;
  const minWidth = Math.max(76, font * 7.25);
  const maxColumns = Math.max(1, Math.floor((width + gap) / (minWidth + gap)));
  const maxPrint = compact ? 174 : Math.min(348, 15 * font);
  const minimum = Math.min(maxPrint, Math.max(72, font * 5.9));
  let fit = { columns: maxColumns, height: Math.floor(minimum + label) };
  let best = minimum;
  for (let n = 1; n <= maxColumns; n++) {
    const rows = Math.max(1, Math.ceil(total / n));
    const h = (height + gap) / rows - gap;
    const w = (width + gap) / n - gap;
    const print = Math.min(h - label, ((w - 8) * 88) / 63, maxPrint);
    if (print < best || (print === best && n > fit.columns)) continue;
    best = print;
    fit = { columns: n, height: Math.floor(print + label) };
  }
  return fit;
}
