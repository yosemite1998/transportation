const state = {
  data: null,
  sar: [],
  optical: null,
  weather: null,
  ontology: null,
  ontologyText: "",
  ontologyDetail: null,
  ontologySelectedId: "",
  decisionContext: null,
  decisionMessages: [],
  selected: null,
  routeFilter: "all",
  riskFilter: "all",
  opticalVisible: true,
  sarVisible: false,
  riskVisible: false,
  objectPopupOpen: false,
  sarOpacity: 0.58,
  viewBox: { x: 0, y: 0, w: 1000, h: 700 },
  drag: null,
};

const colors = {
  R4: "#bd3f3a",
  R3: "#d86f2b",
  R2: "#d6a21f",
  R1: "#2f6fba",
  R0: "#93a19d",
};

const warningColors = {
  蓝色: "#2f6fba",
  黄色: "#d6a21f",
  橙色: "#d86f2b",
  红色: "#bd3f3a",
};

const INSAR_WINDOW_DAYS = 90;
const MAP_VIEW_ASPECT = 1000 / 700;

const cityCoords = {
  杭州市: [120.16, 30.25],
  临安: [119.72, 30.23],
  临安区: [119.72, 30.23],
  余杭: [120.3, 30.42],
  余杭区: [120.3, 30.42],
  湖州市: [120.09, 30.89],
  德清: [120.08, 30.54],
  德清县: [120.08, 30.54],
  嘉兴市: [120.75, 30.75],
  海宁: [120.69, 30.53],
  海宁市: [120.69, 30.53],
  绍兴市: [120.58, 30.03],
  金华市: [119.65, 29.08],
  宁波市: [121.55, 29.87],
};

const riskRank = { R0: 0, R1: 1, R2: 2, R3: 3, R4: 4 };
const $ = (id) => document.getElementById(id);

Promise.all([
  fetch("./data/prototype-data.json").then((res) => res.json()),
  fetch("./data/optical-basemap.json").then((res) => res.json()).catch(() => ({ basemap: null })),
  fetch("./data/sar-overlays.json").then((res) => res.json()).catch(() => ({ overlays: [] })),
  fetch("./api/weather/snapshot").then((res) => res.json()).catch(() => null),
  fetch("./api/ontology/graph").then((res) => res.json()).catch(() => null),
  fetch("./api/ontology/text").then((res) => res.text()).catch(() => ""),
  fetch("./api/decision/context").then((res) => res.json()).catch(() => null),
])
  .then(([data, optical, sar, weather, ontology, ontologyText, decisionContext]) => {
    state.data = data;
    state.optical = optical.basemap;
    state.sar = sar.overlays || [];
    state.weather = weather;
    state.ontology = ontology;
    state.ontologyText = ontologyText;
    state.decisionContext = decisionContext;
    state.selected = sarCoveredUnits()[0] || data.slopeUnits[0];
    state.objectPopupOpen = isHighRiskUnit(state.selected);
    initControls();
    renderAll();
  })
  .catch((err) => {
    document.body.innerHTML = `<main class="detail-band">数据加载失败：${err.message}</main>`;
  });

function initControls() {
  const routes = ["all", ...state.data.routeSummary.map((r) => r.name)];
  $("routeFilter").innerHTML = routes
    .map((name) => `<option value="${escapeAttr(name)}">${name === "all" ? "全部路线" : name}</option>`)
    .join("");

  $("routeFilter").addEventListener("change", (event) => {
    state.routeFilter = event.target.value;
    const first = filteredUnits()[0];
    if (first) state.selected = first;
    renderAll();
  });

  $("riskFilter").addEventListener("change", (event) => {
    state.riskFilter = event.target.value;
    if (state.riskFilter !== "all") {
      setRiskMode(true);
    }
    const first = filteredUnits()[0];
    if (first) state.selected = first;
    renderAll();
  });

  $("opticalToggle").addEventListener("change", (event) => {
    state.opticalVisible = event.target.checked;
    renderMap();
  });

  $("sarToggle").addEventListener("change", (event) => {
    setRiskMode(event.target.checked);
    renderAll();
  });

  $("riskToggle").addEventListener("change", (event) => {
    setRiskMode(event.target.checked);
    renderAll();
  });

  $("sarOpacity").addEventListener("input", (event) => {
    state.sarOpacity = Number(event.target.value) / 100;
    renderMap();
  });

  $("zoomIn").addEventListener("click", () => zoomAtCenter(0.72));
  $("zoomOut").addEventListener("click", () => zoomAtCenter(1.38));
  $("fitView").addEventListener("click", () => {
    state.viewBox = { x: 0, y: 0, w: 1000, h: 700 };
    renderMap();
  });
  $("focusSelected").addEventListener("click", () => focusSelected(0.22));
  initMapInteractions();

  $("resetView").addEventListener("click", () => {
    state.routeFilter = "all";
    state.riskFilter = "all";
    state.viewBox = { x: 0, y: 0, w: 1000, h: 700 };
    state.opticalVisible = true;
    state.sarVisible = false;
    state.riskVisible = false;
    state.objectPopupOpen = false;
    $("routeFilter").value = "all";
    $("riskFilter").value = "all";
    $("opticalToggle").checked = true;
    $("sarToggle").checked = false;
    $("riskToggle").checked = false;
    state.selected = sarCoveredUnits()[0] || state.data.slopeUnits[0];
    renderAll();
  });

  $("collectWeather").addEventListener("click", async () => {
    $("collectWeather").textContent = "采集中";
    $("collectWeather").disabled = true;
    try {
      state.weather = await fetch("./api/weather/collect", { method: "POST" }).then((res) => res.json());
    } finally {
      $("collectWeather").textContent = "采集";
      $("collectWeather").disabled = false;
      renderAll();
    }
  });

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => activateTab(tab.dataset.tab));
  });
  window.addEventListener("ontology3d-ready", () => {
    if ($("ontologyPanel").classList.contains("active")) renderOntologyPanel();
  });
  window.addEventListener("ontology-node-select", (event) => {
    if (event.detail?.id) selectOntologyNode(event.detail.id);
  });

  $("decisionAskForm").addEventListener("submit", submitDecisionQuestion);
  document.querySelectorAll(".prompt-chip").forEach((button) => {
    button.addEventListener("click", () => {
      $("decisionQuestion").value = button.dataset.prompt;
      activateTab("decision");
      $("decisionQuestion").focus();
    });
  });

  ["rainScenario", "doDrainage", "doSupport", "doTraffic"].forEach((id) => {
    $(id).addEventListener("input", renderScenario);
    $(id).addEventListener("change", renderScenario);
  });
}

function activateTab(tabName) {
  document.querySelectorAll(".tab").forEach((item) => item.classList.toggle("active", item.dataset.tab === tabName));
  document.querySelectorAll(".tab-panel").forEach((panel) => panel.classList.remove("active"));
  $(`${tabName}Panel`).classList.add("active");
  document.body.classList.toggle("ontology-mode", tabName === "ontology");
  document.body.classList.toggle("decision-mode", tabName === "decision");
  if (tabName === "ontology") {
    renderOntologyPanel();
  }
  if (tabName === "decision") {
    renderDecisionPanel();
  }
}

function setRiskMode(enabled) {
  state.riskVisible = enabled;
  if (enabled) {
    state.sarVisible = true;
  } else {
    state.sarVisible = false;
  }
  $("riskToggle").checked = state.riskVisible;
  $("sarToggle").checked = state.sarVisible;
}

function renderAll() {
  renderSummary();
  renderMap();
  renderSelectedOverview();
  renderUnitList();
  renderEvidence();
  renderWeatherPanel();
  renderScenario();
  renderDataInventory();
  renderOntologyPanel();
  renderDecisionPanel();
  renderDetailBand();
}

function filteredUnits() {
  return sarCoveredUnits().filter((unit) => {
    if (state.routeFilter !== "all" && unit.route !== state.routeFilter) return false;
    if (state.riskFilter !== "all") {
      const required = riskRank[state.riskFilter];
      const actual = riskRank[unit.riskLevel.slice(0, 2)];
      if (actual < required) return false;
    }
    return true;
  });
}

