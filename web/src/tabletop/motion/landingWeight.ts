import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import type { BoardMotion } from "./planCues.ts";

export type Mana = "W" | "U" | "B" | "R" | "G" | "C";
export type Landing = { commander:boolean; mana:Mana[]; kind:"land"|"permanent"; value:number; power:number; tint:string; shake:number };

export function landingWeight(value:number, land:boolean) {
  // CSS displacement at a 1080p table. Higher values have diminishing returns.
  return land ? .75 : 1.38 + Math.min(5.85, .6*Math.max(0,Number.isFinite(value)?value:0));
}

export function landingFor(view:BoardMotion["view"], card:Record<string,JsonValue>, land:boolean):Landing {
  const definition=typeof card.cid==="string"?record(view.definitions?.[card.cid]):{};
  const mana=card.mv??definition.mv;
  const value=land?0:typeof mana==="number"&&Number.isFinite(mana)?Math.max(0,mana):0;
  const cost=String(card.m??definition.m??"");
  const visible=!card.fd&&!card.phased_out&&typeof card.n==="string"&&card.n!=="?";
  const commander=visible&&(card.cmd===1||card.cmd===true);
  // A colourless payment isn't a colour. Respect the visible face's colours
  // (including explicit devoid) before falling back to printed mana symbols.
  const projected=card.colors??definition.colors;
  const symbols=Array.isArray(projected)?list(projected):cost.match(/[WUBRG]/g)??[];
  const colours:Mana[]=visible?["W","U","B","R","G"].filter(c=>symbols.includes(c)) as Mana[]:[];
  const signature:Mana[]=colours.length?colours:["C"];
  const tint=colours.length>1?"#ffda77":({W:"#ffe5a9",U:"#66caff",B:"#c999ff",R:"#ff8745",G:"#7df0a2"} as Record<string,string>)[colours[0]]??(land?"#a1dfd4":"#ffdc86");
  return {kind:land?"land":"permanent",commander,mana:signature,value,power:commander?1.55:land?.42:.76+Math.min(value,10)*.054,
    tint:commander?"#ffe294":tint,shake:commander?8.4:landingWeight(value,land)};
}
