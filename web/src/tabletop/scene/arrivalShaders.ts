export const streakVertex = `
varying vec2 coords;
varying vec3 lum;
void main(){
  coords=uv*2.-1.;
  #ifdef USE_INSTANCING_COLOR
    lum=instanceColor;
  #else
    lum=vec3(1.);
  #endif
  gl_Position=projectionMatrix*modelViewMatrix*instanceMatrix*vec4(position,1.);
}
`;
export const streakFragment = `
varying vec2 coords;varying vec3 lum;
uniform float fade;
void main(){
  float star=clamp(1.-length(coords),0.,1.);
  float core=pow(star,3.);
  float alpha=(.46*star*star+.72*pow(star,7.))*fade;
  gl_FragColor=vec4(mix(lum,vec3(1.,.96,.78),core),alpha);
  #include <colorspace_fragment>
}
`;