function sarCoveredUnits() {
  if (!state.data?.slopeUnits) return [];
  return state.data.slopeUnits.filter((unit) => isPointInSarCoverage(unit.position));
}

function renderSummary() {
  const units = sarCoveredUnits();
  const r4 = units.filter((u) => u.riskLevel.startsWith("R4")).length;
  const r3 = units.filter((u) => u.riskLevel.startsWith("R3")).length;
  const trigger = state.weather?.stats?.rainfallTriggerIndex ?? 0;
  $("summaryStrip").innerHTML = [
    metric(units.length, "SAR覆盖对象"),
    metric(r4, "红色风险"),
    metric(r3, "橙色风险"),
    metric(trigger, "气象触发指数"),
  ].join("");
}

function metric(value, label) {
  return `<div class="metric"><b>${value}</b><span>${label}</span></div>`;
}

function renderMap() {
  const svg = $("riskMap");
  const bounds = getDisplayBounds();
  const selectedRoutes = new Set(filteredUnits().map((u) => u.route));
  const units = filteredUnits();
  svg.setAttribute("viewBox", `${state.viewBox.x} ${state.viewBox.y} ${state.viewBox.w} ${state.viewBox.h}`);
  const sarClipPath = renderSarClipPath(bounds);

  const opticalLayer = state.opticalVisible && state.optical ? renderOpticalView(bounds) : "";

  const sarLayer = state.sarVisible
    ? state.sar
        .map((tile) => {
          const rect = boundsToRect(tile.bounds, bounds);
          return `
            <image class="sar-image" href="${escapeAttr(tile.preview)}" x="${rect.x}" y="${rect.y}" width="${rect.width}" height="${rect.height}" opacity="${state.sarOpacity}" preserveAspectRatio="none"></image>
            <rect class="sar-footprint" x="${rect.x}" y="${rect.y}" width="${rect.width}" height="${rect.height}"></rect>`;
        })
        .join("")
    : "";

  const routeLines = state.data.routes
    .filter((route) => state.routeFilter === "all" || route.name === state.routeFilter)
    .map((route) => {
      const d = route.points
        .map((point, index) => {
          const [x, y] = project(point, bounds);
          return `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ");
      const active = selectedRoutes.has(route.name) ? " active-route" : "";
      return `<path class="route-line${active}" d="${d}"></path>`;
    })
    .join("");

  const weatherLayer = state.riskVisible ? renderWeatherPulses(bounds) : "";
  const markers = state.riskVisible
    ? units
    .map((unit) => {
      const [x, y] = project(unit.position, bounds);
      const key = unit.riskLevel.slice(0, 2);
      const radius = 6 + Math.max(0, unit.riskScore - 45) / 10;
      const selected = state.selected?.id === unit.id ? " selected" : "";
      return `<circle class="risk-marker${selected}" data-unit="${unit.id}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${radius.toFixed(1)}" fill="${colors[key]}"></circle>`;
    })
    .join("")
    : "";
  const riskOverlay = state.riskVisible ? `<g clip-path="url(#sarCoverageClip)">${weatherLayer}${markers}</g>` : "";
  const selectedAnchor = state.objectPopupOpen ? renderSelectedMapAnchor(bounds) : "";

  const labels = state.data.routeSummary.slice(0, 7).map((route, index) => {
    const unit = sarCoveredUnits().find((u) => u.route === route.name);
    if (!unit) return "";
    const [x, y] = project(unit.position, bounds);
    return `<text class="map-label" x="${x + 9}" y="${y - 9 - index * 2}">${escapeHtml(route.name)}</text>`;
  });

  svg.innerHTML = `${sarClipPath}${opticalLayer}${sarLayer}${routeLines}${riskOverlay}${labels.join("")}${selectedAnchor}`;
  svg.querySelectorAll(".risk-marker").forEach((marker) => {
    marker.addEventListener("click", () => {
      state.selected = state.data.slopeUnits.find((unit) => unit.id === marker.dataset.unit);
      if (isHighRiskUnit(state.selected)) {
        state.objectPopupOpen = true;
        focusSelected(0.2);
      }
      renderAll();
    });
  });
  renderMapStatus();
  renderMapObjectPopup(bounds);
}

function initMapInteractions() {
  const svg = $("riskMap");
  svg.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const factor = event.deltaY < 0 ? 0.82 : 1.18;
      zoomAtPointer(event, factor);
    },
    { passive: false }
  );

  svg.addEventListener("pointerdown", (event) => {
    if (event.target.classList.contains("risk-marker")) return;
    svg.setPointerCapture(event.pointerId);
    state.drag = {
      id: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      view: { ...state.viewBox },
    };
    svg.classList.add("is-dragging");
  });

  svg.addEventListener("pointermove", (event) => {
    if (!state.drag || state.drag.id !== event.pointerId) return;
    const rect = svg.getBoundingClientRect();
    const dx = ((event.clientX - state.drag.x) / rect.width) * state.drag.view.w;
    const dy = ((event.clientY - state.drag.y) / rect.height) * state.drag.view.h;
    state.viewBox = clampViewBox({
      ...state.drag.view,
      x: state.drag.view.x - dx,
      y: state.drag.view.y - dy,
    });
    renderMap();
  });

  svg.addEventListener("pointerup", endDrag);
  svg.addEventListener("pointercancel", endDrag);
}

function endDrag(event) {
  const svg = $("riskMap");
  if (state.drag?.id === event.pointerId) {
    state.drag = null;
    svg.classList.remove("is-dragging");
  }
}

function zoomAtCenter(factor) {
  const vb = state.viewBox;
  zoomAtSvgPoint(vb.x + vb.w / 2, vb.y + vb.h / 2, factor);
}

function zoomAtPointer(event, factor) {
  const svg = $("riskMap");
  const rect = svg.getBoundingClientRect();
  const px = state.viewBox.x + ((event.clientX - rect.left) / rect.width) * state.viewBox.w;
  const py = state.viewBox.y + ((event.clientY - rect.top) / rect.height) * state.viewBox.h;
  zoomAtSvgPoint(px, py, factor);
}

function zoomAtSvgPoint(px, py, factor) {
  const vb = state.viewBox;
  const nextW = clamp(vb.w * factor, 115, 1000);
  const nextH = nextW * 0.7;
  state.viewBox = clampViewBox({
    x: px - ((px - vb.x) / vb.w) * nextW,
    y: py - ((py - vb.y) / vb.h) * nextH,
    w: nextW,
    h: nextH,
  });
  renderMap();
}

function focusSelected(scale = 0.26) {
  if (!state.selected) return;
  const [x, y] = project(state.selected.position, getDisplayBounds());
  const nextW = 1000 * scale;
  const nextH = nextW * 0.7;
  state.viewBox = clampViewBox({
    x: x - nextW / 2,
    y: y - nextH / 2,
    w: nextW,
    h: nextH,
  });
  renderMap();
}

function clampViewBox(viewBox) {
  const w = clamp(viewBox.w, 115, 1000);
  const h = w * 0.7;
  return {
    x: clamp(viewBox.x, 0, 1000 - w),
    y: clamp(viewBox.y, 0, 700 - h),
    w,
    h,
  };
}

function renderMapStatus() {
  const zoom = (1000 / state.viewBox.w).toFixed(state.viewBox.w < 500 ? 1 : 0);
  const layers = [
    state.opticalVisible ? "可见光" : "",
    state.sarVisible ? "SAR" : "",
    state.riskVisible ? "风险节点" : "",
  ].filter(Boolean).join(" / ");
  $("mapStatus").textContent = `Zoom ${zoom}x · ${layers || "道路"} · 滚轮缩放 / 拖拽平移`;
}

function getDisplayBounds() {
  if (!state.optical?.bounds) return state.data.bounds;
  return coverBounds(state.optical.bounds, MAP_VIEW_ASPECT);
}

function renderWeatherPulses(bounds) {
  if (!state.weather?.warnings?.length) return "";
  return state.weather.warnings
    .slice(0, 8)
    .map((warning, index) => {
      const coord = coordForWarning(warning);
      if (!coord) return "";
      if (!isPointInSarCoverage(coord)) return "";
      const [x, y] = project(coord, bounds);
      const cls = warning.level === "红色" ? "red" : warning.level === "橙色" ? "orange" : "";
      const radius = 13 + Math.min(20, warning.slopeRiskBoost || 8);
      return `<circle class="weather-pulse ${cls}" style="transform-origin:${x}px ${y}px; animation-delay:${index * 0.18}s" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${radius}"></circle>`;
    })
    .join("");
}

function renderSelectedMapAnchor(bounds) {
  const unit = state.selected;
  if (!unit || !isHighRiskUnit(unit) || !isPointInSarCoverage(unit.position)) return "";

  const [px, py] = project(unit.position, bounds);
  return `
    <g class="map-callout-layer">
      <circle class="callout-anchor" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="12"></circle>
      <circle class="callout-anchor-ring" style="transform-origin:${px.toFixed(1)}px ${py.toFixed(1)}px" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="22"></circle>
    </g>`;
}

function renderMapObjectPopup(bounds) {
  const popup = $("mapObjectPopup");
  const unit = state.selected;
  if (!popup || !state.objectPopupOpen || !unit || !isHighRiskUnit(unit) || !isPointInSarCoverage(unit.position)) {
    if (popup) popup.innerHTML = "";
    return;
  }

  const [px, py] = project(unit.position, bounds);
  const screenPoint = svgPointToMapPixels(px, py);
  if (!screenPoint) {
    popup.innerHTML = "";
    return;
  }

  const key = unit.riskLevel.slice(0, 2);
  const metrics = unit.metrics || {};
  const tile = sarTileForPoint(unit.position);
  const cumulative = estimateCumulativeDeformation(metrics.losVelocity);
  const trend = deformationTrend(metrics.acceleration);
  const confidence = Math.round((unit.confidence || 0) * 100);
  const cause = dominantCause(unit.causeScores);
  const segment = `${unit.route} ${unit.stake.split("+")[0]}段`;
  const position = fitPopupPosition(screenPoint.x, screenPoint.y, popup);

  popup.style.left = `${position.x}px`;
  popup.style.top = `${position.y}px`;
  popup.classList.toggle("anchor-left", position.anchor === "left");
  popup.classList.toggle("anchor-right", position.anchor === "right");
  popup.style.setProperty("--anchor-y", `${Math.round(screenPoint.y - position.y)}px`);
  popup.innerHTML = `
    <div class="risk-callout-card">
      <div class="callout-head">
        <div>
          <span>当前高风险对象</span>
          <b>${escapeHtml(unit.id)} · ${escapeHtml(unit.stake)}</b>
        </div>
        <div class="callout-actions">
          <strong style="background:${colors[key]}">${unit.riskScore}</strong>
          <button type="button" class="callout-close" id="closeMapPopup" aria-label="关闭风险对象弹窗">×</button>
        </div>
      </div>
      <div class="slope-scene" aria-hidden="true">
        <div class="road-surface"><i></i></div>
        <div class="road-label">高速公路</div>
        <div class="slope-face"></div>
        <div class="insar-stack">
          <span style="height:${sparkHeight(metrics.losVelocity, 28)}%"></span>
          <span style="height:${sparkHeight(metrics.losVelocity + metrics.acceleration * 4, 28)}%"></span>
          <span style="height:${sparkHeight(metrics.losVelocity + metrics.acceleration * 8, 28)}%"></span>
          <span style="height:${sparkHeight(metrics.losVelocity + metrics.acceleration * 12, 28)}%"></span>
        </div>
        <div class="deform-arrow">LOS</div>
      </div>
      <div class="callout-grid">
        <span>标段<b>${escapeHtml(segment)}</b></span>
        <span>类型<b>${escapeHtml(unit.type)}</b></span>
        <span>InSAR速度<b>${formatNumber(metrics.losVelocity, 1)} mm/a</b></span>
        <span>${INSAR_WINDOW_DAYS}日累计<b>${formatNumber(cumulative, 1)} mm</b></span>
        <span>形变趋势<b>${escapeHtml(trend)}</b></span>
        <span>SAR覆盖<b>${escapeHtml(tile?.id || "已覆盖")}</b></span>
      </div>
      <p>${escapeHtml(cause)}主导，排水${escapeHtml(unit.drainage)}，置信度 ${confidence}%。${escapeHtml(unit.recommendation)}</p>
    </div>`;
  $("closeMapPopup")?.addEventListener("click", () => {
    state.objectPopupOpen = false;
    renderMap();
  });
}

function svgPointToMapPixels(x, y) {
  const svg = $("riskMap");
  const rect = svg.getBoundingClientRect();
  const vb = state.viewBox;
  const scale = Math.max(rect.width / vb.w, rect.height / vb.h);
  const renderedWidth = vb.w * scale;
  const renderedHeight = vb.h * scale;
  return {
    x: (rect.width - renderedWidth) / 2 + (x - vb.x) * scale,
    y: (rect.height - renderedHeight) / 2 + (y - vb.y) * scale,
  };
}

function fitPopupPosition(x, y, popup) {
  const parent = popup.parentElement.getBoundingClientRect();
  const width = Math.min(330, Math.max(278, parent.width - 28));
  const height = 282;
  const gap = 22;
  popup.style.width = `${width}px`;
  const preferRight = x < parent.width * 0.58;
  const rawX = preferRight ? x + gap : x - width - gap;
  const rawY = y - height * 0.48;
  return {
    x: clamp(rawX, 12, parent.width - width - 12),
    y: clamp(rawY, 58, parent.height - height - 12),
    anchor: preferRight ? "left" : "right",
  };
}

function isHighRiskUnit(unit) {
  if (!unit) return false;
  return riskRank[unit.riskLevel.slice(0, 2)] >= riskRank.R3;
}

function sarTileForPoint(point) {
  return state.sar.find((tile) => pointInBounds(point, tile.bounds));
}

function estimateCumulativeDeformation(velocity) {
  return (Number(velocity) || 0) * (INSAR_WINDOW_DAYS / 365);
}

function deformationTrend(acceleration) {
  const value = Number(acceleration) || 0;
  if (value >= 0.9) return "加速明显";
  if (value >= 0.35) return "持续加速";
  if (value >= 0.08) return "缓慢加速";
  return "近稳态";
}

function dominantCause(scores = {}) {
  const top = Object.entries(scores).sort((a, b) => b[1] - a[1])[0];
  return top ? top[0] : "多因子";
}

function sparkHeight(value, max) {
  return clamp(Math.round(((Number(value) || 0) / max) * 82 + 12), 16, 94);
}

function formatNumber(value, digits = 0) {
  return Number(value || 0).toFixed(digits);
}

function coordForWarning(warning) {
  const text = `${warning.area || ""}${warning.title || ""}`;
  const key = Object.keys(cityCoords).find((name) => text.includes(name));
  if (key) return cityCoords[key];
  return cityCoords["杭州市"];
}

function coverBounds(bounds, targetAspect) {
  const [minLon, minLat, maxLon, maxLat] = bounds;
  const width = maxLon - minLon;
  const height = maxLat - minLat;
  const sourceAspect = width / height;
  const centerLon = (minLon + maxLon) / 2;
  const centerLat = (minLat + maxLat) / 2;

  if (sourceAspect < targetAspect) {
    const displayHeight = width / targetAspect;
    return [minLon, centerLat - displayHeight / 2, maxLon, centerLat + displayHeight / 2];
  }

  const displayWidth = height * targetAspect;
  return [centerLon - displayWidth / 2, minLat, centerLon + displayWidth / 2, maxLat];
}

function renderOpticalView(bounds) {
  const [west, south, east, north] = viewBoxToBounds(state.viewBox, bounds);
  const zoom = 1000 / state.viewBox.w;
  const width = clamp(Math.round(900 * zoom), 900, 1800);
  const height = Math.round(width * (state.viewBox.h / state.viewBox.w));
  const query = new URLSearchParams({
    west: west.toFixed(8),
    south: south.toFixed(8),
    east: east.toFixed(8),
    north: north.toFixed(8),
    width: String(width),
    height: String(height),
  });
  return `<image class="optical-image optical-view" href="./api/optical/view.jpg?${query.toString()}" x="${state.viewBox.x.toFixed(2)}" y="${state.viewBox.y.toFixed(2)}" width="${state.viewBox.w.toFixed(2)}" height="${state.viewBox.h.toFixed(2)}" opacity="0.96" preserveAspectRatio="none"></image>`;
}

function viewBoxToBounds(viewBox, bounds) {
  const [minLon, minLat, maxLon, maxLat] = bounds;
  const west = minLon + (viewBox.x / 1000) * (maxLon - minLon);
  const east = minLon + ((viewBox.x + viewBox.w) / 1000) * (maxLon - minLon);
  const north = maxLat - (viewBox.y / 700) * (maxLat - minLat);
  const south = maxLat - ((viewBox.y + viewBox.h) / 700) * (maxLat - minLat);
  return [west, south, east, north];
}

function boundsToRect(tileBounds, mapBounds) {
  const [minLon, minLat, maxLon, maxLat] = tileBounds;
  const [x1, y1] = project([minLon, maxLat], mapBounds);
  const [x2, y2] = project([maxLon, minLat], mapBounds);
  return {
    x: Math.min(x1, x2).toFixed(1),
    y: Math.min(y1, y2).toFixed(1),
    width: Math.abs(x2 - x1).toFixed(1),
    height: Math.abs(y2 - y1).toFixed(1),
  };
}

function renderSarClipPath(bounds) {
  const rects = state.sar
    .map((tile) => {
      const rect = boundsToRect(tile.bounds, bounds);
      return `<rect x="${rect.x}" y="${rect.y}" width="${rect.width}" height="${rect.height}"></rect>`;
    })
    .join("");
  return `<defs><clipPath id="sarCoverageClip">${rects}</clipPath></defs>`;
}

function isPointInSarCoverage(point) {
  if (!point || !state.sar.length) return false;
  return state.sar.some((tile) => pointInBounds(point, tile.bounds));
}

function pointInBounds(point, bounds) {
  const [lon, lat] = point;
  const [minLon, minLat, maxLon, maxLat] = bounds;
  return lon >= minLon && lon <= maxLon && lat >= minLat && lat <= maxLat;
}

function project(point, bounds) {
  const [minX, minY, maxX, maxY] = bounds;
  const pad = 0;
  const x = pad + ((point[0] - minX) / (maxX - minX)) * (1000 - pad * 2);
  const y = 700 - pad - ((point[1] - minY) / (maxY - minY)) * (700 - pad * 2);
  return [x, y];
}

function renderUnitList() {
  const units = filteredUnits();
  $("objectCount").textContent = `${units.length} 个`;
  $("unitList").innerHTML = units
    .map((unit) => {
      const key = unit.riskLevel.slice(0, 2);
      const active = state.selected?.id === unit.id ? " active" : "";
      return `
        <button class="unit-row${active}" data-unit="${unit.id}">
          <div class="unit-top">
            <div class="unit-name"><span class="risk-dot ${key.toLowerCase()}"></span>${escapeHtml(unit.id)} · ${escapeHtml(unit.route)}</div>
            <span class="score-pill" style="background:${colors[key]}">${unit.riskScore}</span>
          </div>
          <div class="unit-meta">${escapeHtml(unit.stake)} · ${escapeHtml(unit.type)} · ${escapeHtml(unit.mainCause)} · 置信度 ${Math.round(unit.confidence * 100)}%</div>
        </button>`;
    })
    .join("");

  document.querySelectorAll(".unit-row").forEach((row) => {
    row.addEventListener("click", () => {
      state.selected = state.data.slopeUnits.find((unit) => unit.id === row.dataset.unit);
      if (isHighRiskUnit(state.selected)) {
        state.objectPopupOpen = true;
        setRiskMode(true);
      } else {
        state.objectPopupOpen = false;
      }
      focusSelected(isHighRiskUnit(state.selected) ? 0.2 : 0.24);
      renderAll();
    });
  });
}

function renderSelectedOverview() {
  const unit = state.selected;
  if (!unit) return;
  const key = unit.riskLevel.slice(0, 2);
  $("selectedOverview").innerHTML = `
    <div class="selected-kicker">当前研判对象</div>
    <div class="selected-title">
      <b>${escapeHtml(unit.id)} · ${escapeHtml(unit.route)}</b>
      <span class="score-pill" style="background:${colors[key]}">${unit.riskScore}</span>
    </div>
    <div class="selected-meta">${escapeHtml(unit.stake)} · ${escapeHtml(unit.type)} · ${escapeHtml(unit.soil)}</div>
    <div class="selected-actions">
      <button class="text-button" id="overviewFocus">定位</button>
      <button class="text-button" id="overviewScenario">推演</button>
    </div>
  `;
  $("overviewFocus").addEventListener("click", () => {
    if (isHighRiskUnit(state.selected)) {
      state.objectPopupOpen = true;
      setRiskMode(true);
    }
    focusSelected(0.2);
    renderAll();
  });
  $("overviewScenario").addEventListener("click", () => activateTab("scenario"));
}

function renderEvidence() {
  const unit = state.selected;
  if (!unit) return;
  $("selectedBadge").textContent = `${unit.id} · ${unit.riskLevel}`;
  const metrics = unit.metrics;
  $("evidencePanel").innerHTML = `
    <div class="evidence-block">
      <div class="unit-top">
        <b>${escapeHtml(unit.route)} ${escapeHtml(unit.stake)}</b>
        <span class="score-pill" style="background:${colors[unit.riskLevel.slice(0, 2)]}">${unit.riskScore}</span>
      </div>
      <p class="unit-meta">${escapeHtml(unit.type)} · ${escapeHtml(unit.soil)} · 排水：${escapeHtml(unit.drainage)}</p>
    </div>
    <div class="evidence-block">
      <b>证据链</b>
      ${barRows(unit.causeScores)}
    </div>
    <div class="evidence-block">
      <b>关键观测</b>
      <p class="unit-meta">24h雨量 ${metrics.rain24h} mm，72h有效雨量 ${metrics.rain72h} mm，LOS速度 ${metrics.losVelocity} mm/a，加速度 ${metrics.acceleration}，NDVI下降 ${metrics.ndviDrop}</p>
    </div>
    <div class="evidence-block">
      <b>处置建议</b>
      <p class="unit-meta">${escapeHtml(unit.recommendation)}</p>
    </div>
  `;
  renderCausalGraph(unit);
}

function barRows(scores) {
  return Object.entries(scores)
    .sort((a, b) => b[1] - a[1])
    .map(([name, score]) => {
      const pct = Math.round(score * 100);
      return `
        <div class="bar-row">
          <span>${escapeHtml(name)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
          <b>${pct}</b>
        </div>`;
    })
    .join("");
}

function renderCausalGraph(unit) {
  const hot = new Set();
  Object.entries(unit.causeScores).forEach(([key, value]) => {
    if (value > 0.55) hot.add(key);
  });
  const nodes = [
    ["持续降雨", 90, 60, hot.has("降雨触发")],
    ["排水状态", 265, 60, hot.has("排水失效")],
    ["植被/扰动", 440, 60, hot.has("植被/扰动")],
    ["土体含水量", 180, 155, hot.has("降雨触发") || hot.has("排水失效")],
    ["地质易损性", 385, 155, hot.has("地质易损")],
    ["形变速度", 165, 250, hot.has("形变加速")],
    ["形变加速度", 345, 250, hot.has("形变加速")],
    ["边坡风险", 255, 325, true],
  ];
  const edges = [
    [90, 78, 170, 138],
    [265, 78, 190, 138],
    [440, 78, 205, 148],
    [385, 173, 345, 232],
    [180, 173, 165, 232],
    [180, 173, 345, 232],
    [165, 268, 245, 307],
    [345, 268, 265, 307],
  ];
  $("causalGraph").innerHTML = `
    <defs>
      <marker id="arrow" markerWidth="8" markerHeight="8" refX="8" refY="4" orient="auto">
        <path d="M0,0 L8,4 L0,8 Z" fill="#91a29d"></path>
      </marker>
    </defs>
    ${edges.map((e) => `<line class="graph-edge" x1="${e[0]}" y1="${e[1]}" x2="${e[2]}" y2="${e[3]}"></line>`).join("")}
    ${nodes
      .map(
        ([name, x, y, isHot]) => `
        <g>
          <rect class="graph-node${isHot ? " hot" : ""}" x="${x - 48}" y="${y - 18}" width="96" height="36" rx="6"></rect>
          <text class="graph-text" x="${x}" y="${y + 4}">${name}</text>
        </g>`
      )
      .join("")}`;
}

function renderWeatherPanel() {
  const weather = state.weather;
  if (!weather) {
    $("weatherPanelContent").innerHTML = `<div class="evidence-block"><p class="unit-meta">气象 API 暂不可用。请使用 Flask 原型服务启动页面。</p></div>`;
    return;
  }
  const warnings = weather.warnings || [];
  const sourceText =
    weather.sources
      ?.map((s) => {
        const extra = s.filtered_non_province ? `，过滤省外${s.filtered_non_province}条` : "";
        const time = s.last_collect && s.last_collect !== "-" ? `，${escapeHtml(s.last_collect)}` : "";
        return `${escapeHtml(s.name)}：${escapeHtml(s.status)}，${s.count}条${extra}${time}`;
      })
      .join("；") || "待采集";
  $("weatherPanelContent").innerHTML = `
    <div class="weather-summary">
      ${metric(weather.stats.total, "采集预警")}
      ${metric(weather.stats.matched, "匹配高速")}
      ${metric(weather.stats.maxLevel, "最高等级")}
      ${metric(weather.stats.rainfallTriggerIndex, "触发指数")}
    </div>
    <div class="evidence-block" style="margin-top:10px">
      <b>${escapeHtml(weather.collectionMode || "本地气象模块")}</b>
      <p class="unit-meta">${escapeHtml(weather.dataPolicy || "服务端实时采集后进入本地高速辖区筛查。")}</p>
    </div>
    <div class="warning-list">
      ${warnings.length ? warnings.map(renderWarningCard).join("") : `<div class="evidence-block"><p class="unit-meta">当前实时采集结果中暂无匹配杭州高速关注范围的气象预警。</p></div>`}
    </div>
    <div class="evidence-block" style="margin-top:10px">
      <b>数据源</b>
      <p class="unit-meta">${sourceText}</p>
      <p class="unit-meta">本地模块：${escapeHtml(weather.modulePath || "prototype/weather_agent")}</p>
    </div>
  `;
}

function renderWarningCard(warning) {
  const color = warningColors[warning.level] || "#93a19d";
  return `
    <article class="warning-card">
      <div class="unit-top">
        <b>${escapeHtml(warning.title)}</b>
        <span class="level-pill" style="background:${color}">${escapeHtml(warning.level)}</span>
      </div>
      <p class="unit-meta">${escapeHtml(warning.content)}</p>
      <div class="warning-meta">
        <span>${escapeHtml(warning.source)}</span>
        <span>${escapeHtml(warning.area)}</span>
        <span>${escapeHtml(warning.warning_type)}</span>
        <span>边坡增益 +${warning.slopeRiskBoost}</span>
      </div>
    </article>
  `;
}

function renderScenario() {
  const unit = state.selected;
  if (!unit) return;
  const rain = Number($("rainScenario").value);
  $("rainOutput").textContent = `${rain} mm`;
  const weatherBoost = Math.round((state.weather?.stats?.rainfallTriggerIndex || 0) / 12);
  let simulated = unit.riskScore + weatherBoost;
  simulated += Math.max(-16, Math.round((rain - unit.metrics.rain24h) * 0.12));
  const actions = [];
  if ($("doDrainage").checked) {
    simulated -= unit.drainage === "良好" ? 5 : 14;
    actions.push("清沟疏排降低入渗与汇流放大效应");
  }
  if ($("doSupport").checked) {
    simulated -= unit.type.includes("边坡") ? 11 : 7;
    actions.push("临时支护降低形变加速度传导");
  }
  if ($("doTraffic").checked) {
    simulated -= unit.type.includes("路堤") || unit.soil.includes("软土") ? 10 : 4;
    actions.push("限载降低路基和路堤附加荷载");
  }
  simulated = clamp(Math.round(simulated), 8, 99);
  const delta = simulated - unit.riskScore;
  const before = riskLevel(unit.riskScore);
  const after = riskLevel(simulated);
  $("scenarioResult").innerHTML = `
    <div class="scenario-score">
      <div><span class="muted">当前风险</span><b>${unit.riskScore}</b><span>${before}</span></div>
      <div><span class="muted">气象叠加后</span><b>${simulated}</b><span>${after}</span></div>
    </div>
    <div class="scenario-line"><span>风险变化</span><b style="color:${delta <= 0 ? "var(--green)" : "var(--red)"}">${delta > 0 ? "+" : ""}${delta}</b></div>
    <p class="unit-meta">气象触发指数贡献 +${weatherBoost}；${actions.length ? actions.join("；") : "未选择工程干预，结果仅随预报降雨和动态气象预警变化。"}</p>
  `;
}

function riskLevel(score) {
  if (score >= 88) return "R4 红色";
  if (score >= 74) return "R3 橙色";
  if (score >= 58) return "R2 黄色";
  if (score >= 38) return "R1 关注";
  return "R0 正常";
}

function renderDataInventory() {
  $("dataStamp").textContent = state.data.generatedAt;
  $("rasterTable").innerHTML = `
    <p class="unit-meta">${escapeHtml(state.data.dataNotice)}</p>
    ${state.data.rasters
      .map(
        (raster) => `
        <div class="inventory-row">
          <b>${escapeHtml(raster.name)}</b>
          <span>${escapeHtml(raster.type)} · ${raster.bands}波段 · ${escapeHtml(raster.crs)}</span>
          <span>${raster.size[0]}×${raster.size[1]}</span>
        </div>`
      )
      .join("")}
    <div class="inventory-row">
      <b>可见光底图</b>
      <span>${state.optical ? `${escapeHtml(state.optical.source)} · ${escapeHtml(state.optical.crs)}` : "未加载"}</span>
      <span>${state.optical ? `${state.optical.previewSize[0]}×${state.optical.previewSize[1]}` : "-"}</span>
    </div>
    <div class="inventory-row">
      <b>SAR预览层</b>
      <span>${state.sar.length} 张原始像素 overlay 预览，按经纬度范围贴合地图</span>
      <span>1400px</span>
    </div>
  `;
}

function renderOntologyPanel() {
  const statsEl = $("ontologyStats");
  const sceneEl = $("ontologyScene");
  if (!statsEl || !sceneEl) return;
  const ontology = state.ontology;
  if (!ontology) {
    statsEl.innerHTML = `<div class="evidence-block"><p class="unit-meta">本体模型暂未加载，请确认 Flask 服务可访问 TTL 文件。</p></div>`;
    $("ontologyDetail").innerHTML = `<p class="unit-meta">等待本体模型数据。</p>`;
    sceneEl.innerHTML = `<div class="ontology-fallback">等待本体图谱数据</div>`;
    return;
  }

  $("ontologySceneMeta").textContent = `${ontology.nodes?.length || 0} 节点 · ${ontology.links?.length || 0} 关系`;
  $("ontologyDownload").href = "./api/ontology/text";
  $("ontologyStats").innerHTML = [
    ontologyMetric(ontology.tripleCount, "TTL 三元组"),
    ontologyMetric(ontology.stats?.classes, "业务概念类"),
    ontologyMetric((ontology.stats?.objectProperties || 0) + (ontology.stats?.datatypeProperties || 0), "对象/数据属性"),
    ontologyMetric(ontology.stats?.rules, "SHACL/规则"),
    ontologyMetric(ontology.stats?.causalNodes, "因果节点"),
    ontologyMetric(ontology.stats?.causalEdges, "因果边"),
  ].join("");
  $("ontologyEdges").innerHTML = renderOntologyEdges(ontology.causalEdges || []);
  renderOntologyDetail();

  if (!state.ontologySelectedId) {
    const preferred = ontology.nodes?.find((node) => node.localName === "RoadAsset") || ontology.nodes?.[0];
    if (preferred?.id) selectOntologyNode(preferred.id, { silent: true });
  }

  if ($("ontologyPanel").classList.contains("active")) {
    if (window.Ontology3D) {
      requestAnimationFrame(() => window.Ontology3D.render(sceneEl, ontology));
    } else if (!sceneEl.querySelector("canvas")) {
      sceneEl.innerHTML = `<div class="ontology-fallback">3D 引擎加载中</div>`;
    }
  }
}

async function selectOntologyNode(id, options = {}) {
  state.ontologySelectedId = id;
  if (!options.silent) {
    state.ontologyDetail = null;
    renderOntologyDetail();
  }
  try {
    state.ontologyDetail = await fetch(`./api/ontology/detail?id=${encodeURIComponent(id)}`).then((res) => res.json());
  } catch (error) {
    state.ontologyDetail = { label: "加载失败", localName: id, error: error.message };
  }
  renderOntologyDetail();
}

function renderOntologyDetail() {
  const detailEl = $("ontologyDetail");
  if (!detailEl) return;
  const detail = state.ontologyDetail;
  if (!state.ontologySelectedId) {
    $("ontologyDetailMeta").textContent = "点击 3D 节点查看";
    detailEl.innerHTML = `<div class="ontology-empty">点击左侧 3D 本体图中的概念、属性或关系，查看它关联的数据库表、字段和值。</div>`;
    return;
  }
  if (!detail) {
    $("ontologyDetailMeta").textContent = "加载中";
    detailEl.innerHTML = `<div class="ontology-empty">正在读取本体对象详情...</div>`;
    return;
  }
  $("ontologyDetailMeta").textContent = `${detail.kind || "node"} · ${detail.localName || ""}`;
  const table = detail.table;
  detailEl.innerHTML = `
    <div class="ontology-detail-title">
      <b>${escapeHtml(detail.label || detail.localName)}</b>
      <span>${escapeHtml(detail.localName || "")}</span>
    </div>
    ${detail.error ? `<div class="evidence-block"><p class="unit-meta">${escapeHtml(detail.error)}</p></div>` : ""}
    ${table ? renderOntologyTableDetail(table) : `<div class="ontology-empty">该对象暂无直接落库表。可查看下方本体属性和关系。</div>`}
    ${renderOntologyTriples(detail.triples || [])}
    ${renderOntologyRelationList(detail.relations || {})}
  `;
}

function renderOntologyTableDetail(table) {
  const samples = table.samples || [];
  const columns = table.columns || [];
  return `
    <div class="ontology-data-card">
      <div class="ontology-card-head">
        <b>关联表：${escapeHtml(table.name)}</b>
        <span>${table.rowCount} 行${table.filter ? ` · ${escapeHtml(table.filter.column)}=${escapeHtml(table.filter.value)}` : ""}</span>
      </div>
      <div class="ontology-field-grid">
        ${columns
          .map(
            (column) => `
          <div>
            <b>${escapeHtml(column.name)}</b>
            <span>${escapeHtml(column.type || "TEXT")}${column.pk ? " · PK" : ""}</span>
          </div>`
          )
          .join("")}
      </div>
      <div class="ontology-sample-table">
        ${samples.length ? renderSampleRows(samples) : `<p class="unit-meta">暂无样例值。</p>`}
      </div>
    </div>`;
}

function renderSampleRows(rows) {
  const columns = Object.keys(rows[0] || {});
  return `
    <table>
      <thead><tr>${columns.map((column) => `<th>${escapeHtml(column)}</th>`).join("")}</tr></thead>
      <tbody>
        ${rows
          .map((row) => `<tr>${columns.map((column) => `<td>${escapeHtml(row[column])}</td>`).join("")}</tr>`)
          .join("")}
      </tbody>
    </table>`;
}

function renderOntologyTriples(triples) {
  if (!triples.length) return "";
  return `
    <div class="ontology-data-card">
      <div class="ontology-card-head"><b>本体属性和值</b><span>${triples.length} 条</span></div>
      <div class="ontology-kv-list">
        ${triples
          .map(
            (triple) => `
          <div>
            <span>${escapeHtml(triple.predicate)}</span>
            <b>${escapeHtml(triple.value)}</b>
          </div>`
          )
          .join("")}
      </div>
    </div>`;
}

function renderOntologyRelationList(relations) {
  const outgoing = relations.outgoing || [];
  const incoming = relations.incoming || [];
  if (!outgoing.length && !incoming.length) return "";
  return `
    <div class="ontology-data-card">
      <div class="ontology-card-head"><b>关联关系</b><span>出 ${outgoing.length} · 入 ${incoming.length}</span></div>
      <div class="ontology-relation-list">
        ${outgoing
          .map((item) => `<div><span>出</span><b>${escapeHtml(shortIri(item.relation_label || item.predicate_iri))}</b><em>${escapeHtml(shortIri(item.target_iri))}</em></div>`)
          .join("")}
        ${incoming
          .map((item) => `<div><span>入</span><b>${escapeHtml(shortIri(item.relation_label || item.predicate_iri))}</b><em>${escapeHtml(shortIri(item.source_iri))}</em></div>`)
          .join("")}
      </div>
    </div>`;
}

function shortIri(value) {
  return String(value || "").split("#").pop().split("/").pop();
}

function ontologyMetric(value, label) {
  return `
    <div class="ontology-metric">
      <b>${Number(value || 0).toLocaleString("zh-CN")}</b>
      <span>${escapeHtml(label)}</span>
    </div>`;
}

function renderOntologyEdges(edges) {
  const rows = edges
    .slice(0, 9)
    .map(
      (edge) => `
      <div class="ontology-edge-row">
        <b>${escapeHtml(edge.source)}</b>
        <span>${edge.weight ? Number(edge.weight).toFixed(2) : "-"}</span>
        <b>${escapeHtml(edge.target)}</b>
        <em>${escapeHtml(edge.evidence)}</em>
      </div>`
    )
    .join("");
  return `
    <div class="ontology-scene-head">
      <b>因果边样例</b>
      <span>${edges.length} 条</span>
    </div>
    <div class="ontology-edge-list">${rows || `<p class="unit-meta">暂无因果边。</p>`}</div>`;
}

function renderDecisionPanel() {
  const context = state.decisionContext;
  if (!$("decisionScenario")) return;
  if (!context) {
    $("decisionModelStatus").textContent = "场景库未加载";
    $("decisionScenario").innerHTML = `<p class="unit-meta">请确认 SQLite 数据库已创建并可访问。</p>`;
    $("decisionRiskList").innerHTML = "";
    renderDecisionMessages();
    return;
  }
  const llm = context.llm || {};
  $("decisionModelStatus").textContent = llm.configured
    ? `${llm.provider || "Deepseek"} · ${llm.model || "model"} · 已配置`
    : `${llm.provider || "Deepseek"} · ${llm.model || "model"} · 待配置API-key`;
  const scenario = context.scenario || {};
  $("decisionScenario").innerHTML = `
    <p class="unit-meta">${escapeHtml(scenario.name || "未命名场景")}</p>
    <div class="decision-stat-grid">
      ${decisionStat(context.stats?.riskAssets, "风险对象")}
      ${decisionStat(context.stats?.maintenanceActions, "处置动作")}
      ${decisionStat(context.stats?.ontologyConcepts, "本体概念")}
      ${decisionStat(context.stats?.ontologyProperties, "本体属性")}
    </div>
    <p class="unit-meta">${escapeHtml(scenario.weather_context || "")}</p>
    <p class="unit-meta">目标：${escapeHtml(scenario.objective || "")}</p>
  `;
  $("decisionRiskList").innerHTML = (context.risks || [])
    .slice(0, 5)
    .map((risk) => {
      const level = String(risk.risk_level || "R0").slice(0, 2);
      return `
        <button class="decision-risk-row" data-asset="${escapeAttr(risk.asset_id)}">
          <span class="risk-dot ${level.toLowerCase()}"></span>
          <b>${escapeHtml(risk.route_name)} ${escapeHtml(risk.stake_no)}</b>
          <strong>${Number(risk.risk_score || 0).toFixed(0)}</strong>
          <em>${escapeHtml(risk.predicted_hazard)}</em>
        </button>`;
    })
    .join("");
  document.querySelectorAll(".decision-risk-row").forEach((row) => {
    row.addEventListener("click", () => {
      $("decisionQuestion").value = `围绕${row.querySelector("b").textContent}，解释风险成因并给出雨前处置建议。`;
      $("decisionQuestion").focus();
    });
  });
  renderDecisionMessages();
}

function decisionStat(value, label) {
  return `<span><b>${Number(value || 0)}</b>${escapeHtml(label)}</span>`;
}

function renderDecisionMessages() {
  const box = $("decisionMessages");
  if (!box) return;
  const messages = state.decisionMessages.length
    ? state.decisionMessages
    : [
        {
          role: "assistant",
          text: "我已连接 SQLite 场景库和动态本体模型。你可以问：最高风险点、因果归因、do 干预方案、交通管控条件或雨后复盘。",
          meta: "本地场景助手",
        },
      ];
  box.innerHTML = messages
    .map(
      (message) => {
        const visual = message.role === "assistant" ? renderReasoningVisual(message.text) : "";
        return `
      <div class="decision-message ${message.role}">
        ${visual}
        <div class="decision-answer">${formatDecisionText(message.text)}</div>
        <span>${escapeHtml(message.meta || "")}</span>
      </div>`;
      }
    )
    .join("");
  box.scrollTop = box.scrollHeight;
}

function renderReasoningVisual(text) {
  if (!/(研判结论|推理链路|因果路径|处置建议)/.test(String(text))) return "";
  const topRisk = state.decisionContext?.risks?.[0] || null;
  const steps = extractReasoningSteps(text, topRisk);
  const nodes = extractCausalNodes(text, topRisk);
  const riskLevel = topRisk?.risk_level || inferRiskLevel(text);
  const riskScore = topRisk?.risk_score ? Number(topRisk.risk_score).toFixed(0) : inferRiskScore(text);
  const assetName = topRisk ? `${topRisk.route_name} ${topRisk.stake_no}` : inferAssetName(text);
  const hazard = topRisk?.predicted_hazard || "灾害风险";

  return `
    <div class="reasoning-visual">
      <div class="reasoning-head">
        <div>
          <b>${escapeHtml(assetName)}</b>
          <span>${escapeHtml(hazard)}</span>
        </div>
        <strong>${escapeHtml(riskLevel || "动态研判")}${riskScore ? ` · ${riskScore}` : ""}</strong>
      </div>
      <div class="reasoning-grid">
        <div class="reasoning-block">
          <div class="reasoning-label">推理链路</div>
          <div class="reasoning-step-list">
            ${steps.map((step, index) => renderReasoningStep(step, index)).join("")}
          </div>
        </div>
        <div class="reasoning-block">
          <div class="reasoning-label">因果路径</div>
          <div class="causal-lane">
            ${nodes.map((node, index) => renderCausalNode(node, index, nodes.length)).join("")}
          </div>
        </div>
      </div>
    </div>`;
}

function renderReasoningStep(step, index) {
  return `
    <div class="reasoning-step">
      <i>${index + 1}</i>
      <div>
        <b>${formatInlineMarkdown(step.title)}</b>
        <p>${formatInlineMarkdown(step.body)}</p>
      </div>
    </div>`;
}

function renderCausalNode(node, index, total) {
  const value = node.value != null ? `<em>${Math.round(Number(node.value) * 100)}%</em>` : "";
  return `
    <div class="causal-node-wrap">
      <div class="causal-node ${index === total - 1 ? "outcome" : ""}">
        <b>${escapeHtml(node.label)}</b>
        ${value}
        <span>${escapeHtml(node.type || causalNodeType(node.label, index, total))}</span>
      </div>
      ${index < total - 1 ? `<div class="causal-arrow">→</div>` : ""}
    </div>`;
}

function extractReasoningSteps(text, topRisk) {
  const section = markdownSection(text, "推理链路");
  const steps = [...section.matchAll(/^\s*\d+\.\s+(.+)$/gm)]
    .map((match) => splitStep(match[1]))
    .filter((step) => step.title || step.body)
    .slice(0, 5);
  if (steps.length) return steps;

  if (!topRisk) return [];
  const basis = parseJson(topRisk.decision_basis) || {};
  return [
    { title: "风险对象识别", body: `${topRisk.route_name} ${topRisk.stake_no} 风险分 ${topRisk.risk_score}，等级 ${topRisk.risk_level}` },
    { title: "暴雨触发", body: `未来24h ${basis.rain24h_mm || "-"} mm，72h ${basis.rain72h_mm || "-"} mm` },
    { title: "工程脆弱性", body: topRisk.drainage_condition || basis.drainage_condition || "排水与地质条件放大风险" },
    { title: "形变确认", body: `LOS速度 ${basis.los_velocity_mm_per_year || "-"} mm/a，加速度 ${basis.deformation_acceleration || "-"}` },
    { title: "结果判断", body: topRisk.predicted_hazard },
  ];
}

function splitStep(line) {
  const cleaned = stripMarkdown(line);
  const parts = cleaned.split(/[:：]/);
  if (parts.length > 1) {
    return { title: parts.shift().trim(), body: parts.join("：").trim() };
  }
  return { title: cleaned.slice(0, 18), body: cleaned };
}

function extractCausalNodes(text, topRisk) {
  const mermaid = text.match(/```mermaid\s*([\s\S]*?)```/i);
  if (mermaid) {
    const labels = [];
    mermaid[1].split(/\r?\n/).forEach((line) => {
      if (!line.includes("-->")) return;
      line.split(/-->/).forEach((part) => {
        const label = normalizeCausalLabel(part);
        if (label && !labels.includes(label)) labels.push(label);
      });
    });
    if (labels.length > 1) return enrichCausalNodes(labels);
  }

  const section = markdownSection(text, "因果路径");
  const inlinePath = section.match(/`([^`]*->[^`]*)`/)?.[1] || section.split(/\r?\n/).find((line) => line.includes("->")) || "";
  const labels = inlinePath
    .split(/\s*[-=]+>\s*/)
    .map(normalizeCausalLabel)
    .filter(Boolean);
  if (labels.length > 1) return enrichCausalNodes(labels);

  if (topRisk?.causal_path) {
    return enrichCausalNodes(topRisk.causal_path.split(/\s*[-=]+>\s*/).map(normalizeCausalLabel).filter(Boolean));
  }
  return fallbackCausalNodes(topRisk);
}

function enrichCausalNodes(labels) {
  const evidence = state.decisionContext?.evidence || [];
  return labels.slice(0, 7).map((label, index, array) => {
    const hit = evidence.find((item) => label.includes(item.causal_node) || item.causal_node.includes(label) || label.includes(item.causal_node.split("/")[0]));
    return {
      label,
      value: hit?.evidence_value,
      type: hit?.node_type || causalNodeType(label, index, array.length),
    };
  });
}

function fallbackCausalNodes(topRisk) {
  const evidence = (state.decisionContext?.evidence || []).filter((item) => !topRisk || item.asset_id === topRisk.asset_id);
  const nodes = evidence.slice(0, 4).map((item) => ({
    label: item.causal_node,
    value: item.evidence_value,
    type: item.node_type,
  }));
  if (topRisk?.predicted_hazard) nodes.push({ label: topRisk.predicted_hazard, type: "结果" });
  return nodes;
}

function markdownSection(text, title) {
  const pattern = new RegExp(`^##\\s*${title}\\s*$([\\s\\S]*?)(?=^##\\s+|$)`, "m");
  return String(text ?? "").match(pattern)?.[1] || "";
}

function normalizeCausalLabel(value) {
  const cleaned = stripMarkdown(String(value || "")).trim();
  const bracket = cleaned.match(/^[A-Za-z0-9_]*\s*[\[{（]([^\]}）]+)[\]}）]/);
  const label = (bracket ? bracket[1] : cleaned)
    .replace(/^[\[{(（]+|[\]})）;]+$/g, "")
    .replace(/^["']|["']$/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return (causalLabelMap[label] || label).slice(0, 24);
}

const causalLabelMap = {
  HeavyRainfall: "暴雨降雨",
  ShortDurationRainstorm: "短历时强降雨",
  AntecedentRainfall: "前期累计降雨",
  DrainageFailure: "排水失效/边沟淤堵",
  RainfallInfiltration: "降雨入渗",
  SoilSaturation: "土体饱和度上升",
  PoreWaterPressureRise: "孔隙水压力上升",
  ShearStrengthReduction: "抗剪强度下降",
  InSARAcceleration: "InSAR形变加速",
  HistoricalSettlementTrend: "历史沉降持续发展",
  SlopeInstability: "边坡失稳",
  LandslideOutcome: "滑坡",
  CollapseOutcome: "塌陷",
  UnevenSettlementOutcome: "路基不均匀沉降",
  SubgradeBearingLoss: "路基承载力下降",
  SoftSoilCompression: "软土压缩性高",
  SlopeToeErosion: "坡脚冲刷",
};

function causalNodeType(label, index, total) {
  if (index === total - 1 || /滑坡|沉降|塌陷|预警|风险|失稳/.test(label)) return "结果";
  if (/暴雨|降雨|雨量/.test(label)) return "触发";
  if (/排水|淤堵|土|地质|软弱/.test(label)) return "条件";
  if (/InSAR|形变|沉降|速度/.test(label)) return "证据";
  return "因素";
}

function inferRiskLevel(text) {
  return String(text).match(/R[0-4]\s*[\u4e00-\u9fa5]+/)?.[0] || "";
}

function inferRiskScore(text) {
  return String(text).match(/风险(?:评分|分)?\s*[*：: ]+([0-9.]+)/)?.[1] || "";
}

function inferAssetName(text) {
  return String(text).match(/(?:杭瑞|杭州绕城|沪昆|长深|杭长)[^\s，。]*\s*K\d+\+\d+/)?.[0] || "当前研判对象";
}

function parseJson(value) {
  try {
    return JSON.parse(value);
  } catch {
    return null;
  }
}

function stripMarkdown(value) {
  return String(value ?? "")
    .replace(/\*\*/g, "")
    .replace(/`/g, "")
    .replace(/^[-*]\s+/, "")
    .trim();
}

function formatDecisionText(text) {
  const lines = String(text ?? "").split(/\r?\n/);
  const html = [];
  let listType = null;

  const closeList = () => {
    if (listType) {
      html.push(`</${listType}>`);
      listType = null;
    }
  };
  const inline = (value) =>
    escapeHtml(value)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");

  for (let index = 0; index < lines.length; index += 1) {
    const raw = lines[index];
    const line = raw.trim();
    if (!line) {
      closeList();
      continue;
    }

    if (line.startsWith("```")) {
      closeList();
      const language = line.replace(/^```/, "").trim();
      const codeLines = [];
      index += 1;
      while (index < lines.length && !lines[index].trim().startsWith("```")) {
        codeLines.push(lines[index]);
        index += 1;
      }
      html.push(`<pre class="decision-code" data-lang="${escapeAttr(language)}"><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
      continue;
    }

    const next = lines[index + 1]?.trim() || "";
    if (line.includes("|") && /^\|?\s*:?-{3,}/.test(next)) {
      closeList();
      const headers = splitMarkdownRow(line);
      index += 2;
      const rows = [];
      while (index < lines.length && lines[index].trim().includes("|")) {
        rows.push(splitMarkdownRow(lines[index].trim()));
        index += 1;
      }
      index -= 1;
      html.push(`
        <table>
          <thead><tr>${headers.map((cell) => `<th>${inline(cell)}</th>`).join("")}</tr></thead>
          <tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${inline(cell)}</td>`).join("")}</tr>`).join("")}</tbody>
        </table>`);
      continue;
    }

    const heading = line.match(/^(#{2,4})\s+(.+)$/);
    if (heading) {
      closeList();
      const level = Math.min(4, heading[1].length + 1);
      html.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      continue;
    }

    const ordered = line.match(/^\d+\.\s+(.+)$/);
    if (ordered) {
      if (listType !== "ol") {
        closeList();
        listType = "ol";
        html.push("<ol>");
      }
      html.push(`<li>${inline(ordered[1])}</li>`);
      continue;
    }

    const unordered = line.match(/^[-*]\s+(.+)$/);
    if (unordered) {
      if (listType !== "ul") {
        closeList();
        listType = "ul";
        html.push("<ul>");
      }
      html.push(`<li>${inline(unordered[1])}</li>`);
      continue;
    }

    closeList();
    html.push(`<p>${inline(line)}</p>`);
  }
  closeList();
  return html.join("");
}

function formatInlineMarkdown(value) {
  return escapeHtml(value)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

function splitMarkdownRow(line) {
  return line
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

async function submitDecisionQuestion(event) {
  event.preventDefault();
  const question = $("decisionQuestion").value.trim();
  if (!question) return;
  state.decisionMessages.push({ role: "user", text: question, meta: "你" });
  $("decisionQuestion").value = "";
  $("decisionAsk").disabled = true;
  $("decisionAsk").textContent = "研判中";
  renderDecisionMessages();
  try {
    const response = await fetch("./api/decision/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, selectedAsset: state.selected?.id || null }),
    }).then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    });
    state.decisionMessages.push({
      role: "assistant",
      text: response.answer,
      meta: `${response.mode} · ${response.model}`,
    });
    state.decisionContext = await fetch("./api/decision/context").then((res) => res.json()).catch(() => state.decisionContext);
  } catch (error) {
    state.decisionMessages.push({
      role: "assistant",
      text: `问答接口暂不可用：${error.message}`,
      meta: "错误",
    });
  } finally {
    $("decisionAsk").disabled = false;
    $("decisionAsk").textContent = "发送";
    renderDecisionPanel();
  }
}

function renderDetailBand() {
  const unit = state.selected;
  if (!unit) return;
  const trigger = state.weather?.stats?.rainfallTriggerIndex ?? 0;
  $("detailBand").innerHTML = `
    <div class="detail-grid">
      <div class="detail-cell">
        <span>当前对象</span>
        <b>${unit.id} · ${escapeHtml(unit.route)} · ${escapeHtml(unit.stake)}</b>
      </div>
      <div class="detail-cell"><span>主因判断</span><b>${escapeHtml(unit.mainCause)}</b></div>
      <div class="detail-cell"><span>形变速度</span><b>${unit.metrics.losVelocity} mm/a</b></div>
      <div class="detail-cell"><span>气象触发</span><b>${trigger}</b></div>
      <div class="detail-cell"><span>建议</span><b>${escapeHtml(unit.recommendation)}</b></div>
    </div>
  `;
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[char]);
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/`/g, "&#96;");
}
