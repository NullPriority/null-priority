import type { Profile } from "./DeckTypography";
import type { ArtworkFace } from "./ArtworkCardFace";
import { glyphFor } from "./ManaText";
import { manaOutlineFromArtwork, roundGoldBevel } from "./overartFinish";
import { overartTrim, type OverartLetteringLayout } from "./overartGeometry";
import { proxyRulesText } from "./proxyRulesText";
import { drawOriginalPicture, type PicturePlacement } from "./overartSourcePicture";
import { extractPrintedGoldTitle, type TitleBounds } from "./printedTitle";
import { portraitCanvasSize, portraitPlacement, printPngDataUrl } from "./printPortrait";
import { drawSubtitleInk } from "./subtitleInk";

type Layer = { label: string; png: string };
type Glyph = { text: string; family?: string; ink: string; circle: string };
type WordRun = { text: string; glyph?: Glyph; width: number };
export type LetteringProofRows = {
  title_top: number; title_left: number; title_right: number; type_top: number;
  subtitle_left: number; subtitle_center: number; rules_top: number;
};

const ink = "#171109";
const bodyFont = '"Matrix II Book", "Matrix II", "Times New Roman", Georgia, serif';
const typeFont = '"ITC Stone Serif", "Times New Roman", Georgia, serif';

function drawing(width: number, height: number) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser could not create a lettering layer.");
  ctx.fontKerning = "normal";
  return { canvas, ctx };
}

function smallCaps(ctx: CanvasRenderingContext2D, text: string, size: number, family: string, ratio: number) {
  const runs: { text: string; font: string; x: number; ascent: number }[] = [];
  const fullFont = `bold ${size}px ${family}`;
  const smallFont = `bold ${size * ratio}px ${family}`;
  let width = 0;
  let ascent = 0;
  let descent = 0;
  let inkLeft = Infinity, inkRight = -Infinity;
  for (const span of text.match(/\p{Ll}+|[^\p{Ll}]+/gu) ?? []) {
    const font = /^\p{Ll}/u.test(span) ? smallFont : fullFont;
    const capitals = span.toUpperCase();
    ctx.font = font;
    const metrics = ctx.measureText(capitals);
    const previous = runs.at(-1);
    const previousLetter = previous?.text.at(-1);
    const nextLetter = capitals[0];
    if (previousLetter && /\p{L}/u.test(previousLetter) && /\p{L}/u.test(nextLetter)) {
      ctx.font = smallFont;
      width += ctx.measureText(previousLetter + nextLetter).width
        - ctx.measureText(previousLetter).width - ctx.measureText(nextLetter).width;
    }
    runs.push({ text: capitals, font, x: width, ascent: metrics.actualBoundingBoxAscent });
    inkLeft = Math.min(inkLeft, width - metrics.actualBoundingBoxLeft);
    inkRight = Math.max(inkRight, width + metrics.actualBoundingBoxRight);
    width += metrics.width;
    ascent = Math.max(ascent, metrics.actualBoundingBoxAscent);
    descent = Math.max(descent, metrics.actualBoundingBoxDescent);
  }
  return { runs, width, ascent, descent, inkLeft, inkRight };
}

function drawSmallCaps(ctx: CanvasRenderingContext2D, line: ReturnType<typeof smallCaps>,
  x: number, y: number, maxWidth: number, treatment: "ink" | "gold" | "embossed" = "ink", alignInk = false) {
  const widthScale = treatment === "embossed" ? .64 : 1;
  const scale = Math.min(widthScale, maxWidth / Math.max(1, line.width));
  const left = alignInk || treatment === "embossed" ? x - line.inkLeft * scale : x;
  const top = treatment === "embossed" ? y - (line.ascent + line.descent) / 2 : y;
  ctx.save();
  ctx.translate(left, top + line.ascent);
  ctx.scale(scale, 1);
  const mask = treatment === "embossed" ? drawing(ctx.canvas.width, ctx.canvas.height).ctx : undefined;
  if (mask) {
    mask.setTransform(ctx.getTransform());
    mask.textBaseline = ctx.textBaseline;
    mask.textAlign = ctx.textAlign;
  }
  if (treatment !== "ink") {
    for (const run of line.runs) {
      ctx.font = run.font;
      ctx.strokeText(run.text, run.x, 0);
    }
  }
  for (const run of line.runs) {
    ctx.font = run.font;
    if (treatment === "embossed" && run.ascent > 0) {
      const gold = ctx.createLinearGradient(0, -run.ascent, 0, 0);
      gold.addColorStop(0, "#ffedaa");
      gold.addColorStop(.31, "#f9d77a");
      gold.addColorStop(.59, "#edbd53");
      gold.addColorStop(1, "#bd8126");
      ctx.fillStyle = gold;
    }
    ctx.fillText(run.text, run.x, 0);
    if (mask) {
      mask.font = run.font;
      mask.fillText(run.text, run.x, 0);
    }
  }
  ctx.restore();
  const bounds = { left: left + line.inkLeft * scale, right: left + line.inkRight * scale, top,
    bottom: top + line.ascent + line.descent };
  if (mask) roundGoldBevel(ctx, mask, bounds);
  return bounds;
}

