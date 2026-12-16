import type {Group} from "three";

export type LivingCue = "touch" | "burn" | "wrath" | "arrival" | "visitor" | "rest";
export type LivingSet = {
  root: Group;
  route?: {
    left: Group; span:number; heading:number;
    point(f:number,y:number,z?:number):[number,number,number];
  };
  ambient?: boolean;
  /** Local time and normalized progress. Idle visitors get seven seconds. */
  pose(time: number, kind: LivingCue, progress: number, story?: number, turn?: number): void;
};
