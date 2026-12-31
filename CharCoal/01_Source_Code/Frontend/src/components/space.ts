import * as THREE from "three";
import { viewer, type Arc, type Look, type See, type Sky, type Tie, type V3 } from "../utils/orbits";

/** The solar system in three dimensions behind the names of the departments. It only draws: places come from
 *  `utils/orbits`, one unit is one pixel at the sun, and everything to read or press lies above it as ordinary HTML. */
export interface Planet { id: string; at: V3; r: number; look: Look }
export interface Line { arc: Arc<Tie>; color: string; line: "solid" | "dashed" | "dotted" }
export interface Space {
  resize(width: number, height: number): void;
  links(lines: Line[]): void;
  /** Turn one planet to the front and come nearer, or go back to the whole system. */
  focus(at: V3 | null): void;
  turn(dx: number, dy: number): void;
  reset(): void;
  /** Hold still while somebody reads or points at something. */
  calm(on: boolean): void;
  /** Only these planets and links stay lit; null lights all. */
  light(planets: Set<string> | null, links: Set<string> | null): void;
  dispose(): void;
}

const NOISE = /* glsl */ `
float hash(vec3 p){ p=fract(p*vec3(.1031,.1030,.0973)); p+=dot(p,p.yxz+33.33); return fract((p.x+p.y)*p.z); }
float noise(vec3 p){ vec3 i=floor(p),f=fract(p); f=f*f*f*(f*(f*6.-15.)+10.);
  return mix(mix(mix(hash(i),hash(i+vec3(1,0,0)),f.x),mix(hash(i+vec3(0,1,0)),hash(i+vec3(1,1,0)),f.x),f.y),
             mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x),mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y),f.z); }
float fbm(vec3 p){ float s=0.,a=.5; for(int i=0;i<5;i++){ s+=a*noise(p); p=p*2.03+17.1; a*=.5; } return s; }`;

const VERTEX = /* glsl */ `
varying vec3 vP; varying vec3 vN; varying vec3 vW; varying mat3 turn;
void main(){ vP=normalize(position); turn=mat3(normalize(modelMatrix[0].xyz),normalize(modelMatrix[1].xyz),normalize(modelMatrix[2].xyz)); vN=normalize(mat3(modelMatrix)*normal); vec4 w=modelMatrix*vec4(position,1.); vW=w.xyz; gl_Position=projectionMatrix*viewMatrix*w; }`;

