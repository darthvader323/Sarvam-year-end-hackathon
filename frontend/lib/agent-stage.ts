"use client";

import { useEffect, useRef, type ReactNode, type RefObject } from "react";
import { motionSpec, useMotion } from "@/lib/motion";

/* ============================================================
   AGENT STAGE
   The WebGL2 engine behind the Agent Faces: one hook that draws
   a few shader passes and blends them between agent states.

   Geometry has no vertex data. A pass asks for `count` vertices
   and `instances` copies, and its vertex shader places them from
   gl_VertexID and gl_InstanceID.

   Every state is a weight from 0 to 1 on its own critically
   damped spring, so a change of state picks up from wherever the
   shape is, even halfway through another change.

   Browsers cap live WebGL contexts, so a stage holds one only
   while it is on or near the screen.

   Uniforms every pass can read:
     uI uL uK uC uS   weights: idle, listening, thinking, creating, speaking
     uR               0–1, how much the thinking weight is searching (eases in and out)
     uT               seconds, running faster while the agent works
     uV               a phase that runs on with the voice
     uSpin            accumulated idle, thinking and creating time for continuous rotations
     uB               seconds since "creating" last began
     uLevel           voice level 0–1
     uTap             orb-press position and progress from 0 to 1
     uMouse uHover    pointer (shortest side is -1 to 1) and how much it counts
     uBox            the element marked data-origin: its center and half size, in pixels from the lower left
     uRes uFit        canvas size in pixels, and clip units per stage unit
     uInk uBg uTint   theme ink, the surface behind, and a tint for lit surfaces
     uLight           1 in the light theme
     uCol[5]          the palette a background was given, dark to light (the last repeats when it has four)
     uImg uPic        the picture, and 1 once it has loaded
   ============================================================ */

export type AgentFaceState = "idle" | "listening" | "thinking" | "searching" | "creating" | "speaking";

/** The props every Agent Face shares. */
export type AgentFaceProps = {
  /** What the agent is doing. Searching combines the thinking pose with a scan. */
  state?: AgentFaceState;
  /** Voice level from 0 to 1, or a ref holding one that you write each frame. Omit it to use a simulated voice. */
  level?: number | RefObject<number | null>;
  /** Size in px, or any CSS width such as "100%". It stays square. */
  size?: number | string;
  /** Tracks the mouse, pen and touch. */
  interactive?: boolean;
  className?: string;
};

/** Four colors (five for the gradients), or a set for each theme. */
export type StageColors = readonly string[] | { light: readonly string[]; dark: readonly string[] };

/** The props every Shader Background shares. It fills whatever box you put it in, behind its children.
    Put `data-origin` on your prompt box and the picture starts from there. */
export type ShaderBackgroundProps = {
  /** What your AI is doing. The background picks up its pace, and swells with the voice while it speaks. */
  state?: AgentFaceState;
  /** Voice level from 0 to 1, or a ref holding one that you write each frame. Omit it to use a simulated voice. */
  level?: number | RefObject<number | null>;
  /** Four colors, dark to light, or a set for each theme. The gradients take five; each says what they paint. */
  colors?: StageColors;
  /** 1 is the designed pace. 0 stands still. */
  speed?: number;
  /** Tracks the mouse, pen and touch. */
  interactive?: boolean;
  className?: string;
  /** Shown on top. */
  children?: ReactNode;
};

export type StagePass = {
  /** Vertex shader body. Left out: one full-screen triangle that passes `v`, the stage position. */
  vert?: string;
  frag: string;
  mode?: "triangles" | "strip" | "points";
  count?: number;
  instances?: number;
  /** Solid geometry: depth test on, blending off. */
  depth?: boolean;
};

export type StageOptions = Pick<AgentFaceProps, "state" | "level" | "interactive"> & {
  /** Keep this outside the component so it doesn't change between renders. */
  passes: StagePass[];
  /** Same-origin or CORS-enabled. */
  image?: string;
  /** Device-pixel-ratio cap. Lower it for heavy full-screen shaders. */
  maxDpr?: number;
  /** The moment of "creating" to show when motion is reduced, in seconds. */
  settled?: number;
  colors?: StageColors;
  /** Multiplies the pace. */
  speed?: number;
  /** Draws behind the element's own children. The element needs `isolate`. */
  behind?: boolean;
};

