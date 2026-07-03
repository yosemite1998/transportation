import * as THREE from "three";

const instances = new WeakMap();

const colors = {
  ontology: 0x17443c,
  concept: 0x0f8b8d,
  property: 0x66736f,
  rule: 0x2f6fba,
  causalNode: 0xd86f2b,
  HazardFactor: 0xbd3f3a,
  ConditionFactor: 0xd6a21f,
  ProcessFactor: 0x1f7a67,
  AssetState: 0x2f6fba,
  HazardOutcome: 0xbd3f3a,
  Intervention: 0x6d5a9c,
};

function dispose(container) {
  const current = instances.get(container);
  if (!current) return;
  cancelAnimationFrame(current.frame);
  window.removeEventListener("resize", current.resize);
  current.renderer.dispose();
  current.scene.traverse((object) => {
    if (object.geometry) object.geometry.dispose();
    if (object.material) {
      if (object.material.map) object.material.map.dispose();
      object.material.dispose();
    }
  });
  container.innerHTML = "";
  instances.delete(container);
}

function makeLabel(text, color = "#17211f") {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const value = String(text || "").slice(0, 18);
  const fontSize = 26;
  ctx.font = `700 ${fontSize}px Microsoft YaHei, PingFang SC, Arial`;
  const width = Math.ceil(ctx.measureText(value).width + 30);
  canvas.width = Math.max(96, width);
  canvas.height = 46;
  ctx.font = `700 ${fontSize}px Microsoft YaHei, PingFang SC, Arial`;
  ctx.fillStyle = "rgba(255,255,255,0.86)";
  ctx.strokeStyle = "rgba(23,33,31,0.12)";
  ctx.lineWidth = 2;
  roundRect(ctx, 1, 1, canvas.width - 2, canvas.height - 2, 12);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = color;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(value, canvas.width / 2, canvas.height / 2 + 1);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: texture,
      transparent: true,
      depthTest: false,
    })
  );
  sprite.scale.set(canvas.width * 0.32, canvas.height * 0.32, 1);
  return sprite;
}

function roundRect(ctx, x, y, width, height, radius) {
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.lineTo(x + width - radius, y);
  ctx.quadraticCurveTo(x + width, y, x + width, y + radius);
  ctx.lineTo(x + width, y + height - radius);
  ctx.quadraticCurveTo(x + width, y + height, x + width - radius, y + height);
  ctx.lineTo(x + radius, y + height);
  ctx.quadraticCurveTo(x, y + height, x, y + height - radius);
  ctx.lineTo(x, y + radius);
  ctx.quadraticCurveTo(x, y, x + radius, y);
  ctx.closePath();
}

function displayNodes(graph) {
  const score = (node) => {
    if (node.kind === "ontology") return 0;
    if (node.kind === "class") return 1;
    if (node.kind === "causalNode") return 2;
    if (node.kind === "rule") return 3;
    if (node.kind?.includes("Property")) return 4;
    return 5;
  };
  return [...(graph.nodes || [])].sort((a, b) => score(a) - score(b)).slice(0, 110);
}

function layout(nodes) {
  const buckets = new Map();
  nodes.forEach((node) => {
    const key = node.kind === "causalNode" ? node.group : node.group || node.kind;
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(node);
  });

  const positions = new Map();
  const specs = {
    ontology: { radius: 0, y: 104, z: 0 },
    concept: { radius: 178, y: 56, z: 0 },
    HazardFactor: { radius: 220, y: -18, z: 32 },
    ConditionFactor: { radius: 205, y: -42, z: -34 },
    ProcessFactor: { radius: 230, y: -78, z: 18 },
    AssetState: { radius: 190, y: -108, z: -20 },
    HazardOutcome: { radius: 150, y: -142, z: 36 },
    Intervention: { radius: 122, y: -178, z: -40 },
    property: { radius: 262, y: -42, z: -92 },
    rule: { radius: 132, y: -226, z: 76 },
  };
  const order = Object.keys(specs);

  order.forEach((key, groupIndex) => {
    const bucket = buckets.get(key) || [];
    const spec = specs[key];
    bucket.forEach((node, index) => {
      const count = Math.max(bucket.length, 1);
      const angle = (Math.PI * 2 * index) / count + groupIndex * 0.34;
      const wobble = (index % 3) * 16;
      positions.set(node.id, new THREE.Vector3(
        Math.cos(angle) * (spec.radius + wobble),
        spec.y,
        Math.sin(angle) * (spec.radius + wobble) + spec.z
      ));
    });
  });

  nodes.forEach((node, index) => {
    if (positions.has(node.id)) return;
    const angle = index * 0.72;
    positions.set(node.id, new THREE.Vector3(Math.cos(angle) * 250, -120, Math.sin(angle) * 250));
  });

  return positions;
}

