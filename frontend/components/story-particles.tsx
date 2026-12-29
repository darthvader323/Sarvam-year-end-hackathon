"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";

/** Where the Life Graph's stars sit, as shares of the screen; the landing page labels one. */
export const NODES: [number, number][] = [[0.2, 0.6], [0.31, 0.5], [0.42, 0.57], [0.5, 0.44], [0.61, 0.55], [0.72, 0.47], [0.81, 0.58], [0.4, 0.66]];
const EDGES = [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 6], [2, 7]];

const VERT = /* glsl */ `
attribute float aSize;
attribute vec3 aColor;
uniform float uDpr;
uniform float uNight;
varying vec3 vColor;
void main() {
  vColor = mix(aColor, vec3(1.0, 0.93, 0.84), uNight * 0.75);
  gl_Position = vec4(position.x * 2.0 - 1.0, 1.0 - position.y * 2.0, 0.0, 1.0);
  gl_PointSize = aSize * uDpr * (1.0 + uNight * 0.5);
}`;

const FRAG = /* glsl */ `
varying vec3 vColor;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = smoothstep(0.45, 0.2, d) + 0.35 * smoothstep(1.0, 0.2, d);
  gl_FragColor = vec4(vColor, min(a, 1.0));
}`;

const rand = (i: number, k: number) => { const x = Math.sin(i * 127.1 + k * 311.7) * 43758.5453; return x - Math.floor(x); };

/**
 * One swarm of light that changes shape with the story: fireflies over the
 * meadow, a ring round the question, their voice as a waveform, lines of
 * writing, the Life Graph, and back into the morning.
 * `scene` runs 0 to 5; `night` 0 to 1.
 */
export default function StoryParticles({ scene, night }: { scene: { get(): number }; night: { readonly current: number } }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current!;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: false });
    } catch {
      return; // without WebGL the story still reads
    }
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const n = window.innerWidth < 700 ? 450 : 1000;
    const pos = new Float32Array(n * 3);
    const size = new Float32Array(n);
    const colour = new Float32Array(n * 3);
    const palette = ["#f4765c", "#e8759c", "#f2b33a", "#f8a68e"].map((c) => new THREE.Color(c));
    for (let i = 0; i < n; i++) {
      palette[i % palette.length].toArray(colour, i * 3);
      size[i] = 3 + rand(i, 1) * 5;
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(pos, 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("aSize", new THREE.BufferAttribute(size, 1));
    geometry.setAttribute("aColor", new THREE.BufferAttribute(colour, 3));
    const material = new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthTest: false, uniforms: { uDpr: { value: 1 }, uNight: { value: 0 } } });
    const points = new THREE.Points(geometry, material);
    points.frustumCulled = false;
    const world = new THREE.Scene();
    world.add(points);
    const camera = new THREE.Camera();

    const resize = () => {
      const dpr = Math.min(1.25, window.devicePixelRatio || 1);
      renderer.setPixelRatio(dpr);
      renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
      material.uniforms.uDpr.value = dpr;
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);

    // Where particle i sits in each scene, as shares of the screen.
    const shapes: ((i: number, t: number) => [number, number])[] = [
      // fireflies over the flowers
      (i, t) => [rand(i, 2) + 0.012 * Math.sin(t * 0.6 + i), 0.66 + rand(i, 3) * 0.32 + 0.014 * Math.cos(t * 0.8 + i * 1.7)],
      // a loose ring round the question
      (i, t) => { const a = rand(i, 4) * Math.PI * 2 + t * 0.08; const r = 0.85 + rand(i, 5) * 0.35; return [0.5 + Math.cos(a) * 0.36 * r, 0.54 + Math.sin(a) * 0.11 * r]; },
      // their voice
      (i, t) => {
        const bars = 56;
        const b = i % bars;
        const x = b / (bars - 1);
        const level = (0.25 + 0.75 * Math.abs(Math.sin(b * 0.57) * Math.sin(b * 0.17 + 1.0))) * Math.sin(Math.PI * (0.08 + 0.84 * x));
        const h = 0.13 * level * (0.75 + 0.25 * Math.sin(t * 3.0 + b * 0.6));
        return [0.5 + (x - 0.5) * Math.min(0.7, 760 / canvas.clientWidth), 0.56 + (rand(i, 6) * 2 - 1) * h];
      },
      // drifting aside while the page is read
      (i, t) => { const side = i % 2 ? 0.06 : 0.76; return [side + rand(i, 7) * 0.18 + 0.01 * Math.sin(t * 0.5 + i), 0.2 + rand(i, 8) * 0.6 + 0.012 * Math.cos(t * 0.4 + i)]; },
      // the Life Graph
      (i, t) => {
        if (i < n * 0.45) { // bright clusters: the memories
          const [x, y] = NODES[i % NODES.length];
          const a = rand(i, 9) * Math.PI * 2;
          const r = rand(i, 10) ** 2 * 0.016;
          return [x + Math.cos(a) * r, y + Math.sin(a) * r * 1.6 + 0.002 * Math.sin(t + i)];
        }
        if (i < n * 0.7) { // the threads between them
          const [a, b] = EDGES[i % EDGES.length];
          const k = rand(i, 11);
          return [NODES[a][0] + (NODES[b][0] - NODES[a][0]) * k, NODES[a][1] + (NODES[b][1] - NODES[a][1]) * k];
        }
        return [rand(i, 12), rand(i, 13) * 0.62];
      },
      // rising into the morning
      (i, t) => [rand(i, 14) + 0.02 * Math.sin(t * 0.3 + i), 1 - ((rand(i, 15) + t * (0.012 + rand(i, 16) * 0.02)) % 1)],
    ];

    let raf = 0;
    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      const t = still ? 0 : now / 1000;
      const s = Math.min(5, Math.max(0, scene.get()));
      const from = Math.min(4, Math.floor(s));
      for (let i = 0; i < n; i++) {
        // Each light leaves a little before or after its neighbours.
        const k = Math.min(1, Math.max(0, (s - from - rand(i, 17) * 0.3) / 0.7));
        const e = k * k * (3 - 2 * k);
        const [ax, ay] = shapes[from](i, t);
        const [bx, by] = shapes[from + 1](i, t);
        pos[i * 3] = ax + (bx - ax) * e;
        pos[i * 3 + 1] = ay + (by - ay) * e;
      }
      geometry.attributes.position.needsUpdate = true;
      material.uniforms.uNight.value = night.current;
      renderer.render(world, camera);
    };
    raf = requestAnimationFrame(frame);

    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
      geometry.dispose();
      material.dispose();
      renderer.dispose();
    };
  }, [scene, night]);

  return <canvas ref={ref} aria-hidden className="pointer-events-none absolute inset-0 size-full" />;
}
