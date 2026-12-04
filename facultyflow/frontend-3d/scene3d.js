import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";

const CAMERA_PRESETS = {
  overview: { pos: new THREE.Vector3(0, 5.5, 14), target: new THREE.Vector3(0, 0.5, 0) },
  courses: { pos: new THREE.Vector3(0, 7.5, 10.5), target: new THREE.Vector3(0, 0.4, 0) },
  analytics: { pos: new THREE.Vector3(-8.5, 4.2, 7.5), target: new THREE.Vector3(-4.5, 0.8, 0) },
  security: { pos: new THREE.Vector3(8.5, 4.0, 7.5), target: new THREE.Vector3(4.5, 0.8, 0) },
};

export class FacultyFlow3DScene {
  constructor(canvas, { onHover, onSelect } = {}) {
    this.canvas = canvas;
    this.onHover = onHover;
    this.onSelect = onSelect;
    this.bloomEnabled = true;
    this.autoRotate = true;
    this.clickables = [];
    this.hoveredObj = null;

    this.targetCamPos = CAMERA_PRESETS.overview.pos.clone();
    this.targetLookAt = CAMERA_PRESETS.overview.target.clone();
    this.isTransitioning = false;

    this._initRenderer();
    this._initScene();
    this._initLights();
    this._buildModels();
    this._initPostProcessing();
    this._initInteraction();

    this.timer = new THREE.Timer();
    this.timer.connect(document);

    window.addEventListener("resize", () => this._onResize());
    this.renderer.setAnimationLoop(() => this._animate());
  }

  _initRenderer() {
    this.renderer = new THREE.WebGLRenderer({
      canvas: this.canvas,
      antialias: true,
      powerPreference: "high-performance",
    });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.setSize(window.innerWidth, window.innerHeight);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.02;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  }

  _initScene() {
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xf5f4f0);
    this.scene.fog = new THREE.FogExp2(0xf5f4f0, 0.02);

