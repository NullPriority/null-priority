import { Color } from "three";

// The impact starts in shadow. Each palette moves through body color
// and its second hue before exposing a much hotter, short-lived crest.
// The motion columns describe curl, rise, lateral spread and break-up.
// Material weights select mist, branching growth, water and embers.
type Recipe = readonly [string, string, string, string, number, number, number, number, number, number, number, number];
export const recipes: Record<string, Recipe> = {
  WU: ["#173964","#35a4d2","#e7e5bd","#f8ffff", .36,.30,.88, 4, .3,0,.95,0],
  UB: ["#100e27","#352267","#2076aa","#67eaff",-1.17,.25,.68, 6, .97,.11,.58,0],
  BR: ["#27091e","#951532","#ee4b24","#ffd17a",.79,.41,.92,10,.46,.12,0,1],
  RG: ["#152518","#47822e","#b84814","#ffc954",-.32,.27,1.03,8,.03,.68,0,.92],
  WG: ["#0e352a","#53ad60","#dbde93","#fff8ce",.6,.34,.89,5,.42,.77,.15,.08],
  WB: ["#090615","#42253d","#edac39","#fff8db",-.94,.29,.87,5,1,.03,.08,.35],
  UR: ["#230f34","#0d6bba","#f8491e","#fff6df",-1.24,.4,.95,11,.08,.24,.95,.93],
  BG: ["#070f13","#103929","#6eb638","#d4fa84",.36,.18,1.04,7,.45,1,.2,.04],
  WR: ["#520f18","#dd4524","#ffb642","#fffde6",.1,.44,.87,6,.08,0,.08,.98],
  UG: ["#053435","#0d9577","#4ac2be","#b8fff3",1.08,.38,.93,7,.16,.74,.89,0],

  WUG:["#133d3f","#268589","#9ac75c","#fff1ce",-.62,.46,.94,4,.28,.42,.83,.12],
  WUB:["#111326","#4a3c76","#6dbbdf","#fffbe6",1.31,.37,.76,6,.82,.23,.87,.03],
  UBR:["#150b25","#612564","#c54120","#6ecdf9",-.9,.5,.91,9,.94,.05,.47,.83],
  BRG:["#200b0f","#61431d","#ee4e0c","#b6fb78",-.2,.36,1.05,11,.38,.52,0,1],
  WRG:["#24311c","#629b38","#de8331","#fff7bc",.55,.52,1.1,4,.13,.92,.04,.51],
  WBG:["#14172a","#365529","#acaa5c","#ffe4b0",-.73,.22,.76,8,.44,.88,.23,.01],
  WUR:["#1b213f","#307bce","#e5674e","#fff3d4",1.44,.44,.94,5,.25,0,.82,.87],
  UBG:["#071724","#176553","#784791","#99fbd9",-.43,.31,1.09,6,.72,.97,.52,.02],
  WBR:["#280f21","#a03c37","#dba364","#fff0c8",.63,.26,1.18,10,.44,.09,.05,.98],
  URG:["#143548","#167ea0","#568d48","#ff894b",-.28,.53,1.02,5,.09,.55,.92,.41],

  WUBR:["#201831","#355884","#ff7245","#fff5ce",.3,.33,.91,12,.16,.36,.51,.92],
  UBRG:["#160d29","#434693","#49a25b","#ff6541",-1.58,.52,1.08,9,.88,.56,.8,.86],
  WBRG:["#381026","#775327","#e54d27","#fff7c0",.16,.59,1.1,7,.24,.55,.11,1],
  WURG:["#17503d","#3f9cd3","#e99d4e","#fffdd6",.71,.46,1.14,3,.56,.53,.8,.27],
  WUBG:["#121a30","#485293","#4dcc86","#fff1ce",1.17,.42,1.05,9,.58,1,.37,.12],
  WUBRG:["#281b48","#159bd3","#ff6e3b","#fffdeb",1.76,.61,1.16,5,.66,.58,.9,.74],
  W:["#482a08","#d39441","#f9d986","#fffcef",.24,.36,.90,8,.38,0,.04,.12],
  U:["#03254c","#006399","#15c6db","#e2ffff",-.88,.46,1.01,5,.11,.05,.99,0],
  B:["#04060e","#271533","#276354","#bf85f9",.56,.18,.97,6,.94,0,.25,0],
  R:["#661712","#cf320c","#ff932b","#fff3ae",-.31,.53,.83,9,.02,0,0,1],
  G:["#092d1e","#16793a","#a4df52","#f3ffc2",.32,.34,1.01,7,.18,.73,.03,0],
  C:["#1c2023","#436372","#e3a455","#e3faff",-.21,.23,.9,11,.13,.68,.11,.27],
  frost:["#10244a","#136095","#64dcef","#f0ffff",-.14,.46,.99,10,.16,.87,.35,.03],
  shatter:["#190e0d","#693d2a","#ff6214","#ffde63",.31,.28,1.,10,.09,.86,0,1],
  dawn:["#3e2461","#1161b6","#e85323","#fff8dd",-1.1,.44,.98,7,.16,.03,.8,.84],
  dusk:["#150c24","#136648","#9e4bce","#feccff",.69,.35,.97,6,.73,.63,.11,.06],
};

export function blendUniforms(key: string) {
  const [shadow,body,edge,flash,twist,rise,reach,freq,mist,sap,water,heat]=recipes[key];
  return {
    shadowInk:{value:new Color(shadow)}, bodyInk:{value:new Color(body)},
    edgeInk:{value:new Color(edge)}, hotInk:{value:new Color(flash)},
    flow:{value:[twist,rise,reach,freq]}, substance:{value:[mist,sap,water,heat]},
    prismatic:{value:Number(key==="WUBRG")},
    variant:{value:Object.keys(recipes).indexOf(key)+1},
  };
}