async function decodeFile(file: File) {
  if (file.size > 5 * 1024 * 1024) throw new Error("Choose an artwork image no larger than 5 MiB.");
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    return image;
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function loadGlyphs(text: string) {
  const result = new Map<string, Glyph>();
  const probe = document.createElement("i");
  probe.hidden = true;
  document.body.append(probe);
  try {
    for (const token of new Set(text.match(/\{[^{}]+\}/gu))) {
      const glyph = glyphFor(token.slice(1, -1).toUpperCase());
      if (!glyph) continue;
      probe.className = "ms ms-cost ms-" + glyph[0];
      const character = getComputedStyle(probe, "::before").content;
      if (character === "none" || character === "normal") continue;
      const computed = getComputedStyle(probe);
      result.set(token, { text: character.slice(1, -1), family: computed.fontFamily,
        ink: computed.color, circle: computed.backgroundColor });
    }
  } finally {
    probe.remove();
  }
  await Promise.all([...new Set([...result.values()].map(glyph => glyph.family))]
    .filter(family => family).map(family => document.fonts.load("24px " + family)));
  return result;
}

function drawGlyph(ctx: CanvasRenderingContext2D, glyph: Glyph, x: number, y: number, size: number, outline?: string) {
  ctx.save();
  const center = x + size / 2;
  const disk = (radius: number, color: string) => {
    ctx.beginPath();
    ctx.arc(center, y, radius * size, 0, 2 * Math.PI);
    ctx.fillStyle = color;
    ctx.fill();
  };
  if (outline) disk(.565, outline);
  const circle = glyph.circle === "rgba(0, 0, 0, 0)" || glyph.circle === "transparent" ? "#eee0c7" : glyph.circle;
  disk(.5, circle);
  if (!outline) {
    ctx.strokeStyle = "#23190f";
    ctx.lineWidth = size * .04;
    ctx.stroke();
  }
  ctx.fillStyle = glyph.ink;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = size * .78 + "px " + (glyph.family ?? bodyFont);
  ctx.fillText(glyph.text, center, y + size * .03);
  ctx.restore();
}

function layoutRules(ctx: CanvasRenderingContext2D, rules: string, frameWidth: number, size: number,
  glyphs: Map<string, Glyph>) {
  const lines: WordRun[][] = [];
  for (const paragraph of rules.split(/\r?\n/u).filter(line => line.trim())) {
    let line: WordRun[] = [];
    let used = 0;
    for (const word of paragraph.trim().split(/\s+/u)) {
      const segments = word.split(/(\{[^{}]+\})/gu).filter(Boolean).map(text => {
        const glyph = glyphs.get(text);
        return { text, glyph, width: glyph ? size + 2 : ctx.measureText(text).width };
      });
      const wordWidth = segments.reduce((sum, segment) => sum + segment.width, 0);
      if (wordWidth > frameWidth) return undefined;
      const space = ctx.measureText(" ").width;
      if (used && used + space + wordWidth > frameWidth) {
        lines.push(line);
        line = [];
        used = 0;
      }
      if (used) {
        line.push({ text: " ", width: space });
        used += space;
      }
      line.push(...segments);
      used += wordWidth;
    }
    lines.push(line);
  }
  return lines;
}

function writeRules(ctx: CanvasRenderingContext2D, rules: string, h: number, glyphs: Map<string, Glyph>,
  left: number, right: number, top: number, bottom: number, compact: boolean,
  treatment?: { family: string; color: string; stroke?: string; preferred?: number; minimum?: number; leading?: number }) {
  const boxWidth = right - left;
  ctx.fillStyle = treatment?.color ?? ink;
  ctx.textBaseline = compact ? "alphabetic" : "top";
  for (let size = Math.round(h * (treatment?.preferred ?? (compact ? .020 : .024))); size >= Math.round(h * (treatment?.minimum ?? .014)); size--) {
    ctx.font = size + "px " + (treatment?.family ?? bodyFont);
    const lines = layoutRules(ctx, rules, boxWidth, size, glyphs);
    const metrics = ctx.measureText("Hgjpqy");
    const inkHeight = metrics.actualBoundingBoxAscent + metrics.actualBoundingBoxDescent;
    const pitch = compact ? Math.max(Math.round(size * (treatment?.leading ?? .96)), Math.ceil(inkHeight) + 1) : Math.ceil(size * 1.1);
    if (!lines || (compact ? (lines.length - 1) * pitch + inkHeight : lines.length * pitch) > bottom - top) continue;
    lines.forEach((line, index) => {
      let x = left;
      const y = top + index * pitch;
      for (const run of line) {
        if (run.glyph) drawGlyph(ctx, run.glyph, x, y + size * .52, size * .91);
        else {
          const baseline = y + (compact ? metrics.actualBoundingBoxAscent : 0);
          if (treatment?.stroke) {
            ctx.strokeStyle = treatment.stroke;
            ctx.lineWidth = Math.max(1, size * .10);
            ctx.lineJoin = "round";
            ctx.strokeText(run.text, x, baseline);
          }
          ctx.fillText(run.text, x, baseline);
        }
        x += run.width;
      }
    });
    return top + lines.length * pitch;
  }
  throw new Error("The entire rules text will not fit the selected rules panel.");
}

function erasePrintedDivider(ctx: CanvasRenderingContext2D, source: number, textLeft: number, textRight: number) {
  const { width: w, height: h } = ctx.canvas;
  const radius = Math.max(5, Math.ceil(h * .008));
  const top = Math.round(source * h) - radius;
  const left = Math.max(0, Math.floor(w * (textLeft - .045)));
  const span = Math.min(w, Math.ceil(w * (textRight + .04))) - left;
  const image = ctx.getImageData(left, top, span, 2 * radius + 1);
  const { data, height } = image;
  const rowLightness = (y: number) => {
    let sum = 0;
    const start = Math.floor(span * .29), end = Math.ceil(span * .71);
    for (let x = start; x < end; x++) {
      const i = (y * span + x) * 4;
      sum += .23 * data[i] + .65 * data[i + 1] + .12 * data[i + 2];
    }
    return sum / (end - start);
  };
  const rows = Array.from({ length: height }, (_, y) => rowLightness(y));
  const paper = (rows[0] + rows[height - 1]) / 2;
  const darkest = rows.indexOf(Math.min(...rows));
  let first = darkest, last = first;
  if (first === 0 || first === height - 1 || paper - rows[first] < 22) return false;
  while (first > 1 && rows[first - 1] < paper - 2.5) first--;
  while (last < height - 2 && rows[last + 1] < paper - 2.5) last++;
  if (last - first > Math.ceil(.005 * h)) return false;
  const halo = Math.max(2, Math.round(.0033 * h));
  first = Math.max(1, first - halo);
  last = Math.min(height - 2, last + halo);
  for (let x = 0; x < span; x++) {
    const before = x * 4;
    const after = ((height - 1) * span + x) * 4;
    const core = (darkest * span + x) * 4;
    if (data[before + 1] < 132 || data[after + 1] < 132
      || data[core + 1] > Math.min(data[before + 1], data[after + 1]) - 11) continue;
    for (let y = first; y <= last; y++) {
      const blend = y / (height - 1);
      const pixel = (y * span + x) * 4;
      for (let c = 0; c < 3; c++) data[pixel + c] = data[before + c] + (data[after + c] - data[before + c]) * blend;
    }
  }
  ctx.putImageData(image, left, top);
  return true;
}

export async function composeTransparentCard(backingFile: File, foregroundFile: File | undefined, face: ArtworkFace,
  title: string, rowPercent: number, titleSource?: { file: File; bounds: TitleBounds },
  overartLayout?: OverartLetteringLayout, inset = 0, originalPicture?: { file: File; placement: PicturePlacement },
  underprintFile?: File) {
  if (!(rowPercent >= 8 && rowPercent <= 25)) throw new Error("Choose a valid subtitle position.");
  const titleLeft = overartLayout ? overartLayout.titleLeft / 100 : .074;
  const titleCenterY = overartLayout ? overartLayout.titleCenterY / 100 : .062;
  const titleHeight = overartLayout ? overartLayout.titleHeight / 100 : .036;
  const typeTop = overartLayout ? overartLayout.typeTop / 100 : .751;
  let statsDivider = overartLayout ? overartLayout.statsDivider / 100 : .91;
  const rulesLeft = overartLayout ? overartLayout.rulesLeft / 100 : .084;
  const rulesRight = overartLayout ? overartLayout.rulesRight / 100 : .914;
  const manaRight = overartLayout ? overartLayout.manaRight / 100 : .94;
  const manaRow = overartLayout ? overartLayout.manaRow / 100 : rowPercent / 100;
  const subtitleAnchor = overartLayout ? overartLayout.subtitleLeft / 100 : .07;
  if (!(titleCenterY >= .035 && titleCenterY <= .108 && titleHeight >= .021 && titleHeight <= .043
    && titleLeft >= .045 && titleLeft <= .24 && typeTop >= .64 && typeTop <= .85
    && statsDivider >= .83 && statsDivider <= .945 && statsDivider - typeTop >= .065
    && rulesLeft >= .045 && rulesLeft <= .24 && rulesRight >= .86 && rulesRight <= .97 && manaRight >= .42 && manaRight <= .96
    && manaRow >= .07 && manaRow <= .25 && subtitleAnchor >= .045 && subtitleAnchor <= .30)) {
    throw new Error("Set the title and rules positions within the blank, with room below the type line.");
  }
  const rulesText = proxyRulesText(face.oracle_text, face.name, title);
  const [backing, foreground, glyphs, printedTitle, original, underprint] = await Promise.all([
    decodeFile(backingFile), foregroundFile ? decodeFile(foregroundFile) : undefined, loadGlyphs(face.mana_cost + rulesText),
    titleSource ? decodeFile(titleSource.file) : undefined,
    originalPicture ? decodeFile(originalPicture.file) : undefined,
    underprintFile ? decodeFile(underprintFile) : undefined,
  ]);
  const fullWidth = backing.naturalWidth, fullHeight = backing.naturalHeight;
  const trim = overartTrim(fullWidth, fullHeight, inset);
  const { width: w, height: h, pixelsPerMillimetre } = portraitCanvasSize(trim.width, trim.height);
  if (trim.width < 250 || trim.height < 350 || fullWidth > 4096 || fullHeight > 4096 ||
      w > 4096 || h > 4096 || Math.max(fullWidth * fullHeight, w * h) > 8_000_000) {
    throw new Error("Choose a portrait backing from 250 × 350 pixels through the artwork size limit.");
  }
  if (foreground && (foreground.naturalWidth !== fullWidth || foreground.naturalHeight !== fullHeight)) {
    throw new Error("The foreground PNG must match the backing dimensions.");
  }
  if (underprint && (!overartLayout || underprint.naturalWidth !== fullWidth || underprint.naturalHeight !== fullHeight)) {
    throw new Error("The rules underprint PNG must match the Overframe backing dimensions.");
  }
  const result = drawing(w, h);
  const view = portraitPlacement(trim.width, trim.height, w, h);
  const expandedWidth = Math.round(fullWidth * view.width / trim.width);
  const expandedHeight = Math.round(fullHeight * view.height / trim.height);
  if (inset && (expandedWidth > 4096 || expandedHeight > 4096 || expandedWidth * expandedHeight > 8_000_000)) {
    throw new Error("The expanded artwork exceeds the artwork size limit.");
  }
  const expanded = inset ? drawing(expandedWidth, expandedHeight).ctx : undefined;
  expanded?.drawImage(backing, 0, 0, expandedWidth, expandedHeight);
  const drawTrim = (ctx: CanvasRenderingContext2D, image: HTMLImageElement) => ctx.drawImage(
    image, trim.left, trim.top, trim.width, trim.height, view.left, view.top, view.width, view.height,
  );
  const drawExpanded = (layer: HTMLCanvasElement) => expanded?.drawImage(
    layer, view.left, view.top, view.width, view.height,
    trim.left * expandedWidth / fullWidth, trim.top * expandedHeight / fullHeight,
    trim.width * expandedWidth / fullWidth, trim.height * expandedHeight / fullHeight,
  );
  const layers: Layer[] = [];
  const push = (label: string, layer: HTMLCanvasElement, lettering = true) => {
    const png = layer.toDataURL("image/png");
    layers.push({ label, png });
    result.ctx.drawImage(layer, 0, 0);
    if (lettering) drawExpanded(layer);
  };
  const art = drawing(w, h);
  if (view.width < w || view.height < h) {
    art.ctx.fillStyle = "#111827";
    art.ctx.fillRect(0, 0, w, h);
  }
  drawTrim(art.ctx, backing);
  const stat = face.power != null && face.toughness != null ? face.power + "/" + face.toughness
    : face.loyalty ?? face.defense;
  const sourceDivider = overartLayout?.sourceDivider;
  let redrawnDivider = false;
  if (stat && sourceDivider !== undefined && Math.abs(sourceDivider / 100 - statsDivider) > .004) {
    redrawnDivider = erasePrintedDivider(art.ctx, sourceDivider / 100, rulesLeft, rulesRight);
    if (redrawnDivider) drawExpanded(art.canvas);
    else statsDivider = sourceDivider / 100;
  }
  push("Artwork backing", art.canvas, false);
  if (original && originalPicture) {
    const sourceLayer = drawing(w, h);
    drawOriginalPicture(sourceLayer.ctx, original, originalPicture.placement, typeTop - .017);
    push("Original picture", sourceLayer.canvas);
  }
  if (foreground) {
    const artFront = drawing(w, h);
    drawTrim(artFront.ctx, foreground);
    push("Foreground artwork", artFront.canvas, false);
    expanded?.drawImage(foreground, 0, 0, expandedWidth, expandedHeight);
  }
  if (underprint) {
    const x = rulesLeft * w;
    const y = (typeTop - .014) * h;
    const width = (rulesRight - rulesLeft) * w;
    const height = (Math.min(.965, statsDivider + .045) * h) - y;
    const subject = drawing(w, h);
    subject.ctx.beginPath();
    subject.ctx.roundRect(x, y, width, height, .008 * w);
    subject.ctx.clip();
    drawTrim(subject.ctx, underprint);
    push("Rules underprint", subject.canvas);
    const paper = drawing(w, h);
    paper.ctx.beginPath();
    paper.ctx.roundRect(x, y, width, height, .008 * w);
    paper.ctx.fillStyle = "rgba(236, 217, 185, 0.84)";
    paper.ctx.fill();
    push("Rules paper", paper.canvas);
  }

  const cost = face.mana_cost.match(/\{[^{}]+\}/gu) ?? [];
  const step = Math.min(.048 * w, (overartLayout ? .27 : .43) * w / Math.max(1, cost.length));
  const size = step * (overartLayout ? .78 : .9);
  const manaLeft = manaRight * w - (cost.length - 1) * step - size * (overartLayout ? 1.095 : 1);
  const manaOutline = overartLayout && cost.length
    ? manaOutlineFromArtwork(result.ctx, manaLeft + size / 2, h * manaRow, size, step, cost.length) : undefined;

  const header = drawing(w, h);
  const name = title.trim() || face.name;
  let titleBounds = { top: titleCenterY * h, left: .055 * w, right: .865 * w };
  if (printedTitle && titleSource) {
    extractPrintedGoldTitle(printedTitle, header.ctx, titleSource.bounds);
    titleBounds = { top: titleSource.bounds.top * h / 100, left: titleSource.bounds.left * w / 100,
      right: titleSource.bounds.right * w / 100 };
  } else {
    header.ctx.textBaseline = "alphabetic";
    const headFont = '"Matrix II", "Times New Roman", Georgia, serif';
    await document.fonts.load("bold 24px " + headFont);
    header.ctx.font = "bold 100px " + headFont;
    const capMetrics = header.ctx.measureText("H");
    const capHeight = capMetrics.actualBoundingBoxAscent + capMetrics.actualBoundingBoxDescent;
    const titleSize = Math.round(titleHeight * h * 100 / Math.max(1, capHeight));
    const titleLine = smallCaps(header.ctx, name, titleSize, headFont, .74);
    header.ctx.strokeStyle = overartLayout ? "#3b210f" : "#271b0c";
    header.ctx.lineWidth = Math.max(1, w * (overartLayout ? .0047 : .0048));
    header.ctx.lineJoin = "round";
    header.ctx.fillStyle = "#f4d45b";
    const titleWidth = overartLayout ? .925 - titleLeft : .77;
    titleBounds = drawSmallCaps(header.ctx, titleLine, titleLeft * w, titleCenterY * h, titleWidth * w,
      overartLayout ? "embossed" : "gold");
  }
  push("Title", header.canvas);

  let subtitleLeft = subtitleAnchor * w;
  if (name !== face.name) {
    const subtitle = drawing(w, h);
    const subtitleCenter = h * (rowPercent + (overartLayout ? 0 : .6)) / 100;
    const anchor = subtitleAnchor * w;
    const sharesRow = Boolean(overartLayout && cost.length && Math.abs(subtitleCenter - h * manaRow) < Math.max(size, .025 * h));
    let subtitleWidth = .30 * w;
    if (sharesRow && manaLeft > anchor + .07 * w) subtitleWidth = Math.min(subtitleWidth, manaLeft - anchor - .018 * w);
    const bounds = await drawSubtitleInk(subtitle.ctx, face.name, overartLayout ? anchor : Math.round(anchor),
      subtitleCenter, subtitleWidth, h, Boolean(overartLayout), overartLayout ? h * overartLayout.subtitleHeight / 100 : undefined);
    subtitleLeft = bounds.left;
    push("Subtitle", subtitle.canvas);
  }

  if (cost.length) {
    const mana = drawing(w, h);
    const y = h * manaRow;
    cost.forEach((token, index) => drawGlyph(mana.ctx, glyphs.get(token) ?? {
      text: token.slice(1, -1), ink: "#171109", circle: "#eee0c7",
    }, (overartLayout ? manaLeft + index * step : manaRight * w - (cost.length - index) * step), y, size, manaOutline));
    push("Mana cost", mana.canvas);
  }

  const kind = drawing(w, h);
  kind.ctx.textBaseline = "alphabetic";
  kind.ctx.fillStyle = ink;
  const type = "[" + face.type_line.replace(" — ", overartLayout ? " / " : "/") + "]";
  const typeLine = smallCaps(kind.ctx, type, Math.round(h * .0265), typeFont, .84);
  const typeLeft = overartLayout ? rulesLeft : .082;
  const typeBounds = drawSmallCaps(kind.ctx, typeLine, w * typeLeft, h * typeTop,
    w * ((overartLayout ? rulesRight : .912) - typeLeft), "ink", Boolean(overartLayout));
  push("Type", kind.canvas);

  const rulesTop = overartLayout ? typeBounds.bottom + .0035 * h : h * (typeTop + .028);
  if (rulesText) {
    const rules = drawing(w, h);
    writeRules(rules.ctx, rulesText, h, glyphs, w * rulesLeft, w * rulesRight, rulesTop,
      h * (statsDivider - .006), Boolean(overartLayout));
    push("Rules", rules.canvas);
  }

  if (stat) {
    const stats = drawing(w, h);
    if (redrawnDivider) {
      stats.ctx.fillStyle = "#392514";
      stats.ctx.fillRect(w * (rulesLeft - .012), h * statsDivider, w * (rulesRight - rulesLeft + .024), Math.max(1, h * .0018));
    }
    stats.ctx.font = "bold " + Math.round(h * .027) + "px " + typeFont;
    stats.ctx.textBaseline = "alphabetic";
    stats.ctx.textAlign = "right";
    stats.ctx.fillStyle = ink;
    const measured = stats.ctx.measureText(stat);
    const baseline = overartLayout ? h * (statsDivider + .004) + measured.actualBoundingBoxAscent : h * (statsDivider + .025);
    stats.ctx.fillText(stat, w * (overartLayout ? rulesRight : .918) - (overartLayout ? measured.actualBoundingBoxRight : 0), baseline);
    push("Printed stats", stats.canvas);
  }

  const proof: LetteringProofRows = {
    title_top: 100 * titleBounds.top / h, title_left: 100 * titleBounds.left / w, title_right: 100 * titleBounds.right / w,
    type_top: 100 * typeTop, subtitle_left: 100 * subtitleLeft / w, subtitle_center: rowPercent, rules_top: 100 * rulesTop / h,
  };
  const image = await printPngDataUrl(result.canvas, pixelsPerMillimetre);
  return { image, expandedImage: expanded?.canvas.toDataURL("image/png"), layers, proof };
}

const studioTypefaces: Record<string, string> = {
  engraved: "Georgia, serif",
  humanist: "Georgia, serif",
  "blackletter-initial": '"Old English Text MT", Georgia, serif',
  monoline: '"Segoe UI", sans-serif',
  "foil-title": "Georgia, serif",
  "wood-type": '"Rockwell", Georgia, serif',
  museum: '"Segoe UI", sans-serif',
  outlined: '"Segoe UI", sans-serif',
};

function studioInk(context: CanvasRenderingContext2D, top: number, bottom: number, left = .064, span = .8) {
  const { width, height } = context.canvas;
  const samples = context.getImageData(Math.floor(width * left), Math.floor(height * top),
    Math.floor(width * span), Math.floor(height * (bottom - top))).data;
  let light = 0, total = 0;
  for (let i = 0; i < samples.length; i += 44) {
    light += .21 * samples[i] + .72 * samples[i + 1] + .07 * samples[i + 2] > 148 ? 1 : 0;
    total++;
  }
  return light * 2 > total ? { fill: "#171713", edge: "#fff7e8" } : { fill: "#fff7e8", edge: "#111416" };
}

function studioLine(ctx: CanvasRenderingContext2D, text: string, width: number, size: number, family: string,
  x: number, center: number, color: ReturnType<typeof studioInk>, outline = false, fontWeight: number | string = 650, minScale = 0) {
  ctx.font = `${fontWeight} ${size}px ${family}`;
  let metrics = ctx.measureText(text);
  if (metrics.width > width) {
    const fitted = size * width / metrics.width;
    if (fitted < size * minScale) throw new Error("A printed line exceeds the deck’s maximum shrink. Reduce the size or allow more shrink.");
    ctx.font = `${fontWeight} ${minScale ? fitted : Math.max(12, Math.floor(fitted))}px ${family}`;
    metrics = ctx.measureText(text);
  }
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  const y = center + (metrics.actualBoundingBoxAscent - metrics.actualBoundingBoxDescent) / 2;
  if (outline) {
    ctx.lineWidth = Math.max(1, size * .055);
    ctx.lineJoin = "round";
    ctx.strokeStyle = color.edge;
    ctx.strokeText(text, x, y, width);
  }
  ctx.fillStyle = color.fill;
  ctx.fillText(text, x, y, width);
}

function statWidth(ctx: CanvasRenderingContext2D, stat: string, family: string, size: number) {
  ctx.font = "700 " + size + "px " + family;
  return ctx.measureText(stat).width;
}

/** Same transparent-ink process as Overframe, using the studio's own layout and typography. */
export async function studioLetteringPng(backing: string, face: ArtworkFace, style: string,
  options: { layout?: string; flavor?: string; typography?: Profile } = {}): Promise<string> {
  const image = await decodeFile(new File([await (await fetch(backing)).blob()], "proof.png", { type: "image/png" }));
  const { naturalWidth: w, naturalHeight: h } = image;
  const substrate = drawing(w, h);
  substrate.ctx.drawImage(image, 0, 0);
  const { ctx, canvas } = drawing(w, h);
  const title = face.display_name || face.name;
  const rules = proxyRulesText(face.oracle_text, face.name, title);
  const cost = face.mana_cost.match(/\{[^{}]+\}/gu) ?? [];
  const glyphs = await loadGlyphs(face.mana_cost + rules);
  // Existing automatic non-integrated recipes retain their original sizes and fitting.
  const profile = options.typography;
  const custom = profile && (profile.mode === "strict" || profile.family !== "serif" ||
    profile.title_case !== "canonical" || profile.title_size !== 72 || profile.type_size !== 48 ||
    profile.rules_size !== 44 || profile.stats_size !== 68 || profile.weight !== 600 ||
    profile.line_height !== 1.12 || profile.max_reduction !== 12) ? profile : undefined;
  const px = h / 1408;
  const minScale = custom ? 1 - custom.max_reduction / 100 : 0;
  const family = custom ? { serif: "Georgia, serif", sans: "Arial, sans-serif", mono: '"Courier New", monospace' }[custom.family]
    : studioTypefaces[style] ?? "Georgia, serif";
  const header = studioInk(substrate.ctx, .035, .125);
  const offset = options.layout === "side-caption";
  const artLed = offset || ["bare-inscription", "luminous-baseline", "negative-space"].includes(options.layout ?? "");
  const left = .058 * w;
  const bodyLeft = (offset ? .36 : .058) * w;
  const right = .942 * w;
  const body = studioInk(substrate.ctx, .77, .96, bodyLeft / w, (right - bodyLeft) / w);
  const pitch = Math.min(custom ? 58 * px / .88 : .046 * w, .30 * w / Math.max(1, cost.length));
  const costLeft = right - pitch * cost.length;
  const titleWidth = costLeft - left - (cost.length ? pitch * .50 : 0);
  const titleColor = style === "foil-title" ? { fill: "#f2ca74", edge: "#42280e" } : header;
  const titleSize = custom ? px * custom.title_size : h * (style === "museum" ? .031 : .038);
  const titleWeight = custom?.title_case === "small_caps" ? "small-caps " + custom.weight : custom?.weight;
  studioLine(ctx, custom?.title_case === "upper" ? title.toUpperCase() : title, titleWidth, titleSize, family,
    left, h * (face.display_name ? .059 : .075), titleColor, true, titleWeight, minScale);
  if (face.display_name) studioLine(ctx, face.name, right - left, custom ? 38 * px : h * .0205, family, left, h * .104, header, true, 550, minScale);
  cost.forEach((token, i) => {
    const glyph = glyphs.get(token);
    if (!glyph) throw new Error("A mana symbol does not have a printable glyph.");
    drawGlyph(ctx, glyph, costLeft + pitch * i, h * .064, pitch * .88);
  });
  studioLine(ctx, face.type_line, right - bodyLeft, custom ? custom.type_size * px : h * .0215, family, bodyLeft, h * .766, body, artLed, custom ? 600 : 650, minScale);
  const stat = face.power != null && face.toughness != null ? face.power + "/" + face.toughness
    : face.loyalty ?? face.defense;
  const bottom = h * (stat == null ? .97 : .936);
  const flavor = options.flavor?.trim();
  const reserve = flavor ? h * (offset ? .071 : .058) : 0;
  const rulesEnd = rules ? writeRules(ctx, rules, h, glyphs, bodyLeft, right, h * .794, bottom - reserve, true,
    { family, color: body.fill, stroke: artLed ? body.edge : undefined, preferred: custom ? custom.rules_size / 1408 : .028,
      minimum: custom ? custom.rules_size / 1408 * minScale : undefined, leading: custom?.line_height }) : h * .794;
  if (flavor) {
    const size = h * .0175;
    ctx.font = "italic " + size + "px " + family;
    const lines = layoutRules(ctx, "“" + flavor + "”", right - bodyLeft, size, new Map());
    const first = Math.max(rulesEnd + h * .007, h * .86);
    if (!lines || first + lines.length * size * 1.1 > bottom) throw new Error("Shorten the flavor text to keep the complete rules readable.");
    lines.forEach((line, index) => studioLine(ctx, line.map(run => run.text).join(""), right - bodyLeft,
      size, family, bodyLeft, first + size * (.5 + index * 1.1), body, artLed, "italic 400"));
  }
  if (stat != null) studioLine(ctx, String(stat), custom ? w * .26 : w * .14, custom ? px * custom.stats_size : h * .029,
    family, custom ? right - Math.min(w * .26, statWidth(ctx, String(stat), family, px * custom.stats_size)) : w * .808,
    h * .957, body, artLed, custom ? 700 : 650, minScale);
  return canvas.toDataURL("image/png");
}
