// The drop of JARVIS. The same formulas as desktop/crates/app/src/orb.rs in the
// program, run on the graphics card, so what moves here is what sits on the desktop.
const VERTEX = 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
const FRAGMENT = `precision highp float;
uniform float size,t,voice;uniform vec3 body;uniform vec2 shade,gaze;uniform vec4 look;uniform vec3 accent;
// body: ear, mind, talk. shade: light, tint. look: open, happy, wide, blush.
const float R=.39;
float bump(vec3 p){
  float o=sin(p.x*2.1+t*.7)*sin(p.y*2.4-t*.5+1.)*sin(p.z*1.9+t*.4+.6)*.07;
  o+=body.x*voice*.07*smoothstep(-.4,1.,p.z)*sin(p.z*9.-t*7.);
  float a=p.z*2.2+t*1.6,c=cos(a),s=sin(a),u=p.x*c+p.y*s,v=p.y*c-p.x*s;
  o+=body.y*.06*(sin(u*3.4+.8)*cos(v*3.1)+.4*sin(u*5.3-v*4.1));
  o+=body.z*(.025+.13*voice)*(.5*sin(p.y*5.-t*5.+sin(p.x*2.+t))+.6*sin(p.x*3.3+t*3.1)*sin(p.z*3.+t*2.3));
  return o;}
vec3 film(float x){vec3 w=.5+.5*cos(6.2831853*(x+vec3(.52,.38,.2)));return w*w;}
float fall(float a,float b,float x){return 1.-smoothstep(a,b,x);}
vec3 face(vec3 b,vec3 col){
  float a=gaze.x*.46,s=sin(a),c=cos(a);b=vec3(b.x*c-b.z*s,b.y,b.x*s+b.z*c);
  a=gaze.y*.4;s=sin(a);c=cos(a);b=vec3(b.x,b.y*c-b.z*s,b.y*s+b.z*c);
  if(b.z<=0.)return col;
  float pt=1.6/(size*R)/max(b.z,.3);vec3 milk=vec3(.97,.96,1.);
  vec2 eye=vec2(.14*look.z*(1.+.18*(1.-look.x)),max(.26*look.z*look.x,.018));
  float shut=max(1.-smoothstep(.05,.3,look.x),smoothstep(.35,.75,look.y));
  float bend=(smoothstep(.2,.6,look.y)*2.-1.)*.1;
  for(int i=0;i<2;i++){float sd=i==0?-1.:1.;
    vec2 q=vec2((b.x-sd*.5)/.17,(b.y+.33)/.1);col=mix(col,vec3(1.,.5,.58),exp(-dot(q,q))*look.w*.75);
    float dx=b.x-sd*.34,away=(length(vec2(dx,b.y)/eye)-1.)*min(eye.x,eye.y);
    col+=accent*exp(-max(away,0.)*11.)*.22*(1.-shut);
    vec3 e=mix(milk,accent*.45+.6,fall(-1.2,.3,b.y/(.26*look.z))*.55);
    col=mix(col,e,clamp(.5-away/pt,0.,1.)*(1.-shut));
    float arc=1.-dx*dx/.0289,off=b.y-bend*arc+bend*.4,ln=max(abs(off)*.72-.024,abs(dx)-.165);
    col=mix(col,milk,clamp(.5-ln/pt,0.,1.)*shut);}
  return col;}
void main(){
  vec2 w=(gl_FragCoord.xy-size*.5)/(size*R);float far=max(length(w),1e-4);
  if(far>1.28){gl_FragColor=vec4(0.);return;}
  float edge=1.+bump(vec3(w/far,0.)),cover=clamp((edge-far)*size*R+.5,0.,1.);
  if(cover<=0.){gl_FragColor=vec4(0.);return;}
  float o=min(far/edge,1.),deep=sqrt(max(1.-o*o,0.));vec3 p=vec3(w/far*o,deep);
  float h=bump(p);vec3 lean=(vec3(bump(p+vec3(.02,0.,0.)),bump(p+vec3(0.,.02,0.)),bump(p+vec3(0.,0.,.02)))-h)/.02;
  lean-=dot(lean,p)*p;vec3 n=vec3(w/edge-lean.xy,max(deep-lean.z,0.));n/=max(length(n),.001);
  float k=1.-n.z,rim=k*sqrt(max(k,0.));vec2 aw=2.*n.z*n.xy;
  float lamp=smoothstep(.5,.8,aw.y)*smoothstep(-.75,-.1,aw.x)*fall(.1,.75,aw.x);
  float strip=fall(0.,.1,abs(aw.x-.78))*smoothstep(-.7,.4,aw.y);
  vec3 shine=film(rim*.9+n.y*.28+n.x*.18+t*.03);shine=mix(vec3((shine.r+shine.g+shine.b)/3.),shine,shade.y);
  float low=pow(max(-n.y,0.),3.)*.7;
  vec3 col=vec3(.018,.022,.05)+accent*accent*(.07+low*1.3)*shade.y+shine*(rim*2.6+.12)*shade.x;
  col=face(p,1.-exp(-1.35*col));
  col+=(vec3(.25,.28,.29)*lamp+vec3(.35,.3,.25)*strip)*shade.x*(1.-col*.6);
  gl_FragColor=vec4(clamp(col,0.,1.)*cover,cover);}`;