function render(container, graph) {
  if (!container || !graph?.nodes?.length) return;
  const current = instances.get(container);
  if (current?.graph === graph && container.querySelector("canvas")) {
    current.resize();
    return;
  }
  dispose(container);

  const width = Math.max(360, container.clientWidth || 720);
  const height = Math.max(320, container.clientHeight || 460);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xf7fbfa);

  const camera = new THREE.PerspectiveCamera(42, width / height, 1, 2200);
  camera.position.set(0, -20, 620);

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height);
  container.innerHTML = "";
  container.appendChild(renderer.domElement);

  const root = new THREE.Group();
  scene.add(root);
  scene.add(new THREE.AmbientLight(0xffffff, 0.72));
  const light = new THREE.DirectionalLight(0xffffff, 1.1);
  light.position.set(160, 240, 340);
  scene.add(light);

  const nodes = displayNodes(graph);
  const visible = new Set(nodes.map((node) => node.id));
  const positions = layout(nodes);
  const selectable = [];

  nodes.forEach((node) => {
    const group = node.kind === "causalNode" ? node.group : node.group || node.kind;
    const color = colors[group] || colors[node.kind] || 0x66736f;
    const radius = node.kind === "ontology" ? 14 : node.kind === "class" ? 9 : node.kind === "rule" ? 7 : 8;
    const sphere = new THREE.Mesh(
      new THREE.SphereGeometry(radius, 24, 18),
      new THREE.MeshStandardMaterial({
        color,
        roughness: 0.42,
        metalness: 0.18,
        emissive: color,
        emissiveIntensity: node.kind === "ontology" ? 0.08 : 0.02,
      })
    );
    sphere.position.copy(positions.get(node.id));
    sphere.userData = node;
    selectable.push(sphere);
    root.add(sphere);

    const hitArea = new THREE.Mesh(
      new THREE.SphereGeometry(Math.max(radius + 8, 18), 16, 12),
      new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false })
    );
    hitArea.position.copy(sphere.position);
    hitArea.userData = node;
    selectable.push(hitArea);
    root.add(hitArea);

    const label = makeLabel(node.name, node.kind === "ontology" ? "#17443c" : "#17211f");
    label.position.copy(sphere.position).add(new THREE.Vector3(0, radius + 15, 0));
    label.userData = node;
    selectable.push(label);
    root.add(label);
  });

  const edgePositions = [];
  let linkCount = 0;
  (graph.links || []).forEach((link) => {
    if (!visible.has(link.source) || !visible.has(link.target)) return;
    const from = positions.get(link.source);
    const to = positions.get(link.target);
    if (!from || !to) return;
    edgePositions.push(from.x, from.y, from.z, to.x, to.y, to.z);
    linkCount += 1;
  });
  if (edgePositions.length) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(edgePositions, 3));
    root.add(new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({ color: 0x8ea09b, transparent: true, opacity: 0.54 })));
  }

  const grid = new THREE.GridHelper(560, 12, 0xd7dfdc, 0xe6ecea);
  grid.position.y = -250;
  root.add(grid);

  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let downX = 0;
  let downY = 0;
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  renderer.domElement.addEventListener("pointerdown", (event) => {
    dragging = true;
    downX = event.clientX;
    downY = event.clientY;
    lastX = event.clientX;
    lastY = event.clientY;
    renderer.domElement.setPointerCapture(event.pointerId);
  });
  renderer.domElement.addEventListener("pointermove", (event) => {
    if (!dragging) return;
    root.rotation.y += (event.clientX - lastX) * 0.008;
    root.rotation.x += (event.clientY - lastY) * 0.006;
    root.rotation.x = Math.max(-0.62, Math.min(0.48, root.rotation.x));
    lastX = event.clientX;
    lastY = event.clientY;
  });
  renderer.domElement.addEventListener("pointerup", (event) => {
    const moved = Math.hypot(event.clientX - downX, event.clientY - downY);
    if (moved < 4) {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hit = raycaster.intersectObjects(selectable, false)[0];
      if (hit?.object?.userData) {
        window.dispatchEvent(new CustomEvent("ontology-node-select", { detail: hit.object.userData }));
      }
    }
    dragging = false;
  });
  renderer.domElement.addEventListener("pointerleave", () => {
    dragging = false;
  });
  renderer.domElement.addEventListener("wheel", (event) => {
    event.preventDefault();
    camera.position.z = Math.max(380, Math.min(900, camera.position.z + event.deltaY * 0.35));
  }, { passive: false });

  const resize = () => {
    const nextWidth = Math.max(360, container.clientWidth || width);
    const nextHeight = Math.max(320, container.clientHeight || height);
    camera.aspect = nextWidth / nextHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(nextWidth, nextHeight);
  };
  window.addEventListener("resize", resize);

  const state = { graph, renderer, scene, resize, frame: 0 };
  const animate = () => {
    if (!dragging) root.rotation.y += 0.0022;
    renderer.render(scene, camera);
    state.frame = requestAnimationFrame(animate);
  };
  animate();
  instances.set(container, state);

  window.Ontology3DState = {
    nodeCount: nodes.length,
    linkCount,
    rendered: true,
  };
}

window.Ontology3D = { render, dispose };
window.dispatchEvent(new CustomEvent("ontology3d-ready"));
