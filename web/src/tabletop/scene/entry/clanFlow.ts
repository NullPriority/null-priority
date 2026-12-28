export const clanFlow = `
      if(variant==16.){
        // Abzan: beads of amber sap coalesce, then harden over dark bark.
        float setTime=smoothstep(.16,.62,t);
        float sap=.51*slow+.31*eddy+.18*grain+.12*sin(a*4.+u*4.-2.2*t)-.24*abs(wave-.54);
        float pool=smoothstep(.32,.52,sap+.07*setTime);
        float meniscus=ridge(sap-.45+.07*setTime,.028);
        float glint=ridge(current-.89,.06)*pool;
        color=mix(shadowInk,bodyInk*1.7,smoothstep(.2,.66,cloud));
        color=mix(color,vec3(.78,.205,.012)*(.45+.78*eddy),pool);
        color+=vec3(1.,.49,.055)*(meniscus*.82+pool*(.45*light+.14*setTime));
        color+=hotInk*(glint*.53+meniscus*.54*eddy+sparkle*.84);
        density*=.41+.68*pool+.2*meniscus;
      }else if(variant==17.){
        // Jeskai: the three fires surge together, separated by white heat.
        float sweep=wave-.47-.19*sin(3.*a+u*1.8-5.*t+1.9*slow)-.13*(eddy-.5);
        float breath=smoothstep(.12,.74,eddy+.26*grain-.21*t);
        float soul=ridge(sweep,.035+.026*breath);
        float billow=ridge(abs(sweep)-.125,.104);
        vec3 mist=vec3(.018,.285,1.)*(.51+.78*luster+.79*billow);
        vec3 blood=vec3(1.,.076,.008)*(.47+.48*heat+.63*billow);
        color=mix(shadowInk,mix(blood,mist,smoothstep(-.009,.009,sweep)),.47+.53*breath);
        color=mix(color,hotInk*1.64,smoothstep(.15,.81,soul));
        color+=hotInk*(.21*light+.44*sparkle)*breath;
        density*=(.4+.68*breath)*(.55+.64*max(soul,billow));
      }else if(variant==18.){
        // Sultai: a thin oil film sheds violet perfume and venom-green flecks.
        float film=.54*slow+.31*eddy+.15*grain+.11*wave-.12*t;
        float sheen=.5+.5*sin(20.*film+3.*u-2.6*t);
        float slick=smoothstep(.25,.72,film+.13*luster);
        float poison=smoothstep(.61,.86,.6*grain+.4*eddy)*slick;
        float wisp=ridge(film-.52+.07*sin(4.*a-3.*t),.041);
        color=mix(shadowInk*.56,mix(bodyInk*1.45,edgeInk*1.32,sheen),slick);
        color+=mix(vec3(.035,.52,.66),vec3(.36,.092,.73),sheen)*(.53*wisp+.42*luster);
        color+=vec3(.29,.91,.074)*poison*(.54+.57*current);
        color+=hotInk*(.33*wisp*luster+.24*light*slick+.64*sparkle);
        density*=.26+.68*slick+.25*wisp;
      }else if(variant==19.){
        // Mardu: torn scarlet streamers snap across a wake of cinders.
        float gust=p.y+.36*p.x+.115*slow-.29*t;
        float lash=sin(28.*gust+eddy*1.9+.74*sin(3.*a-t*13.));
        float cloth=smoothstep(-.35,.46,lash+.26*(grain-.5));
        float fray=ridge(lash-.38,.16)*smoothstep(.23,.72,cloud);
        float ember=smoothstep(.5,.9,.66*grain+.47*heat-.21*t);
        color=mix(shadowInk*.48,vec3(.92,.032,.013)*(.42+.72*heat),cloth);
        color+=edgeInk*(.64*light*cloth+.56*ember);
        color+=hotInk*(fray*1.14+sparkle*.85+.47*ember*light);
        density*=.27+.72*cloth+.29*max(fray,ember);
      }else{
        // Temur: first the hot fault, then blue ice buckles and refreezes.
        float thaw=1.-smoothstep(.24,.65,t);
        float fault=wave-.39-.15*sin(5.*a+slow*3.)-.12*(grain-.5);
        float magma=ridge(fault,.025+.055*thaw)*(.45+.55*heat);
        float frost=smoothstep(.28,.69,cloud+.16*current-.16*thaw);
        float shard=vein*smoothstep(.31,.78,grain+.24*eddy)*frost;
        color=mix(shadowInk,mix(edgeInk,bodyInk*1.72,smoothstep(.21,.61,wave)),frost);
        color+=vec3(.41,.94,1.)*(shard*.73+light*.56+luster*.42+sparkle*.68);
        color=mix(color,hotInk*vec3(1.48,.71,.23),smoothstep(.095,.68,magma)*(.43+.57*thaw));
        density*=.33+.65*frost+.3*max(magma,shard);
      }
`;