// ear, mind, talk, light, tint, open, happy, wide, blush
const POSES = {
  listening: [1, 0, 0, 1, 1, 1, 0, 1.04, 0],
  thinking: [0, 1, 0, 1, 1, 0.72, 0, 1, 0],
  speaking: [0, 0, 1, 1, 1, 1, 0.12, 1, 0.25],
  sleeping: [0, 0, 0, 0.85, 0.85, 0, 0, 1, 0.2],
  happy: [0, 0, 0, 1, 1, 1, 1, 1.05, 1],
  muted: [0, 0, 0, 0.7, 0.15, 0.5, 0, 1, 0],
};

export class Orb {
  constructor(canvas, still) {
    Object.assign(this, { canvas, still, time: 2.3, level: 0, aim: [0, 0], gaze: [0, 0], lid: 0, brief: 0 });
    this.state = 'listening';
    this.pose = [...POSES.listening];
    const gl = (this.gl = canvas.getContext('webgl', { premultipliedAlpha: true, antialias: false }));
    if (!gl) throw new Error('no WebGL');
    const program = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(kind);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error('shader');
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(gl.getAttribLocation(program, 'p'), 2, gl.FLOAT, false, 0, 0);
    this.at = (name) => (this.places[name] ??= gl.getUniformLocation(program, name));
    this.places = {};
    gl.uniform3f(this.at('accent'), 0.247, 0.816, 0.925);
  }
  // Something is this far to the right and up from its middle, in its radii.
  look(x, y) {
    const far = Math.hypot(x, y), turn = (1 - Math.exp(-far / 2.3)) / Math.max(far, 0.001);
    this.aim = [x * turn, y * turn];
  }
  please() { this.brief = 1.6; }
  blink() { this.lid = 0.2; }
  step(seconds) {
    const near = (rate) => (this.still ? 1 : 1 - Math.exp(-seconds * rate));
    this.brief = Math.max(0, this.brief - seconds);
    this.lid = Math.max(0, this.lid - seconds);
    const goal = POSES[this.brief > 0 ? 'happy' : this.state], part = near(7), turn = near(13);
    this.pose = this.pose.map((v, i) => v + (goal[i] - v) * part);
    const aim = this.state === 'thinking' && this.brief <= 0 ? [Math.sin(this.time * 0.9) * 0.55, 0.62] : this.aim;
    this.gaze = this.gaze.map((v, i) => v + (aim[i] - v) * turn);
    // Nobody is heard on this page: the voice is made up, in the rhythm of words.
    const says = this.state === 'speaking' ? 0.35 + 0.35 * Math.sin(this.time * 9) * Math.sin(this.time * 3.7) : 0.16;
    this.level += (says - this.level) * part;
    if (!this.still) this.time += seconds;
  }
  draw() {
    const { gl, pose: p } = this, size = this.canvas.width;
    gl.viewport(0, 0, size, size);
    gl.uniform1f(this.at('size'), size);
    gl.uniform1f(this.at('t'), this.time);
    gl.uniform1f(this.at('voice'), this.level);
    gl.uniform3f(this.at('body'), p[0], p[1], p[2]);
    gl.uniform2f(this.at('shade'), p[3], p[4]);
    const lid = this.lid > 0 ? Math.abs((this.lid / 0.2) * 2 - 1) : 1;
    gl.uniform4f(this.at('look'), p[5] * lid, p[6], p[7], p[8]);
    gl.uniform2f(this.at('gaze'), this.gaze[0], this.gaze[1]);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
}
