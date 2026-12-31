export const shardFlow = `
  if(variant<11.5){
    // Bant: ivory pennons catch the light in sequence above a green lee.
    float gust=sin(15.*a-4.6*wave+3.1*slow-6.*t);
    float sail=smoothstep(-.2,.86,gust)*smoothstep(.17,.7,s+.4*eddy);
    float sun=ridge(wave-.29-.73*t-.18*sin(3.*a+slow*3.),.087);
    float gilt=ridge(gust-.36,.16)*smoothstep(.37,.73,cloud+.2*s);
    color=mix(vec3(.006,.094,.055),vec3(.024,.35,.53),smoothstep(.25,.74,eddy));
    color=mix(color,vec3(.21,.74,.14),smoothstep(.4,.85,slow)*(1.-sail));
    color+=vec3(.87,1.,.98)*(sail*(.52+.83*sun)+.26*light);
    color+=vec3(1.45,.86,.23)*(gilt+.88*sun+.77*sparkle);
    density*=.53+.48*sail+.24*sun;
  } else if(variant<12.5){
    // Esper: intersecting reflections skate over black etherium.
    float bevel=abs(fract(dot(p,vec2(2.15,-1.87))+.21*slow+.12*eddy-.67*t)-.5);
    float facet=abs(fract(dot(p,vec2(.62,2.53))-.29*slow+.58*t)-.5);
    float polish=smoothstep(.09,.46,facet)*smoothstep(.13,.69,cloud);
    float cut=ridge(bevel-.061,.027)*(.47+.94*polish);
    float glint=ridge(facet-.17,.023)*smoothstep(.15,.4,bevel);
    color=mix(vec3(.003,.005,.016),vec3(.023,.12,.46),polish);
    color+=vec3(.026,.43,1.43)*(cut+.29*vein+.23*light);
    color+=vec3(.89,1.14,1.29)*(glint+.52*cut*luster+.63*sparkle);
    density*=(.69+.5*smoothstep(.07,.33,bevel))*(1.-.48*smoothstep(.46,.8,t)*grain);
  } else if(variant<13.5){
    // Grixis: cold streaks shear sideways under a separate bank of cinders.
    float drag=sin(4.*a+8.*t+3.1*slow);
    float tide=wave-.43-.17*drag+.24*(t-.3);
    float undertow=ridge(tide,.063)+.52*ridge(tide+.16,.033);
    float brine=smoothstep(.22,.64,eddy+.23*dir.y);
    float coal=smoothstep(.55,.8,.56*grain+.44*slow+.1*heat)*smoothstep(.04,.21,tide);
    color=mix(vec3(.003,.006,.014),vec3(.005,.087,.135),brine);
    color+=vec3(.015,.75,1.12)*undertow*(.24+.82*brine);
    color=mix(color,vec3(1.47,.18,.009)*(.57+.71*heat+sparkle),coal);
    density*=(.86+.27*dir.y)*(.65+.54*max(brine,coal));
  } else if(variant<14.5){
    // Jund: plates of char separate at the hot front and cool from the tips.
    float split=smoothstep(.25,.64,.55*eddy+.39*grain+.18*heat-.45*age);
    float magma=vein*(.27+.85*split)+.82*ridge(cloud-.54-.13*age,.043)*heat;
    float basalt=smoothstep(.34,.67,slow+.24*age);
    color=mix(vec3(.011,.009,.006),vec3(.058,.15,.021),basalt);
    color+=vec3(.59,.032,.002)*split*(.24+.9*heat);
    color+=vec3(1.52,.23,.006)*magma;
    color+=vec3(1.,.8,.17)*(sparkle*heat+.46*light*split);
    density*=.54+.52*split+.19*vein;
  } else {
    // Naya: dappled light blooms through a canopy, followed by scarlet sap.
    float canopy=smoothstep(.32,.6,.58*slow+.42*eddy+.12*s);
    float bloom=smoothstep(.04,.32,t-.21*u+.12*eddy);
    float petal=smoothstep(.53,.76,.55*grain+.45*(1.-slow)+.13*heat)*bloom;
    float shaft=ridge(p.x+.51*p.y+.38*sin(3.*a+seed*6.)+1.1*t-.52,.16);
    color=mix(vec3(.007,.081,.019),vec3(.13,.63,.034),canopy);
    color=mix(color,vec3(1.33,.059,.008),petal);
    color+=vec3(.92,.58,.044)*(.55*vein*bloom+.36*light);
    color+=vec3(1.29,1.14,.7)*(shaft*canopy+.56*sparkle+.68*vein*petal);
    density*=.5+.48*canopy+.26*max(petal,vein);
  }
`;