const PLANET = /* glsl */ `
uniform vec3 a,b,c,sun; uniform float seed,dim; uniform int kind; varying mat3 turn;
varying vec3 vP; varying vec3 vN; varying vec3 vW;
${NOISE}
float craters(vec3 p){ vec3 i=floor(p),f=fract(p); float d=9.; for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)for(int z=-1;z<=1;z++){ vec3 g=vec3(x,y,z); vec3 o=vec3(hash(i+g),hash(i+g+7.7),hash(i+g+3.1)); float r=.35+.65*hash(i+g+5.); d=min(d,length(g+o-f)/r); } return smoothstep(.3,.42,d)-.45*smoothstep(.42,.56,d); }
float height(vec3 p){ float h=0.; if(kind==0) h=fbm(p*1.7+seed)*1.1+.13*craters(p*2.1+seed); else if(kind==1) h=max(.5,fbm(p*1.7+seed)); else h=1.-abs(2.*fbm(p*1.25+seed)-1.); return h; }
void main(){
  vec3 N=normalize(vN), V=normalize(cameraPosition-vW), p=vP, col; float shine=0., air=.35;
  if(kind==2){  // bands of a gas giant, pulled along by the wind, and one storm
    vec3 q=p*vec3(1.6,5.,1.6)+seed; float w=fbm(q+fbm(q*1.7)*1.2)-.5;
    float l=p.y+w*.13, n=noise(vec3(l*9.+seed,seed,2.)), m=noise(vec3(l*24.,seed*3.,5.));
    col=mix(a,b,smoothstep(.32,.68,n)); col=mix(col,c,smoothstep(.5,.85,m)*.75); col*=.88+.3*fbm(p*vec3(5.,26.,5.)+seed);
    vec2 s=vec2(atan(p.x,p.z)-.5,(p.y+.32)*2.3); float e=length(s)/.34; col=mix(col,mix(b*.8,c,.25+.4*noise(vec3(s*14.,seed))),smoothstep(1.,.7,e)*.85);
    col*=1.-.28*smoothstep(.72,1.,abs(p.y));
  } else if(kind==3){  // a calm ice giant
    float w=fbm(p*vec3(1.4,4.,1.4)+seed); col=mix(a,b,smoothstep(.25,.75,w+.25*p.y)); col=mix(col,c,smoothstep(.62,.8,fbm(p*vec3(2.,13.,2.)+seed+4.))*.5); air=.8;
  } else {
    float h=height(p); vec3 t=normalize(cross(p,vec3(.3,1.,.2))), u=cross(p,t); float e=.03;
    vec3 g=t*(height(p+t*e)-h)+u*(height(p+u*e)-h); N=normalize(N-turn*g*(kind==1?7.:kind==0?11.:5.));
    if(kind==0){ col=mix(a,b,smoothstep(.35,.75,h)); col=mix(col,c,smoothstep(.68,.98,h)); }
    else if(kind==1){ float land=smoothstep(.5,.515,h); col=mix(a*(.7+.8*fbm(p*3.+seed)),mix(b,c,smoothstep(.54,.68,h+.12*noise(p*9.))),land); col=mix(col,vec3(.9),smoothstep(.86,.93,abs(p.y)+.08*noise(p*8.)));
      shine=1.-land; float cl=smoothstep(.52,.72,fbm(p*vec3(2.6,4.6,2.6)+fbm(p*3.+seed)*1.6)); col=mix(col,vec3(.93,.95,.97),cl*.85); shine*=1.-cl; air=1.; }
    else { col=mix(a,b,fbm(p*3.+seed*2.)); col=mix(col,c,smoothstep(.86,.985,h)); }
  }
  vec3 L=normalize(normalize(sun-vW)*1.0+vec3(0.,.2,.95)); float d=dot(N,L), smoothd=dot(normalize(vN),L);
  float day=smoothstep(-.08,.95,d)*smoothstep(-.2,.15,smoothd);
  vec3 light=vec3(1.18,1.05,.9)*day*1.35+vec3(.018,.022,.032);
  vec3 o=col*light; o+=vec3(1.,.85,.6)*pow(max(0.,dot(reflect(-L,N),V)),38.)*shine*.55;
  float rim=pow(1.-max(0.,dot(normalize(vN),V)),3.2); o+=mix(c,vec3(.6,.78,1.),.35)*rim*day*air*.75; o*=1.-rim*.35;
  gl_FragColor=vec4(o*dim,1.);
  #include <colorspace_fragment>
}`;

const SUN = /* glsl */ `
uniform float time; varying vec3 vP; varying vec3 vN; varying vec3 vW;
${NOISE}
void main(){ vec3 p=vP; float t=time*.045;
  float w=fbm(p*3.2+t), g=fbm(p*8.+w*2.6-t), f=fbm(p*21.+g*2.+t*2.), hot=smoothstep(.3,.72,g*.62+f*.3+w*.14);
  float fil=1.-abs(2.*fbm(p*5.+vec3(0.,t,w))-1.); float edge=max(0.,dot(normalize(vN),normalize(cameraPosition-vW)));
  vec3 col=mix(vec3(.62,.13,.005),vec3(1.,.42,.03),hot); col=mix(col,vec3(1.,.83,.34),smoothstep(.55,.98,hot)*.95); col+=vec3(1.,.72,.3)*pow(fil,9.)*.4;
  col*=mix(.8,1.18,pow(edge,.55)); col+=vec3(1.,.5,.1)*pow(1.-edge,2.4)*1.1;
  gl_FragColor=vec4(col,1.);
  #include <colorspace_fragment>
}`;
const GLOW = /* glsl */ `
uniform float r; varying vec2 vUv; 
void main(){ float d=length(vUv-.5)*2.*r, x=max(0.,d-1.); vec3 c=vec3(1.,.52,.13)*exp(-x*13.)*.6+vec3(1.,.33,.05)*exp(-x*3.)*.2+vec3(.6,.2,.05)*exp(-x*.75)*.085;
  gl_FragColor=vec4(c*smoothstep(r,r*.55,d),1.);
  #include <colorspace_fragment>
}`;
const RING = /* glsl */ `
uniform vec3 a,sun; uniform float seed,dim,size; varying vec2 vR; varying vec3 vC; varying vec3 vW;
${NOISE}
void main(){ float d=length(vR)/size, band=noise(vec3(d*26.,seed,1.))*.6+noise(vec3(d*70.,seed,4.))*.4;
  float o=smoothstep(1.28,1.36,d)*smoothstep(2.12,2.02,d)*mix(.35,1.,band)*(1.-.85*smoothstep(.025,.0,abs(d-1.76)));
  vec3 L=normalize(normalize(sun-vC)*1.0+vec3(0.,.2,.95)), q=vW-vC; float along=dot(q,L), off=length(q-L*along); float shade=along<0.?smoothstep(size*.9,size*1.04,off):1.;
  gl_FragColor=vec4(a*(.55+.6*band)*mix(.08,1.05,shade)*dim,o);
  #include <colorspace_fragment>
}`;

