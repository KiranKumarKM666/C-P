import { useEffect, useRef } from "react";
import * as THREE from "three";

function makePlanetTexture(w, h, painter) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d");
  painter(ctx, w, h);
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  return tex;
}

export default function ThreeSpaceCanvas() {
  const containerRef = useRef(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const isDark = () => document.documentElement.getAttribute("data-theme") === "dark";

    const w = el.clientWidth || window.innerWidth || 1280;
    const h = el.clientHeight || window.innerHeight || 720;
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(46, w / Math.max(1, h), 0.1, 200);
    camera.position.set(0, 3.2, 21);

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    } catch {
      return undefined;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h);
    el.appendChild(renderer.domElement);

    // Lighting for realistic shaded globes
    scene.add(new THREE.AmbientLight(0xffffff, 0.75));
    const sun = new THREE.DirectionalLight(0xfff5e4, 1.5);
    sun.position.set(16, 10, 14);
    scene.add(sun);

    const systemGroup = new THREE.Group();
    scene.add(systemGroup);

    // Procedural Textures: Earth, Moon, Mars, Saturn + Rings, Neptune
    const earthTex = makePlanetTexture(512, 256, (ctx, w, h) => {
      ctx.fillStyle = "#124e89";
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = "#2d8a5e";
      [[110, 95, 58, 36], [235, 118, 72, 48], [390, 90, 62, 42], [430, 185, 42, 28]].forEach(([x, y, rx, ry]) => {
        ctx.beginPath();
        ctx.ellipse(x, y, rx, ry, 0.3, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.fillStyle = "rgba(255,255,255,0.22)";
      for (let i = 0; i < 14; i++) {
        ctx.beginPath();
        ctx.ellipse((i * 41) % w, 40 + ((i * 29) % 175), 34, 6, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.fillStyle = "#e8f1f8";
      ctx.fillRect(0, 0, w, 16);
      ctx.fillRect(0, h - 18, w, 18);
    });

    const marsTex = makePlanetTexture(256, 128, (ctx, w, h) => {
      ctx.fillStyle = "#b54a2c";
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = "#8a321a";
      for (let i = 0; i < 18; i++) {
        ctx.beginPath();
        ctx.arc((i * 23) % w, (i * 19) % h, 8 + (i % 6), 0, Math.PI * 2);
        ctx.fill();
      }
    });

    const saturnTex = makePlanetTexture(256, 128, (ctx, w, h) => {
      const bands = ["#d9b97b", "#c49f5d", "#e3c993", "#b8904f", "#d7b676"];
      bands.forEach((col, i) => {
        ctx.fillStyle = col;
        ctx.fillRect(0, (h / bands.length) * i, w, h / bands.length + 1);
      });
    });

    const ringTex = makePlanetTexture(256, 64, (ctx, w, h) => {
      const gr = ctx.createLinearGradient(0, 0, w, 0);
      gr.addColorStop(0, "rgba(218,195,148,0.0)");
      gr.addColorStop(0.25, "rgba(218,195,148,0.75)");
      gr.addColorStop(0.65, "rgba(180,155,112,0.45)");
      gr.addColorStop(1, "rgba(218,195,148,0.0)");
      ctx.fillStyle = gr;
      ctx.fillRect(0, 0, w, h);
    });

    const neptuneTex = makePlanetTexture(256, 128, (ctx, w, h) => {
      ctx.fillStyle = "#2655a8";
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = "rgba(147,197,253,0.35)";
      ctx.fillRect(0, 38, w, 14);
      ctx.fillRect(0, 82, w, 9);
    });

    const moonTex = makePlanetTexture(128, 64, (ctx, w, h) => {
      ctx.fillStyle = "#cbd5e1";
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = "#94a3b8";
      for (let i = 0; i < 12; i++) {
        ctx.beginPath();
        ctx.arc((i * 19) % w, (i * 13) % h, 4 + (i % 4), 0, Math.PI * 2);
        ctx.fill();
      }
    });

    // Earth & Moon focal assembly
    const earth = new THREE.Mesh(
      new THREE.SphereGeometry(2.15, 42, 42),
      new THREE.MeshStandardMaterial({ map: earthTex, roughness: 0.72, metalness: 0.08 })
    );
    earth.position.set(-4.6, 0.3, 0);
    systemGroup.add(earth);

    const moon = new THREE.Mesh(
      new THREE.SphereGeometry(0.45, 24, 24),
      new THREE.MeshStandardMaterial({ map: moonTex, roughness: 0.9 })
    );
    systemGroup.add(moon);

    const mars = new THREE.Mesh(
      new THREE.SphereGeometry(0.92, 32, 32),
      new THREE.MeshStandardMaterial({ map: marsTex, roughness: 0.85 })
    );
    systemGroup.add(mars);

    const saturnGroup = new THREE.Group();
    const saturn = new THREE.Mesh(
      new THREE.SphereGeometry(1.5, 36, 36),
      new THREE.MeshStandardMaterial({ map: saturnTex, roughness: 0.75 })
    );
    const satRing = new THREE.Mesh(
      new THREE.RingGeometry(2.05, 3.1, 64),
      new THREE.MeshBasicMaterial({ map: ringTex, transparent: true, opacity: 0.82, side: THREE.DoubleSide })
    );
    satRing.rotation.x = Math.PI / 2.4;
    saturnGroup.add(saturn, satRing);
    systemGroup.add(saturnGroup);

    const neptune = new THREE.Mesh(
      new THREE.SphereGeometry(1.05, 32, 32),
      new THREE.MeshStandardMaterial({ map: neptuneTex, roughness: 0.7 })
    );
    systemGroup.add(neptune);

    // Subtle Orbital Rings
    const orbitMats = [];
    [5.8, 9.2, 12.6].forEach((rad, i) => {
      const oMat = new THREE.MeshBasicMaterial({
        color: isDark() ? 0x64748b : 0x475569,
        transparent: true,
        opacity: isDark() ? 0.28 : 0.16,
      });
      const oRing = new THREE.Mesh(new THREE.TorusGeometry(rad, 0.018, 10, 120), oMat);
      oRing.rotation.x = Math.PI / 2.25 + i * 0.08;
      oRing.position.copy(earth.position);
      orbitMats.push(oMat);
      systemGroup.add(oRing);
    });

    // 2,200 Cosmic Starfield
    const starCount = 2200;
    const pos = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i++) {
      pos[i * 3] = (Math.random() - 0.5) * 80;
      pos[i * 3 + 1] = (Math.random() - 0.5) * 55;
      pos[i * 3 + 2] = (Math.random() - 0.5) * 45 - 12;
    }
    const starGeo = new THREE.BufferGeometry();
    starGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const starMat = new THREE.PointsMaterial({
      size: 0.09,
      color: isDark() ? 0xf8fafc : 0x334155,
      transparent: true,
      opacity: isDark() ? 0.72 : 0.34,
    });
    const stars = new THREE.Points(starGeo, starMat);
    scene.add(stars);

    const syncTheme = () => {
      const d = isDark();
      starMat.color.setHex(d ? 0xf8fafc : 0x334155);
      starMat.opacity = d ? 0.72 : 0.34;
      orbitMats.forEach((m) => {
        m.color.setHex(d ? 0x64748b : 0x475569);
        m.opacity = d ? 0.28 : 0.16;
      });
    };
    const obs = new MutationObserver(syncTheme);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    let px = 0;
    let py = 0;
    const onMove = (e) => {
      px = (e.clientX / window.innerWidth - 0.5) * 1.4;
      py = (e.clientY / window.innerHeight - 0.5) * 0.9;
    };
    window.addEventListener("pointermove", onMove, { passive: true });

    const onResize = () => {
      if (!el) return;
      camera.aspect = el.clientWidth / Math.max(1, el.clientHeight);
      camera.updateProjectionMatrix();
      renderer.setSize(el.clientWidth, el.clientHeight);
    };
    window.addEventListener("resize", onResize);

    let t = 0.6;
    let rafId = 0;
    const tick = () => {
      if (!reduced) t += 0.008;
      earth.rotation.y += reduced ? 0 : 0.004;
      mars.rotation.y += reduced ? 0 : 0.006;
      saturn.rotation.y += reduced ? 0 : 0.005;
      neptune.rotation.y += reduced ? 0 : 0.004;

      moon.position.set(earth.position.x + Math.cos(t * 1.9) * 3.1, earth.position.y + Math.sin(t * 1.9) * 0.7, Math.sin(t * 1.9) * 3.1);
      mars.position.set(earth.position.x + Math.cos(t * 0.65 + 1.1) * 5.8, 0.6 * Math.sin(t * 0.65), Math.sin(t * 0.65 + 1.1) * 5.8);
      saturnGroup.position.set(earth.position.x + Math.cos(t * 0.42 + 2.8) * 9.2, 0.9 * Math.sin(t * 0.42 + 1), Math.sin(t * 0.42 + 2.8) * 9.2);
      neptune.position.set(earth.position.x + Math.cos(t * 0.28 + 4.4) * 12.6, -0.7 * Math.sin(t * 0.28), Math.sin(t * 0.28 + 4.4) * 12.6);

      stars.rotation.y = t * 0.025;
      systemGroup.rotation.y += (px * 0.14 - systemGroup.rotation.y) * 0.04;
      systemGroup.rotation.x += (py * 0.08 - systemGroup.rotation.x) * 0.04;

      renderer.render(scene, camera);
      if (!reduced) rafId = requestAnimationFrame(tick);
    };
    tick();

    return () => {
      cancelAnimationFrame(rafId);
      obs.disconnect();
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("resize", onResize);
      [earthTex, marsTex, saturnTex, ringTex, neptuneTex, moonTex].forEach((tx) => tx.dispose());
      starGeo.dispose();
      starMat.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === el) el.removeChild(renderer.domElement);
    };
  }, []);

  return <div ref={containerRef} className="fixed inset-0 pointer-events-none z-0" aria-hidden="true" />;
}
