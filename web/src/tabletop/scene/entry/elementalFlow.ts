export const elementalFlow = `
  if(variant==27.){
    // Daybreak. Broad shafts split into illuminated grains of dust.
    float sun=sin(a*13.+2.2*slow+seed+u*.7);
    float shaft=pow(.5+.5*sun,7.)*(.32+.68*s);
    float ray=ridge(wave-.56-.09*sin(a*6.+t*6.),.03);
    color=mix(bodyInk,edgeInk,smoothstep(.2,.75,cloud));
    color+=hotInk*(.18+shaft*.93+ray*.61+.7*sparkle);
    density*=.43+.46*shaft+.33*ray+.26*coverage;
  }else if(variant==28.){
    // Foam rolls off a cobalt body and breaks on the return flow.
    float lift=.39+.22*sin(3.*a-2.8*t)+.16*eddy;
    float crest=ridge(wave-lift,.085);
    float glass=.5+.5*cos(21.*wave+2.8*slow-7.*t);
    float bead=smoothstep(.49,.88,grain*.6+fine*.41+.21*crest);
    color=mix(shadowInk,bodyInk,.16+.75*cloud);
    color=mix(color,edgeInk,.08+.68*glass*eddy+.21*crest);
    color+=hotInk*(.38*crest+bead*(.5+.49*light)+.31*sparkle);
    density*=.74+.2*glass+.23*bead;
  }else if(variant==29.){
    // Swamp. Blue-black liquid with transient oil and reflected pinlights.
    float slick=.13+.52*a+.45*wave-1.1*t+.79*cloud;
    float oil=pow(.5+.5*cos(slick*14.),7.)*smoothstep(.43,.76,grain);
    float depth=smoothstep(.23,.68,slow+.18*eddy);
    color=mix(shadowInk,bodyInk,.35*depth);
    color+=edgeInk*oil*.52+hotInk*(.15*light*depth+sparkle*.39);
    density*=1.08-.32*grain+.27*depth;
  }else if(variant==30.){
    float fire=smoothstep(.4,.94,.65*slow+.52*grain+.3*heat);
    color=mix(shadowInk,bodyInk,fire);
    color+=edgeInk*(.34*heat+light*.48)+hotInk*(.41*light*fire+.86*sparkle);
    density*=.34+.43*heat+.46*fire;
  }else if(variant==31.){
    // Wildwood. Green shoots radiate from the ground in diverging streams.
    float sap=.5+.5*sin(13.*a+2.9*slow+1.66*grain+u*3.);
    float frond=smoothstep(.26,.81,sap+.24*cloud-.25*u);
    float shoot=frond*ridge(wave-.54-.14*sap,.2);
    color=mix(shadowInk,bodyInk,smoothstep(.29,.67,cloud+frond*.14));
    color+=edgeInk*(shoot+.38*light+.23*vein*frond)+hotInk*(.13*light+.56*sparkle);
    density*=.58+.53*frond+.17*shoot;
  }else if(variant==32.){
    // Tempered metal. A second narrow shock pushes into the cooling seam.
    float crack=vein*smoothstep(.38,.62,cloud);
    float rebound=smoothstep(.58,.71,mass)*ridge(t-.42,.065)*ridge(wave-.55,.13);
    float glint=pow(current,8.)*smoothstep(.26,.62,grain);
    color=mix(shadowInk,bodyInk,.1+.59*grain);
    color+=edgeInk*(.21*light+crack*.79+.61*rebound)+hotInk*(glint*.45+.64*rebound+.51*sparkle);
    density*=.71+.29*glint+.23*crack;
  }else if(variant==33.){
    float rime=smoothstep(.48,.77,cloud+.32*grain);
    color=mix(bodyInk,edgeInk,clamp(.32+.49*light+.32*rime,0.,1.));
    color+=hotInk*(vein*.55+.36*light+.67*sparkle);
    density*=.55+.37*rime+.25*vein;
  }else if(variant==34.){
    float crack=vein*(.26+.85*heat);
    color=mix(shadowInk,bodyInk,.55*cloud);
    color+=edgeInk*(.32*light+.86*crack)+hotInk*(.35*heat*crack+.61*sparkle);
    density*=.7+.31*crack;
  }else if(variant==35.){
    float line=wave-.39-.16*sin(4.*a-t*4.+eddy);
    color=mix(bodyInk,edgeInk,smoothstep(-.12,.09,line));
    color=mix(color,hotInk,clamp(.84*ridge(line,.08)+.41*light,0.,1.));
    density*=.55+.55*coverage;
  }else{
    float nectar=pow(.5+.5*sin(3.*a-5.*t+slow*5.+u*3.2),3.);
    color=mix(shadowInk,bodyInk,cloud);
    color+=edgeInk*nectar*(.39+.63*light)+hotInk*(.14*vein*nectar+.54*sparkle);
    density*=.72+.4*nectar;
  }
`;
