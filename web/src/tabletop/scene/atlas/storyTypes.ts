import type { World } from "../worlds";
export type StoryEvent = "idle" | "land" | "cast" | "resolve" | "edge" | "elimination" | "victory";
export type StoryProps = Readonly<{
  world: World;
  event: StoryEvent;
  serial: number;
  focal?: {x:number; y:number};
  id: string;
}>;