const COMMON = `#version 300 es
precision highp float;
precision highp int;
#define PI 3.14159265
#define TAU 6.2831853
uniform float uT, uV, uB, uLevel, uLight, uHover, uPic;
uniform float uI, uL, uK, uC, uS, uR;
uniform vec2 uRes, uFit, uMouse;
uniform float uDpr;
uniform vec4 uBox;
uniform vec3 uSpin;
// Last orb-press in stage coordinates and its normalized age. A completed
// response costs no distance calculation in the strand and surface shaders.
uniform vec3 uTap;
float tapWave(vec2 point) {
  if (uTap.z >= 1.0) return 0.0;
  float d = length(point - uTap.xy) - 1.6 * uTap.z;
  return exp(-64.0 * d * d) * (1.0 - smoothstep(0.32, 1.0, uTap.z));
}
float tapBeat() {
  return smoothstep(0.0, 0.22, uTap.z) * (1.0 - smoothstep(0.22, 1.0, uTap.z));
}
uniform vec3 uInk, uBg, uTint, uCol[5];
uniform sampler2D uImg;

mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

// Integer hash: a steady random number for instance i, channel k
uint pcg(uint v) {
  uint s = v * 747796405u + 2891336453u;
  uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
  return (w >> 22u) ^ w;
}
float rnd(int i, int k) { return float(pcg(uint(i) * 7u + uint(k) * 92821u + 17u)) / 4294967295.0; }
float h21(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float h31(vec3 p) { p = fract(p * 0.1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
float noise(vec3 p) {
  vec3 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(h31(i), h31(i + vec3(1, 0, 0)), f.x), mix(h31(i + vec3(0, 1, 0)), h31(i + vec3(1, 1, 0)), f.x), f.y),
             mix(mix(h31(i + vec3(0, 0, 1)), h31(i + vec3(1, 0, 1)), f.x), mix(h31(i + vec3(0, 1, 1)), h31(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}
float fbm(vec3 p) { float a = 0.5, s = 0.0; for (int i = 0; i < 4; i++) { s += a * noise(p); p = p * 2.03 + 7.1; a *= 0.5; } return s; }

// Smooth union of two distances
float smin(float a, float b, float k) { float h = max(k - abs(a - b), 0.0) / k; return min(a, b) - h * h * k * 0.25; }

// The palette as one ramp: 0 is its first color, 1 its last
vec3 ramp(float t) { t = clamp(t, 0.0, 1.0) * 3.0; return mix(mix(uCol[0], uCol[1], smoothstep(0.0, 1.0, t)), mix(uCol[2], uCol[3], smoothstep(2.0, 3.0, t)), smoothstep(1.0, 2.0, t)); }

// Matte surface from 0 (shadow) to 1 (lit), tuned for both themes
vec3 clay(float t) {
  t = clamp(t, 0.0, 1.0);
  return uTint * (uLight > 0.5 ? mix(vec3(0.20), vec3(1.0), t) : mix(vec3(0.035), vec3(0.97), t));
}

// Picture colour, cut to a square, y up
vec3 pic(vec2 uv) { return texture(uImg, vec2(uv.x, 1.0 - uv.y)).rgb; }

// Simple perspective: the stage is -1 to 1 on its shortest side
vec4 cam(vec3 p) { float w = 1.0 - p.z / 4.4; return vec4(p.xy * uFit, -p.z * 0.22 * w, w); }

const vec3 SUN = vec3(-0.46, 0.70, 0.55);
`;

const GRAIN = `// How far a pixel is from the marked element, in CSS pixels
// With no box on screen, distances start 40px out, so ripples still spread from the centre but nothing is cut out
float fromBox(vec2 px) { if (uBox.z <= 0.0) return length(px - uBox.xy) / uDpr + 40.0; vec2 d = abs(px - uBox.xy) - uBox.zw; return (length(max(d, 0.0)) + min(max(d.x, d.y), 0.0)) / uDpr; }

// A grain too fine to see that stops soft gradients from banding
float grain() { return (h21(gl_FragCoord.xy + fract(uT) * 61.0) - 0.5) / 128.0; }
`;

const FULL_SCREEN = `out vec2 v;
void main() {
  vec2 q = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2)) * 2.0 - 1.0;
  v = q / uFit;
  gl_Position = vec4(q, 0.0, 1.0);
}`;

/** A made-up voice with syllables and pauses, shared by every stage so they speak together. */
function simulatedVoice(t: number) {
  const syllable = Math.pow(0.5 + 0.5 * Math.sin(t * 9.1 + Math.sin(t * 3.3) * 1.6), 1.4);
  const phrase = Math.min(1, Math.max(0, 0.62 + 0.7 * Math.sin(t * 1.15) + 0.35 * Math.sin(t * 2.7 + 1)));
  return 0.08 + 0.92 * syllable * phrase;
}

