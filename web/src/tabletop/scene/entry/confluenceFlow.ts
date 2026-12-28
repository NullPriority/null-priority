export const confluenceFlow = `
  if (variant == 21.) {
    // Artifice: a cold steel shock followed by staggered pulses of gilt.
    float strike = wave-.28-.46*smoothstep(.02,.39,t)+.055*sin(11.*a+3.*slow);
    float silver = ridge(strike,.042)+.57*ridge(strike+.17,.025);
    float ratchet = smoothstep(.05,.61,sin(17.*a+2.8*eddy-11.*t));
    float brass = ridge(strike+.08+.06*grain,.035)*ratchet;
    vec3 steelBlue = mix(vec3(.014,.026,.051),vec3(.11,.21,.32),cloud);
    color = steelBlue*(.52+.67*current)+vec3(.78,.88,1.)*silver*(.52+.88*ratchet);
    color += vec3(1.,.51,.075)*(brass*1.82+.22*ratchet*heat+.62*sparkle);
    density *= .41+.34*ratchet+.54*min(1.,silver+brass);
  } else if (variant == 22.) {
    // Chaos: countercurrents tear through the violet body at different speeds.
    float shear = sin(5.*a+7.*wave+6.*eddy-9.*t);
    float split = sin(3.*a-8.*wave+3.1*slow+11.*t);
    float tear = ridge(shear+.24*split,.18);
    float flare = ridge(split-.39*shear,.13)*smoothstep(.31,.71,grain);
    color = mix(vec3(.041,.012,.098),vec3(.16,.055,.48),cloud);
    color += mix(vec3(.033,.94,.31),vec3(.05,.39,1.),smoothstep(-.4,.4,split))*(.19*current+1.36*tear);
    color += vec3(1.,.132,.018)*(flare*2.18+sparkle+.27*heat*max(0.,-shear));
    density *= .21+.58*smoothstep(.14,.67,cloud+.26*shear)+.46*max(tear,flare);
  } else if (variant == 23.) {
    // Aggression: a compressed bone-white lip exposes a smoldering underside.
    float thrust = wave-.62-.14*sin(4.*a+4.*t+eddy*2.)+.11*grain;
    float split = smoothstep(-.42,.52,sin(9.*a+wave*4.-t*6.+slow*5.));
    float bone = ridge(thrust,.038)*split;
    float fire = ridge(thrust+.135,.102)*(.41+.79*heat)*(1.-smoothstep(.36,.75,t));
    color = mix(vec3(.039,.009,.012),vec3(.13,.16,.049),slow*slow);
    color += vec3(1.,.07,.012)*(1.38*fire+.26*current+.53*sparkle);
    color += hotInk*(bone*1.81+.17*light*split);
    density *= .38+.45*split+.45*min(1.,bone+fire);
  } else if (variant == 24.) {
    // Altruism: warm light passes from one lifted fold to the next.
    float fold = wave-.45-.2*sin(2.*a+3.7*slow-4.8*t);
    float gift = smoothstep(-.42,.48,sin(3.*a-6.*t+2.*eddy));
    float curl = ridge(fold,.088)+.63*ridge(fold-.182,.034);
    color = mix(vec3(.014,.163,.088),vec3(.025,.282,.55),slow);
    color *= .6+.51*current;
    color += mix(vec3(.15,.82,.62),vec3(1.,.34,.073),gift)*(.24+.95*curl);
    color += hotInk*(.83*curl*gift+.38*sparkle+.15*light);
    density *= .37+.31*gift+.54*min(1.,curl+.38*luster);
  } else if (variant == 25.) {
    // Growth: luminous patches bloom in succession over an inky blue root.
    float sap = smoothstep(.03,.31,t-.18*u+.12*(slow-.5));
    float bud = .59*eddy+.41*grain+.22*sap-.11*wave;
    float bloom = smoothstep(.62,.84,bud);
    float pollen = smoothstep(.68,.91,fine)*smoothstep(.55,.73,bud);
    color = mix(vec3(.021,.012,.061),vec3(.114,.094,.42),cloud);
    color += vec3(.028,.38,.56)*light*(1.-bloom);
    color += mix(vec3(.02,.42,.19),vec3(.32,.94,.28),bloom)*bloom;
    color += hotInk*(1.48*pollen+.15*bloom*current);
    density *= .33+.43*sap+.49*bloom;
  } else {
    // Maelstrom: separated spectral crests converge over deep indigo troughs.
    float twist = 2.*a+2.35*wave+1.86*slow-4.1*t;
    float band = fract(twist*.15915494);
    vec3 tint = mix(vec3(1.,.79,.42),vec3(.035,.32,1.),smoothstep(.13,.19,band));
    tint = mix(tint,vec3(.43,.048,.92),smoothstep(.33,.39,band));
    tint = mix(tint,vec3(1.,.077,.012),smoothstep(.53,.59,band));
    tint = mix(tint,vec3(.018,.84,.19),smoothstep(.73,.79,band));
    tint = mix(tint,vec3(1.,.79,.42),smoothstep(.93,1.,band));
    float fold = wave-.63-.112*sin(3.*a+4.*slow-6.*t);
    float rim = ridge(fold,.052)+.57*ridge(fold+.219+.075*eddy,.033);
    color = vec3(.022,.012,.083)*(.64+.94*cloud)+tint*(.081+.18*current+1.58*rim);
    color += hotInk*(.33*ridge(fold,.015)+.8*sparkle*rim);
    density *= .42+.22*coverage+.63*min(1.,rim*1.7);
  }
`;