const TUBE = /* glsl */ `
uniform vec3 a; uniform float dim,span,dash,part; varying vec2 vUv; varying vec3 vN; varying vec3 vW;
void main(){ if(dash>0. && fract(vUv.x*span/dash)>part) discard; float f=max(0.,dot(normalize(vN),normalize(cameraPosition-vW)));
  gl_FragColor=vec4(a*mix(.55,1.1,f),dim);
  #include <colorspace_fragment>
}`;

const KIND = { rock: 0, earth: 1, gas: 2, ice: 3, crack: 4 } as const;
const ease = (k: number, dt: number) => 1 - Math.exp(-k * dt);
const vec = (p: V3) => new THREE.Vector3(...p);

export function openSpace(canvas: HTMLCanvasElement, sky: Sky, planets: Planet[], still: boolean, moved: (see: See) => void): Space {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: "high-performance" });
  renderer.setClearColor(0x07070b);
  const { width: W, height: H, sunR, eye: far } = sky, scene = new THREE.Scene(), system = new THREE.Group();
  const camera = new THREE.PerspectiveCamera((Math.atan(H / 2 / far) * 360) / Math.PI, W / H, 20, 12000);
  scene.add(system);
  const own: { dispose(): void }[] = [];
  const keep = <X extends { dispose(): void }>(x: X) => { own.push(x); return x; };
  const shader = (fragmentShader: string, uniforms: Record<string, unknown>, more: THREE.ShaderMaterialParameters = {}, vertexShader = VERTEX) =>
    new THREE.ShaderMaterial({ vertexShader, fragmentShader, uniforms: Object.fromEntries(Object.entries(uniforms).map(([k, value]) => [k, { value }])), ...more });

  // stars all around, in the colours stars have
  let s = 7;
  const rnd = () => { s = (s * 16807) % 2147483647; return s / 2147483647; };
  for (const [count, size, strength] of [[3600, 1.2, 0.5], [620, 2, 0.75], [80, 3.2, 0.95]]) {
    const p = new Float32Array(count * 3), col = new Float32Array(count * 3), c = new THREE.Color();
    for (let i = 0; i < count; i++) {
      const y = rnd() * 2 - 1, w = rnd() * Math.PI * 2, d = 2600 + rnd() * 2600, e = Math.sqrt(1 - y * y);
      p.set([Math.cos(w) * e * d, y * d, Math.sin(w) * e * d], i * 3);
      c.setHSL(rnd() < 0.6 ? 0.09 : 0.6, 0.35 * rnd(), (0.45 + 0.55 * rnd()) * strength); col.set([c.r, c.g, c.b], i * 3);
    }
    const g = keep(new THREE.BufferGeometry());
    g.setAttribute("position", new THREE.BufferAttribute(p, 3)); g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    const m = keep(new THREE.PointsMaterial({ size: size * Math.min(2, window.devicePixelRatio || 1), sizeAttenuation: false, vertexColors: true, transparent: true, depthWrite: false }));
    m.onBeforeCompile = (x) => { x.fragmentShader = x.fragmentShader.replace("#include <color_fragment>", "#include <color_fragment>\n diffuseColor.a*=smoothstep(.5,.15,length(gl_PointCoord-.5));"); };
    system.add(new THREE.Points(g, m));
  }

  const reach = 7.5, glow = new THREE.Mesh(keep(new THREE.PlaneGeometry(2, 2)), keep(shader(GLOW, { r: reach }, { blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false },
    "varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }")));
  glow.scale.setScalar(sunR * reach); glow.renderOrder = -1;
  scene.add(glow);  // always faces the reader
  const ball = keep(new THREE.SphereGeometry(1, 72, 48)), fire = keep(shader(SUN, { time: 0 })), star = new THREE.Mesh(ball, fire);
  star.scale.setScalar(sunR); system.add(star);

  const sunWorld = new THREE.Vector3(0, 0, 0);
  const worlds = planets.map((d, i) => {
    const seed = 3.7 + i * 5.31, tone = (h: string) => new THREE.Color(h);
    const mat = keep(shader(PLANET, { a: tone(d.look.a), b: tone(d.look.b), c: tone(d.look.c), sun: sunWorld, seed, dim: 1, kind: KIND[d.look.kind] }));
    const group = new THREE.Group(), body = new THREE.Mesh(ball, mat);
    group.position.copy(vec(d.at)); group.rotation.z = -0.42 + ((i * 7) % 10) * 0.07;
    body.scale.setScalar(d.look.ring ? d.r * 0.86 : d.r); body.rotation.y = i * 1.9; group.add(body);
    const mats = [mat];
    if (d.look.ring) {
      const size = d.r * 0.86, ring = keep(shader(RING, { a: tone(d.look.ring), sun: sunWorld, seed, dim: 1, size }, { side: THREE.DoubleSide, transparent: true, depthWrite: false },
        "varying vec2 vR; varying vec3 vC; varying vec3 vW; void main(){ vR=position.xy; vC=(modelMatrix*vec4(0.,0.,0.,1.)).xyz; vec4 w=modelMatrix*vec4(position,1.); vW=w.xyz; gl_Position=projectionMatrix*viewMatrix*w; }"));
      const disc = new THREE.Mesh(keep(new THREE.RingGeometry(size * 1.26, size * 2.14, 96)), ring);
      disc.rotation.x = -1.22; group.rotation.z = 0.32; group.add(disc); mats.push(ring);
    }
    system.add(group);
    return { id: d.id, body, mats, dim: 1, speed: 0.05 + (i % 5) * 0.013 };
  });

  // links are tubes in space: they pass before and behind planets
  let ties: { id: string; mat: THREE.ShaderMaterial; group: THREE.Group; geo: THREE.BufferGeometry[]; dim: number }[] = [];
  const cone = keep(new THREE.ConeGeometry(1, 2.4, 20)), up = new THREE.Vector3(0, 1, 0);
  const clear = () => { for (const l of ties) { system.remove(l.group); l.mat.dispose(); l.geo.forEach((g) => g.dispose()); } ties = []; };

  // the picture opens from the side and turns to the reader once; after that it sways a little, which shows its depth
  const turn = { x: still ? 0 : 0.55, y: still ? 0 : -1.1 }, want = { x: 0, y: 0 }, back = { x: 0, y: 0 };
  const eye = new THREE.Vector3(0, 0, still ? far : far * 1.35), goal = new THREE.Vector3(0, 0, far);
  let near: Set<string> | null = null, lines: Set<string> | null = null, last = performance.now(), frame = 0, seen = true, moving = true, time = 0, sway = 0, quiet = false, focused = false;
  const v = new THREE.Vector3();
  const see: See = (p) => { system.localToWorld(v.set(...p)); const z = v.z, k = far / Math.max(far * 0.05, camera.position.z - z); v.project(camera); return { x: ((v.x + 1) / 2) * W, y: ((1 - v.y) / 2) * H, s: k, z }; };
  const draw = (now: number) => {
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    const e = still ? 1 : ease(3.6, dt), dx = want.x - turn.x, dy = want.y - turn.y;
    if (!still) { time += dt; sway += ((quiet || focused ? 0 : 1) - sway) * ease(2.5, dt); }
    const go = Math.abs(dx) + Math.abs(dy) > 1e-4 || eye.distanceTo(goal) > 0.05 || sway > 0.002;
    turn.x += dx * e; turn.y += dy * e; eye.lerp(goal, e);
    system.rotation.set(turn.x + Math.sin(time * 0.31) * 0.03 * sway, turn.y + Math.sin(time * 0.23) * 0.075 * sway, 0);
    camera.position.copy(eye); camera.updateMatrixWorld(); system.updateMatrixWorld();
    if (!still) { fire.uniforms.time.value += dt; star.rotation.y += dt * 0.03; }
    const fade = still ? 1 : ease(8, dt);
    for (const w of worlds) {
      if (!still) w.body.rotation.y += dt * w.speed;
      w.dim += ((near && !near.has(w.id) ? 0.25 : 1) - w.dim) * fade;
      for (const m of w.mats) m.uniforms.dim.value = w.dim;
    }
    for (const l of ties) { l.dim += ((lines && !lines.has(l.id) ? 0.1 : 1) - l.dim) * fade; l.mat.uniforms.dim.value = l.dim; }
    renderer.render(scene, camera);
    if (go || moving) { moving = go; moved(see); }
  };
  const loop = (now: number) => { frame = 0; draw(now); if (seen && !document.hidden && !still) frame = requestAnimationFrame(loop); };
  const wake = () => { if (!frame && seen && !document.hidden) { last = performance.now(); frame = requestAnimationFrame(loop); } };
  const watch = new IntersectionObserver(([x]) => { seen = x.isIntersecting; wake(); });
  watch.observe(canvas); document.addEventListener("visibilitychange", wake); wake();

  return {
    resize(w, h) {
      moving = true;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(5e6 / (w * h)))); renderer.setSize(w, h, false); wake();
    },
    links(list) {
      clear();
      ties = list.map(({ arc, color, line }) => {
        const curve = new THREE.QuadraticBezierCurve3(vec(arc.a), vec(arc.q), vec(arc.b)), long = curve.getLength(), group = new THREE.Group();
        const mat = shader(TUBE, { a: new THREE.Color(color), dim: 1, span: long, dash: line === "solid" ? 0 : line === "dashed" ? 24 : 11, part: line === "dashed" ? 0.62 : 0.38 }, { transparent: true },
          VERTEX.replace("varying vec3 vP;", "varying vec2 vUv; varying vec3 vP;").replace("void main(){", "void main(){ vUv=uv;"));
        const tube = new THREE.TubeGeometry(curve, 56, arc.width, 9); group.add(new THREE.Mesh(tube, mat));
        const geo: THREE.BufferGeometry[] = [tube];
        for (const [end, id, t] of [[arc.a, arc.tie.a, 0], [arc.b, arc.tie.b, 1]] as [V3, string, number][]) {
          if (arc.tie.to === null || !(arc.tie.to === id || arc.tie.both_ways)) continue;
          const dir = curve.getTangent(t).multiplyScalar(t ? 1 : -1), tip = new THREE.Mesh(cone.clone(), mat);
          tip.geometry.setAttribute("uv", new THREE.BufferAttribute(new Float32Array(tip.geometry.getAttribute("position").count * 2), 2)); geo.push(tip.geometry);
          tip.scale.setScalar(4 + arc.width * 1.6); tip.position.copy(vec(end)).addScaledVector(dir, 6); tip.quaternion.setFromUnitVectors(up, dir); group.add(tip);
        }
        system.add(group);
        return { id: arc.tie.id, mat, group, geo, dim: 1 };
      });
      moving = true; wake();
    },
    focus(p) {
      focused = !!p;
      if (!p) { Object.assign(want, back); goal.set(0, 0, far); }
      else {  // bring it to the front beside the sun, by the shorter way, and to the left of the panel
        const yaw = -Math.atan2(p[0], p[2]) + 1.05, tau = Math.PI * 2;
        want.y = turn.y + ((((yaw - turn.y + Math.PI) % tau) + tau) % tau) - Math.PI; want.x = Math.atan2(p[1], Math.hypot(p[0], p[2])) * 0.8;
        const at = viewer(sky, want.y, want.x)(p), k = far / at.s; // how far it is then
        goal.set((at.x - W / 2) / at.s + 0.15 * W * 0.72, ((H / 2 - at.y) / at.s) * 0.8, far - k + k * 0.72);
      }
      wake();
    },
    turn(dx, dy) { want.y += dx * 0.005; want.x = Math.max(-1.35, Math.min(1.35, want.x + dy * 0.005)); if (!focused) Object.assign(back, want); wake(); },
    reset() { const tau = Math.PI * 2; turn.y -= Math.round(turn.y / tau) * tau; back.x = back.y = want.x = want.y = 0; focused = false; goal.set(0, 0, far); wake(); },
    calm(on) { quiet = on; },
    light(ids, links) { near = ids; lines = links; wake(); },
    dispose() { cancelAnimationFrame(frame); watch.disconnect(); document.removeEventListener("visibilitychange", wake); clear(); own.forEach((x) => x.dispose()); renderer.dispose(); },
  };
}
