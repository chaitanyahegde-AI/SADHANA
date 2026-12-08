/* Sadhana 3D bottle viewer (three.js, WebGL).
 *
 * A real 3D bottle drawn in the browser: glass, coloured liquid and a wrap-around label.
 * The label is your artwork (products.label_image) or, if there is none, one drawn from
 * the product name. Drag to turn it; it turns slowly on its own.
 *
 * Built file: static/js/bottle3d.js. To rebuild after editing this source:
 *   npm i three@0.187.0 esbuild
 *   npx esbuild static/js/src/bottle3d.js --bundle --minify --format=iife --outfile=static/js/bottle3d.js
 *
 * API (window.SadhanaBottle):
 *   const v = SadhanaBottle.create(containerEl, { autoRotate: true, interactive: true, onSwipe(dir) {} })
 *   v.show(product, dir)  // product = {id, name, notes, size, color, label, shape}; dir = 1 (next), -1 (prev), 0
 *   v.dispose()
 */
import {
  WebGLRenderer, Scene, PerspectiveCamera, Group, Mesh, Vector2, Color, LatheGeometry, CylinderGeometry,
  PlaneGeometry, CircleGeometry, MeshPhysicalMaterial, MeshStandardMaterial, MeshBasicMaterial, CanvasTexture,
  TextureLoader, SRGBColorSpace, ACESFilmicToneMapping, PMREMGenerator, DirectionalLight, DoubleSide,
} from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

export function supported() {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
  } catch (e) {
    return false;
  }
}

/* ---------- shapes: [radius, height] outline from the base up ---------- */
const SHAPES = {
  // Tall PET honey / syrup bottle with a rounded shoulder and short neck.
  bottle: {
    outline: [[0, 0], [0.84, 0], [0.95, 0.05], [1, 0.18], [1, 3.05], [0.99, 3.25], [0.94, 3.5], [0.84, 3.78],
      [0.68, 4.05], [0.5, 4.28], [0.4, 4.42], [0.37, 4.58], [0.4, 4.62], [0.4, 4.7]],
    fill: 3.55, label: [0.75, 2.75], cap: { r: 0.44, y: 4.6, h: 0.52 }, camY: 2.45, dist: 13.4,
  },
  // Wide jar (honeycomb, creamed honey).
  jar: {
    outline: [[0, 0], [1.1, 0], [1.24, 0.06], [1.28, 0.2], [1.28, 1.85], [1.22, 2.02], [1.08, 2.12], [1.06, 2.32]],
    fill: 1.8, label: [0.45, 1.05], cap: { r: 1.12, y: 2.2, h: 0.42 }, camY: 1.25, dist: 9.4,
  },
};

function lathe(points, scale = 1, top = Infinity) {
  const pts = [];
  for (const [r, y] of points) {
    if (y > top) break;
    pts.push(new Vector2(Math.max(0, r * scale), y));
  }
  if (top !== Infinity) {
    const last = pts[pts.length - 1];
    pts.push(new Vector2(last.x, top), new Vector2(0, top));
  }
  return new LatheGeometry(pts, 96);
}

