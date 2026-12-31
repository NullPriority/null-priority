import { audible, getMix } from "./mix";
import { validRecording, warmIntro } from "./recordedScore";
import type { World } from "../scene/worlds";

const recordings = import.meta.glob<unknown>("./recordings/*.json", { eager: true, import: "default" });

export const mapRecording = (world: World) => recordings["./recordings/" + world + ".json"];

export function warmScore(world: World | undefined) {
  const mix = getMix();
  const track = world && audible(mix) && mix.music && mapRecording(world);
  warmIntro(world && validRecording(track, world) ? track : undefined);
}
