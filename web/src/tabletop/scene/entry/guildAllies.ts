export const guildAllies = `
  if(variant<1.5){
    // Azorius. A rolling blue breaker folds once, catching ivory light on the return.
    float swell=wave-.39-.34*smoothstep(.04,.46,t)-.114*sin(3.*a-4.8*t+1.9*slow);
    float roll=ridge(swell,.057+.052*eddy);
    float foam=smoothstep(.26,.69,.59*grain+.44*eddy-.14*age);
    float undertow=ridge(swell+.22+.09*(slow-.5),.03+.021*grain);
    color=mix(shadowInk*.66,vec3(.023,.248,.85),smoothstep(.18,.73,cloud+.24*current));
    color+=bodyInk*(.73*luster+.74*undertow);
    color=mix(color,edgeInk*1.32,smoothstep(.12,.67,roll*(.59+.77*foam)));
    color+=hotInk*(.72*roll*foam+.61*undertow*foam+.52*sparkle);
    density*=.39+.85*smoothstep(.22,.66,cloud+.38*roll+.32*undertow);
  }else if(variant<2.5){
    // Dimir. Thin violet whispers shear into cyan glints inside a retreating ink wash.
    float curl=sin(4.*a+7.6*u+3.1*eddy+2.8*slow+6.4*t);
    float wisp=ridge(curl-.23-.4*(grain-.5),.135);
    float dye=smoothstep(.29,.73,cloud+.12*curl);
    float glint=smoothstep(.42,.8,grain+.23*light)*wisp;
    color=mix(shadowInk,vec3(.168,.034,.401),dye);
    color+=vec3(.282,.109,.674)*(.41*luster+.84*wisp);
    color+=edgeInk*(.76*light+.24*current)+hotInk*(glint+.54*sparkle);
    density*=.21+.99*smoothstep(.18,.67,.57*dye+.33*eddy+.31*wisp-.28*age);
  }else if(variant<3.5){
    // Rakdos. A short flare tears into hot coals suspended in dark red smoke.
    float flare=1.-smoothstep(.19,.68,t);
    float burn=smoothstep(.36,.79,.52*eddy+.43*grain+.24*heat-.21*age);
    float coal=smoothstep(.60,.95,fine*.76+.26*grain)*smoothstep(.25,.57,u);
    float lick=ridge(wave-.28-.41*eddy-.105*sin(7.*a+slow*3.-t*7.),.096);
    color=mix(shadowInk*.68,bodyInk*1.39,burn);
    color+=vec3(.96,.021,.007)*(.86*lick+.46*burn*flare+.33*light);
    color+=edgeInk*(coal+.7*burn*lick)+hotInk*(coal+.72*sparkle)*(.48+.8*flare);
    density*=.29+.93*smoothstep(.21,.76,.46*burn+.27*grain+.55*lick+coal);
  }else if(variant<4.5){
    // Gruul. Separate pieces of living sod and lava with a charred crust.
    float fault=.54*eddy+.22*grain+.24*slow+.084*sin(7.*a+3.*u+seed*9.)-.11*vein;
    float sod=smoothstep(.49,.541,fault);
    float lava=1.-smoothstep(.422,.482,fault);
    float split=vein*smoothstep(.14,.49,u)*(1.-smoothstep(.39,.86,t));
    vec3 stone=vec3(.31,.014,.005)+vec3(.89,.061,.008)*(.55*heat+.61*light+.77*split);
    vec3 moss=mix(vec3(.014,.226,.028),vec3(.119,.917,.054),smoothstep(.28,.76,grain+.2*current));
    color=vec3(.026,.013,.012)+sod*moss+lava*(stone+hotInk*(.46*sparkle+.18*split));
    density*=.39+.85*smoothstep(.21,.69,.44*s+.46*grain+.28*(lava+sod));
  }else{
    // Selesnya. Pale warmth rises through green sap in uneven shafts of pollen.
    float breeze=a+.044*sin(5.*a+3.*slow-3.*t)+.051*(eddy-.5);
    float beam=smoothstep(.17,.89,.61*sin(17.*breeze+seed*9.)+.39*sin(9.*a+2.3*u-3.*t));
    float bud=smoothstep(.22,.72,1.91*t+.47*eddy-.36*u);
    float petal=smoothstep(.24,.79,.74*beam+.39*grain+.21*light)*bud;
    color=mix(shadowInk,vec3(.051,.592,.129),smoothstep(.18,.72,cloud+.11*current));
    color=mix(color,vec3(1.04,.697,.213),petal);
    color+=hotInk*(petal*(.35+.69*light)+.86*sparkle*bud+.21*beam);
    density*=.33+.92*smoothstep(.22,.75,.43*cloud+.32*eddy+.54*beam+.18*bud);
  }
`;
