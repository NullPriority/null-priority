import type { CampaignCard } from "./presentation";
import { cardImageUrl } from "../cardSurface/cardSurfaceArtwork";

export function printUrl(card: CampaignCard, size: "normal" | "large" = "normal") {
  if (card.artUrl && (size === "normal" || !card.oracleId)) return card.artUrl;
  return card.oracleId ? cardImageUrl({ cid: card.oracleId, n: card.name }, size) : undefined;
}

const pigments = [
  ["#142f42","#287887","#aee0d0"], ["#3b2031","#ad5142","#ffb473"],
  ["#231e3e","#715584","#e4add1"], ["#172e2a","#3a745c","#bdd486"],
  ["#332737","#ac7542","#f5d892"], ["#14233d","#3a5599","#91d6ea"],
];

const sigils = {
  wing: "M0-54 11-16 64-38 55-15 25-7 47-5 37 12 18 11 32 23 15 30 0 53-15 30-32 23-18 11-37 12-47-5-25-7-55-15-64-38-11-16Z",
  sword: "M0-68 15-42 8 18 39 8 35 25 6 29 8 50 0 61-8 50-6 29-35 25-39 8-8 18-15-42Z",
  shield: "M-48-38 0-58 48-38 40 12 20 42 0 56-20 42-40 12Z",
  astrolabe: "M0-66 10-18 43-43 18-9 65 0 18 9 43 43 10 18 0 66-10 18-43 43-18 9-65 0-18-9-43-43-10-18Z",
  jewel: "M0-65 43-7 43 22 0 57-43 22-43-7ZM0-42-24-6 0 36 24-6Z",
  flame: "M0 54C-47 40-58 10-30-22L-23 3Q-1-13-5-61 23-46 25-15L39-29C57 3 55 40 0 54Z",
  crown: "M-49 23-63-36-29-16-25-40-8-21 0-59 8-21 25-40 29-16 63-36 49 23ZM-47 31H47V44H-47Z",
};

function symbol(card: CampaignCard) {
  const types = card.typeLine ?? "";
  const role = card.role ?? "";
  if (card.signature || types.includes("Legendary")) return sigils.crown;
  if (/Angel|Bird|Dragon|Spirit|Fairy|Faerie/.test(types)) return sigils.wing;
  if (types.includes("Creature")) return sigils.sword;
  if (/Protection|Recovery/.test(role)) return sigils.shield;
  if (types.includes("Artifact")) return sigils.jewel;
  if (/Instant|Sorcery/.test(types)) return sigils.flame;
  return sigils.astrolabe;
}

function escapeText(value: string) {
  return value.replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;");
}

function lines(text: string, width: number, count: number) {
  const words = text.split(/\s+/);
  const rows = [""];
  for (const word of words) {
    const index = rows.length-1;
    if (rows[index] && rows[index].length + 1 + word.length > width) {
      if (rows.length >= count) {
        rows[index] = rows[index].replace(/[,.;:]?$/, "…");
        break;
      }
      rows.push(word);
    } else rows[index] += (rows[index] ? " " : "") + word;
  }
  return rows.map(escapeText);
}

/** An original campaign print for the interval before an authorized image arrives, or if it is missing. */
export function campaignPrint(card: CampaignCard) {
  const key = card.oracleId ?? card.name;
  const index = Array.from(key).reduce((n,c) => (31*n+c.charCodeAt(0)) % 65521, 1);
  const [dark,mid,light] = pigments[index % pigments.length];
  const names = lines(card.name,24,2);
  const type = lines(card.typeLine ?? card.role ?? "",32,1)[0];
  const cost = escapeText(card.manaCost ?? "");
  const rules = lines(card.rulesText ?? "",35,5);
  const stats = card.power != null && card.toughness != null ? escapeText(card.power + "/" + card.toughness) : "";
  const rays = Array.from({ length: 12 },(_,i) =>
    `<path transform="rotate(${i*30})" d="M0-95l9-37-9-12-9 12Z" />`).join("");
  const peaks = Array.from({ length: 17 },(_,i) =>
    `L${i*24} ${245+((i+2)*index % 57)}`).join("");
  const design = `<svg xmlns="http://www.w3.org/2000/svg" width="432" height="604" viewBox="0 0 432 604">
    <defs>
      <linearGradient id="s" x2="0" y2="1"><stop stop-color="${dark}"/><stop offset=".8" stop-color="${mid}"/><stop offset="1" stop-color="${light}"/></linearGradient>
      <linearGradient id="g" x2=".8" y2="1"><stop stop-color="#d59645"/><stop offset=".38" stop-color="#fff1ab"/><stop offset=".95" stop-color="#eda256"/></linearGradient>
      <clipPath id="p"><rect x="24" y="98" width="384" height="244" /></clipPath>
    </defs>
    <rect width="432" height="604" rx="22" fill="#10151b"/>
    <rect x="12" y="12" width="408" height="580" rx="13" fill="${dark}" stroke="url(#g)" stroke-width="4"/>
    <rect x="22" y="22" width="388" height="550" rx="8" fill="#f4e8ce"/>
    <g font-family="Georgia,serif" fill="${dark}">
      ${names.map((row,i)=>`<text x="36" y="${(names.length === 1 ? 69 : 51)+i*29}" font-size="${names.length === 1 ? 28 : 25}" font-weight="bold" textLength="${Math.min(359,row.length*14.5)}" lengthAdjust="spacingAndGlyphs">${row}</text>`).join("")}
      <g clip-path="url(#p)">
        <rect x="22" y="97" width="388" height="248" fill="url(#s)"/>
        <path fill="${dark}" opacity=".86" transform="translate(24)" d="M0 367 ${peaks}V367Z"/>
        <path d="M12 321L126 270 256 328 337 293 421 312V342H12Z"/>
        <g transform="translate(216 213)">
          <g transform="rotate(${index%30})" stroke="${light}" fill="${light}" fill-opacity=".22" opacity=".6">${rays}</g>
          <circle r="101" fill="none" stroke="#f5d98c" stroke-width="4" stroke-dasharray="1 7"/>
          <circle r="92" fill="${mid}" stroke="url(#g)" stroke-width="3"/>
          <circle r="82" fill="${dark}" stroke="${light}" stroke-width="1.6"/>
          <path fill="url(#g)" fill-rule="evenodd" d="${symbol(card)}"/>
          <path fill="#fff1cb" d="M0-18 4-4 19 0 4 4 0 18-4 4-19 0-4-4Z"/>
        </g>
        <path fill="none" stroke="url(#g)" stroke-width="4" d="M24 114l34 34 32-34M342 114l34 34 32-34M24 320l34-34 32 34m252 0 34-34 32 34"/>
      </g>
      <rect x="22" y="342" width="388" height="46" fill="${mid}"/>
      <text x="37" y="373" fill="#fff4d6" font-size="21" font-weight="bold" textLength="${Math.min(type.length*11.3,355)}" lengthAdjust="spacingAndGlyphs">${type}</text>
      ${rules.map((row,i)=>`<text x="38" y="${421+i*24}" font-size="20" textLength="${Math.min(352,row.length*9.3)}" lengthAdjust="spacingAndGlyphs">${row}</text>`).join("")}
      <text x="37" y="553" font-size="20" font-weight="bold">${cost}</text>
      <text x="397" y="555" text-anchor="end" font-size="24" font-weight="bold">${stats}</text>
    </g>
    <text x="216" y="588" text-anchor="middle" font-size="11" font-family="sans-serif" letter-spacing="3" fill="#f5d892">THE EMBER MARCH</text>
  </svg>`;
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(design);
}
