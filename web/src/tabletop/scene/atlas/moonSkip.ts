// The stone and the pool share one clock. Horizontal advance is continuous
// across the bounces. A shorter flight span reduces height quadratically.
export const contacts = [0, .266, .456, .587] as const;
export const speed = 252;

export function skipHeading(x: number, z: number, serial: number) {
  // The shore throws inward. A nearly central gesture still has a direction.
  const kick = .085 * Math.sin(serial * 3.87);
  const angle = Math.atan2(-z * .26, x > 0 ? -Math.max(x, 72) : Math.max(-x, 72));
  return angle + kick;
}

export function stoneHeight(t: number) {
  if (t <= 0) return 0;
  for (let i=1;i<contacts.length;i++) {
    const end = contacts[i];
    if (t <= end) return 2450 * (t - contacts[i-1]) * (end - t);
  }
  return 0;
}

// x,y convert UV distance to scene units. z,w point along the flight.
// Surface normals and light are computed on the moving bed underneath.
// The contact field tapers into the existing water well before the next turn.
export const waterTrail = `
  uniform vec4 uPool;
  float wavelet(vec2 local, float t, float mass, bool reflected) {
    if(t<=0. || t>=.47) return 0.;
    local.x -= 12.*t;
    float r=length(local);
    float wave=r-142.*t;
    if(abs(wave)>36.)return 0.;
    float life=smoothstep(0.,.05,t)*(1.-smoothstep(.09,.47,t));
    float offset=sin(local.x*.087+local.y*.158+3.*t);
    float phase=wave+.8*offset;
    if (reflected) {
      vec2 dir=local/max(1.,r);
      float rake=.5+.5*dot(dir,vec2(-.58,-.815));
      float spec=pow(abs(2.*rake-1.),4.);
      float streak=.59+.28*cos(local.x*.19-.2*local.y)+.13*offset;
      float rim=phase+1.8;
      float curl=phase+14.;
      float shine=exp(-.136*rim*rim)+.38*exp(-.19*curl*curl);
      return mass*life*(spec+.16)*streak*(.18*exp(-.016*phase*phase)+shine);
    }
    float front=exp(-.012*phase*phase);
    float lee=phase+16.;
    return mass*life*(front+.36*exp(-.021*lee*lee))*(.87+.13*offset);
  }
  float skips(vec2 delta, float t, bool reflected){
    vec2 p=delta*uPool.xy;
    float dip=0.;
    ${contacts.map((start,i)=>`dip+=wavelet(p-uPool.zw*${(start*speed).toFixed(4)},t-${start.toFixed(3)},${(1-i*.17).toFixed(2)},reflected);`).join("\n    ")}
    return reflected ? dip : .010*min(1.14,dip);
  }
`;
