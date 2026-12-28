import type { JsonValue } from "../../generated/protocol.ts";
import type { ProjectedView } from "../../protocol.ts";
import { allowed, themes, type Loadout, type StyleSlot } from "../motion/effectLibrary.ts";
import { cardMotionCases, cardMotionFrames } from "./cardMotionCases.ts";
import { entryCases, entryFrames } from "./entryCases.ts";
import type { ArrivalStyle } from "../arrivalAppearance";
import { playerMotionCases } from "./playerMotionCases";
import { normalizeCardFaces, reviewFace, supplementTable } from "./fixtureRoster.ts";

type Row = Record<string, JsonValue>;
const object = (v: JsonValue): Row => v && typeof v === "object" && !Array.isArray(v) ? v : {};
export type MotionCase = {
  id: string; group: string; title: string; durationMs: number; figure?: typeof playerMotionCases[number]["figure"];
  gesture?: string; key: string; effects?: Loadout; arrival?: ArrivalStyle; kind: "Cards" | "Entries" | "Players" | "Effects";
};
const cards: MotionCase[] = cardMotionCases.map(item => ({...item, key: item.id, id:"card/"+item.id, kind:"Cards"}));
const gestures: MotionCase[] = playerMotionCases.map(item => ({...item,key:item.id,gesture:item.name,kind:"Players"}));
const combat: MotionCase[] = [
  ["attack", "Declare attackers"], ["block","Declare blockers"], ["unblocked","Unblocked hit"],
  ["blocked","Attacker meets a blocker"], ["first-strike","First strike"], ["combat-death","Lethal combat damage"],
  ["commander-hit","Commander damage"], ["pulse","Damage to each opponent"], ["drain","Each opponent loses life"],
].map(([key,title])=>({id:"effect/"+key,group:"Combat & life",key,title,kind:"Effects",durationMs:2600}));
const slots: [string,StyleSlot,string][] = [
  ["blast","damage","Mass damage"], ["damage","damage","Damage to a creature"], ["bolt","damage","Damage to a player"],
  ["sweep","destroy","Board-wide destruction"], ["destroy","destroy","Destroy a permanent"],
  ["banish","exile","Board-wide exile"], ["exile","exile","Exile a permanent"],
  ["counter","counter","Counterspell"], ["restore","restore","Gain life"], ["resolve","resolve","Resolution"],
  ["cast","resolve","Cast a spell"], ["enhance","restore","Place a counter"],
];
const looks: MotionCase[] = slots.flatMap(([key,slot,group]) => allowed[slot].map(skin => ({
  key, group, title:group+" · "+themes[skin].label, id:"effect/"+key+"/"+skin, kind:"Effects" as const,
  durationMs: ["blast","sweep","banish"].includes(key)?3150:2650, effects:{[slot]:skin},
})));
export const allCases: MotionCase[] = [...cards, ...entryCases, ...combat, ...looks, ...gestures];
export const shortList = [
  "card/draw","card/cast-remote","card/discard-many","card/put-back","card/search-shuffle","card/top-exile","card/top-exile-many","card/grave-exile","card/battle","card/siege-exile",
  "card/siege-cast","card/siege-return","card/ability","card/copy","card/tokens","card/equip","card/commander","card/cast","card/control",
  "entry/green","entry/commander-green","entry/mana-0","entry/mana-10","entry/style-frost",
  "effect/blocked","effect/first-strike","effect/combat-death","card/restore","card/life-permanent","card/life-fallback","card/counter","card/resolve",
  "card/destroy","card/grave-exile-many","effect/blast/flame","effect/sweep/stone","effect/banish/star","effect/pulse","effect/drain",
  "player/keeper/hello","player/ram/cameo","player/moth/celebrate","player/golem/visitor",
].map(id=>allCases.find(row=>row.id===id)).filter((a):a is MotionCase=>!!a);

export function reviewBase(input: ProjectedView) {
  const base = supplementTable(input, "scene/dungeon", false);
  base.decision=null;
  base.events=[]; base.fullSnapshot=true; base.viewRevision=1; base.packetNumber=1; base.viewHash="animation-start";
  delete base.receivedAt;
  base.state.turn={seq:7,number:7,phase:"precombat_main",step:"main",active:"A",priority:"A",passes:[]};
  base.state.stack=[];
  for (const seat of Object.values(object(base.state.players))) {
    const row=object(seat);
    delete row.dungeon_journey; delete row.dungeon_room_v1;
    row.cmd=(row.cmd as Row[]).filter(c=>!!c.cmd);
    row.lib_n=82;
  }
  return normalizeCardFaces(base);
}