/* ---------- label drawn from text when there is no artwork ---------- */
function drawLabel(p) {
  const W = 2048, H = 900, c = document.createElement("canvas");
  c.width = W; c.height = H;
  const g = c.getContext("2d");
  g.fillStyle = "#FBF6EC"; g.fillRect(0, 0, W, H);
  // paper grain
  g.globalAlpha = 0.05;
  for (let i = 0; i < 2400; i++) { g.fillStyle = i % 2 ? "#8a6a3a" : "#fff"; g.fillRect(Math.random() * W, Math.random() * H, 2, 2); }
  g.globalAlpha = 1;
  g.strokeStyle = p.color || "#C8821E"; g.lineWidth = 6; g.strokeRect(28, 28, W - 56, H - 56);
  g.lineWidth = 2; g.strokeRect(44, 44, W - 88, H - 88);
  // The front of the bottle faces the camera at u = 0.25 of the texture; centre the text there.
  const cx = W * 0.25;
  g.textAlign = "center";
  g.fillStyle = p.color || "#C8821E";
  g.font = '400 40px "Space Mono", monospace';
  g.fillText("SADHANA  ·  MALNAD", cx, 150);
  g.fillStyle = "#2A2118";
  let size = 150;
  const title = (p.name || "").replace(/,\s*[\d.]+\s*(ml|l|g|kg)\b.*$/i, "");
  // Wrap the name over two lines if needed, as large as fits in the front half of the label.
  const words = title.split(" "), lines = [];
  let fit;
  do {
    g.font = `650 ${size}px "Playfair Display", Georgia, serif`;
    lines.length = 0; let line = "";
    for (const w of words) {
      const t = line ? line + " " + w : w;
      if (g.measureText(t).width > W * 0.42 && line) { lines.push(line); line = w; } else { line = t; }
    }
    lines.push(line);
    fit = lines.length <= 2 && lines.every(l => g.measureText(l).width <= W * 0.44);
    size -= 6;
  } while (!fit && size > 56);
  const top = lines.length === 1 ? 360 : 300;
  lines.forEach((l, i) => g.fillText(l, cx, top + i * size * 1.08));
  g.font = 'italic 500 50px "Lora", Georgia, serif'; g.fillStyle = "#6A5A44";
  g.fillText(p.notes || "Raw · Never heated", cx, 560);
  g.fillStyle = p.color || "#C8821E";
  g.beginPath(); g.arc(cx, 640, 10, 0, Math.PI * 2); g.fill();
  g.font = '600 64px "DM Sans", sans-serif'; g.fillStyle = "#2A2118";
  g.fillText(p.size || "", cx, 760);
  // back panel
  const bx = W * 0.72;
  g.font = '400 34px "Space Mono", monospace'; g.fillStyle = "#7D6A4E";
  ["RAW  ·  UNHEATED", "CLOTH-STRAINED", "BOTTLED IN KARNATAKA"].forEach((t, i) => g.fillText(t, bx, 360 + i * 80));
  const tex = new CanvasTexture(c);
  tex.colorSpace = SRGBColorSpace; tex.anisotropy = 8;
  return tex;
}

function shadowTexture() {
  const c = document.createElement("canvas"); c.width = c.height = 256;
  const g = c.getContext("2d"), grd = g.createRadialGradient(128, 128, 10, 128, 128, 128);
  grd.addColorStop(0, "rgba(30,20,8,0.55)"); grd.addColorStop(1, "rgba(30,20,8,0)");
  g.fillStyle = grd; g.fillRect(0, 0, 256, 256);
  return new CanvasTexture(c);
}