type Rgb = [number, number, number];
let probe: CanvasRenderingContext2D | null = null;

/** Any CSS colour as 0–1 red, green and blue, or null when it is transparent. */
function rgb(css: string): Rgb | null {
  probe ??= document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  if (!probe || !css) return null;
  probe.clearRect(0, 0, 1, 1);
  probe.fillStyle = css;
  probe.fillRect(0, 0, 1, 1);
  const [r, g, b, a] = probe.getImageData(0, 0, 1, 1).data;
  return a < 128 ? null : [r / 255, g / 255, b / 255];
}

/** The colour the stage sits on: the nearest ancestor with a fill. */
function surfaceBehind(el: Element): Rgb {
  for (let e: Element | null = el; e; e = e.parentElement) {
    const color = rgb(getComputedStyle(e).backgroundColor);
    if (color) return color;
  }
  return [1, 1, 1];
}

/* Browsers keep about 16 WebGL contexts and drop the oldest past that, which leaves an empty box. A page can show more
   stages than that at once, so only MAX_LIVE run. When another comes on screen, the one that has run longest holds its
   last frame as a still picture and gives up its context; it runs again once a stage leaves the screen. */
const MAX_LIVE = 12;
/** How long a stage draws before it may be held, in ms, so its picture has faded in. */
const SETTLED = 600;
/** Running stages, longest first. Calling one makes it draw again. */
const running = new Set<() => void>();
/** Stages on screen that haven't had a turn yet, or whose context the browser took back. */
const waiting = new Set<() => void>();
/** Stages on screen showing a still picture. */
const held = new Set<() => void>();
const oldest = <T,>(set: Set<T>) => set.values().next().value;
/** Gives a free place to the stage that has waited longest. */
const nextTurn = () => {
  if (running.size >= MAX_LIVE) return;
  const next = oldest(waiting) ?? oldest(held);
  if (!next) return;
  waiting.delete(next);
  held.delete(next);
  next();
};

