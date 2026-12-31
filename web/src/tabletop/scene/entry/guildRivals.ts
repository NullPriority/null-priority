export const guildRivals = `
  if(variant==6.){
    // Orzhov: a broken seam of gold catches the light over black silk.
    float fold=wave-.51-.17*sin(3.*a-4.3*t+2.7*slow);
    float metal=ridge(fold,.023+.039*eddy);
    float foil=ridge(fold-.087+.1*(grain-.5),.022);
    float burnish=smoothstep(.22,.73,eddy*.65+.46*grain);
    color=mix(shadowInk*.21,bodyInk*.41,cloud);
    color+=edgeInk*(metal*1.61+foil*.83+.27*luster+.21*light)*(.38+.82*burnish);
    color+=hotInk*(metal*burnish+sparkle*.95+light*.21);
    density*=.91+.21*burnish;
  } else if(variant==7.){
    // Izzet: a branching copper discharge, then a separate return stroke.
    float flash=ridge(t-.265,.118), echo=ridge(t-.535,.064);
    float split=smoothstep(.31,.78,u);
    float kink=.76*(grain-.5)+.33*(fine-.5)+.94*(eddy-.5);
    float arc=sin(3.*a+seed*6.+1.58*u)+kink;
    float branch=max(ridge(arc,.081),split*ridge(arc-.62*split,.054));
    float reply=sin(4.*a+seed*6.-1.3*u+.85)-kink;
    float strike=branch*(.29+1.64*flash)+echo*max(ridge(reply,.086),split*ridge(reply+.71*split,.057))*2.2;
    vec3 bath=vec3(.003,.023,.116)+bodyInk*(.68*eddy+.31*luster)+vec3(.03,.44,1.)*(light+.43*sparkle);
    vec3 copper=vec3(1.58,.29,.014)+vec3(.7,.69,.25)*smoothstep(.56,1.14,strike);
    color=mix(bath,copper,smoothstep(.11,.51,strike));
    density*=.67+.45*smoothstep(.24,.72,cloud+strike);
  } else if(variant==8.){
    // Golgari: irregular colonies take hold, leaving dark gaps between roots.
    float spread=smoothstep(.1,.48,1.4*t-u*.27+.16*eddy);
    float colony=smoothstep(.51,.76,grain*.55+eddy*.59);
    float fertile=smoothstep(.32,.71,.53*slow+.34*eddy+.24*grain+.09*sin(a*5.+3.*slow));
    float root=vein*(.07+1.35*fertile)*(.26+.95*spread);
    color=mix(shadowInk,bodyInk,cloud*.93);
    color+=edgeInk*(root+colony*.54+.16*light);
    color+=hotInk*(sparkle*spread+.39*root*colony+.08*luster);
    density*=.69+.46*fertile;
  } else if(variant==9.){
    // Boros: a fast white-hot compression front sheds ragged scarlet flames.
    float tongue=.5+.5*sin(9.*a+4.6*slow+2.2*eddy-6.*t+u*2.1);
    float flare=smoothstep(.27,.81,tongue*.64+grain*.35+.24*s);
    float line=wave-.25-.47*smoothstep(.01,.39,t)-.17*(flare-.5);
    float blast=ridge(line,.033+.041*flare)*(1.-smoothstep(.4,.72,t));
    float fire=ridge(line+.16,.11+.19*flare)*(.31+.69*heat);
    color=mix(shadowInk,vec3(1.13,.038,.009),fire);
    color+=edgeInk*(flare*fire*.66+.47*sparkle);
    color+=hotInk*blast*(.82+1.35*flare);
    density*=.42+.75*smoothstep(.12,.7,fire+.61*flare+blast);
  } else {
    // Simic: a receding cobalt swell leaves a spreading jade bloom behind.
    float surge=wave-.37-.34*sin(3.14*t)-.15*(slow-.5);
    float lip=ridge(surge,.043+.047*eddy);
    float wash=ridge(surge+.17+.09*(eddy-.5),.051);
    float shoot=smoothstep(.36,.77,.54*slow+.32*grain+.27*sin(6.*a+3.*eddy+wave*2.));
    float growth=shoot*smoothstep(.025,.39,t+.13*slow-.29*u);
    vec3 water=mix(vec3(.003,.037,.13),vec3(.007,.29,.54),cloud);
    color=mix(water,vec3(.091,.81,.19),growth);
    color+=edgeInk*(.56*wash+.65*luster+.34*lip);
    color+=hotInk*(lip*(.18+.84*grain)+.53*sparkle+.19*wash*current);
    density*=.58+.56*smoothstep(.13,.68,lip+growth+wash+.33*eddy);
  }
`;