/* ---------- one bottle ---------- */
function buildBottle(p, labelTex) {
  const shape = SHAPES[p.shape] || SHAPES.bottle;
  const color = new Color(p.color || "#C8821E");
  const group = new Group();

  const glass = new Mesh(lathe(shape.outline), new MeshPhysicalMaterial({
    color: 0xffffff, roughness: 0.06, metalness: 0, transparent: true, opacity: 0.22, clearcoat: 1,
    clearcoatRoughness: 0.05, side: DoubleSide, depthWrite: false,
  }));
  glass.renderOrder = 3;

  const glow = color.clone().lerp(new Color("#FFD27A"), 0.35);
  const liquid = new Mesh(lathe(shape.outline, 0.955, shape.fill), new MeshPhysicalMaterial({
    color: glow, roughness: 0.06, metalness: 0, transmission: 0.82, thickness: 1.4, ior: 1.49,
    attenuationColor: color, attenuationDistance: 1.6, clearcoat: 0.8, clearcoatRoughness: 0.05,
    emissive: color, emissiveIntensity: 0.18, specularIntensity: 1,
  }));
  liquid.renderOrder = 1;

  const [ly0, ly1] = shape.label;
  const r = shape.outline.reduce((m, [x]) => Math.max(m, x), 0) * 1.012;
  // thetaStart chosen so the label's centre (u = 0.25) faces the camera (+z).
  const labelGeo = new CylinderGeometry(r, r, ly1 - ly0, 128, 1, true, -Math.PI * 0.5, Math.PI * 2);
  const label = new Mesh(labelGeo, new MeshStandardMaterial({ map: labelTex, roughness: 0.55, metalness: 0 }));
  label.position.y = (ly0 + ly1) / 2;
  label.renderOrder = 2;

  const capMat = new MeshPhysicalMaterial({ color: p.capColor || 0xf6f1e6, roughness: 0.35, clearcoat: 0.4 });
  const cap = new Mesh(new CylinderGeometry(shape.cap.r, shape.cap.r * 1.02, shape.cap.h, 64, 1), capMat);
  cap.position.y = shape.cap.y + shape.cap.h / 2;
  const capTop = new Mesh(new CircleGeometry(shape.cap.r * 0.92, 64), capMat);
  capTop.rotation.x = -Math.PI / 2; capTop.position.y = shape.cap.y + shape.cap.h + 0.001;

  group.add(liquid, label, glass, cap, capTop);
  group.userData = { shape, dispose() { group.traverse(o => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); }); } };
  return group;
}

