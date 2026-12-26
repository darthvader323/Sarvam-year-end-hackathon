/* ============================================================
   AGENT CHARACTER
   What the raymarched Agent Faces share, on top of the Agent
   Stage: the pose (they turn to look, lean in to listen, hop as
   they create), eyes and mouth that change with the state, studio
   lighting and the marcher. A face only says what it is made of:

     float body(vec3 q)          its shape, as a distance
     vec3 surf(q, n, rd, occ)    its material and face
     vec4 aura(float md)         light or fuzz outside the shape
   ============================================================ */

import type { StagePass } from "./agent-stage";

const KIT = `
float gM;
vec3 gP;
float fillW(float d) { float w = max(fwidth(d), 1e-4); return 1.0 - smoothstep(-w, w, d); }
float rbox(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
float sdRoundBox(vec3 p, vec3 b, float r) { vec3 q = abs(p) - b + r; return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0) - r; }
float sdEll(vec3 p, vec3 r) { float k0 = length(p / r); float k1 = length(p / (r * r)); return k0 * (k0 - 1.0) / k1; }
float capsule2(vec2 p, float h, float r) { p.y -= clamp(p.y, -h, h); return length(p) - r; }
float sdArc2(vec2 p, float a, float ra, float rb) { vec2 sc = vec2(sin(a), cos(a)); p.x = abs(p.x); return ((sc.y * p.x > sc.x * p.y) ? length(p - sc * ra) : abs(length(p) - ra)) - rb; }
float sdSeg(vec2 p, vec2 a, vec2 b) { vec2 pa = p - a, ba = b - a; return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0)); }
float sdStar5(vec2 p, float r, float rf) { const vec2 k1 = vec2(0.809016994375, -0.587785252292); const vec2 k2 = vec2(-k1.x, k1.y); p.x = abs(p.x); p -= 2.0 * max(dot(k1, p), 0.0) * k1; p -= 2.0 * max(dot(k2, p), 0.0) * k2; p.x = abs(p.x); p.y -= r; vec2 ba = rf * vec2(-k1.y, k1.x) - vec2(0.0, 1.0); float h = clamp(dot(p, ba) / dot(ba, ba), 0.0, r); return length(p - ba * h) * sign(p.y * ba.x - p.x * ba.y); }
float spark4(vec2 p, float s) { s = max(s, 1e-3); vec2 q = abs(p) / s; return (pow(q.x, 0.55) + pow(q.y, 0.55) - 0.95) * s; }
mat3 rotY(float a) { float c = cos(a), s = sin(a); return mat3(c, 0.0, -s, 0.0, 1.0, 0.0, s, 0.0, c); }
mat3 rotX(float a) { float c = cos(a), s = sin(a); return mat3(1.0, 0.0, 0.0, 0.0, c, s, 0.0, -s, c); }

// Eyes acquire a target before the head catches up. Pause at either
// end of a search sweep so the agent appears to inspect each result.
vec2 target(float t) {
  vec2 drift = vec2(0.32 * sin(t * 0.52), 0.13 * sin(t * 0.73));
  vec2 think = vec2(0.48 * tanh(2.6 * sin(t * 0.68)), 0.60);
  vec2 scan = vec2(0.78 * tanh(2.8 * sin(t * 0.98)), 0.16 * cos(t * 1.96) - 0.08);
  vec2 g = drift * uI + mix(think, scan, uR) * uK;
  g += vec2(0.10, 0.08 + 0.14 * uLevel) * uL + vec2(0.0, 0.16) * uC;
  return g * (1.0 - uHover * (1.0 - uK * 0.72))
    + clamp(uMouse, -1.0, 1.0) * (0.78 - 0.55 * uK);
}
vec2 gaze() { return target(uT); }
float blinkK() {
  float bl = fract(uT * 0.19 + 0.4 + 0.05 * sin(uT * 0.52));
  return smoothstep(0.0, 0.014, bl) - smoothstep(0.017, 0.045, bl);
}
// A soft beat in [0,1] with a rounded peak and time to settle.
float beat(float phase) { float a = 0.5 + 0.5*cos(phase); return a*a*a; }
float bandAt(float d, float width) { float x=d/width; return exp(-x*x); }
float voice() { return uS * uLevel; }
float sW() { return uK * uR; }
float tW() { return uK * (1.0 - uR); }
mat3 rotZ(float a) { float c = cos(a), s = sin(a); return mat3(c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0); }
float sdCylY(vec3 p, float r, float h) { vec2 d = abs(vec2(length(p.xz), p.y)) - vec2(r, h); return min(max(d.x, d.y), 0.0) + length(max(d, 0.0)); }

// Each character sets its own framing and six poses. Blend the transforms
// once per fragment, outside the distance and normal sampling loops.
mat3 turn;
vec3 offset;
vec3 stretch;
void stagePose(float size, vec4 rest, vec4 listen, vec4 think, vec4 search, vec4 create, vec4 talk) {
  vec4 a = uI*rest + uL*listen + tW()*think + sW()*search + uC*create + uS*talk;
  vec2 g = target(uT - 0.12);
  turn = rotX(g.y * 0.38) * rotY(-g.x * 0.46) * rotZ(a.z);
  offset = vec3(a.xy, 0.105 * uL);
  float k = a.w - 0.052 * tapBeat() - 0.008 * blinkK();
  stretch = vec3(1.0 + 0.48*k, 1.0/(1.0+k), 1.0 + 0.48*k) / size;
}
vec3 pose(vec3 p) { return (turn * (p - offset)) * stretch; }

// The signature expression is supplied by the character, in eye space.
float maker(vec2 q, float side);
float eyesD(vec2 uv, float sep) {
  uv -= gaze() * vec2(0.07, 0.05);
  vec2 q = vec2(abs(uv.x) - sep, uv.y);
  float idle = capsule2(q, 0.055, 0.048);
  float lis = capsule2(q, 0.041, 0.062 + 0.009 * uLevel);
  vec2 lid = vec2(q.x, q.y - 0.018 + 0.24 * q.x);
  float thk = capsule2(lid.yx, 0.032, 0.026);
  float hunt = capsule2(q, 0.027, 0.052 + 0.009 * sign(uv.x) * gaze().x);
  float cre = maker(q, sign(uv.x));
  float spk = sdArc2(q + vec2(0.0, 0.03), 1.18, 0.058 + 0.012 * uLevel, 0.025);
  float d = idle * uI + lis * uL + mix(thk, hunt, uR) * uK + cre * uC + spk * uS;
  d = mix(d, spk, tapBeat() * (uI + uL));
  return mix(d, capsule2(q.yx, 0.034, 0.012), blinkK() * (uI + uL + sW()));
}
float mouthD(vec2 uv) {
  vec2 m = uv - vec2(0.0, -0.15) - gaze() * vec2(0.06, 0.04);
  float mo = 0.012 + 0.05 * uLevel;
  return (length(m / vec2(0.05, mo)) - 1.0) * min(0.05, mo) + (1.0 - uS) * 0.4;
}
float faceD(vec2 uv, float sep) { return min(eyesD(uv, sep), mouthD(uv)); }
// Eyes and mouth in ink, with a glossy catchlight in each eye
void paintFace(inout vec3 col, vec2 uv, float sep, vec3 ink, float front) {
  vec2 e = uv - gaze() * vec2(0.07, 0.05);
  vec2 lens = vec2(e.x - sign(e.x) * sep, e.y);
  float d = eyesD(uv, sep);
  float spec = fillW(length(lens - vec2(-0.014, 0.037)) - 0.017);
  float glint = fillW(length(lens - vec2(0.016, 0.014)) - 0.006);
  vec3 iris = ink * (0.42 + 0.85 * smoothstep(0.0, 0.09, -lens.y));
  iris += (1.65 * spec + 0.46 * glint) * (1.0 - tapBeat()) * (uI + uL + sW()) * (1.0 - blinkK());
  col *= 1.0 - 0.23 * front * bandAt(d,0.016);
  col = mix(col, iris, fillW(d) * front);
  col = mix(col, ink, fillW(mouthD(uv)) * front);
}

// A curved cyclorama with two narrow strip boxes. Evaluate reflections
// in world space so they slide across the model as its surface turns.
vec3 env(vec3 r) {
  vec3 light = vec3(0.012,0.010,0.032) + vec3(0.085,0.095,0.19)*smoothstep(0.2,0.98,r.y);
  float top = rbox(rot(0.38)*(r.xy-vec2(-0.37,0.75)),vec2(0.34,0.067),0.042);
  light += vec3(4.8,4.4,4.6)*(1.0-smoothstep(-0.014,0.030,top))*smoothstep(-0.13,0.16,r.z);
  float warm = dot(r, normalize(vec3(-0.95,0.12,-0.30)));
  float cool = dot(r, normalize(vec3(0.93,0.32,-0.26)));
  light += vec3(2.4,0.34,0.86) * smoothstep(0.78,0.99,warm);
  light += vec3(0.16,1.55,2.7) * smoothstep(0.81,0.995,cool);
  light += vec3(2.2,1.15,1.25)*bandAt(r.z+0.42,0.055)*smoothstep(0.56,0.86,-r.x);
  light += vec3(1.25,1.8,2.9)*bandAt(r.z+0.30,0.075)*smoothstep(0.45,0.85,r.x);
  light += vec3(0.54,0.25,0.43)*smoothstep(0.79,1.0,-r.y);
  light += vec3(1.6,1.65,2.0)*smoothstep(0.92,0.99,dot(r,normalize(vec3(0.33,0.76,-0.6))));
  return light;
}
// Clear coat, with a bright rolled edge and a dark band just inside.
vec3 lacquer(vec3 n, vec3 rd, vec3 tint) {
  float f = clamp(dot(n,-rd),0.0,1.0);
  float side = smoothstep(-0.72,0.72,n.x+0.28*n.y);
  vec3 rim = mix(vec3(1.0,0.38,0.19),vec3(0.26,0.48,1.0),side);
  return tint * rim * (1.12*bandAt(f-0.20,0.085)+0.34*bandAt(f-0.44,0.10))
    + (0.11+0.85*pow(1.0-f,3.0))*env(reflect(rd,n));
}
float nap(vec3 q) {
  vec3 p=q*130.0;
  return 0.70*noise(p*vec3(1.5,0.45,0.9)) + 0.30*noise(p*2.0);
}
vec3 blush(vec3 col, vec2 uv, float gap, float strength) {
  vec2 c = (vec2(abs(uv.x)-gap,uv.y+0.075))/vec2(0.106,0.068);
  return mix(col,vec3(1.0,0.18,0.24),exp(-dot(c,c))*strength);
}
const vec3 KEY = vec3(-0.50, 0.70, 0.55);
// base colour, gloss 0 matte to 1 lacquer, sss how much light soaks through, rim a coloured edge light, occ ambient occlusion
vec3 shade(vec3 base, vec3 n, vec3 rd, float gloss, float sss, vec3 rim, float occ) {
  vec3 L = normalize(KEY);
  float ndl = dot(n, L);
  float ndv = max(dot(n, -rd), 0.0);
  float wrap = 0.18 + 0.42 * sss;
  float key = clamp((ndl + wrap)/(1.0 + wrap),0.0,1.0);
  vec3 sky = mix(vec3(0.15,0.075,0.14),vec3(0.26,0.32,0.49),0.5+0.5*n.y);
  vec3 col = base*(sky + vec3(1.0,0.92,0.86)*key*key*1.27);
  col += base*base * sss * (0.24 + 0.2*smoothstep(0.3,1.0,-n.y));
  col += vec3(1.0,0.49,0.22)*smoothstep(0.60,0.99,dot(n,normalize(vec3(-0.90,0.16,-0.39))))*(0.45+sss);
  col += vec3(0.21,0.38,0.96)*smoothstep(0.65,0.98,dot(n,normalize(vec3(0.92,0.05,-0.4))))*0.85;
  col *= occ;
  vec3 reflected = env(reflect(rd,n));
  col += reflected*(0.015+0.35*gloss*gloss)*occ;
  col += gloss*lacquer(n,rd,0.5+base*0.5);
  col += (rim+base*0.32)*pow(max(0.0,1.0-ndv),2.6)*(1.5-0.6*gloss);
  col += vec3(1.0,0.90,0.76)*pow(max(0.0,dot(n,normalize(L-rd))),13.0+90.0*gloss)*(0.095+0.32*gloss);
  return col;
}
`;

