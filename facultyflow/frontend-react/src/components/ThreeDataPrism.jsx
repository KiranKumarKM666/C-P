import { useEffect, useRef } from "react";
import * as THREE from "three";

export default function ThreeDataPrism({
  mode = "bars", // bars | risk | prism
  items = [],    // [{ label, value (0-100), cie (0-100), risk ('Green'|'Yellow'|'Orange'|'Red') }]
  threshold = 75,
  riskRatio = 0.2,
  height = 200,
}) {
  const hostRef = useRef(null);

  useEffect(() => {
    const el = hostRef.current;
    if (!el) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const w = el.clientWidth || 420;
    const h = el.clientHeight || height;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, w / Math.max(1, h), 0.1, 80);
    camera.position.set(0, 3.2, 8.2);
    camera.lookAt(0, 0.9, 0);

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    } catch {
      return undefined;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h);
    el.appendChild(renderer.domElement);

    scene.add(new THREE.AmbientLight(0xffffff, 0.85));
    const dl = new THREE.DirectionalLight(0xffffff, 0.8);
    dl.position.set(6, 10, 8);
    scene.add(dl);

    const stage = new THREE.Group();
    scene.add(stage);

    if (items.length > 0 && (mode === "bars" || mode === "risk")) {
      // Base grid floor
      const grid = new THREE.GridHelper(9, 9, 0x64748b, 0x94a3b8);
      grid.material.transparent = true;
      grid.material.opacity = 0.22;
      stage.add(grid);

      if (mode === "bars") {
        // Cutoff plane at threshold (e.g. 75% attendance or 40% CIE)
        const planeY = (threshold / 100) * 3.0;
        const cutGeo = new THREE.PlaneGeometry(8.2, 2.2);
        const cutMat = new THREE.MeshBasicMaterial({
          color: 0xdc2626,
          transparent: true,
          opacity: 0.14,
          side: THREE.DoubleSide,
        });
        const cutPlane = new THREE.Mesh(cutGeo, cutMat);
        cutPlane.rotation.x = Math.PI / 2;
        cutPlane.position.y = planeY;
        stage.add(cutPlane);

        const slice = items.slice(0, 14);
        const step = 7.4 / Math.max(1, slice.length);
        slice.forEach((it, i) => {
          const val = Math.max(2, Math.min(100, Number(it.value ?? 0)));
          const barH = (val / 100) * 3.0;
          const color =
            val >= threshold ? 0x059669 : val >= threshold - 10 ? 0xd97706 : 0xdc2626;
          const geo = new THREE.BoxGeometry(Math.min(0.45, step * 0.68), barH, 0.45);
          const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.35, metalness: 0.12 });
          const bar = new THREE.Mesh(geo, mat);
          bar.position.set(-((slice.length - 1) * step) / 2 + i * step, barH / 2, 0);
          stage.add(bar);
        });
      } else {
        // 3D Risk Scatter (Attendance X, CIE Y, Risk Z)
        const cutPlane = new THREE.Mesh(
          new THREE.PlaneGeometry(4.2, 4.2),
          new THREE.MeshBasicMaterial({ color: 0xdc2626, transparent: true, opacity: 0.11, side: THREE.DoubleSide })
        );
        cutPlane.rotation.x = Math.PI / 2;
        cutPlane.position.y = 0.05;
        cutPlane.position.x = -1.6;
        stage.add(cutPlane);

        items.slice(0, 30).forEach((it) => {
          const att = Number(it.value ?? 75);
          const cie = Number(it.cie ?? 50);
          const color =
            it.risk === "Red" || it.risk === "Critical"
              ? 0xdc2626
              : it.risk === "Orange" || it.risk === "Yellow" || it.risk === "Advisory"
              ? 0xd97706
              : 0x059669;
          const node = new THREE.Mesh(
            new THREE.SphereGeometry(0.18, 16, 16),
            new THREE.MeshStandardMaterial({ color, roughness: 0.3 })
          );
          node.position.set(((att - 50) / 50) * 3.6, (cie / 100) * 2.8, it.risk === "Red" ? 1.1 : -0.6);
          stage.add(node);
        });
      }
    } else {
      camera.position.set(0, 0.2, 5.4);
      camera.lookAt(0, 0, 0);
      const color = riskRatio > 0.35 ? 0xdc2626 : riskRatio > 0.15 ? 0xd97706 : 0x059669;
      stage.add(
        new THREE.Mesh(
          new THREE.OctahedronGeometry(1.35, 0),
          new THREE.MeshBasicMaterial({ color, wireframe: true, transparent: true, opacity: 0.72 })
        )
      );
    }

    let pointerX = 0;
    const onMove = (e) => {
      const r = el.getBoundingClientRect();
      pointerX = ((e.clientX - r.left) / Math.max(1, r.width) - 0.5) * 0.7;
    };
    el.addEventListener("pointermove", onMove, { passive: true });

    let t = 0;
    let rafId = 0;
    const animate = () => {
      if (!reduced) t += 0.008;
      stage.rotation.y = Math.sin(t * 0.7) * 0.24 + pointerX * 0.4;
      renderer.render(scene, camera);
      if (!reduced) rafId = requestAnimationFrame(animate);
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      el.removeEventListener("pointermove", onMove);
      renderer.dispose();
      if (renderer.domElement.parentNode === el) el.removeChild(renderer.domElement);
    };
  }, [mode, JSON.stringify(items), threshold, riskRatio, height]);

  return (
    <div
      ref={hostRef}
      style={{ height: `${height}px` }}
      className="w-full overflow-hidden rounded-xl"
      aria-label="Data-driven 3D threshold stage"
    />
  );
}