/* ---------- viewer ---------- */
export function create(container, opts = {}) {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.domElement.style.cssText = "width:100%;height:100%;display:block;touch-action:pan-y;cursor:grab";
  renderer.domElement.setAttribute("aria-hidden", "true");
  container.appendChild(renderer.domElement);

  const scene = new Scene();
  const pmrem = new PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  const key = new DirectionalLight(0xfff1dc, 1.6); key.position.set(4, 6, 5); scene.add(key);
  const rim = new DirectionalLight(0xffd9a0, 1.4); rim.position.set(-5, 3, -4); scene.add(rim);
  const back = new DirectionalLight(0xffc870, 2.2); back.position.set(0, 2.5, -8); scene.add(back);

  const camera = new PerspectiveCamera(28, 1, 0.1, 100);
  const floor = new Mesh(new PlaneGeometry(4.2, 4.2), new MeshBasicMaterial({ map: shadowTexture(), transparent: true, depthWrite: false }));
  floor.rotation.x = -Math.PI / 2; floor.position.y = -0.01; scene.add(floor);

  const textures = new Map();
  const loader = new TextureLoader();
  let current = null, leaving = null, anim = null, spin = 0.35, velocity = 0;
  let dragging = false, lastX = 0, dragDX = 0, downAt = 0;
  let visible = true, raf = 0, disposed = false, lastT = performance.now();
  const auto = opts.autoRotate !== false && !reduceMotion();

  function labelFor(p) {
    const k = p.label || "gen:" + p.id + ":" + p.color + ":" + p.name;
    if (textures.has(k)) return textures.get(k);
    let tex;
    if (p.label) {
      tex = loader.load(p.label, t => { t.colorSpace = SRGBColorSpace; t.anisotropy = 8; t.needsUpdate = true; });
    } else {
      tex = drawLabel(p);
      // Redraw once the web fonts are ready so the label uses Playfair / Lora.
      if (document.fonts && document.fonts.status !== "loaded") {
        document.fonts.ready.then(() => { const fresh = drawLabel(p); tex.image = fresh.image; tex.needsUpdate = true; });
      }
    }
    textures.set(k, tex);
    return tex;
  }

  function frame(shape) {
    camera.position.set(0, shape.camY + 0.9, shape.dist);
    camera.lookAt(0, shape.camY, 0);
  }

  function resize() {
    const w = container.clientWidth || 300, h = container.clientHeight || 300;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    // Keep the whole bottle in view on narrow containers.
    camera.fov = w / h < 0.75 ? 34 : 28;
    camera.updateProjectionMatrix();
  }

  function show(p, dir = 0) {
    const next = buildBottle(p, labelFor(p));
    next.rotation.y = current ? current.rotation.y : -0.35;
    scene.add(next);
    frame(next.userData.shape);
    if (leaving) { scene.remove(leaving); leaving.userData.dispose(); leaving = null; }
    if (current && dir && !reduceMotion()) {
      leaving = current;
      next.position.x = dir * 4.5;
      anim = { t0: performance.now(), dur: 750, dir, from: current, to: next };
    } else if (current) {
      scene.remove(current); current.userData.dispose();
    }
    current = next;
    kick();
  }

  const ease = t => 1 - Math.pow(1 - t, 3);

  function tick(t) {
    raf = 0;
    if (disposed) return;
    const dt = Math.min(0.05, (t - lastT) / 1000); lastT = t;
    if (anim) {
      const k = Math.min(1, (t - anim.t0) / anim.dur), e = ease(k);
      anim.from.position.x = -anim.dir * 4.5 * e;
      anim.from.rotation.y += dt * 9 * (1 - e);
      anim.to.position.x = anim.dir * 4.5 * (1 - e);
      anim.to.rotation.y += dt * 9 * (1 - e) + dt * 2;
      if (k >= 1) { scene.remove(anim.from); anim.from.userData.dispose(); leaving = null; anim = null; }
    }
    if (current && !dragging) {
      velocity *= Math.pow(0.04, dt);
      current.rotation.y += velocity * dt + (auto ? spin * dt : 0);
    }
    // Gentle bob while idle (the shadow on the floor stays put).
    if (current && auto && !anim) current.position.y = Math.sin(t / 900) * 0.07;
    renderer.render(scene, camera);
    if (visible && (auto || anim || Math.abs(velocity) > 0.01 || dragging)) kick();
  }
  function kick() { if (!raf && !disposed) raf = requestAnimationFrame(tick); }

  /* drag to turn; a long or fast fling asks for the next / previous product */
  const el = renderer.domElement;
  if (opts.interactive !== false) {
    el.addEventListener("pointerdown", e => {
      dragging = true; lastX = e.clientX; dragDX = 0; downAt = performance.now(); velocity = 0;
      el.setPointerCapture(e.pointerId); el.style.cursor = "grabbing"; kick();
    });
    el.addEventListener("pointermove", e => {
      if (!dragging || !current) return;
      const dx = e.clientX - lastX; lastX = e.clientX; dragDX += dx;
      current.rotation.y += dx * 0.012;
      velocity = dx * 0.6;
    });
    const up = () => {
      if (!dragging) return;
      dragging = false; el.style.cursor = "grab";
      const ms = performance.now() - downAt, w = container.clientWidth || 1;
      const fling = Math.abs(dragDX) > w * 0.35 || (Math.abs(dragDX) > 60 && Math.abs(dragDX) / ms > 1.1);
      if (fling && opts.onSwipe) opts.onSwipe(dragDX < 0 ? 1 : -1);
      kick();
    };
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
  }

  const ro = new ResizeObserver(() => { resize(); kick(); });
  ro.observe(container);
  const io = new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible) { lastT = performance.now(); kick(); } });
  io.observe(container);
  document.addEventListener("visibilitychange", () => { visible = !document.hidden; if (visible) { lastT = performance.now(); kick(); } });
  resize();

  return {
    show,
    nudge(amount) { velocity += amount; kick(); },
    dispose() {
      disposed = true; ro.disconnect(); io.disconnect(); cancelAnimationFrame(raf);
      [current, leaving].forEach(g => g && g.userData.dispose());
      textures.forEach(t => t.dispose());
      renderer.dispose(); el.remove();
    },
  };
}

window.SadhanaBottle = { create, supported };