const MARCH = `
float map(vec3 p) { return body(pose(p)) * 0.84; }
vec3 calcN(vec3 p) {
  const vec2 k = vec2(1.0, -1.0); float h = 0.0015;
  return normalize(k.xyy * map(p + k.xyy * h) + k.yyx * map(p + k.yyx * h) + k.yxy * map(p + k.yxy * h) + k.xxx * map(p + k.xxx * h));
}
float calcAO(vec3 p, vec3 n) { float o = 0.0, s = 1.0; for (int i = 1; i <= 4; i++) { float h = 0.05 * float(i); o += (h - map(p + n * h)) * s; s *= 0.6; } return clamp(1.0 - 2.2 * o, 0.0, 1.0); }
void main() {
  perform();
  vec3 ro = vec3(0.0, 0.0, 3.0);
  vec3 rd = normalize(vec3(v * 0.33, -1.0));
  float t = 1.8, md = 1e3, mt = 1.8;
  for (int i = 0; i < 90; i++) {
    float d = map(ro + rd * t);
    if (d < md) { md = d; mt = t; }
    if (d < 0.0006 || t > 4.6) break;
    t += d;
  }
  float pw = 1.85 / min(uRes.x, uRes.y);
  float a = 1.0 - smoothstep(0.0, pw, md);
  vec3 col = vec3(0.0);
  if (a > 0.0) {
    vec3 p = ro + rd * mt;
    vec3 n = calcN(p);
    float ao = calcAO(p, n);
    vec3 q = pose(p);
    body(q);
    col = surf(q, n, rd, ao);
    col = clamp((col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14), 0.0, 1.0);
  }
  vec4 au = aura(md) * (1.0 - smoothstep(0.62, 0.98, length(v)));
  o = vec4(col * a + au.rgb * (1.0 - a), a + au.a * (1.0 - a));
}
`;

/** For a face with nothing outside its shape. */
export const NO_AURA = `vec4 aura(float md) { return vec4(0.0); }`;

/** One face's shader, ready for `useAgentStage`. */
export const character = (body: string): StagePass[] => [{ frag: KIT + body + MARCH }];
