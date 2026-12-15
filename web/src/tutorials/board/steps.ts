import type { Topic } from "./positions";
import script from "./script.json";
export type Cue = keyof typeof script;
type Move = "cast"|"activate"|"block"|"attack";
export type Step = {
 cue?: Cue;
 focus?:string;
 inspect?:readonly string[];
 observe?:boolean;
 task:string;
 title?:string;
 body?:string;
 move?:Move;
 source?:string;
 target?:string;
 quiz?:readonly [string,string,string][];
 wait?: "resolved"|"combat"|"main"|"reply"|"dragon"|"win"|"draw";
 end?:boolean;
};
const read=(cue:Cue,focus:string,task:string):Step=>({cue,focus,task});
const cast=(source:string,task:string,cue?:Cue,target?:string):Step=>({cue,task,source,target,focus:"hand:"+source,move:"cast"});
const attack=(source:string,task:string,cue?:Cue):Step=>({source,move:"attack",focus:source.split("|")[0],task,cue});
const win:Step={wait:"win",task:"Let combat damage resolve.",title:"Finish the game",body:"Watch the life total as your attack connects."};
export const plans: Record<Topic,Step[]>={
 types:[
  {...read("K1","cmd","Inspect Kenrith in the command zone."),inspect:["cmd"]},
  {...read("K2","Runeclaw Bear","Which can block an attacker?"),quiz:[
    ["Sol Ring","","Sol Ring makes mana. Look for a creature."],
    ["Bonesplitter","","Bonesplitter strengthens a creature. It can’t block on its own."],
    ["Runeclaw Bear","yes",""],
    ["Jace Beleren","","Jace can be attacked. Only a creature can block for him."],
  ]},
  {...read("K3","Bonesplitter","Compare Bonesplitter with Sol Ring."),inspect:["Sol Ring", "Bonesplitter"]},
  {...read("K4","Holy Strength","Find the Aura on Runeclaw Bear."),inspect:["Holy Strength", "hand:The Birth of Meletis"]},
  {...read("K5","Jace Beleren","Look at Jace’s three loyalty counters."),inspect:["Jace Beleren"]},
  {...read("K6","hand:Invasion of Zendikar","Inspect the Siege. Leave it in your hand for now."),inspect:["hand:Invasion of Zendikar"]},
  {cue:"K7",move:"activate",source:"Jace Beleren",target:"A",focus:"Jace Beleren",task:"Select Jace. Choose −1, then your portrait and Confirm."},
  {cue:"K10",wait:"draw",focus:"Jace Beleren",task:"Jace has two loyalty left. Why can’t he use −1 again?",quiz:[
    ["Already used this turn","yes",""],
    ["Not enough loyalty","","He has two loyalty. Check when he last used an ability."],
    ["Not enough mana","","The cost is loyalty. How often can Jace use a loyalty ability?"],
  ]},
  cast("The Birth of Meletis","Cast The Birth of Meletis. Find a basic Plains if one is available.","K11"),
  {...cast("Invasion of Zendikar","Cast Invasion of Zendikar. Choose Seat B to protect it. Find two basic lands.","K12"),wait:"resolved"},
  {cue:"K13",focus:"Invasion of Zendikar",wait:"resolved",task:"Who can attack this Siege?",quiz:[["Seat B","","Seat B protects the Siege. The other player can attack it."],["I can","yes",""]]},
 ],
 strike:[
  {cue:"wheel",focus:"wheel",task:"Select all five colors to explore their strengths."},
  {cue:"E1",move:"activate",source:"Zhur-Taa Druid",focus:"Zhur-Taa Druid",task:"Tap Zhur-Taa Druid for green mana."},
  {...read("E1b","Zhur-Taa Druid","Watch the damage trigger resolve."),observe:true,wait:"resolved"},
  {...read("E4","Typhoid Rats","Compare the Rats with your Knight."),inspect:["Typhoid Rats"]},
  {...read("E5","Knight of Meadowgrain","First strike can prevent the Rats from dealing any damage."),inspect:["Knight of Meadowgrain"]},
  {...read("E6","Fencing Ace","How much does the unblocked Ace deal?"),quiz:[["One","","The Ace also deals damage in the regular step."],["Two","yes",""]]},
  attack("Knight of Meadowgrain|Fencing Ace","Attack Seat B with the Knight and the Ace. Confirm both.","E7"),
  {wait:"combat",title:"Two damage steps",body:"First strike killed the Rats before they could hit back. The unblocked Ace hit twice. Lifelink gained you two life.",task:"Which ability gained you life?",quiz:[["First strike","","First strike changes when damage is dealt."],["Lifelink","yes",""]]}
 ],
 keywords:[
  {cue:"E2",move:"block",source:"Giant Spider|Serra Angel",target:"Wind Drake",focus:"Giant Spider",task:"Choose Giant Spider or Serra Angel, then Wind Drake. Confirm the block."},
  {...cast("Raging Goblin","Cast Raging Goblin. It can attack right away.","E2a"),wait:"main"},
  {...cast("Cryptolith Rite","Cast Cryptolith Rite. It gives your creatures a tap ability.","E2b"),wait:"resolved"},
  {...read("E3","Serra Angel","Compare the Angel with Raging Goblin."),inspect:["Raging Goblin","Serra Angel"],wait:"resolved"},
  {...read("E3c","Runeclaw Bear","How much life will the equipped Bear gain you?"),quiz:[["Three","","Lifelink counts damage dealt to the blocker too."],["Five","yes",""]]},
  attack("Raging Goblin|Serra Angel|Runeclaw Bear","Attack Seat B with the Goblin, Angel and equipped Bear. Confirm all three.","E3d"),
  {...read("E3b","Serra Angel","Preview the choice. Leave the Angel ready to block."),wait:"combat"}
 ],
 counters:[
  cast("Hardened Scales","Cast Hardened Scales using one Forest.","F1"),
  {...cast("Hangarback Walker","Cast Hangarback Walker with X set to 3. You pay twice.","F2"),wait:"resolved"},
  {...read("F4","Hangarback Walker","How many counters would it have without Hardened Scales?"),wait:"resolved",quiz:[["Three","yes",""],["Six","","Six mana pays for two X symbols. X itself is three."]]}
 ],
 attachments:[
  {cue:"G1",move:"activate",source:"Bonesplitter",target:"Runeclaw Bear",focus:"Bonesplitter",task:"Choose Equip, target Runeclaw Bear and confirm."},
  {...cast("Holy Strength","Enchant Runeclaw Bear with Holy Strength.","G2","Runeclaw Bear"),wait:"resolved"},
  {cue:"G3",wait:"reply",focus:"stack",task:"Predict the result of Unsummon.",quiz:[["Both stay","","The Aura needs a legal creature to enchant."],["Both return","","Unsummon returns just the creature."],["They separate","yes",""]]},
  {...read("G4","Bonesplitter","Which card can you equip again?"),wait:"resolved",quiz:[["Holy Strength","","The Aura went to the graveyard."],["Bonesplitter","yes",""]]}
 ],
 copy:[
  {...read("H1","Hellkite Punisher","Which creature threatens lethal damage?"),quiz:[["Hellkite Punisher","yes",""],["Colossal Dreadmaw","","Your Dreadmaw can’t block a flyer. Look across the table."]]},
  {...read("H2","hand:Lightning Bolt","You have three red mana available. Look for an instant that copies a spell."),inspect:["hand:Reverberate"]},
  {...cast("Lightning Bolt","Hold priority, then cast Lightning Bolt at Hellkite Punisher.","H3","Hellkite Punisher")},
  {...cast("Reverberate","Cast Reverberate targeting Lightning Bolt on the stack.","H3","Lightning Bolt"),wait:"dragon"},
  {...read("H4","stack","Watch both spells resolve. The flyer takes six damage."),observe:true,wait:"resolved"},
  {...attack("Colossal Dreadmaw","Attack Seat B with Colossal Dreadmaw for lethal damage.","H5"),wait:"main"},win
 ],
 response:[
  {cue:"J1",move:"block",source:"Colossal Dreadmaw",target:"Goblin Piker",focus:"Colossal Dreadmaw",task:"Block Goblin Piker with Colossal Dreadmaw. Keep the Plains untapped."},
  {...read("J2","stack","Which creature is about to deal lethal damage?"),wait:"reply",quiz:[["Goblin Piker","","It’s already blocked. Follow Hatred’s arrow."],["Savannah Lions","yes",""]]},
  cast("Path to Exile","Cast Path to Exile on Savannah Lions while Hatred waits on the stack.","J3","Savannah Lions"),
  {...attack("Colossal Dreadmaw","Attack Seat B with your surviving Dreadmaw.","J4"),wait:"main"},win
 ]
};
