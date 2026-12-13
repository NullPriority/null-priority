import type {Group} from "three";

// One optional object per environment. Model is in physical table space
// (+Y is up, +Z faces the player). A motion sample must be idempotent.
export type TableRelic = {
  root: Group;
  pose: (seconds:number, pulse:number)=>void;
  anchor?: [number,number];
  radius?: number;
};
