import type { PreviewSound } from "../../tabletop/scene/animationPreview.ts";
import { labels, type Mix } from "../../tabletop/audio/mix.ts";
import { themes } from "../../tabletop/motion/effectLibrary.ts";

export function describeSounds(sounds: PreviewSound[], mix: Mix) {
  const counts = new Map<string, number>();
  for (const cue of sounds) {
    const name = "sample" in cue ? cue.sample :
      cue.bus === "voices" ? cue.figure + " · " + cue.word :
      cue.bus === "spells" ? cue.family + " · " + themes[cue.skin].label :
      cue.bus === "cards" ? cue.action + (cue.commander ? " · commander" : "") :
      cue.firstStrike ? "first strike" : cue.blocked ? "block" : "hit";
    const label = labels[cue.bus] + " · " + name.replaceAll("_", " ") + (mix[cue.bus] ? "" : " (off)");
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  return Array.from(counts, ([key, n]) => n === 1 ? key : key + " ×" + n);
}