/** Puts a canvas in the element the returned ref is on, and draws `passes` for the current state. */
export function useAgentStage({ passes, state = "idle", level, image, interactive = true, maxDpr = 2, settled = 6, colors, speed: tempo = 1, behind = false }: StageOptions) {
  const ref = useRef<HTMLDivElement>(null);
  const { reduce, scale } = useMotion();
  const live = useRef({ state, level, interactive, colors, tempo, pace: 1 / scale });
  const kick = useRef<() => void>(() => {});

  useEffect(() => {
    live.current = { state, level, interactive, colors, tempo, pace: 1 / scale };
    kick.current();
  }, [state, level, interactive, colors, tempo, scale]);

  useEffect(() => {
    const host = ref.current;
    if (!host) return;

    let still: HTMLCanvasElement | null = null;
    const again = () => kick.current();

    const mount = () => {
      const canvas = document.createElement("canvas");
      canvas.setAttribute("aria-hidden", "true");
      Object.assign(canvas.style, {
        position: "absolute",
        inset: "0",
        width: "100%",
        height: "100%",
        opacity: "0",
        transition: "opacity var(--orb-motion-duration-slow) var(--orb-motion-ease-out)",
        pointerEvents: "none",
        ...(behind && { zIndex: "-1" }),
      });
      host.appendChild(canvas);
      const gl = canvas.getContext("webgl2", { alpha: true, antialias: true, premultipliedAlpha: true });
      if (!gl) {
        canvas.remove();
        return () => {};
      }

      const programs = passes.map((pass) => {
        const program = gl.createProgram()!;
        for (const [type, source] of [
          [gl.VERTEX_SHADER, COMMON + (pass.vert ?? FULL_SCREEN)],
          [gl.FRAGMENT_SHADER, `${COMMON}${GRAIN}${pass.vert ? "" : "in vec2 v;\n"}out vec4 o;\n${pass.frag}`],
        ] as const) {
          const shader = gl.createShader(type)!;
          gl.shaderSource(shader, source);
          gl.compileShader(shader);
          if (process.env.NODE_ENV !== "production" && !gl.getShaderParameter(shader, gl.COMPILE_STATUS)) console.error("useAgentStage:", gl.getShaderInfoLog(shader));
          gl.attachShader(program, shader);
          gl.deleteShader(shader);
        }
        gl.linkProgram(program);
        const found = new Map<string, WebGLUniformLocation | null>();
        const at = (name: string) => {
          if (!found.has(name)) found.set(name, gl.getUniformLocation(program, name));
          return found.get(name)!;
        };
        return { pass, program, at };
      });

      let disposed = false;
      let raf = 0;
      let last = 0;
      let frame = 0;
      let shownAt = 0;
      let pictured = 0;

      gl.bindVertexArray(gl.createVertexArray());
      gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([128, 128, 128, 255]));
      if (image) {
        const picture = new Image();
        picture.crossOrigin = "anonymous";
        picture.src = image;
        picture.decode().then(
          () => {
            if (disposed) return;
            // The middle square, a little above centre, where faces usually are
            const side = Math.min(picture.naturalWidth, picture.naturalHeight);
            const square = document.createElement("canvas");
            square.width = square.height = Math.min(1024, side);
            square
              .getContext("2d")!
              .drawImage(picture, (picture.naturalWidth - side) / 2, (picture.naturalHeight - side) * 0.3, side, side, 0, 0, square.width, square.height);
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, square);
            gl.generateMipmap(gl.TEXTURE_2D);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
            pictured = 1;
            kick.current();
          },
          () => {},
        );
      }

      let ink: Rgb = [1, 1, 1];
      let tint: Rgb = [1, 1, 1];
      let surface: Rgb = [0, 0, 0];
      let light = 0;
      const palette = new Float32Array(15);
      // Where the picture starts from, such as the prompt box
      const box = [0.5, 0.5, 0, 0];
      const findBox = () => {
        const el = host.querySelector("[data-origin]");
        // No box on screen: keep the last centre but give it no size, so nothing is cut out of the picture
        if (!el?.getClientRects().length) {
          box[2] = box[3] = 0;
          return;
        }
        const a = host.getBoundingClientRect();
        const b = el.getBoundingClientRect();
        box[0] = (b.left + b.width / 2 - a.left) / a.width;
        box[1] = 1 - (b.top + b.height / 2 - a.top) / a.height;
        box[2] = b.width / 2 / a.width;
        box[3] = b.height / 2 / a.height;
      };
      const readColors = () => {
        ink = rgb(getComputedStyle(host).getPropertyValue("--orb-text-primary").trim()) ?? ink;
        surface = surfaceBehind(host);
        light = surface[0] * 0.3 + surface[1] * 0.59 + surface[2] * 0.11 > 0.5 ? 1 : 0;
        const given = live.current.colors;
        const set = given && ("dark" in given ? (light ? given.light : given.dark) : given);
        if (set) for (let i = 0; i < 5; i++) palette.set(rgb(set[Math.min(i, set.length - 1)]) ?? ink, i * 3);
        // A coloured ink tints lit surfaces too; a neutral one leaves them white
        const most = Math.max(...ink);
        tint = most - Math.min(...ink) > 0.12 ? [ink[0] / most, ink[1] / most, ink[2] / most] : [1, 1, 1];
      };
      // Draw in the new colors for a while before this stage may be held, or its still keeps the old ones
      const theme = new MutationObserver(() => {
        readColors();
        shownAt = 0;
        kick.current();
      });
      theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class"] });

      // Weights in uniform order: idle, listening, thinking, creating, speaking
      const slot = (s: AgentFaceState) => ({ idle: 0, listening: 1, thinking: 2, searching: 2, creating: 3, speaking: 4 })[s];
      const weight = [0, 1, 2, 3, 4].map((i) => Number(i === slot(live.current.state)));
      const speed = [0, 0, 0, 0, 0];
      let hurry = Number(live.current.state === "searching");
      let time = 60;
      let voiced = 0;
      let loud = 0;
      // Integrate angular speed instead of multiplying a running clock by
      // a fading weight, which unwinds the entire rotation on exit.
      const spin = [0, 0, 0];
      let built = 0;
      let was = live.current.state;
      const tap = { x: 0, y: 0, age: 1 };
      const pointer = { x: 0, y: 0, toX: 0, toY: 0, on: 0, hover: 0 };

      const draw = (now: number) => {
        raf = 0;
        const { state, level, interactive, pace, tempo } = live.current;
        const real = (last ? Math.min((now - last) / 1000, 0.05) : 0) * pace;
        last = now;
        // Colours can change without any event (a token set on a parent), so look again a few times a second
        if (reduce || frame++ % 20 === 0) {
          readColors();
          findBox();
        }

        // Exact critically damped step. Preserve velocity when interrupted,
        // even when a busy GPU skips frames. Keep background pacing separate.
        const omega = behind ? 4.2 : 4 / motionSpec.spring.base.visualDuration;
        const decay = Math.exp(-omega * real);
        for (let i = 0; i < 5; i++) {
          const to = Number(i === slot(state));
          if (reduce) weight[i] = to;
          else {
            const offset = weight[i] - to;
            const impulse = (speed[i] + omega * offset) * real;
            weight[i] = to + (offset + impulse) * decay;
            speed[i] = (speed[i] - omega * impulse) * decay;
          }
        }
        hurry += (Number(state === "searching") - hurry) * (reduce ? 1 : 1 - decay);
        time += real * tempo * (0.75 + weight[1] * 0.1 + weight[2] * 0.55 + weight[3] * 0.25 + weight[4] * 0.25 + hurry * 0.9);
        if (state === "creating") built = reduce ? settled : was === "creating" ? built + real : 0;
        if (!reduce) {
          spin[0] += real * weight[0];
          spin[1] += real * weight[2] * (1 - hurry);
          spin[2] += real * weight[3];
        }
        was = state;

        const given = typeof level === "object" ? level?.current : level;
        const amplitude = typeof given === "number" && Number.isFinite(given) ? Math.max(0, Math.min(1, given)) : reduce ? 0.6 : simulatedVoice(now / 1000);
        const heard = amplitude * (weight[4] + weight[1] * 0.55);
        loud += (heard - loud) * (reduce ? 1 : 1 - Math.exp(-real * 14));
        voiced += real * (0.6 + loud * 5);
        const follow = reduce ? 1 : 1 - Math.exp(-real * 3 / motionSpec.spring.micro.visualDuration);
        tap.age = interactive && !reduce ? Math.min(1, tap.age + real / motionSpec.spring.emphasis.visualDuration) : 1;
        pointer.x += (pointer.toX - pointer.x) * follow;
        pointer.y += (pointer.toY - pointer.y) * follow;
        pointer.hover += (Number(pointer.on && interactive) - pointer.hover) * follow;

        // A CSS-zoomed ancestor enlarges the canvas, so draw that many more pixels
        const zoom = (host as Element & { currentCSSZoom?: number }).currentCSSZoom ?? 1;
        const dpr = Math.min(window.devicePixelRatio || 1, maxDpr) * zoom;
        const w = Math.max(1, Math.round(host.clientWidth * dpr));
        const h = Math.max(1, Math.round(host.clientHeight * dpr));
        if (canvas.width !== w || canvas.height !== h) {
          canvas.width = w;
          canvas.height = h;
        }
        gl.viewport(0, 0, w, h);
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

        const least = Math.min(w, h);
        for (const { pass, program, at } of programs) {
          gl.useProgram(program);
          gl.uniform1f(at("uT"), time);
          gl.uniform1f(at("uV"), voiced);
          gl.uniform1f(at("uB"), built);
          gl.uniform3fv(at("uSpin"), spin);
          gl.uniform3f(at("uTap"), tap.x, tap.y, tap.age);
          gl.uniform1f(at("uLevel"), loud);
          gl.uniform1f(at("uLight"), light);
          gl.uniform1f(at("uHover"), pointer.hover);
          gl.uniform1f(at("uPic"), pictured);
          gl.uniform1f(at("uI"), weight[0]);
          gl.uniform1f(at("uL"), weight[1]);
          gl.uniform1f(at("uK"), weight[2]);
          gl.uniform1f(at("uC"), weight[3]);
          gl.uniform1f(at("uS"), weight[4]);
          gl.uniform1f(at("uR"), hurry);
          gl.uniform2f(at("uRes"), w, h);
          gl.uniform1f(at("uDpr"), dpr);
          gl.uniform4f(at("uBox"), box[0] * w, box[1] * h, box[2] * w, box[3] * h);
          gl.uniform2f(at("uFit"), least / w, least / h);
          gl.uniform2f(at("uMouse"), pointer.x * pointer.hover, pointer.y * pointer.hover);
          gl.uniform3f(at("uInk"), ...ink);
          gl.uniform3f(at("uBg"), ...surface);
          gl.uniform3f(at("uTint"), ...tint);
          if (at("uCol")) gl.uniform3fv(at("uCol"), palette);
          if (pass.depth) {
            gl.enable(gl.DEPTH_TEST);
            gl.disable(gl.BLEND);
          } else {
            gl.disable(gl.DEPTH_TEST);
            gl.enable(gl.BLEND);
            gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
          }
          const mode = pass.mode === "strip" ? gl.TRIANGLE_STRIP : pass.mode === "points" ? gl.POINTS : gl.TRIANGLES;
          gl.drawArraysInstanced(mode, 0, pass.count ?? 3, pass.instances ?? 1);
        }
        canvas.style.opacity = "1";
        shownAt ||= now;
        still?.remove();
        still = null;
        // Someone is waiting and this has run longest: keep this frame, read while the context still holds it
        if (waiting.size && oldest(running) === again && (reduce || now - shownAt > SETTLED)) return hold(canvas);
        if (!reduce) raf = requestAnimationFrame(draw);
      };

      kick.current = () => {
        if (!disposed && !raf) raf = requestAnimationFrame(draw);
      };

      const move = (e: PointerEvent) => {
        if (!e.isPrimary || reduce || !live.current.interactive) return;
        const r = host.getBoundingClientRect();
        const half = Math.min(r.width, r.height) / 2;
        if (!half) return;
        pointer.toX = (e.clientX - r.left - r.width / 2) / half;
        pointer.toY = -(e.clientY - r.top - r.height / 2) / half;
        pointer.on = 1;
      };
      const down = (e: PointerEvent) => {
        if (behind || reduce || !e.isPrimary || e.button !== 0 || !live.current.interactive) return;
        move(e);
        tap.x = pointer.toX;
        tap.y = pointer.toY;
        tap.age = 0;
      };
      const leave = () => {
        pointer.on = 0;
      };
      const lift = (e: PointerEvent) => {
        if (e.pointerType !== "mouse") leave();
      };
      // Past the browser's limit the oldest context is dropped, which would leave a broken white box
      const dropped = () => {
        if (disposed) return;
        release();
        waiting.add(retry);
      };
      canvas.addEventListener("webglcontextlost", dropped);
      host.addEventListener("pointerdown", down);
      host.addEventListener("pointermove", move);
      host.addEventListener("pointerup", lift);
      host.addEventListener("pointercancel", leave);
      host.addEventListener("pointerleave", leave);
      const resize = new ResizeObserver(() => kick.current());
      resize.observe(host);
      kick.current();

      return () => {
        disposed = true;
        cancelAnimationFrame(raf);
        resize.disconnect();
        theme.disconnect();
        host.removeEventListener("pointerdown", down);
        host.removeEventListener("pointermove", move);
        host.removeEventListener("pointerup", lift);
        host.removeEventListener("pointercancel", leave);
        host.removeEventListener("pointerleave", leave);
        kick.current = () => {};
        gl.getExtension("WEBGL_lose_context")?.loseContext();
        canvas.remove();
      };
    };

    let unmount: (() => void) | null = null;
    const release = () => {
      unmount?.();
      unmount = null;
      running.delete(again);
    };
    const hold = (canvas: HTMLCanvasElement) => {
      still = document.createElement("canvas");
      still.setAttribute("aria-hidden", "true");
      still.style.cssText = canvas.style.cssText;
      still.width = canvas.width;
      still.height = canvas.height;
      still.getContext("2d")?.drawImage(canvas, 0, 0);
      host.appendChild(still);
      release();
      held.add(retry);
      nextTurn();
      // With reduced motion nothing draws by itself, so ask the next one
      if (waiting.size) oldest(running)?.();
    };
    const exit = () => {
      waiting.delete(retry);
      held.delete(retry);
      still?.remove();
      still = null;
      if (!unmount) return;
      release();
      nextTurn();
    };
    const retry = () => {
      if (unmount) return;
      if (running.size >= MAX_LIVE) {
        waiting.add(retry);
        oldest(running)?.();
        return;
      }
      running.add(again);
      unmount = mount();
    };
    const io = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) exit();
        else if (!waiting.has(retry) && !held.has(retry)) retry();
      },
      { rootMargin: "80px" },
    );
    io.observe(host);
    // A still picture has the old theme's colors, so it asks for another turn
    const themed = new MutationObserver(() => {
      if (!held.delete(retry)) return;
      waiting.add(retry);
      if (running.size < MAX_LIVE) nextTurn();
      else oldest(running)?.();
    });
    themed.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class"] });
    return () => {
      io.disconnect();
      themed.disconnect();
      exit();
    };
  }, [passes, image, maxDpr, settled, behind, reduce]);

  return ref;
}