const members=(view:ProjectedView, seat:string)=>object(object(view.state.players)[seat]);
function fxFrames(key: string, table: ProjectedView): [ProjectedView, ProjectedView] {
  const before=structuredClone(table);
  const actors=["A","B","C","D"];
  const player=(v:ProjectedView, id:string)=>members(v,id);
  const units=(v:ProjectedView, id:string)=>(player(v,id).bf as Row[]).filter(c=>String(c.t).includes("Creature"));
  const attacker=units(before,"A")[0], defender=units(before,"B")[0];
  const attacking=String(attacker.id), blocking=String(defender.id);
  function replaceBody(card: Row, face: Row) {
    for (const key of Object.keys(card)) delete card[key];
    Object.assign(card, face);
  }
  if (key==="first-strike" || key==="combat-death") {
    replaceBody(attacker,reviewFace("Jor Kadeen, the Prevailer",attacking));
  } else if (key==="commander-hit") {
    const seat = player(before,"A");
    const [commander,...remaining] = seat.cmd as Row[];
    if (commander) {
      replaceBody(attacker,{...commander,id:attacking});
      seat.cmd = remaining;
    }
  }
  delete attacker.summoning_sick;
  // Aarakocra Sneak flies, so the blocking creature needs reach.
  if (["block","blocked","combat-death","damage"].includes(key)) {
    replaceBody(defender,reviewFace("Dwynen, Gilt-Leaf Daen",blocking,"B"));
  }
  const isCombat=["attack","block","unblocked","blocked","first-strike","commander-hit","combat-death"].includes(key);
  const isMass=key==="blast";
  const isBlocked=["block","blocked","combat-death"].includes(key);
  const spell = isCombat ? undefined : reviewFace(isMass ? "Blasphemous Act" : "Lightning Bolt", "A969");
  if (spell && key!=="pulse") before.state.stack=[{...spell,id:"S970",kind:"spell",ctl:"A"}];
  if (isCombat) {
    before.state.turn={seq:7,number:7,phase:"combat",step:key==="attack"?"declare_attackers":
      key==="block"?"declare_blockers":"combat_damage",active:"A",priority:"A"};
    if(key==="commander-hit") attacker.cmd=1;
    if(key!=="attack") {
      attacker.attacking="B"; attacker.tap=1;
      before.state.combat={atk:{[attacking]:"B"},blk:isBlocked && key!=="block"?{[blocking]:[attacking]}:{}};
    }
  }
  const after=structuredClone(before);
  after.fullSnapshot=false;after.packetNumber++;after.viewRevision++;after.baseViewHash=before.viewHash;after.viewHash="end-"+key;
  const emit=(code:string,fields:Row={},seat="A")=>after.events.push({c:code,id:after.events.length+1,pub:true,a:seat,s:code,...fields});
  function hurt(seat:string,amt:number) {const p=player(after,seat);p.life=Number(p.life)-amt;}
  function remove(card: Row,seat:string,zone:string) {
    const p=player(after,seat);
    p.bf=(p.bf as Row[]).filter(c=>c.id!==card.id);
    const list=[...(p[zone] as Row[]??[]),{...card,incarnation:Number(card.incarnation??1)+1}];
    p[zone]=list; p[zone+"_n"]=list.length;
  }
  const motion=(kind:string,fields:Row)=>({motion:{kind,v:1,...fields}});
  if(isCombat){
    if(key==="attack" || key==="block"){
      const block=key==="block";
      after.state.combat={atk:{[attacking]:"B"},blk:block?{[blocking]:[attacking]}:{}};
      const changed=units(after,block?"B":"A")[0];
      if(block) changed.blocking=[attacking];else {changed.attacking="B"; changed.tap=1;}
      emit(block?"combat.block":"combat.attack",{cards:[changed]},block?"B":"A");
    }else{
      const amount=Number(attacker.p)||3;
      const target=isBlocked?{kind:"card",ref:blocking}:{kind:"seat",ref:"B"};
      const first=key==="first-strike" || key==="combat-death";
      const hits = [{source:{kind:"card",ref:attacking},recipient:target,amount}];
      if (isBlocked && !first) {
        const damage=Number(defender.p);
        hits.push({source:{kind:"card",ref:blocking},recipient:{kind:"card",ref:attacking},amount:damage});
        units(after,"A")[0].dmg=damage;
      }
      emit("combat.damage",motion("hits",{turn:7,step:first?1:2,firstStrike:first,hits}));
      if(!isBlocked)hurt("B",amount);
      else if(key==="combat-death") {remove(defender,"B","gy");emit("state.creatures_died",{cards:[defender]},"B");}
      else units(after,"B")[0].dmg=amount;
      if(key==="commander-hit")player(after,"B").cmd_dmg=[{cid:attacker.cid,owner:"A",n:attacker.n,amount}];
    }
  }else if(key==="pulse") {
    const hits=actors.slice(1).map(ref=>({recipient:{kind:"seat",ref},amount:3}));
    actors.slice(1).forEach(seat=>hurt(seat,3));
    emit("effect.damage",motion("effect_damage",{hits,each_opponent:true}));
  }else if(spell){
    const source={v:1,kind:"spell",label:spell.n};
    if(isMass){
      const hits:Row[]=[];
      for(const seat of actors) for(const card of units(before,seat)) {
        remove(card,seat,"gy");
        hits.push({recipient:{kind:"card",ref:card.id},amount:13});
        emit("zone.move",{...motion("depart",{ref:card.id,seat,to:"gy"}),source});
      }
      if(hits.length) {
        emit("effect.damage.fixed_set",{...motion("effect_damage",{hits}),source});
        emit("state.creatures_died",{cards:actors.flatMap(seat=>units(before,seat))});
      }
    } else {
      const to=key==="bolt"?{kind:"seat",ref:"B"}:{kind:"card",ref:blocking};
      emit("effect.damage",{...motion("effect_damage",{hits:[{recipient:to,amount:3}]}),source});
      if(key==="bolt")hurt("B",3);else units(after,"B")[0].dmg=3;
    }
    const a=player(after,"A");
    a.gy=[...(a.gy as Row[]??[]),spell];a.gy_n=(a.gy as Row[]).length;
    after.state.stack=[];
    emit("stack.resolve",motion("stack",{ref:"S970",arrival:{seat:"A",zone:"gy",ref:spell.id}}));
  }
  return [before, after];
}

export function animationFrames(item: MotionCase, base: ProjectedView) {
  if (item.kind==="Players") return [base,base] as const;
  if (item.kind==="Entries") return entryFrames(item.key,base).map(normalizeCardFaces);
  const pair=item.kind==="Effects" && item.key!=="drain" && (combat.some(c=>c.key===item.key)||["blast","damage","bolt"].includes(item.key))
    ? fxFrames(item.key,base) : cardMotionFrames(item.key,base);
  return pair.map(normalizeCardFaces);
}