    this.camera = new THREE.PerspectiveCamera(50, window.innerWidth / window.innerHeight, 0.1, 120);
    this.camera.position.copy(CAMERA_PRESETS.overview.pos);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.06;
    this.controls.maxDistance = 28;
    this.controls.minDistance = 4;
    this.controls.maxPolarAngle = Math.PI * 0.48;
  }

  _initLights() {
    const hemi = new THREE.HemisphereLight(0xffffff, 0xd6d3cd, 1.2);
    this.scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xffffff, 1.7);
    keyLight.position.set(8, 16, 10);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.bias = -0.0005;
    this.scene.add(keyLight);

    const greenRim = new THREE.PointLight(0x40916c, 16, 22);
    greenRim.position.set(-5, 4, -4);
    this.scene.add(greenRim);

    const warmRim = new THREE.PointLight(0x74c69d, 14, 22);
    warmRim.position.set(5, 4, 4);
    this.scene.add(warmRim);
  }

  _buildModels() {
    // Warm-stone studio floor + subtle grid
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(50, 50),
      new THREE.MeshStandardMaterial({ color: 0xeceae4, roughness: 0.9, metalness: 0.04 })
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -1.21;
    floor.receiveShadow = true;
    this.scene.add(floor);

    const grid = new THREE.GridHelper(36, 36, 0xd6d1ca, 0xe7e3dd);
    grid.position.y = -1.2;
    this.scene.add(grid);

    // 1. Central Academic HoloSphere Core (forest green signature)
    this.coreGroup = new THREE.Group();
    const coreGeo = new THREE.IcosahedronGeometry(1.15, 1);
    const coreMat = new THREE.MeshPhysicalMaterial({
      color: 0x2d6a4f,
      emissive: 0x1b4332,
      emissiveIntensity: 0.25,
      roughness: 0.18,
      metalness: 0.2,
      clearcoat: 1.0,
      clearcoatRoughness: 0.1,
    });
    this.coreMesh = new THREE.Mesh(coreGeo, coreMat);
    this.coreMesh.castShadow = true;
    this.coreMesh.userData = {
      type: "CORE",
      title: "FacultyFlow Academic Core",
      meta: "3D Matrix Health • Real-time Sync",
      view: "overview",
    };
    this.coreGroup.add(this.coreMesh);
    this.clickables.push(this.coreMesh);

    const wireCore = new THREE.Mesh(
      new THREE.IcosahedronGeometry(1.32, 1),
      new THREE.MeshBasicMaterial({ color: 0x40916c, wireframe: true, transparent: true, opacity: 0.4 })
    );
    this.coreGroup.add(wireCore);

    this.rings = [];
    const ringColors = [0x2d6a4f, 0x40916c, 0x74c69d];
    ringColors.forEach((col, i) => {
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(1.75 + i * 0.42, 0.032, 16, 80),
        new THREE.MeshStandardMaterial({ color: col, roughness: 0.25, metalness: 0.6 })
      );
      ring.rotation.x = Math.PI * (0.28 + i * 0.18);
      ring.rotation.y = i * 0.7;
      ring.castShadow = true;
      this.rings.push(ring);
      this.coreGroup.add(ring);
    });
    this.coreGroup.position.set(0, 1.0, 0);
    this.scene.add(this.coreGroup);

    // 2. Course Constellation (6 interactive 3D nodes)
    this.courseNodes = [];
    const courses = [
      { code: "CS301", name: "Algorithms", att: 91, avg: 85, color: 0x2d6a4f },
      { code: "CS304", name: "Database Systems", att: 87, avg: 81, color: 0x40916c },
      { code: "AI402", name: "Machine Learning", att: 94, avg: 89, color: 0x1b4332 },
      { code: "SE210", name: "Software Engg", att: 82, avg: 78, color: 0xc05621 },
      { code: "CN315", name: "Computer Networks", att: 88, avg: 83, color: 0x52b788 },
      { code: "CY401", name: "Cyber Security", att: 93, avg: 87, color: 0x2d6a4f },
    ];

    courses.forEach((c, idx) => {
      const angle = (idx / courses.length) * Math.PI * 2;
      const radius = 5.2;
      const height = 0.8 + (c.att / 100) * 1.6;

      const tower = new THREE.Mesh(
        new THREE.CylinderGeometry(0.42, 0.55, height, 6),
        new THREE.MeshPhysicalMaterial({
          color: c.color,
          roughness: 0.28,
          metalness: 0.18,
          clearcoat: 0.75,
        })
      );
      tower.position.set(Math.cos(angle) * radius, -1.2 + height / 2, Math.sin(angle) * radius);
      tower.castShadow = true;
      tower.receiveShadow = true;
      tower.userData = {
        type: "COURSE",
        title: `${c.code} — ${c.name}`,
        meta: `Attendance: ${c.att}% • Mean Score: ${c.avg}%`,
        view: "courses",
      };
      this.scene.add(tower);
      this.courseNodes.push(tower);
      this.clickables.push(tower);
    });

    // 3. Analytics Cluster (left)
    this.analyticsGroup = new THREE.Group();
    this.analyticsGroup.position.set(-4.8, -1.2, 0);
    const barHeights = [1.4, 2.2, 1.8, 2.7, 2.1];
    barHeights.forEach((h, i) => {
      const bar = new THREE.Mesh(
        new THREE.BoxGeometry(0.45, h, 0.45),
        new THREE.MeshPhysicalMaterial({
          color: 0x40916c,
          roughness: 0.22,
          metalness: 0.15,
          clearcoat: 0.75,
        })
      );
      bar.position.set((i - 2) * 0.7, h / 2, 0);
      bar.castShadow = true;
      bar.userData = {
        type: "ANALYTICS",
        title: `Metric Pillar #${i + 1}`,
        meta: `Performance Index: ${Math.round(h * 34)}%`,
        view: "analytics",
      };
      this.analyticsGroup.add(bar);
      this.clickables.push(bar);
    });
    this.scene.add(this.analyticsGroup);

    // 4. Security Vault Node (right)
    this.securityGroup = new THREE.Group();
    this.securityGroup.position.set(4.8, 0.6, 0);
    const vaultCore = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.95, 0),
      new THREE.MeshPhysicalMaterial({
        color: 0x1b4332,
        roughness: 0.18,
        metalness: 0.25,
        clearcoat: 1.0,
      })
    );
    vaultCore.castShadow = true;
    vaultCore.userData = {
      type: "SECURITY",
      title: "JWT + RBAC Security Vault",
      meta: "XSS Sanitized • Role-Guarded Endpoints",
      view: "security",
    };
    const vaultShield = new THREE.Mesh(
      new THREE.OctahedronGeometry(1.3, 0),
      new THREE.MeshBasicMaterial({ color: 0x2d6a4f, wireframe: true, transparent: true, opacity: 0.35 })
    );
    this.securityGroup.add(vaultCore, vaultShield);
    this.clickables.push(vaultCore);
    this.scene.add(this.securityGroup);

    // 5. Subtle Ambient Particles
    const count = 260;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 36;
      positions[i * 3 + 1] = Math.random() * 14;
      positions[i * 3 + 2] = (Math.random() - 0.5) * 36;
    }
    const starGeo = new THREE.BufferGeometry();
    starGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    this.stars = new THREE.Points(
      starGeo,
      new THREE.PointsMaterial({ color: 0x40916c, size: 0.06, transparent: true, opacity: 0.35 })
    );
    this.scene.add(this.stars);
  }

  _initPostProcessing() {
    this.composer = new EffectComposer(this.renderer);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.bloomPass = new UnrealBloomPass(
      new THREE.Vector2(window.innerWidth, window.innerHeight),
      0.16,
      0.35,
      0.92
    );
    this.composer.addPass(this.bloomPass);
    this.composer.addPass(new OutputPass());
  }

  _initInteraction() {
    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();

    const updatePointer = (e) => {
      const rect = this.renderer.domElement.getBoundingClientRect();
      this.pointer.set(
        ((e.clientX - rect.left) / rect.width) * 2 - 1,
        -((e.clientY - rect.top) / rect.height) * 2 + 1
      );
    };

    this.renderer.domElement.addEventListener("pointermove", (e) => {
      updatePointer(e);
      this.raycaster.setFromCamera(this.pointer, this.camera);
      const hits = this.raycaster.intersectObjects(this.clickables, false);
      const hit = hits.length > 0 ? hits[0].object : null;

      if (this.hoveredObj && this.hoveredObj !== hit) {
        this.hoveredObj.scale.setScalar(1);
      }
      this.hoveredObj = hit;
      if (hit) {
        hit.scale.setScalar(1.08);
        this.renderer.domElement.style.cursor = "pointer";
        this.onHover?.(hit.userData);
      } else {
        this.renderer.domElement.style.cursor = "grab";
        this.onHover?.(null);
      }
    });

    this.renderer.domElement.addEventListener("pointerdown", (e) => {
      updatePointer(e);
      this.raycaster.setFromCamera(this.pointer, this.camera);
      const hits = this.raycaster.intersectObjects(this.clickables, false);
      if (hits.length > 0) {
        this.onSelect?.(hits[0].object.userData);
      }
    });
  }

  setCameraPreset(name) {
    const preset = CAMERA_PRESETS[name];
    if (!preset) return;
    this.targetCamPos.copy(preset.pos);
    this.targetLookAt.copy(preset.target);
    this.isTransitioning = true;
  }

  setBloom(enabled) {
    this.bloomEnabled = enabled;
    this.bloomPass.enabled = enabled;
  }

  setAutoRotate(enabled) {
    this.autoRotate = enabled;
  }

  _onResize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
    this.composer.setSize(w, h);
  }

  _animate() {
    this.timer.update();
    const dt = Math.min(this.timer.getDelta(), 0.05);
    const elapsed = this.timer.getElapsed();

    this.coreMesh.rotation.y += dt * 0.45;
    this.coreMesh.position.y = Math.sin(elapsed * 1.4) * 0.12;
    this.rings.forEach((r, i) => {
      r.rotation.z += dt * (0.25 + i * 0.12) * (i % 2 === 0 ? 1 : -1);
    });

    this.securityGroup.rotation.y += dt * 0.5;
    this.securityGroup.position.y = 0.6 + Math.sin(elapsed * 1.8) * 0.12;

    this.stars.rotation.y += dt * 0.015;

    if (this.isTransitioning) {
      this.camera.position.lerp(this.targetCamPos, 0.06);
      this.controls.target.lerp(this.targetLookAt, 0.06);
      if (this.camera.position.distanceTo(this.targetCamPos) < 0.08) {
        this.isTransitioning = false;
      }
    } else if (this.autoRotate) {
      this.controls.autoRotate = true;
      this.controls.autoRotateSpeed = 0.55;
    } else {
      this.controls.autoRotate = false;
    }

    this.controls.update();
    if (this.bloomEnabled) {
      this.composer.render();
    } else {
      this.renderer.render(this.scene, this.camera);
    }
  }
}
