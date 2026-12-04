/* The Merchant Chronicle — Offline Cartographer SVG & Web Client Controller */
(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  const app = {
    state: null,
    activeVenue: "market",
    selectedNodeId: null,
    viewedRealmId: null,
    lastPlayerRealmId: null,
    showStalePrices: true,
    showSceneStrip: true,
    nightOverride: false,
    busy: false,
    autoMarchTimer: null,
    zoom: 1.0,
    panX: 0,
    panY: 0,
    dragging: false,
    dragStart: { x: 0, y: 0 },
    caravanAnim: { roadId: null, t: 0, rafId: null },
    seenToasts: new Set(),
  };

  // ------------------------------------------------------------------
  // Utilities & API Calls
  // ------------------------------------------------------------------
  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function svgEl(tag, attrs = {}, textContent = null) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v !== null && v !== undefined) {
        el.setAttribute(k, String(v));
      }
    }
    if (textContent !== null) {
      el.textContent = textContent;
    }
    return el;
  }

  function pushToast(level, text) {
    const stack = document.getElementById("toast-stack");
    if (!stack || !text) return;
    const item = document.createElement("div");
    item.className = `toast-item ${level || "info"}`;
    item.textContent = text;
    stack.appendChild(item);
    setTimeout(() => {
      item.style.opacity = "0";
      item.style.transition = "opacity 0.35s ease";
      setTimeout(() => item.remove(), 400);
    }, 4200);
  }

  async function fetchState() {
    const resp = await fetch("/api/state", { cache: "no-store" });
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}`);
    }
    const state = await resp.json();
    applyNewState(state);
  }

  async function sendAction(action, payload = {}) {
    if (app.busy) return null;
    app.busy = true;
    try {
      const resp = await fetch("/api/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, payload }),
      });
      const data = await resp.json();
      if (data.message) {
        pushToast(data.ok ? "success" : "error", data.message);
      }
      if (data.state) {
        applyNewState(data.state);
      }
      return data;
    } catch (err) {
      pushToast("error", `Courier error: ${err.message}`);
      stopAutoMarch();
      return null;
    } finally {
      app.busy = false;
    }
  }

  function applyNewState(state) {
    app.state = state;
    if (state.modal || !state.meta.is_traveling) {
      stopAutoMarch();
    }
    const realms = (state.map && state.map.realms) || [];
    const currRealmId = state.map && state.map.current_realm_id;
    if (currRealmId && currRealmId !== app.lastPlayerRealmId) {
      app.lastPlayerRealmId = currRealmId;
      app.viewedRealmId = currRealmId;
      app.zoom = 1.0;
      app.panX = 0;
      app.panY = 0;
    } else if (!app.viewedRealmId || !realms.some((r) => r.realm_id === app.viewedRealmId)) {
      app.viewedRealmId = currRealmId || (realms[0] && realms[0].realm_id) || null;
    }
    if (state.current_city && !app.selectedNodeId) {
      app.selectedNodeId = state.current_city.city_id;
    }
    renderAll();
  }

  function switchViewedRealm(realmId, focusGateId = null) {
    const realms = (app.state && app.state.map && app.state.map.realms) || [];
    const target = realms.find((r) => r.realm_id === realmId);
    if (!target) return;
    app.viewedRealmId = target.realm_id;
    app.zoom = 1.0;
    app.panX = 0;
    app.panY = 0;
    if (focusGateId) {
      app.selectedNodeId = focusGateId;
    } else if (
      app.state.current_city &&
      (target.node_ids || []).includes(app.state.current_city.city_id)
    ) {
      app.selectedNodeId = app.state.current_city.city_id;
    } else {
      app.selectedNodeId = null;
    }
    renderRealmBanner(app.state);
    renderMap(app.state);
    renderInspector(app.state);
  }

  // ------------------------------------------------------------------
  // Map Coordinate Transform & SVG Renderer
  // ------------------------------------------------------------------
  function computeMapTransform(nodesList, leadsList) {
    const pts = [];
    for (const n of nodesList || []) {
      pts.push({ x: Number(n.estimated_x), y: Number(n.estimated_y) });
    }
    for (const l of leadsList || []) {
      pts.push({ x: Number(l.target_x), y: Number(l.target_y) });
    }
    if (!pts.length) {
      return { toSvg: () => ({ sx: 460, sy: 320 }) };
    }
    const minX = Math.min(...pts.map((p) => p.x));
    const maxX = Math.max(...pts.map((p) => p.x));
    const minY = Math.min(...pts.map((p) => p.y));
    const maxY = Math.max(...pts.map((p) => p.y));
    const spanX = Math.max(2.0, maxX - minX);
    const spanY = Math.max(2.0, maxY - minY);
    const padX = 165;
    const padY = 120;
    const width = 920 - padX * 2;
    const height = 640 - padY * 2;
    const scale = Math.min(width / spanX, height / spanY);
    const offsetX = (920 - spanX * scale) / 2;
    const offsetY = (640 - spanY * scale) / 2;

    return {
      toSvg(wx, wy) {
        return {
          sx: offsetX + (wx - minX) * scale,
          sy: 640 - (offsetY + (wy - minY) * scale),
        };
      },
    };
  }

  function quadPoint(p0, pc, p1, t) {
    const u = 1 - t;
    return {
      sx: u * u * p0.sx + 2 * u * t * pc.sx + t * t * p1.sx,
      sy: u * u * p0.sy + 2 * u * t * pc.sy + t * t * p1.sy,
    };
  }

  function roadControlPoint(p0, p1, roadId) {
    const mx = (p0.sx + p1.sx) / 2;
    const my = (p0.sy + p1.sy) / 2;
    const dx = p1.sx - p0.sx;
    const dy = p1.sy - p0.sy;
    const len = Math.max(1, Math.hypot(dx, dy));
    const hashVal = Array.from(String(roadId || "")).reduce(
      (acc, c) => acc + c.charCodeAt(0),
      0
    );
    const dir = hashVal % 2 === 0 ? 1 : -1;
    const bend = Math.min(28, len * 0.14) * dir;
    return {
      sx: mx - (dy / len) * bend,
      sy: my + (dx / len) * bend,
    };
  }

  function stampIdForTier(tier) {
    switch (tier) {
      case "Outpost":
        return "#stamp-outpost";
      case "Village":
        return "#stamp-village";
      case "Town":
        return "#stamp-town";
      case "Metropolis":
        return "#stamp-metropolis";
      case "Abandoned Ruin":
        return "#stamp-ruin";
      case "Border Gate":
        return "#stamp-border-gate";
      default:
        return "#stamp-village";
    }
  }

  function terrainIconFor(terrain) {
    const s = String(terrain || "").toLowerCase();
    if (s.includes("crag") || s.includes("mountain") || s.includes("highland")) {
      return "#icon-terrain-crag";
    }
    if (s.includes("marsh") || s.includes("fen") || s.includes("bog")) {
      return "#icon-terrain-marsh";
    }
    if (s.includes("forest") || s.includes("timber") || s.includes("wood")) {
      return "#icon-terrain-forest";
    }
    return "#icon-terrain-plains";
  }

  function updateViewportTransform() {
    const vp = document.getElementById("map-viewport");
    if (!vp) return;
    const cx = 460;
    const cy = 320;
    vp.setAttribute(
      "transform",
      `translate(${cx + app.panX}, ${cy + app.panY}) scale(${app.zoom}) translate(${-cx}, ${-cy})`
    );
  }

  function renderMap(state) {
    const mapData = state.map || { nodes: [], roads: [], leads: [], realms: [] };
    const realms = mapData.realms || [];
    const activeRealm =
      realms.find((r) => r.realm_id === app.viewedRealmId) ||
      realms.find((r) => r.realm_id === mapData.current_realm_id) ||
      realms[0] ||
      null;

    const visibleNodeSet = activeRealm
      ? new Set(activeRealm.node_ids || [])
      : new Set((mapData.nodes || []).map((n) => n.city_id));

    const visibleNodes = (mapData.nodes || []).filter((n) =>
      visibleNodeSet.has(n.city_id)
    );
    const visibleLeads = (mapData.leads || []).filter((l) =>
      visibleNodeSet.has(l.origin_city_id)
    );
    const visibleRoads = (mapData.roads || []).filter(
      (rd) => visibleNodeSet.has(rd.city_a) && visibleNodeSet.has(rd.city_b)
    );

    const { toSvg } = computeMapTransform(visibleNodes, visibleLeads);

    const gVeil = document.getElementById("layer-foreign-veil");
    const gRoads = document.getElementById("layer-roads");
    const gLeads = document.getElementById("layer-leads");
    const gCross = document.getElementById("layer-crossings");
    const gNodes = document.getElementById("layer-nodes");
    const gLabels = document.getElementById("layer-labels");
    const gCaravan = document.getElementById("layer-caravan");

    [gVeil, gRoads, gLeads, gCross, gNodes, gLabels, gCaravan].forEach((g) => {
      if (g) g.innerHTML = "";
    });

    const nodeCoords = {};
    for (const n of visibleNodes) {
      nodeCoords[n.city_id] = {
        ...toSvg(Number(n.estimated_x), Number(n.estimated_y)),
        node: n,
      };
    }

    // 1. Clickable "Area Past the Gate" Frontier Zones & Sovereign Border Checkwalls
    const portals = activeRealm ? activeRealm.portals || [] : [];
    for (const portal of portals) {
      const gate = nodeCoords[portal.gate_city_id];
      if (!gate) continue;
      const gx = gate.sx;
      const gy = gate.sy;
      const dir = String(portal.direction || "East").toLowerCase();

      let zonePath = "";
      let wallPath = "";
      let lx = gx;
      let ly = gy;
      const pad = 16;

      if (dir.includes("north")) {
        const wy = Math.max(70, gy - 32);
        zonePath = `M 0 0 L 920 0 L 920 ${wy} Q 460 ${wy + 16} 0 ${wy} Z`;
        wallPath = `M 0 ${wy} Q 460 ${wy + 16} 920 ${wy}`;
        lx = Math.min(805, Math.max(115, gx));
        ly = Math.max(36, wy * 0.5);
      } else if (dir.includes("south")) {
        const wy = Math.min(570, gy + 32);
        zonePath = `M 0 ${wy} Q 460 ${wy - 16} 920 ${wy} L 920 640 L 0 640 Z`;
        wallPath = `M 0 ${wy} Q 460 ${wy - 16} 920 ${wy}`;
        lx = Math.min(805, Math.max(115, gx));
        ly = Math.min(604, wy + (640 - wy) * 0.5);
      } else if (dir.includes("west")) {
        const wx = Math.max(85, gx - 34);
        zonePath = `M 0 0 L ${wx} 0 Q ${wx + 18} 320 ${wx} 640 L 0 640 Z`;
        wallPath = `M ${wx} 0 Q ${wx + 18} 320 ${wx} 640`;
        lx = Math.max(58, wx * 0.52);
        ly = Math.min(575, Math.max(65, gy));
      } else {
        // East default
        const wx = Math.min(835, gx + 34);
        zonePath = `M ${wx} 0 L 920 0 L 920 640 L ${wx} 640 Q ${wx - 18} 320 ${wx} 0 Z`;
        wallPath = `M ${wx} 0 Q ${wx - 18} 320 ${wx} 640`;
        lx = Math.min(862, wx + (920 - wx) * 0.52);
        ly = Math.min(575, Math.max(65, gy));
      }

      const portalGrp = svgEl("g", { class: "frontier-portal" });
      if (portal.crossed) {
        portalGrp.appendChild(
          svgEl("path", {
            d: zonePath,
            class: "portal-zone",
            fill: portal.is_return ? "#d9c27a" : "#b9cf8c",
            "fill-opacity": 0.38,
            stroke: "#5e3b1b",
            "stroke-width": 1,
          })
        );
      } else {
        portalGrp.appendChild(
          svgEl("path", {
            d: zonePath,
            class: "portal-zone",
            fill: "url(#hatch-fog)",
            "fill-opacity": 0.9,
            stroke: "#6b4528",
            "stroke-width": 1,
          })
        );
      }

      // Handwritten plaque inside the clickable territory beyond the gate
      const plaqueW = Math.max(142, Math.min(206, String(portal.target_realm_name || "").length * 6.8 + 30));
      const plaqueH = 38;
      const clampedLx = Math.min(920 - plaqueW / 2 - pad, Math.max(plaqueW / 2 + pad, lx));
      const clampedLy = Math.min(640 - plaqueH / 2 - pad, Math.max(plaqueH / 2 + pad, ly));

      portalGrp.appendChild(
        svgEl("rect", {
          x: clampedLx - plaqueW / 2,
          y: clampedLy - plaqueH / 2,
          width: plaqueW,
          height: plaqueH,
          rx: 5,
          class: "portal-plaque",
          fill: portal.crossed ? "#fff8d6" : "#f7e9b5",
          stroke: portal.crossed ? "#4c8233" : "#7c2319",
          "stroke-width": 1.6,
        })
      );

      const actionCaption = portal.crossed
        ? (portal.is_return ? "<- Return to Realm Map" : "Enter Realm Map ->")
        : "Click to Inspect Gate";
      portalGrp.appendChild(
        svgEl(
          "text",
          {
            x: clampedLx,
            y: clampedLy - 3,
            "text-anchor": "middle",
            "font-size": 10.5,
            "font-weight": 700,
            fill: "#2b1c10",
          },
          portal.target_realm_name
        )
      );
      portalGrp.appendChild(
        svgEl(
          "text",
          {
            x: clampedLx,
            y: clampedLy + 11,
            "text-anchor": "middle",
            "font-size": 9.5,
            "font-style": "italic",
            "font-weight": 700,
            fill: portal.crossed ? "#2f5e1e" : "#8b2c20",
          },
          actionCaption
        )
      );

      portalGrp.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (portal.crossed) {
          switchViewedRealm(portal.target_realm_id, portal.gate_city_id);
        } else {
          app.selectedNodeId = portal.gate_city_id;
          if (state.current_city && state.current_city.city_id === portal.gate_city_id) {
            app.activeVenue = "border_gate";
            renderRightPanel(app.state);
          }
          renderMap(app.state);
          renderInspector(app.state);
          pushToast("info", `Approach ${portal.gate_name} to cross into ${portal.target_realm_name}.`);
        }
      });

      gVeil.appendChild(portalGrp);

      // Thick double-ink sovereign frontier checkwall
      gVeil.appendChild(
        svgEl("path", {
          d: wallPath,
          stroke: "#7c2319",
          "stroke-width": 4.4,
          fill: "none",
          "stroke-linecap": "round",
          "pointer-events": "none",
        })
      );
      gVeil.appendChild(
        svgEl("path", {
          d: wallPath,
          stroke: "#f6d574",
          "stroke-width": 1.4,
          fill: "none",
          "stroke-dasharray": "8 4",
          "pointer-events": "none",
        })
      );
    }

    // 2. Dotted Uncharted Leads (filtered to active realm)
    for (const lead of visibleLeads) {
      const origin = nodeCoords[lead.origin_city_id];
      if (!origin) continue;
      const dest = toSvg(Number(lead.target_x), Number(lead.target_y));
      gLeads.appendChild(
        svgEl("line", {
          x1: origin.sx,
          y1: origin.sy,
          x2: dest.sx,
          y2: dest.sy,
          stroke: "#855a18",
          "stroke-width": 1.8,
          "stroke-dasharray": "5 5",
          opacity: 0.8,
        })
      );
      const grp = svgEl("g", {
        transform: `translate(${dest.sx}, ${dest.sy})`,
        style: "cursor:pointer;",
      });
      grp.appendChild(svgEl("use", { href: "#icon-lead", x: -14, y: -14, width: 28, height: 28 }));
      grp.appendChild(
        svgEl(
          "text",
          {
            x: 0,
            y: 22,
            "text-anchor": "middle",
            "font-size": 10,
            "font-style": "italic",
            fill: "#6b4510",
          },
          `${lead.rumored_name}${lead.is_being_scouted ? " (Scouting)" : ""}`
        )
      );
      grp.addEventListener("click", (ev) => {
        ev.stopPropagation();
        app.activeVenue = "tavern";
        renderRightPanel(app.state);
        pushToast("info", `Inspect Frontier Lead '${lead.rumored_name}' in the Tavern.`);
      });
      gLeads.appendChild(grp);
    }

    // 3. Hand-Inked Roads & Crossings (filtered to active realm)
    const roadGeometries = {};
    for (const rd of visibleRoads) {
      const a = nodeCoords[rd.city_a];
      const b = nodeCoords[rd.city_b];
      if (!a || !b) continue;

      const ctrl = roadControlPoint(a, b, rd.road_id);
      roadGeometries[rd.road_id] = { a, b, ctrl, rd };
      const dStr = `M ${a.sx} ${a.sy} Q ${ctrl.sx} ${ctrl.sy} ${b.sx} ${b.sy}`;

      const strokeCol = rd.is_active
        ? "#c95d27"
        : rd.is_border_crossing
        ? "#8b2c20"
        : "#2f1e10";
      const ribbonFill = rd.is_active
        ? "#f7c95c"
        : rd.is_border_crossing
        ? "#e59b7d"
        : "#e8c460";

      // Double-inked golden-ochre meandering road ribbon (ref: 200134)
      const pathOuter = svgEl("path", {
        d: dStr,
        stroke: strokeCol,
        "stroke-width": rd.is_active ? 6.4 : rd.is_rural_spur ? 2.4 : 5.2,
        "stroke-dasharray": rd.is_rural_spur ? "6 4" : null,
        fill: "none",
        "stroke-linecap": "round",
        opacity: 0.92,
        style: "cursor:pointer;",
      });
      const onRoadClick = (ev) => {
        ev.stopPropagation();
        const currId = state.current_city ? state.current_city.city_id : null;
        if (currId && (rd.city_a === currId || rd.city_b === currId)) {
          app.selectedNodeId = rd.city_a === currId ? rd.city_b : rd.city_a;
        } else {
          app.selectedNodeId = rd.city_b;
        }
        renderInspector(app.state);
      };
      pathOuter.addEventListener("click", onRoadClick);
      gRoads.appendChild(pathOuter);

      if (!rd.is_rural_spur) {
        const pathInner = svgEl("path", {
          d: dStr,
          stroke: ribbonFill,
          "stroke-width": rd.is_active ? 3.4 : 2.6,
          fill: "none",
          "stroke-linecap": "round",
          style: "cursor:pointer;",
        });
        pathInner.addEventListener("click", onRoadClick);
        gRoads.appendChild(pathInner);
      }

      // Midpoint crossings (Watercolor river stream + Bridge / Ferry) + Terrain sketch
      const mid = quadPoint(a, ctrl, b, 0.5);
      const tPos = quadPoint(a, ctrl, b, 0.3);
      gCross.appendChild(
        svgEl("use", {
          href: terrainIconFor(rd.mapped_terrain),
          x: tPos.sx - 16,
          y: tPos.sy - 24,
          width: 32,
          height: 24,
          opacity: 0.92,
        })
      );

      const crossingType = String(rd.mapped_crossing_type || "");
      const bridgeStat = String(rd.believed_bridge_status || rd.mapped_bridge_status || "");
      if (crossingType.includes("Ferry") || crossingType.includes("Bridge") || rd.crossing_river_name) {
        const dx = b.sx - a.sx;
        const dy = b.sy - a.sy;
        const len = Math.max(1, Math.hypot(dx, dy));
        const nx = -dy / len;
        const ny = dx / len;
        gRoads.appendChild(
          svgEl("path", {
            d: `M ${mid.sx - nx * 24} ${mid.sy - ny * 24} Q ${mid.sx + nx * 5} ${mid.sy + ny * 5} ${mid.sx + nx * 24} ${mid.sy + ny * 24}`,
            stroke: "#98c9e0",
            "stroke-width": 5.5,
            fill: "none",
            "stroke-linecap": "round",
            opacity: 0.85,
          })
        );
      }
      if (crossingType.includes("Ferry")) {
        gCross.appendChild(
          svgEl("use", { href: "#icon-ferry", x: mid.sx - 14, y: mid.sy - 12, width: 28, height: 24 })
        );
      } else if (bridgeStat === "Collapsed / Washed Out") {
        gCross.appendChild(
          svgEl("use", { href: "#icon-bridge-broken", x: mid.sx - 14, y: mid.sy - 12, width: 28, height: 24 })
        );
      } else if (crossingType.includes("Bridge")) {
        gCross.appendChild(
          svgEl("use", { href: "#icon-bridge", x: mid.sx - 14, y: mid.sy - 12, width: 28, height: 24 })
        );
      }
    }

    // 4. Clickable Settlement Stamps & Animated Tier-Change Labels (filtered to active realm)
    for (const n of visibleNodes) {
      const pos = nodeCoords[n.city_id];
      if (!pos) continue;

      const isSelected = app.selectedNodeId === n.city_id;
      const g = svgEl("g", {
        transform: `translate(${pos.sx}, ${pos.sy})`,
        style: "cursor:pointer;",
      });

      if (n.is_current) {
        g.appendChild(
          svgEl("circle", {
            r: 26,
            fill: "none",
            stroke: "#c05b2b",
            "stroke-width": 2.6,
            "stroke-dasharray": "5 3",
          })
        );
      }
      if (isSelected) {
        g.appendChild(
          svgEl("circle", {
            r: 30,
            fill: "none",
            stroke: "#25274d",
            "stroke-width": 1.8,
          })
        );
      }

      const size =
        n.mapped_tier === "Metropolis"
          ? 64
          : n.mapped_tier === "Town"
          ? 56
          : 48;
      g.appendChild(
        svgEl("use", {
          href: stampIdForTier(n.mapped_tier),
          x: -size / 2,
          y: -size / 2,
          width: size,
          height: size,
        })
      );

      // Small watermill wheel accent for rural Watermill facilities (ref: 200134)
      if (String(n.facility_type || "").includes("Watermill")) {
        g.appendChild(
          svgEl("circle", {
            cx: size / 2 - 4,
            cy: 8,
            r: 5.5,
            fill: "#8f5b2e",
            stroke: "#2b1c10",
            "stroke-width": 1.2,
          })
        );
      }

      // Active Town Fever golden badge
      if (n.has_active_fever) {
        g.appendChild(
          svgEl("circle", {
            cx: 17,
            cy: -16,
            r: 8,
            fill: "#f4cf6a",
            stroke: "#855a18",
            "stroke-width": 1.4,
          })
        );
        g.appendChild(
          svgEl(
            "text",
            {
              x: 17,
              y: -12.5,
              "text-anchor": "middle",
              "font-size": 10,
              "font-weight": 700,
              fill: "#7c350a",
            },
            "!"
          )
        );
      }

      g.addEventListener("click", (ev) => {
        ev.stopPropagation();
        app.selectedNodeId = n.city_id;
        renderMap(app.state);
        renderInspector(app.state);
      });
      gNodes.appendChild(g);

      // City Name + Tier Label (with crossed-out historical tier animation when changed)
      const labelGrp = svgEl("g", { transform: `translate(${pos.sx}, ${pos.sy + 29})` });
      labelGrp.appendChild(
        svgEl(
          "text",
          {
            x: 0,
            y: 0,
            "text-anchor": "middle",
            "font-size": 12.5,
            "font-weight": 700,
            fill: n.is_current ? "#8b2c20" : "#2a1e14",
          },
          n.name
        )
      );

      if (n.tier_changed && n.previous_mapped_tier) {
        const tierTxt = svgEl("text", {
          x: 0,
          y: 13,
          "text-anchor": "middle",
          "font-size": 9.8,
          fill: "#5a4431",
        });
        const oldSpan = svgEl(
          "tspan",
          { "text-decoration": "line-through", fill: "#992828" },
          n.previous_mapped_tier
        );
        const arrSpan = svgEl(
          "tspan",
          { "font-weight": 700, fill: "#2f5e1e" },
          ` -> ${n.mapped_tier}`
        );
        tierTxt.appendChild(oldSpan);
        tierTxt.appendChild(arrSpan);
        labelGrp.appendChild(tierTxt);
      } else {
        labelGrp.appendChild(
          svgEl(
            "text",
            {
              x: 0,
              y: 12.5,
              "text-anchor": "middle",
              "font-size": 9.5,
              "font-style": "italic",
              fill: "#5a4431",
            },
            n.mapped_tier
          )
        );
      }

      if (app.showStalePrices && n.stale_grain_price !== null) {
        const pLine = `G:${n.stale_grain_price}g I:${n.stale_iron_price ?? "?"}g (${n.stale_age}d)`;
        labelGrp.appendChild(
          svgEl(
            "text",
            {
              x: 0,
              y: 23.5,
              "text-anchor": "middle",
              "font-size": 9,
              fill: "#4a331f",
            },
            pLine
          )
        );
      }
      gLabels.appendChild(labelGrp);
    }

    // 5. Caravan Sprite (either parked by current city or animating along active road)
    const tr = mapData.travel;
    if (tr && roadGeometries[tr.road_id]) {
      const geom = roadGeometries[tr.road_id];
      const pStart =
        tr.from_city_id === geom.rd.city_a ? geom.a : geom.b;
      const pEnd =
        tr.from_city_id === geom.rd.city_a ? geom.b : geom.a;
      const targetT = Math.min(1, Math.max(0, Number(tr.pct || 0)));
      const facing = pEnd.sx < pStart.sx ? -1 : 1;

      const wagonGrp = svgEl("g", { id: "caravan-sprite" });
      wagonGrp.appendChild(
        svgEl("use", { href: "#icon-caravan", x: -28, y: -20, width: 56, height: 36 })
      );
      gCaravan.appendChild(wagonGrp);

      if (app.caravanAnim.rafId) {
        cancelAnimationFrame(app.caravanAnim.rafId);
      }
      const startT =
        app.caravanAnim.roadId === tr.road_id ? app.caravanAnim.t : targetT;
      app.caravanAnim.roadId = tr.road_id;
      const t0 = performance.now();
      const dur = 340;

      const stepAnim = (now) => {
        const alpha = Math.min(1, (now - t0) / dur);
        const curT = startT + (targetT - startT) * alpha;
        app.caravanAnim.t = curT;
        const pt = quadPoint(pStart, geom.ctrl, pEnd, curT);
        wagonGrp.setAttribute(
          "transform",
          `translate(${pt.sx}, ${pt.sy - 8}) scale(${facing}, 1)`
        );
        if (alpha < 1) {
          app.caravanAnim.rafId = requestAnimationFrame(stepAnim);
        }
      };
      requestAnimationFrame(stepAnim);
    } else if (state.current_city && nodeCoords[state.current_city.city_id]) {
      const cp = nodeCoords[state.current_city.city_id];
      const wagonGrp = svgEl("g", {
        transform: `translate(${cp.sx + 26}, ${cp.sy - 16})`,
      });
      wagonGrp.appendChild(
        svgEl("use", { href: "#icon-caravan", x: -24, y: -16, width: 48, height: 30 })
      );
      gCaravan.appendChild(wagonGrp);
      app.caravanAnim.roadId = null;
      app.caravanAnim.t = 0;
    }

    updateViewportTransform();
  }

  // ------------------------------------------------------------------
  // Map Inspector & Active Travel Bar
  // ------------------------------------------------------------------
  function renderInspector(state) {
    const box = document.getElementById("map-inspector");
    if (!box) return;
    if (!app.selectedNodeId) {
      box.classList.add("hidden");
      return;
    }

    const node = (state.map.nodes || []).find((n) => n.city_id === app.selectedNodeId);
    if (!node) {
      box.classList.add("hidden");
      return;
    }

    const ledgerRow = (state.known_ledger || []).find((r) => r.city_id === node.city_id);
    const curr = state.current_city;
    const adjRoad =
      curr && curr.city_id !== node.city_id
        ? (curr.neighbors || []).find((nb) => nb.city_id === node.city_id)
        : null;

    let pricesHtml = `<div class="muted">No market prices recorded in ledger yet.</div>`;
    if (ledgerRow && ledgerRow.prices) {
      const items = Object.entries(ledgerRow.prices)
        .map(([k, v]) => `<span><strong>${esc(k)}:</strong> ${Number(v).toFixed(1)}g</span>`)
        .join(" &middot; ");
      pricesHtml = `
        <div class="muted">Belief Age: ${ledgerRow.staleness_days}d (${esc(ledgerRow.source)})</div>
        <div style="margin-top:4px; line-height:1.4;">${items}</div>
      `;
    }

    let routeHtml = "";
    if (adjRoad && !state.meta.is_traveling) {
      const locked = state.player.departure_locked;
      routeHtml = `
        <div style="margin-top:8px; padding-top:7px; border-top:1px dashed #9d7743;">
          <div><strong>Road:</strong> ${esc(adjRoad.road_name)}</div>
          <div class="muted">Dist: ${adjRoad.distance_days}d &middot; ${esc(adjRoad.terrain)} &middot; Danger ${adjRoad.danger_level}</div>
          <div class="muted">Crossing: ${esc(adjRoad.crossing)} (${esc(adjRoad.bridge_status)})</div>
          ${
            adjRoad.is_foreign_border_road
              ? `<div class="badge-warn" style="margin-top:4px;">Crosses Sovereign Frontier (Papers Inspected)</div>`
              : ""
          }
          <div style="margin-top:6px;">
            <label for="inspector-pace" class="muted">Caravan Pace:</label>
            <select id="inspector-pace" style="width:100%; margin:3px 0 6px 0;">
              <option value="Steady Pace">Steady Pace (1.0x speed)</option>
              <option value="Forced March">Forced March (+35% speed, extra fatigue)</option>
              <option value="Cautious Crawl">Cautious Crawl (-25% speed, safer)</option>
            </select>
            <button id="btn-depart-selected" class="ink-btn primary" style="width:100%;" ${
              locked ? "disabled" : ""
            }>
              ${locked ? "Departure Locked (Gear in Yard)" : `Depart for ${esc(node.name)}`}
            </button>
          </div>
        </div>
      `;
    }

    box.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <strong>${esc(node.name)}</strong>
        <button id="btn-close-inspector" class="ink-btn" style="padding:1px 6px; font-size:11px;">x</button>
      </div>
      <div class="muted">${esc(node.mapped_tier)} &middot; ${esc(node.region_name || node.realm_name || "Heartland")}</div>
      ${
        node.facility_type && node.facility_type !== "None"
          ? `<div style="margin-top:3px;"><span class="badge-good">Facility: ${esc(node.facility_type)}</span></div>`
          : ""
      }
      <div style="margin-top:6px;">${pricesHtml}</div>
      ${routeHtml}
    `;
    box.classList.remove("hidden");

    const closeBtn = document.getElementById("btn-close-inspector");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => {
        app.selectedNodeId = null;
        box.classList.add("hidden");
        renderMap(app.state);
      });
    }
    const depBtn = document.getElementById("btn-depart-selected");
    if (depBtn) {
      depBtn.addEventListener("click", () => {
        const paceSel = document.getElementById("inspector-pace");
        sendAction("depart_road", {
          target_city_id: node.city_id,
          pace: paceSel ? paceSel.value : "Steady Pace",
        });
      });
    }
  }

  function renderTravelBar(state) {
    const bar = document.getElementById("travel-bar");
    const tr = state.map && state.map.travel;
    if (!bar) return;
    if (!tr) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.remove("hidden");
    document.getElementById("travel-route-title").textContent = `${tr.road_name} -> ${tr.to_city_name}`;
    document.getElementById("travel-route-meta").textContent =
      `${tr.terrain} | ${tr.weather} | ${tr.pace} | Crossing: ${tr.crossing} (${tr.bridge_status})`;
    document.getElementById("travel-progress-fill").style.width = `${Math.round(tr.pct * 100)}%`;
    document.getElementById("travel-progress-text").textContent = `${tr.progress_days.toFixed(1)} / ${tr.distance_days.toFixed(1)}d`;

    const autoBtn = document.getElementById("btn-auto-march");
    if (autoBtn) {
      autoBtn.textContent = app.autoMarchTimer ? "Pause March" : "Auto-March";
    }
  }

  function stopAutoMarch() {
    if (app.autoMarchTimer) {
      clearInterval(app.autoMarchTimer);
      app.autoMarchTimer = null;
      const autoBtn = document.getElementById("btn-auto-march");
      if (autoBtn) autoBtn.textContent = "Auto-March";
    }
  }

  function toggleAutoMarch() {
    if (app.autoMarchTimer) {
      stopAutoMarch();
      return;
    }
    const autoBtn = document.getElementById("btn-auto-march");
    if (autoBtn) autoBtn.textContent = "Pause March";
    app.autoMarchTimer = setInterval(() => {
      if (!app.state || !app.state.meta.is_traveling || app.state.modal) {
        stopAutoMarch();
        return;
      }
      if (!app.busy) {
        sendAction("travel_step_day", {});
      }
    }, 460);
  }

  // ------------------------------------------------------------------
  // Right 40%: Status Banner, Work Queue, Party, Venues & Chronicle
  // ------------------------------------------------------------------
  function renderStatusBanner(state) {
    const el = document.getElementById("status-banner");
    const p = state.player;
    const c = state.current_city;
    const da = p.draft_animal || {};

    const locTitle = c
      ? `${esc(c.name)} <span class="tier-badge">${esc(c.tier)}</span>`
      : `On the Road <span class="tier-badge">Transit</span>`;

    const wellFedTag = da.is_well_fed
      ? `<span class="badge-good">Well-Fed +10%</span>`
      : "";
    const shoeWarn = da.thrown_shoe ? `<span class="badge-bad">THROWN SHOE!</span>` : "";

    el.innerHTML = `
      <div class="status-top-row">
        <div class="city-heading">Day ${state.meta.day} &mdash; ${locTitle}</div>
        <div class="muted">${c ? esc(c.biome) + " &middot; " + esc(c.realm_name) : esc(p.weather)}</div>
      </div>
      <div class="metrics-grid">
        <div class="metric-pill">
          <span class="muted" style="display:flex; align-items:center; gap:4px;">
            <svg width="14" height="14"><use href="#icon-money-bag" /></svg>
            Purse / Vault
          </span>
          <strong>${p.gold.toFixed(1)}g <span class="muted">/ ${p.vault_total.toFixed(0)}g</span></strong>
        </div>
        <div class="metric-pill">
          <span class="muted">Wagon &amp; Load</span>
          <strong>${p.wagon_condition.toFixed(0)}% <span class="muted">(${p.cargo_weight.toFixed(1)}/${p.wagon_capacity.toFixed(0)}st)</span></strong>
        </div>
        <div class="metric-pill">
          <span class="muted">Retinue Burn</span>
          <strong>${p.daily_total_overhead.toFixed(1)}g/d <span class="muted">(${p.mercenaries.length})</span></strong>
        </div>
        <div class="metric-pill">
          <span class="muted">${p.debt > 0 ? "Guild Debt" : "Net Worth Est."}</span>
          <strong class="${p.debt > 0 ? "badge-bad" : ""}">${p.debt > 0 ? p.debt.toFixed(1) + "g" : p.net_worth_est.toFixed(0) + "g"}</strong>
        </div>
      </div>
      <div class="draft-strip">
        <span style="display:flex; align-items:center; gap:5px;">
          <svg width="18" height="18"><use href="#icon-horse-mini" /></svg>
          <strong>${esc(da.name)}</strong> (${esc(da.animal_type)})
        </span>
        <span>Stam: <strong>${Math.round(da.stamina || 0)}%</strong> &middot; Shoes: <strong>${Math.round(da.shoe_condition || 0)}%</strong> &middot; ${esc(da.health_status)} ${wellFedTag} ${shoeWarn}</span>
      </div>
    `;
  }

  function renderWorkQueue(state) {
    const strip = document.getElementById("work-queue-strip");
    const wo = state.player.work_orders || {};
    const chips = [];
    if (wo.wagon) {
      chips.push(`<span class="order-chip">Wagon: ${esc(wo.wagon.description)} (${wo.wagon.days_left}d)</span>`);
    }
    if (wo.livery) {
      chips.push(`<span class="order-chip">Livery: ${esc(wo.livery.description)} (${wo.livery.days_left}d)</span>`);
    }
    if (wo.mill) {
      chips.push(`<span class="order-chip">Mill: ${esc(wo.mill.description)} (${wo.mill.days_left}d)</span>`);
    }
    for (const sc of wo.scouts || []) {
      if (sc.status === "EN_ROUTE") {
        chips.push(`<span class="order-chip">Scout -> ${esc(sc.target_name)} (${sc.days_left}d)</span>`);
      }
    }
    if (!chips.length) {
      strip.classList.add("hidden");
      strip.innerHTML = "";
      return;
    }
    strip.classList.remove("hidden");
    const pullBtn = state.player.departure_locked
      ? `<button id="btn-pull-early" class="ink-btn danger" style="margin-left:auto; font-size:11px;">Pull Gear Early</button>`
      : "";
    strip.innerHTML = `<strong>Work Queue:</strong> ${chips.join(" ")} ${pullBtn}`;
    const btn = document.getElementById("btn-pull-early");
    if (btn) {
      btn.addEventListener("click", () => sendAction("pull_gear_early", {}));
    }
  }

  function renderPartyDrawer(state) {
    const badge = document.getElementById("party-summary-badge");
    const container = document.getElementById("party-cards");
    const mercs = state.player.mercenaries || [];
    badge.textContent = `${mercs.length} hired (${state.player.daily_total_overhead.toFixed(1)}g/d)`;

    if (!mercs.length) {
      container.innerHTML = `<div class="muted" style="padding:4px;">No hired swords in caravan. Visit the Barracks to recruit guards or specialists.</div>`;
      return;
    }

    container.innerHTML = mercs
      .map(
        (m) => `
      <div class="merc-card">
        <svg width="38" height="38" style="flex-shrink:0;"><use href="#portrait-merc-${m.portrait_variant % 4}" /></svg>
        <div style="min-width:0;">
          <strong>${esc(m.name)}</strong>
          <div class="muted">${esc(m.skill_title)} &middot; ${m.daily_wage.toFixed(1)}g/d &middot; Morale ${m.morale}%</div>
          <div style="font-size:10.5px; color:#3d4d25;">
            ${m.discovered_traits.length ? esc(m.discovered_traits.join(", ")) : "Traits unvetted"}
            ${m.hidden_trait_count > 0 ? `<span class="muted">(+${m.hidden_trait_count} hidden)</span>` : ""}
          </div>
        </div>
      </div>`
      )
      .join("");
  }

  function renderRightPanel(state) {
    renderStatusBanner(state);
    renderWorkQueue(state);
    renderPartyDrawer(state);

    const tabsEl = document.getElementById("venue-tabs");
    const overlay = document.getElementById("travel-lock-overlay");
    const contentEl = document.getElementById("venue-content");

    if (state.meta.is_traveling || !state.current_city) {
      overlay.classList.remove("hidden");
      tabsEl.innerHTML = `<span class="muted">Caravan in Transit — Venues Locked</span>`;
      contentEl.innerHTML = "";
    } else {
      overlay.classList.add("hidden");
      const v = state.venues || {};
      const tabs = [
        { id: "market", label: "Market" },
      ];
      if (v.town_fever) {
        tabs.push({ id: "town_fever", label: "Speculators Alley!", cls: "fever-glow" });
      }
      tabs.push(
        { id: "tavern", label: "Tavern" },
        { id: "barracks", label: "Barracks" },
        { id: "guilds", label: "Guilds" },
        { id: "stable", label: "Stable & Yard" },
        { id: "layover", label: "Kill Time" }
      );
      if (v.border_gate) {
        tabs.push({ id: "border_gate", label: "Border Gate" });
      }
      tabs.push({ id: "ledger", label: "Price Ledger" });

      if (!tabs.some((t) => t.id === app.activeVenue)) {
        app.activeVenue = v.town_fever ? "town_fever" : "market";
      }

      tabsEl.innerHTML = tabs
        .map(
          (t) =>
            `<button class="venue-tab ${t.cls || ""} ${
              app.activeVenue === t.id ? "active" : ""
            }" data-venue="${t.id}">${esc(t.label)}</button>`
        )
        .join("");

      tabsEl.querySelectorAll(".venue-tab").forEach((btn) => {
        btn.addEventListener("click", () => {
          app.activeVenue = btn.getAttribute("data-venue");
          renderRightPanel(app.state);
        });
      });

      renderActiveVenue(state, contentEl);
    }

    // Journey marginalia
    const jEl = document.getElementById("journey-list");
    const logs = state.journey_log || [];
    jEl.innerHTML = logs.length
      ? logs
          .map(
            (e) =>
              `<div class="journey-entry"><strong>D${e.day}:</strong> ${esc(e.summary)}</div>`
          )
          .join("")
      : `<div class="muted">No chronicle entries yet.</div>`;
  }

  function renderActiveVenue(state, container) {
    const v = state.venues || {};
    if (v.is_ruin && ["market", "tavern", "barracks", "guilds", "stable"].includes(app.activeVenue)) {
      container.innerHTML = `
        <div class="parchment-card">
          <h4>Abandoned Ruin — ${esc(state.current_city.name)}</h4>
          <p>Collapsed masonry and overgrown market stalls stand silent. Only travel departures and historical ledger inspection remain here.</p>
          ${renderQuickDepartureCard(state)}
        </div>
      `;
      bindQuickDeparture(state);
      return;
    }

    switch (app.activeVenue) {
      case "market":
        renderMarketVenue(state, container);
        break;
      case "town_fever":
        renderTownFeverVenue(state, container);
        break;
      case "tavern":
        renderTavernVenue(state, container);
        break;
      case "barracks":
        renderBarracksVenue(state, container);
        break;
      case "guilds":
        renderGuildsVenue(state, container);
        break;
      case "stable":
        renderStableVenue(state, container);
        break;
      case "layover":
        renderLayoverVenue(state, container);
        break;
      case "border_gate":
        renderBorderGateVenue(state, container);
        break;
      case "ledger":
        renderStaleLedgerVenue(state, container);
        break;
    }
  }

  function renderQuickDepartureCard(state) {
    const nbs = (state.current_city && state.current_city.neighbors) || [];
    if (!nbs.length) return "";
    const locked = state.player.departure_locked;
    return `
      <div class="parchment-card">
        <h4>Highways From ${esc(state.current_city.name)}</h4>
        <div class="muted" style="margin-bottom:6px;">
          ${locked ? `<span class="badge-bad">Departure Locked: ${esc(state.player.departure_lock_reasons.join("; "))}</span>` : "Select a destination directly or click any city stamp on the map."}
        </div>
        <div style="display:flex; flex-direction:column; gap:5px;">
          ${nbs
            .map(
              (nb) => `
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; border-bottom:1px dotted #c9ae78; padding-bottom:4px;">
              <div>
                <strong>${esc(nb.name)}</strong> <span class="muted">(${nb.distance_days}d &middot; ${esc(nb.terrain)})</span>
              </div>
              <button class="ink-btn primary quick-dep-btn" data-target="${esc(nb.city_id)}" ${locked ? "disabled" : ""}>Depart</button>
            </div>`
            )
            .join("")}
        </div>
      </div>
    `;
  }

  function bindQuickDeparture(state) {
    document.querySelectorAll(".quick-dep-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        sendAction("depart_road", {
          target_city_id: btn.getAttribute("data-target"),
          pace: "Steady Pace",
        });
      });
    });
  }

  // --- Venue: Marketplace (with interactive Buy/Sell sliders) ---
  function renderMarketVenue(state, container) {
    const m = state.venues.market;
    const rowsHtml = (m.rows || [])
      .map((r, idx) => {
        const trend =
          r.ratio_vs_base >= 1.35
            ? `<span class="badge-bad">High (${r.ratio_vs_base}x)</span>`
            : r.ratio_vs_base <= 0.8
            ? `<span class="badge-good">Cheap (${r.ratio_vs_base}x)</span>`
            : `<span class="muted">${r.ratio_vs_base}x</span>`;
        const canBuy = r.max_buy_qty >= 1;
        const canSell = r.player_qty >= 1 && !m.is_bonded_locked;
        const sliderMax = Math.max(1, r.max_buy_qty, Math.floor(r.player_qty));
        const initQty = canBuy ? Math.min(5, r.max_buy_qty) : Math.min(5, Math.floor(r.player_qty)) || 1;
        return `
          <div class="market-row">
            <div>
              <strong>${esc(r.commodity)}</strong><br/>
              <span class="muted">${r.unit_weight}st/u &middot; Stock ${Math.floor(r.stock)}</span>
            </div>
            <div>
              <strong>${r.spot_price.toFixed(1)}g</strong><br/>${trend}
            </div>
            <div>
              Carry: <strong>${r.player_qty.toFixed(0)}</strong>
            </div>
            <div class="slider-row">
              <input type="range" class="mkt-slider" id="mkt-s-${idx}" min="1" max="${sliderMax}" value="${initQty}" style="width:72px;" />
              <input type="number" class="mkt-qty" id="mkt-q-${idx}" min="1" max="${sliderMax}" value="${initQty}" style="width:46px;" />
              <button class="ink-btn green mkt-buy" data-comm="${esc(r.commodity)}" data-idx="${idx}" ${canBuy ? "" : "disabled"}>Buy</button>
              <button class="ink-btn primary mkt-sell" data-comm="${esc(r.commodity)}" data-idx="${idx}" ${canSell ? "" : "disabled"}>Sell</button>
            </div>
          </div>
        `;
      })
      .join("");

    container.innerHTML = `
      ${
        m.is_bonded_locked
          ? `<div class="parchment-card" style="border-color:#992828; background:#fae6dc;">
               <h4>Bonded Transit Seals Affixed</h4>
               <p>Municipal market selling is locked unless you pay the remaining 80% gate duty (${m.bonded_remaining_duty.toFixed(1)}g).</p>
               <button id="btn-unseal-bonded" class="ink-btn primary">Unseal Cargo (${m.bonded_remaining_duty.toFixed(1)}g)</button>
             </div>`
          : ""
      }
      ${
        m.is_outpost_barter
          ? `<div class="parchment-card"><h4>Frontier Outpost Barter Yard</h4><div class="muted">Low local coin liquidity: large cargo sales settle partly in extraction barter goods.</div></div>`
          : ""
      }
      <div class="parchment-card">
        <h4>Municipal Exchange Board &mdash; ${esc(state.current_city.name)}</h4>
        <div class="muted" style="margin-bottom:6px;">Wagon Load: ${state.player.cargo_weight.toFixed(1)} / ${state.player.wagon_capacity.toFixed(1)} stone &middot; Purse: ${state.player.gold.toFixed(1)}g</div>
        ${rowsHtml}
      </div>
      ${renderQuickDepartureCard(state)}
    `;

    (m.rows || []).forEach((_, idx) => {
      const s = document.getElementById(`mkt-s-${idx}`);
      const q = document.getElementById(`mkt-q-${idx}`);
      if (s && q) {
        s.addEventListener("input", () => { q.value = s.value; });
        q.addEventListener("input", () => { s.value = q.value; });
      }
    });

    container.querySelectorAll(".mkt-buy").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = btn.getAttribute("data-idx");
        const qty = Number(document.getElementById(`mkt-q-${idx}`).value || 1);
        sendAction("market_buy", { commodity: btn.getAttribute("data-comm"), quantity: qty });
      });
    });

    container.querySelectorAll(".mkt-sell").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = btn.getAttribute("data-idx");
        const qty = Number(document.getElementById(`mkt-q-${idx}`).value || 1);
        sendAction("market_sell", { commodity: btn.getAttribute("data-comm"), quantity: qty });
      });
    });

    const unseal = document.getElementById("btn-unseal-bonded");
    if (unseal) {
      unseal.addEventListener("click", () => sendAction("unseal_bonded_cargo", {}));
    }
    bindQuickDeparture(state);
  }

  // --- Venue: Stylized "Speculators Alley" Generic Town Fever ---
  function renderTownFeverVenue(state, container) {
    const f = state.venues.town_fever;
    if (!f) {
      container.innerHTML = `<div class="parchment-card">No speculative fever is stirring in this town today.</div>`;
      return;
    }

    const gPct = Math.min(100, Math.max(0, Math.round((f.gauge.value / f.gauge.max) * 100)));

    const actionsHtml = (f.actions || [])
      .map((a, idx) => {
        const inputCtrl = a.requires_amount_input
          ? `<div class="slider-row" style="margin-top:5px;">
               <input type="range" id="fv-s-${idx}" min="${a.min_amount}" max="${a.max_amount}" value="${Math.min(a.max_amount, Math.max(a.min_amount, a.amount_unit === "gold" ? 20 : 1))}" />
               <input type="number" id="fv-n-${idx}" min="${a.min_amount}" max="${a.max_amount}" value="${Math.min(a.max_amount, Math.max(a.min_amount, a.amount_unit === "gold" ? 20 : 1))}" style="width:65px;" />
               <span class="muted">${esc(a.amount_unit)}</span>
             </div>`
          : "";
        return `
          <div class="parchment-card">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
              <div>
                <strong>${esc(a.label)}</strong>
                <div class="muted">${esc(a.description)}</div>
                ${!a.enabled && a.disabled_reason ? `<div class="badge-bad">${esc(a.disabled_reason)}</div>` : ""}
              </div>
              <button class="ink-btn primary fv-exec" data-idx="${idx}" data-aid="${esc(a.action_id)}" ${a.enabled ? "" : "disabled"}>
                ${a.advances_day ? "Act (1 Day)" : "Execute"}
              </button>
            </div>
            ${inputCtrl}
          </div>
        `;
      })
      .join("");

    container.innerHTML = `
      <div class="illuminated-card speculators-banner">
        <svg width="46" height="46" style="flex-shrink:0;"><use href="#icon-pyrite-fever" /></svg>
        <div style="flex:1;">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <strong style="font-size:15px;">${esc(f.title)}</strong>
            <span class="tier-badge">${f.days_left}d Left</span>
          </div>
          <div style="font-size:11.5px; font-style:italic;">${esc(f.subtitle)}</div>
          <div style="margin-top:5px; font-size:11px; display:flex; justify-content:space-between;">
            <span><svg width="13" height="13" style="vertical-align:middle;"><use href="#icon-coin-stack" /></svg> ${esc(f.gauge.label)}</span>
            <strong>${f.gauge.value.toFixed(0)} / ${f.gauge.max}</strong>
          </div>
          <div class="fever-gauge-track">
            <div class="fever-gauge-fill" style="width:${gPct}%;"></div>
          </div>
        </div>
      </div>

      <div class="parchment-card">
        <h4>Crowd &amp; Broker Reports</h4>
        ${(f.status_lines || []).map((l) => `<div>&bull; ${esc(l)}</div>`).join("")}
        ${
          f.position_lines && f.position_lines.length
            ? `<h4 style="margin-top:8px;">Your Local Chits &amp; Holdings</h4>` +
              f.position_lines.map((l) => `<div class="badge-good">&bull; ${esc(l)}</div>`).join("")
            : ""
        }
        ${
          f.clues && f.clues.length
            ? `<h4 style="margin-top:8px;">Intelligence Uncovered</h4>` +
              f.clues.map((l) => `<div>&diams; ${esc(l)}</div>`).join("")
            : ""
        }
      </div>
      ${actionsHtml}
    `;

    (f.actions || []).forEach((a, idx) => {
      if (a.requires_amount_input) {
        const s = document.getElementById(`fv-s-${idx}`);
        const n = document.getElementById(`fv-n-${idx}`);
        if (s && n) {
          s.addEventListener("input", () => { n.value = s.value; });
          n.addEventListener("input", () => { s.value = n.value; });
        }
      }
    });

    container.querySelectorAll(".fv-exec").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = btn.getAttribute("data-idx");
        const aid = btn.getAttribute("data-aid");
        const n = document.getElementById(`fv-n-${idx}`);
        const amount = n ? Number(n.value || 1) : 1.0;
        sendAction("fever_action", { action_id: aid, amount });
      });
    });
  }

  // --- Venue: Tavern ---
  function renderTavernVenue(state, container) {
    const t = state.venues.tavern;
    const leadsHtml = (t.leads || []).length
      ? t.leads
          .map(
            (l) => `
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; padding:5px 0; border-bottom:1px dotted #c9ae78;">
            <div>
              <strong>${esc(l.rumored_name)}</strong> (${esc(l.target_biome)} &middot; ${esc(l.direction)})<br/>
              <span class="muted">${esc(l.description)}</span>
            </div>
            <button class="ink-btn primary dispatch-scout-btn" data-lead="${esc(l.lead_id)}">Scout (${l.scout_cost}g)</button>
          </div>`
          )
          .join("")
      : `<div class="muted">No uncharted frontier leads currently whispered around ${esc(state.current_city.name)}.</div>`;

    const rivalsHtml = (t.rivals_here || []).length
      ? t.rivals_here
          .map(
            (rv) => `
          <div class="parchment-card" style="background:#f9efcf;">
            <div style="display:flex; justify-content:space-between; align-items:center;">
              <strong>${esc(rv.captain_name)} &mdash; ${esc(rv.company_name)}</strong>
              <span class="tier-badge">${esc(rv.standing_label)} (${rv.relation >= 0 ? "+" : ""}${rv.relation})</span>
            </div>
            <div class="muted">${esc(rv.archetype)} &middot; ${rv.wagon_count} Wagon(s) &middot; Net Worth ~${rv.net_worth.toFixed(0)}g</div>
            <div style="font-size:11.5px; font-style:italic; margin:4px 0;">${esc(rv.past_history)}</div>
            <div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:5px;">
              <button class="ink-btn rival-chat-btn" data-cid="${esc(rv.caravan_id)}">
                ${rv.status === "BANKRUPT" ? "Buy Spiced Wine (10g)" : "Share Tankards & Gossip (5g)"}
              </button>
              ${(rv.cargo_offers || [])
                .map(
                  (co) =>
                    `<button class="ink-btn green rival-buy-btn" data-cid="${esc(rv.caravan_id)}" data-comm="${esc(co.commodity)}">Buy 1 ${esc(co.commodity)} (${co.ask_price}g)</button>`
                )
                .join("")}
            </div>
          </div>`
          )
          .join("")
      : `<div class="muted">No rival merchant captains are drinking in town today.</div>`;

    container.innerHTML = `
      <div class="parchment-card">
        <h4>The Boar &amp; Beaker &mdash; Inquiries</h4>
        <div style="display:flex; flex-wrap:wrap; gap:6px;">
          <button id="btn-tavern-gossip" class="ink-btn primary">Buy Round for Teamsters (${t.gossip_cost}g)</button>
          <button id="btn-tavern-f1" class="ink-btn">Tier 1 Inquiry (${t.forensic_t1_cost}g)</button>
          <button id="btn-tavern-f2" class="ink-btn">Tier 2 Forensics (${t.forensic_t2_cost}g)</button>
        </div>
        <div id="forensic-results" style="margin-top:6px;"></div>
      </div>

      <div class="parchment-card">
        <h4>Frontier Outrider Trails</h4>
        ${leadsHtml}
      </div>

      <div class="parchment-card">
        <h4>Rival Captains in Town</h4>
        ${rivalsHtml}
      </div>
    `;

    document.getElementById("btn-tavern-gossip").addEventListener("click", () => sendAction("tavern_gossip", {}));
    document.getElementById("btn-tavern-f1").addEventListener("click", async () => {
      const res = await sendAction("tavern_forensics", { tier: 1 });
      const box = document.getElementById("forensic-results");
      if (box && res && res.extra && res.extra.events && res.extra.events.length) {
        box.innerHTML = res.extra.events.map((e) => `<div class="muted">&bull; ${esc(e)}</div>`).join("");
      }
    });
    document.getElementById("btn-tavern-f2").addEventListener("click", async () => {
      const res = await sendAction("tavern_forensics", { tier: 2 });
      const box = document.getElementById("forensic-results");
      if (box && res && res.extra && res.extra.events && res.extra.events.length) {
        box.innerHTML = res.extra.events.map((e) => `<div class="muted">&bull; ${esc(e)}</div>`).join("");
      }
    });
    container.querySelectorAll(".dispatch-scout-btn").forEach((b) => {
      b.addEventListener("click", () => sendAction("dispatch_scout", { lead_id: b.getAttribute("data-lead") }));
    });
    container.querySelectorAll(".rival-chat-btn").forEach((b) => {
      b.addEventListener("click", () => sendAction("rival_tavern_chat", { caravan_id: b.getAttribute("data-cid") }));
    });
    container.querySelectorAll(".rival-buy-btn").forEach((b) => {
      b.addEventListener("click", () =>
        sendAction("rival_tavern_buy", {
          caravan_id: b.getAttribute("data-cid"),
          commodity: b.getAttribute("data-comm"),
          quantity: 1,
        })
      );
    });
  }

  // --- Venue: Barracks ---
  function renderBarracksVenue(state, container) {
    const b = state.venues.barracks;
    const mercs = state.player.mercenaries || [];

    const hiredHtml = mercs.length
      ? mercs
          .map(
            (m) => `
          <div style="display:flex; justify-content:space-between; align-items:center; padding:5px 0; border-bottom:1px dotted #c9ae78;">
            <div style="display:flex; gap:8px; align-items:center;">
              <svg width="34" height="34"><use href="#portrait-merc-${m.portrait_variant % 4}" /></svg>
              <div>
                <strong>${esc(m.name)}</strong> (${esc(m.skill_title)})<br/>
                <span class="muted">${m.daily_wage.toFixed(1)}g/d &middot; Morale ${m.morale}% &middot; ${
                  m.discovered_traits.length ? esc(m.discovered_traits.join(", ")) : "No traits discovered"
                }</span>
              </div>
            </div>
            <button class="ink-btn danger dismiss-merc-btn" data-idx="${m.index}">Dismiss</button>
          </div>`
          )
          .join("")
      : `<div class="muted">No retainers currently under contract.</div>`;

    const recsHtml = (b.recruits || []).length
      ? b.recruits
          .map(
            (r) => `
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; padding:6px 0; border-bottom:1px dotted #c9ae78;">
            <div style="display:flex; gap:8px; align-items:center;">
              <svg width="36" height="36"><use href="#portrait-merc-${r.portrait_variant % 4}" /></svg>
              <div>
                <strong>${esc(r.name)}</strong> (${esc(r.skill_title)} &middot; ${r.daily_wage.toFixed(1)}g/d)<br/>
                <span class="muted">"${esc(r.first_impression)}"</span><br/>
                <span style="font-size:11px; color:#3d4d25;">Known Traits: ${
                  r.discovered_traits.length ? esc(r.discovered_traits.join(", ")) : "???"
                } ${r.hidden_trait_count > 0 ? `(+${r.hidden_trait_count} hidden)` : ""}</span>
              </div>
            </div>
            <div style="display:flex; flex-direction:column; gap:4px;">
              <button class="ink-btn vet-rec-btn" data-idx="${r.index}" ${r.hidden_trait_count === 0 ? "disabled" : ""}>Vet (5g)</button>
              <button class="ink-btn green hire-rec-btn" data-idx="${r.index}">Hire</button>
            </div>
          </div>`
          )
          .join("")
      : `<div class="muted">No available recruits in ${esc(state.current_city.name)} right now.</div>`;

    container.innerHTML = `
      <div class="parchment-card">
        <h4>Your Hired Retinue</h4>
        ${hiredHtml}
      </div>
      <div class="parchment-card">
        <h4>Local Guildhall Recruits</h4>
        ${recsHtml}
      </div>
    `;

    container.querySelectorAll(".dismiss-merc-btn").forEach((btn) => {
      btn.addEventListener("click", () => sendAction("dismiss_mercenary", { index: Number(btn.getAttribute("data-idx")) }));
    });
    container.querySelectorAll(".vet-rec-btn").forEach((btn) => {
      btn.addEventListener("click", () => sendAction("vet_recruit", { index: Number(btn.getAttribute("data-idx")) }));
    });
    container.querySelectorAll(".hire-rec-btn").forEach((btn) => {
      btn.addEventListener("click", () => sendAction("hire_recruit", { index: Number(btn.getAttribute("data-idx")) }));
    });
  }

  // --- Venue: Counting House / Guilds ---
  function renderGuildsVenue(state, container) {
    const ch = state.venues.counting_house;

    const guildsHtml = (ch.guilds || [])
      .map(
        (g) => `
      <div class="parchment-card">
        <h4>${esc(g.name)} (${esc(g.ethos)})</h4>
        <div class="muted">"${esc(g.motto)}"</div>
        <div style="margin:5px 0;">
          Standing: <strong>${esc(g.standing_name)}</strong> &middot;
          Vault: <strong>${g.vault_balance.toFixed(1)}g</strong> &middot;
          Credit Limit: <strong>${g.borrowing_limit.toFixed(0)}g</strong> (${g.interest_rate_pct}%)
        </div>
        <div class="slider-row" style="margin:6px 0;">
          <input type="number" id="g-amt-${esc(g.guild_id)}" value="50" min="1" style="width:70px;" />
          <button class="ink-btn green g-dep" data-gid="${esc(g.guild_id)}">Deposit</button>
          <button class="ink-btn g-wdr" data-gid="${esc(g.guild_id)}">Withdraw</button>
          ${
            g.standing === 0
              ? `<button class="ink-btn primary g-join" data-gid="${esc(g.guild_id)}">Petition Membership (50g)</button>`
              : `<button class="ink-btn primary g-loan" data-gid="${esc(g.guild_id)}" ${state.player.active_loan ? "disabled" : ""}>Borrow</button>`
          }
          ${
            state.player.active_loan && state.player.active_loan.guild_id === g.guild_id
              ? `<button class="ink-btn danger g-repay" data-gid="${esc(g.guild_id)}">Repay (${state.player.active_loan.total_due.toFixed(1)}g)</button>`
              : ""
          }
        </div>
        <div style="display:flex; gap:6px; flex-wrap:wrap;">
          <button class="ink-btn g-courier" data-gid="${esc(g.guild_id)}">Courier Board (${g.courier_fee === 0 ? "Free" : g.courier_fee + "g"})</button>
          ${
            !g.has_surety_letter && g.standing >= 1
              ? `<button class="ink-btn g-surety" data-gid="${esc(g.guild_id)}">Obtain Surety Letter</button>`
              : g.has_surety_letter
              ? `<span class="badge-good">Surety Letter Held</span>`
              : ""
          }
        </div>
        ${(g.fulfillable_contracts || [])
          .map(
            (fc) => `<div style="margin-top:6px;"><button class="ink-btn green g-con-done" data-gid="${esc(g.guild_id)}" data-cid="${esc(fc.contract_id)}">Fulfill Contract: Deliver ${fc.quantity} ${esc(fc.commodity)} (+${fc.bonus_pct}%)</button></div>`
          )
          .join("")}
        ${(g.available_contracts || [])
          .map(
            (ac) => `
          <div style="margin-top:5px; display:flex; justify-content:space-between; align-items:center; font-size:11.5px;">
            <span>Deliver ${ac.quantity} ${esc(ac.commodity)} -> ${esc(ac.target_city_name)} (${ac.days_left}d, +${ac.bonus_pct}%)</span>
            <button class="ink-btn primary g-con-acc" data-gid="${esc(g.guild_id)}" data-cid="${esc(ac.contract_id)}">Accept</button>
          </div>`
          )
          .join("")}
      </div>`
      )
      .join("");

    const taxHtml = ch.active_tax_here
      ? `<div class="parchment-card">
           <h4>Active Tax-Farm Lease: ${esc(ch.active_tax_here.tax_title)}</h4>
           <div>Collected: <strong>${ch.active_tax_here.total_collected.toFixed(1)}g</strong> | Net P&amp;L: ${ch.active_tax_here.net_profit >= 0 ? "+" : ""}${ch.active_tax_here.net_profit.toFixed(1)}g (${ch.active_tax_here.days_collected}/15d)</div>
         </div>`
      : ch.tax_farm_offer
      ? `<div class="parchment-card">
           <h4>Town Hall Tax-Farming Auction</h4>
           <div><strong>${esc(ch.tax_farm_offer.tax_title)}</strong> (15 Days)</div>
           <div class="muted">Reserve Bid: ${ch.tax_farm_offer.reserve_bid}g | Est. Yield: ~${ch.tax_farm_offer.est_15d_yield}g</div>
           <div class="slider-row" style="margin-top:5px;">
             <input type="number" id="tax-bid-amt" value="${ch.tax_farm_offer.reserve_bid}" min="${ch.tax_farm_offer.reserve_bid}" style="width:80px;" />
             <button id="btn-bid-tax-farm" class="ink-btn primary">Acquire Tax Lease</button>
           </div>
         </div>`
      : "";

    const visasHtml = (ch.visa_offers || []).length
      ? `<div class="parchment-card">
           <h4>Chancery Salvus Conductus Visas (25 Days)</h4>
           ${ch.visa_offers
             .map(
               (vo) => `
             <div style="display:flex; justify-content:space-between; align-items:center; padding:4px 0;">
               <span><strong>${esc(vo.realm_name)}</strong> (${esc(vo.ethos)}) &mdash; ${vo.valid ? `<span class="badge-good">Valid (${vo.days_left}d)</span>` : "No active visa"}</span>
               <button class="ink-btn primary buy-visa-btn" data-rid="${esc(vo.realm_id)}">${vo.valid ? "Renew" : "Purchase"} (${vo.visa_fee}g)</button>
             </div>`
             )
             .join("")}
         </div>`
      : "";

    const bridgesHtml = (ch.destroyed_bridges || []).length
      ? `<div class="parchment-card">
           <h4>Wayside Bridge Reconstruction</h4>
           ${ch.destroyed_bridges
             .map(
               (br) => `
             <div style="display:flex; justify-content:space-between; align-items:center;">
               <span>${esc(br.road_name)} (${esc(br.river_name)})</span>
               <button class="ink-btn primary bridge-fix-btn" data-rid="${esc(br.road_id)}" ${br.can_afford ? "" : "disabled"}>Rebuild (120g + 8 Timber)</button>
             </div>`
             )
             .join("")}
         </div>`
      : "";

    const standingsRows = (ch.standings || [])
      .map(
        (s, i) => `
      <tr style="${s.is_self ? "background:rgba(224,175,73,0.3); font-weight:700;" : ""}">
        <td>#${i + 1}</td>
        <td>${esc(s.name)}</td>
        <td>${s.wagons}W</td>
        <td>${s.net_worth.toFixed(0)}g</td>
        <td>${esc(s.standing)}</td>
      </tr>`
      )
      .join("");

    container.innerHTML = `
      ${guildsHtml || `<div class="parchment-card"><div class="muted">No chartered guild branches operate in ${esc(state.current_city.name)}.</div></div>`}
      ${
        ch.safe_conduct_available
          ? `<div class="parchment-card">
               <h4>Metropolis Safe-Conduct Charter</h4>
               <div class="muted">Halves all municipal gate duties in ${esc(state.current_city.name)} for 30 days.</div>
               <button id="btn-buy-safe-conduct" class="ink-btn primary" style="margin-top:5px;">Buy Charter (150g)</button>
             </div>`
          : ""
      }
      ${taxHtml}
      ${visasHtml}
      ${bridgesHtml}
      <div class="parchment-card">
        <h4>Regional Merchant Standings</h4>
        <table class="ink-table">
          <thead><tr><th>Rank</th><th>Merchant House</th><th>Fleet</th><th>Worth</th><th>Standing</th></tr></thead>
          <tbody>${standingsRows}</tbody>
        </table>
      </div>
    `;

    const bindG = (sel, action) => {
      container.querySelectorAll(sel).forEach((btn) => {
        btn.addEventListener("click", () => {
          const gid = btn.getAttribute("data-gid");
          const inp = document.getElementById(`g-amt-${gid}`);
          sendAction(action, { guild_id: gid, amount: inp ? Number(inp.value || 0) : 0 });
        });
      });
    };
    bindG(".g-dep", "guild_deposit");
    bindG(".g-wdr", "guild_withdraw");
    bindG(".g-loan", "guild_loan_take");
    bindG(".g-repay", "guild_loan_repay");
    bindG(".g-join", "guild_join");
    bindG(".g-courier", "guild_courier_board");
    bindG(".g-surety", "guild_surety_letter");

    container.querySelectorAll(".g-con-acc").forEach((b) =>
      b.addEventListener("click", () =>
        sendAction("guild_contract_accept", { guild_id: b.getAttribute("data-gid"), contract_id: b.getAttribute("data-cid") })
      )
    );
    container.querySelectorAll(".g-con-done").forEach((b) =>
      b.addEventListener("click", () =>
        sendAction("guild_contract_complete", { guild_id: b.getAttribute("data-gid"), contract_id: b.getAttribute("data-cid") })
      )
    );
    const scBtn = document.getElementById("btn-buy-safe-conduct");
    if (scBtn) scBtn.addEventListener("click", () => sendAction("buy_safe_conduct", {}));
    const tfBtn = document.getElementById("btn-bid-tax-farm");
    if (tfBtn) {
      tfBtn.addEventListener("click", () =>
        sendAction("buy_tax_farm", { bid_amount: Number(document.getElementById("tax-bid-amt").value || 0) })
      );
    }
    container.querySelectorAll(".buy-visa-btn").forEach((b) =>
      b.addEventListener("click", () => sendAction("buy_visa", { realm_id: b.getAttribute("data-rid") }))
    );
    container.querySelectorAll(".bridge-fix-btn").forEach((b) =>
      b.addEventListener("click", () => sendAction("fund_bridge_repair", { road_id: b.getAttribute("data-rid") }))
    );
  }

  // --- Venue: Stable, Wheelwright, Farrier, Horse-Fair & Rural Mill (Async Drop-Offs) ---
  function renderStableVenue(state, container) {
    const ww = state.venues.wheelwright;
    const lv = state.venues.livery;
    const mill = state.venues.mill;
    const wo = state.player.work_orders || {};

    const millCard = mill.available
      ? `<div class="parchment-card">
           <h4>Rural Processing &mdash; ${esc(mill.facility_name)}</h4>
           <div class="muted">${esc(mill.input_commodity)} -> ${esc(mill.output_commodity)} (Flat fee: ${mill.fee}g, ${mill.days_required}d)${mill.is_urban_taxed ? " [3x Urban Tax]" : ""}</div>
           <div style="margin:4px 0;">You carry: <strong>${mill.owned_input} ${esc(mill.input_commodity)}</strong>${mill.fuel_commodity ? ` | ${mill.owned_fuel} ${esc(mill.fuel_commodity)}` : ""}</div>
           ${
             wo.mill
               ? `<div class="badge-warn">Active Mill Order: ${esc(wo.mill.description)} (${wo.mill.days_left}d left)</div>`
               : `<div class="slider-row">
                    <input type="number" id="mill-qty" min="1" max="${Math.max(1, mill.max_refine)}" value="${Math.max(1, mill.max_refine)}" style="width:65px;" />
                    <button id="btn-mill-drop" class="ink-btn primary" ${mill.max_refine <= 0 ? "disabled" : ""}>Drop Off Batch (${mill.fee}g)</button>
                  </div>`
           }
         </div>`
      : "";

    container.innerHTML = `
      <div class="parchment-card">
        <h4>Wheelwright's Yard (Parallel Drop-Offs)</h4>
        <div class="muted" style="margin-bottom:6px;">Wagon Condition: <strong>${ww.wagon_condition}%</strong>${ww.has_scarcity ? ` <span class="badge-bad">(Timber/Iron Scarcity +75%)</span>` : ""}</div>
        ${
          wo.wagon
            ? `<div class="badge-warn">In Yard: ${esc(wo.wagon.description)} (${wo.wagon.days_left}d left)</div>`
            : `<div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:6px;">
                 <button id="btn-ww-patch" class="ink-btn primary">Drop Off Patch-Up (15g, 1d)</button>
                 <button id="btn-ww-overhaul" class="ink-btn" ${ww.is_town_or_metro ? "" : "disabled"}>Drop Off Overhaul (${ww.overhaul_cost}g, ${ww.overhaul_days}d)</button>
               </div>
               <div style="display:flex; flex-direction:column; gap:4px;">
                 ${(ww.upgrades || [])
                   .map(
                     (u) => `
                   <div style="display:flex; justify-content:space-between; align-items:center; font-size:11.5px;">
                     <span><strong>${esc(u.label)}</strong> <span class="muted">(${esc(u.effect)})</span></span>
                     ${
                       u.installed
                         ? `<span class="badge-good">Installed</span>`
                         : `<button class="ink-btn ww-upg-btn" data-uid="${esc(u.id)}" ${u.allowed ? "" : "disabled"}>${u.cost}g, ${u.days}d</button>`
                     }
                   </div>`
                   )
                   .join("")}
               </div>`
        }
      </div>

      <div class="parchment-card">
        <h4>Livery Stable, Farrier &amp; Horse-Fair</h4>
        ${
          wo.livery
            ? `<div class="badge-warn">Stabled: ${esc(wo.livery.description)} (${wo.livery.days_left}d left)</div>`
            : `<div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:7px;">
                 <button id="btn-lv-hay" class="ink-btn">Drop Off Straw &amp; Hay (3g, 1d)</button>
                 <button id="btn-lv-oats" class="ink-btn primary">Drop Off Prime Oats (10g, 1d)</button>
                 <button id="btn-lv-full" class="ink-btn green">Full Recovery + Farrier (${(16 + lv.farrier_cost).toFixed(1)}g, 2d)</button>
                 <button id="btn-lv-shoe" class="ink-btn">${esc(lv.shoe_label)} (${lv.farrier_cost}g)</button>
               </div>`
        }
        ${
          lv.is_town_or_metro
            ? `<div><strong>Town Horse-Fair Exchange:</strong></div>
               <div style="display:flex; flex-direction:column; gap:4px; margin-top:4px;">
                 ${(lv.horse_fair_options || [])
                   .map(
                     (hf) => `
                   <div style="display:flex; justify-content:space-between; align-items:center; font-size:11.5px;">
                     <span><strong>${esc(hf.animal_type)}</strong> (Cap ${hf.capacity}st, ${hf.speed_mult}x)</span>
                     ${
                       hf.is_current
                         ? `<span class="badge-good">Current Team</span>`
                         : `<button class="ink-btn swap-horse-btn" data-type="${esc(hf.animal_type)}">Swap (${hf.net_cost}g)</button>`
                     }
                   </div>`
                   )
                   .join("")}
               </div>`
            : `<div class="muted">Horse-Fair draft swaps are held only in Towns and Metropolises.</div>`
        }
      </div>
      ${millCard}
    `;

    const patchBtn = document.getElementById("btn-ww-patch");
    if (patchBtn) patchBtn.addEventListener("click", () => sendAction("start_wagon_repair", { package: "patch" }));
    const ovBtn = document.getElementById("btn-ww-overhaul");
    if (ovBtn) ovBtn.addEventListener("click", () => sendAction("start_wagon_repair", { package: "overhaul" }));
    container.querySelectorAll(".ww-upg-btn").forEach((b) =>
      b.addEventListener("click", () => sendAction("start_wagon_upgrade", { upgrade_id: b.getAttribute("data-uid") }))
    );

    const hayBtn = document.getElementById("btn-lv-hay");
    if (hayBtn) hayBtn.addEventListener("click", () => sendAction("start_livery_order", { package: "hay" }));
    const oatBtn = document.getElementById("btn-lv-oats");
    if (oatBtn) oatBtn.addEventListener("click", () => sendAction("start_livery_order", { package: "oats" }));
    const fullBtn = document.getElementById("btn-lv-full");
    if (fullBtn) fullBtn.addEventListener("click", () => sendAction("start_livery_order", { package: "full" }));
    const shoeBtn = document.getElementById("btn-lv-shoe");
    if (shoeBtn) shoeBtn.addEventListener("click", () => sendAction("farrier_shoe", {}));

    container.querySelectorAll(".swap-horse-btn").forEach((b) =>
      b.addEventListener("click", () => sendAction("swap_draft_animal", { animal_type: b.getAttribute("data-type") }))
    );

    const millBtn = document.getElementById("btn-mill-drop");
    if (millBtn) {
      millBtn.addEventListener("click", () =>
        sendAction("start_mill_order", { quantity: Number(document.getElementById("mill-qty").value || 1) })
      );
    }
  }

  // --- Venue: Kill Time / 1-Day Layover Endeavors ---
  function renderLayoverVenue(state, container) {
    container.innerHTML = `
      <div class="parchment-card">
        <h4>Kill Time in ${esc(state.current_city.name)} (1-Day Activities)</h4>
        <div class="muted" style="margin-bottom:8px;">
          Advances 1 day so your dropped-off horse, wagon repairs, mill batches, and outrider scouts tick forward in parallel.
        </div>
        <div style="display:flex; flex-direction:column; gap:7px;">
          <div class="modal-choice-card">
            <div><strong>Tavern Shore-Leave &amp; Fireside Camaraderie (5g, 1d)</strong><div class="muted">+10 morale and uncovers 1 hidden mercenary trait.</div></div>
            <button id="btn-lay-shore" class="ink-btn primary">1 Day</button>
          </div>
          <div class="modal-choice-card">
            <div><strong>Deep Archive &amp; Municipal Forensics (Free, 1d)</strong><div class="muted">Uncovers hidden upstream CausalLedger mysteries.</div></div>
            <button id="btn-lay-arch" class="ink-btn primary">1 Day</button>
          </div>
          <div class="modal-choice-card">
            <div><strong>Counting-House Brokerage Hustle (+20g Stipend, 1d)</strong><div class="muted">Assist factors balancing bills of exchange to offset payroll.</div></div>
            <button id="btn-lay-brok" class="ink-btn green">1 Day (+20g)</button>
          </div>
          <div class="modal-choice-card">
            <div><strong>Rest Quietly at the Roadside Camp (Free, 1d)</strong><div class="muted">Recovers draft stamina passively (+10% up to 75%).</div></div>
            <button id="btn-lay-wait" class="ink-btn">Wait 1 Day</button>
          </div>
        </div>
      </div>
    `;
    document.getElementById("btn-lay-shore").addEventListener("click", () => sendAction("layover_shore_leave", {}));
    document.getElementById("btn-lay-arch").addEventListener("click", () => sendAction("layover_archive", {}));
    document.getElementById("btn-lay-brok").addEventListener("click", () => sendAction("layover_brokerage", {}));
    document.getElementById("btn-lay-wait").addEventListener("click", () => sendAction("layover_wait", {}));
  }

  // --- Venue: Border Gate ---
  function renderBorderGateVenue(state, container) {
    const bg = state.venues.border_gate;
    if (!bg) return;
    container.innerHTML = `
      <div class="parchment-card">
        <h4>Fortified Frontier Keep &mdash; ${esc(state.current_city.name)}</h4>
        <div><strong>Realm Beyond:</strong> ${esc(bg.target_realm_name)} (${esc(bg.border_direction)})</div>
        ${
          bg.intel_known
            ? `<div style="margin-top:5px;">
                 <div>Ethos: <strong>${esc(bg.ethos)}</strong></div>
                 <div>Contraband Bans: <span class="badge-bad">${esc((bg.contraband_goods || []).join(", ") || "None")}</span></div>
                 <div>Rumored Shortages: <span class="badge-good">${esc((bg.rumored_shortages || []).join(", ") || "Balanced")}</span></div>
                 <div class="muted">${bg.requires_guild_surety ? `Guild Surety Required (or ${bg.surety_bond_amount}g refundable cash bond)` : "No Guild Surety required"}</div>
               </div>`
            : `<div class="muted" style="margin-top:5px;">Foreign rules unknown. Question carters at the Border Inn first!</div>`
        }
        <div style="display:flex; gap:7px; flex-wrap:wrap; margin-top:9px;">
          <button id="btn-bg-intel" class="ink-btn">Question Border Inn Carters (${bg.intel_cost}g)</button>
          ${
            bg.target_realm_id
              ? `<button id="btn-bg-visa" class="ink-btn primary">Buy 25d Warden Visa (${bg.warden_visa_cost}g)</button>`
              : ""
          }
          <button id="btn-bg-papers" class="ink-btn green">Present Papers to Cross Border</button>
        </div>
      </div>
    `;
    document.getElementById("btn-bg-intel").addEventListener("click", () => sendAction("border_gather_intel", {}));
    const vBtn = document.getElementById("btn-bg-visa");
    if (vBtn) vBtn.addEventListener("click", () => sendAction("buy_visa", { realm_id: bg.target_realm_id }));
    document.getElementById("btn-bg-papers").addEventListener("click", () => sendAction("border_present_papers", {}));
  }

  // --- Venue: Stale Believed Market Ledger ---
  function renderStaleLedgerVenue(state, container) {
    const rows = state.known_ledger || [];
    const comms = ["Grain", "Fine Flour", "Iron Ore", "Wrought Iron", "Timber", "Seasoned Planks", "Salt/Spice", "Wool/Textiles"];
    container.innerHTML = `
      <div class="parchment-card">
        <h4>Known Market Ledger (Strict Fog-of-War Beliefs)</h4>
        <div class="muted" style="margin-bottom:6px;">Stale numbers age each day until refreshed by arrival, tavern gossip, or guild couriers.</div>
        <div style="overflow-x:auto;">
          <table class="ink-table">
            <thead>
              <tr>
                <th>Settlement</th>
                <th>Age</th>
                ${comms.map((c) => `<th>${esc(c.split(" ")[0])}</th>`).join("")}
              </tr>
            </thead>
            <tbody>
              ${rows
                .map(
                  (r) => `
                <tr>
                  <td><strong>${esc(r.city_name)}</strong><br/><span class="muted">${esc(r.source)}</span></td>
                  <td>${r.staleness_days === 0 ? `<span class="badge-good">Live</span>` : `${r.staleness_days}d`}</td>
                  ${comms.map((c) => `<td>${r.prices[c] !== undefined ? r.prices[c].toFixed(0) + "g" : "-"}</td>`).join("")}
                </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ------------------------------------------------------------------
  // Interactive Modals
  // ------------------------------------------------------------------
  function renderModal(state) {
    const backdrop = document.getElementById("modal-backdrop");
    const body = document.getElementById("modal-scroll");
    const m = state.modal;
    if (!m) {
      backdrop.classList.add("hidden");
      body.innerHTML = "";
      return;
    }

    backdrop.classList.remove("hidden");

    if (m.type === "crisis") {
      body.innerHTML = `
        <h2 class="modal-title">Road Hazard &mdash; ${esc(m.title)}</h2>
        <p>${esc(m.description)}</p>
        <div class="muted" style="margin-bottom:10px;">Danger Rating: ${m.danger_level}</div>
        ${(m.options || [])
          .map(
            (o) => `
          <div class="modal-choice-card">
            <div>
              <strong>${esc(o.title)}</strong>
              <div>${esc(o.description)}</div>
              <div class="muted">${esc(o.cost_summary)}</div>
            </div>
            <button class="ink-btn primary crisis-opt-btn" data-opt="${o.option_id}">Choose</button>
          </div>`
          )
          .join("")}
      `;
      body.querySelectorAll(".crisis-opt-btn").forEach((b) =>
        b.addEventListener("click", () => sendAction("resolve_crisis", { option_id: Number(b.getAttribute("data-opt")) }))
      );
      return;
    }

    if (m.type === "road_encounter") {
      body.innerHTML = `
        <h2 class="modal-title">Roadside Caravan &mdash; ${esc(m.captain_name)} (${esc(m.company_name)})</h2>
        <div class="muted">${esc(m.archetype)} &middot; ${esc(m.standing_label)} (${m.relation >= 0 ? "+" : ""}${m.relation})</div>
        <p style="font-style:italic;">${esc(m.past_history)}</p>
        <div class="parchment-card"><strong>Outrider Observation:</strong> ${esc(m.visual_clues)}</div>
        ${(m.actions || [])
          .map(
            (a) => `
          <div class="modal-choice-card">
            <div><strong>${esc(a.label)}</strong><div class="muted">${esc(a.detail)}</div></div>
            <button class="ink-btn primary enc-act-btn" data-choice="${esc(a.choice)}">Select</button>
          </div>`
          )
          .join("")}
      `;
      body.querySelectorAll(".enc-act-btn").forEach((b) =>
        b.addEventListener("click", () => sendAction("resolve_road_encounter", { choice: b.getAttribute("data-choice") }))
      );
      return;
    }

    if (m.type === "breakdown") {
      body.innerHTML = `
        <h2 class="modal-title">Catastrophic Breakdown &mdash; ${esc(m.breakdown_type.replace(/_/g, " "))}</h2>
        <p>Your wagon gave way along <strong>${esc(m.road_name)}</strong> (Condition: <strong class="badge-bad">${m.condition}%</strong>).</p>
        <div class="modal-choice-card">
          <div><strong>Wilderness Jury-Rig (+2 Days)</strong><div class="muted">Splices roadside saplings and binds cracked timbers up to 40% condition.</div></div>
          <button id="btn-bd-rig" class="ink-btn primary">Jury-Rig</button>
        </div>
        <div class="modal-choice-card">
          <div><strong>Emergency Cargo Jettison (0 Days)</strong><div class="muted">Dumps 30% of cargo weight and limps forward at 15% condition.</div></div>
          <button id="btn-bd-jet" class="ink-btn danger">Jettison</button>
        </div>
      `;
      document.getElementById("btn-bd-rig").addEventListener("click", () => sendAction("resolve_breakdown", { choice: "jury_rig" }));
      document.getElementById("btn-bd-jet").addEventListener("click", () => sendAction("resolve_breakdown", { choice: "jettison" }));
      return;
    }

    if (m.type === "border_crossing") {
      const contrabandStr = Object.keys(m.contraband_found || {}).length
        ? Object.entries(m.contraband_found)
            .map(([k, q]) => `${q} ${k}`)
            .join(", ")
        : "Clean";
      body.innerHTML = `
        <h2 class="modal-title">Papers, Please &mdash; ${esc(m.gate_city_name)}</h2>
        <p>Crossing into <strong>${esc(m.target_realm_name)}</strong> (${esc(m.target_realm_ethos)})</p>
        <div class="parchment-card">
          <div>1. Salvus Conductus Visa: <strong>${esc(m.visa_status)}</strong></div>
          <div>2. Guild Surety: <strong>${
            !m.requires_guild_surety
              ? "Not Required"
              : m.has_guild_surety
              ? "Guild Letter Verified"
              : m.has_posted_bond
              ? "Cash Bond Posted"
              : `Required (${m.surety_bond_amount}g bond or Guild Letter)`
          }</strong></div>
          <div>3. Contraband Scan: <strong class="${contrabandStr === "Clean" ? "badge-good" : "badge-bad"}">${esc(contrabandStr)}</strong></div>
          <div>4. Packing Profile: <strong>${esc(m.packing_profile.label)}</strong></div>
        </div>
        <div class="modal-choice-card">
          <div><strong>Present Official Documents (Legal Crossing)</strong></div>
          <button id="btn-bc-legal" class="ink-btn green">Present Papers</button>
        </div>
        ${
          m.requires_guild_surety && !m.has_guild_surety && !m.has_posted_bond
            ? `<div class="modal-choice-card">
                 <div><strong>Post ${m.surety_bond_amount}g Refundable Cash Bond &amp; Cross</strong></div>
                 <button id="btn-bc-bond" class="ink-btn primary">Post Bond &amp; Cross</button>
               </div>`
            : ""
        }
        <div class="modal-choice-card">
          <div><strong>Forged Manifest Run</strong><div class="muted">Detection Risk: ${m.smuggling_risk_pct}%</div></div>
          <button id="btn-bc-smuggle" class="ink-btn danger">Attempt Run</button>
        </div>
        <div style="text-align:right; margin-top:8px;">
          <button id="btn-bc-cancel" class="ink-btn">Return to Border Yard</button>
        </div>
      `;
      document.getElementById("btn-bc-legal").addEventListener("click", () => sendAction("resolve_border", { choice: "legal" }));
      const bb = document.getElementById("btn-bc-bond");
      if (bb) bb.addEventListener("click", () => sendAction("resolve_border", { choice: "legal_bond" }));
      document.getElementById("btn-bc-smuggle").addEventListener("click", () => sendAction("resolve_border", { choice: "forged_manifest" }));
      document.getElementById("btn-bc-cancel").addEventListener("click", () => sendAction("resolve_border", { choice: "cancel" }));
      return;
    }

    if (m.type === "arrival") {
      if (["outpost", "border_gate", "ruin", "gatehouse_empty"].includes(m.subtype)) {
        body.innerHTML = `
          <h2 class="modal-title">${esc(m.tier)} Arrival &mdash; ${esc(m.city_name)}</h2>
          <p>${esc(m.summary)}</p>
          ${
            m.expired_visa
              ? `<div class="parchment-card badge-bad">Expired Visa Penalty (${esc(m.expired_visa_realm_name)}): ${m.expired_visa_fine}g</div>`
              : ""
          }
          <button id="btn-arr-enter" class="ink-btn primary">Enter ${esc(m.city_name)}</button>
        `;
        document.getElementById("btn-arr-enter").addEventListener("click", () => sendAction("resolve_arrival", { choice: "enter" }));
        return;
      }

      if (m.subtype === "reeve") {
        body.innerHTML = `
          <h2 class="modal-title">The Village Reeve &mdash; ${esc(m.city_name)}</h2>
          ${
            !m.has_cargo || m.reputation_passed
              ? `<p>The Village Reeve tips his hat and welcomes your wagon onto the green with zero customary toll.</p>
                 <button id="btn-rv-enter" class="ink-btn green">Open Trading on the Green</button>`
              : `<p>Before letting you open your wagon tarps, the Village Reeve steps forward with a wooden hospitality bowl.${
                   m.is_xenophobic ? " <strong class='badge-bad'>Xenophobic Clans watch warily.</strong>" : ""
                 }</p>
                 <div class="modal-choice-card">
                   <div><strong>Pay Customary Gift in Coin</strong><div class="muted">${m.fee_gold}g</div></div>
                   <button id="btn-rv-coin" class="ink-btn primary">Pay ${m.fee_gold}g</button>
                 </div>
                 <div class="modal-choice-card">
                   <div><strong>Offer 1 Unit of Grain or Salt/Spice</strong></div>
                   <button id="btn-rv-food" class="ink-btn" ${m.has_grain || m.has_salt ? "" : "disabled"}>Offer Provisions</button>
                 </div>
                 <div class="modal-choice-card">
                   <div><strong>Persuade the Elders</strong><div class="muted">Diplomatic check (boosted by Silver-Tongued retainers).</div></div>
                   <button id="btn-rv-pers" class="ink-btn">Persuade</button>
                 </div>
                 <button id="btn-rv-back" class="ink-btn">Step Back</button>`
          }
        `;
        const en = document.getElementById("btn-rv-enter");
        if (en) en.addEventListener("click", () => sendAction("resolve_arrival", { choice: "enter" }));
        const rc = document.getElementById("btn-rv-coin");
        if (rc) rc.addEventListener("click", () => sendAction("resolve_arrival", { choice: "coin" }));
        const rf = document.getElementById("btn-rv-food");
        if (rf) rf.addEventListener("click", () => sendAction("resolve_arrival", { choice: "food" }));
        const rp = document.getElementById("btn-rv-pers");
        if (rp) rp.addEventListener("click", () => sendAction("resolve_arrival", { choice: "persuade" }));
        const rb = document.getElementById("btn-rv-back");
        if (rb) rb.addEventListener("click", () => sendAction("resolve_arrival", { choice: "turn_back" }));
        return;
      }

      // Full Gatehouse Customs Modal
      const itemRows = (m.items || [])
        .map(
          (it) => `
        <tr>
          <td><strong>${esc(it.commodity)}</strong></td>
          <td>${it.quantity}</td>
          <td>${it.tariff_rate_pct}%</td>
          <td><strong>${it.line_toll.toFixed(1)}g</strong></td>
          <td class="muted">${esc(it.note)}</td>
        </tr>`
        )
        .join("");
      body.innerHTML = `
        <h2 class="modal-title">${esc(m.city_name)} Gatehouse Customs</h2>
        ${
          m.expired_visa
            ? `<div class="parchment-card badge-bad">Expired Salvus Conductus (${esc(m.expired_visa_realm_name)}): Fine ${m.expired_visa_fine}g + ${m.expired_visa_detention_days}d detention will apply.</div>`
            : ""
        }
        <div class="parchment-card">
          <div>Total Nominal Gate Duty: <strong>${m.effective_nominal_toll.toFixed(1)}g</strong> ${m.has_safe_conduct ? "<span class='badge-good'>(Safe-Conduct 50%)</span>" : ""}</div>
          <div>Known Posture: <strong>${esc(m.known_posture)}</strong> <span class="muted">(${m.posture_staleness_days}d old via ${esc(m.posture_source)})</span></div>
          <div>Packing Profile: <strong>${esc(m.packing_profile.label)}</strong></div>
        </div>
        <table class="ink-table">
          <thead><tr><th>Commodity</th><th>Qty</th><th>Rate</th><th>Line Toll</th><th>Notes</th></tr></thead>
          <tbody>${itemRows}</tbody>
        </table>
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:7px;">
          <button class="ink-btn green gh-btn" data-ch="100">Declare 100% Honest (${m.effective_nominal_toll.toFixed(1)}g)</button>
          <button class="ink-btn primary gh-btn" data-ch="70">Declare 70% Customary</button>
          <button class="ink-btn danger gh-btn" data-ch="40">Declare 40% Aggressive</button>
          <button class="ink-btn gh-btn" data-ch="scout">Wayside Scout (5g)</button>
          <button class="ink-btn gh-btn" data-ch="in_kind">Pay Prisage In Kind</button>
          <button class="ink-btn gh-btn" data-ch="bonded">Bonded Transit (${m.bonded_toll_cost.toFixed(1)}g road toll)</button>
          <button class="ink-btn gh-btn" data-ch="ring_road">Ring-Road Bypass (0g, outside)</button>
          <button class="ink-btn danger gh-btn" data-ch="smuggler">Smuggler's Bypass (-10% wear, +1d)</button>
          ${m.is_metropolis ? `<button class="ink-btn primary gh-btn" data-ch="safe_conduct">Buy 30d Safe-Conduct (150g)</button>` : ""}
          <button class="ink-btn gh-btn" data-ch="turn_back">Remain Outside</button>
        </div>
      `;
      body.querySelectorAll(".gh-btn").forEach((b) =>
        b.addEventListener("click", () => sendAction("resolve_arrival", { choice: b.getAttribute("data-ch") }))
      );
      return;
    }

    if (m.type === "tallage_day30") {
      body.innerHTML = `
        <h2 class="modal-title">Day 30 Annual Counting-House Tallage &mdash; ${esc(m.city_name)}</h2>
        <p>The Senior Guild Assessor summons your ledger for the annual 10% mercantile wealth tithe.</p>
        <div class="parchment-card">
          <div>Vault Deposits: <strong>${m.bank_total.toFixed(1)}g</strong> (Automatic Tithe: ${m.bank_tithe.toFixed(1)}g)</div>
          <div>Physical Cargo: <strong>${m.cargo_value.toFixed(1)}g</strong> | Purse Coin: <strong>${m.purse_gold.toFixed(1)}g</strong></div>
        </div>
        <div class="modal-choice-card">
          <div><strong>100% Honest Declaration</strong><div class="muted">Zero audit risk, +1 Guild Standing.</div></div>
          <button class="ink-btn green tl-btn" data-d="HONEST_100">Declare 100%</button>
        </div>
        <div class="modal-choice-card">
          <div><strong>65% Customary Write-Down</strong><div class="muted">Shelters 35% physical assets; low audit risk.</div></div>
          <button class="ink-btn primary tl-btn" data-d="CUSTOMARY_65">Declare 65%</button>
        </div>
        <div class="modal-choice-card">
          <div><strong>30% Aggressive Evasion</strong><div class="muted">High audit risk (55%); stiff fines if caught.</div></div>
          <button class="ink-btn danger tl-btn" data-d="AGGRESSIVE_30">Declare 30%</button>
        </div>
      `;
      body.querySelectorAll(".tl-btn").forEach((b) =>
        b.addEventListener("click", () => sendAction("resolve_tallage", { declaration_type: b.getAttribute("data-d") }))
      );
      return;
    }

    if (m.type === "chronicle") {
      body.innerHTML = `
        <h2 class="modal-title">The Merchant Chronicle &mdash; Day ${m.day} Reckoning</h2>
        <div class="parchment-card">
          <div>Net Worth: <strong>${m.net_worth.toFixed(1)}g</strong> | Net Profit vs 250g Stake: <strong class="${m.profit >= 0 ? "badge-good" : "badge-bad"}">${m.profit >= 0 ? "+" : ""}${m.profit.toFixed(1)}g</strong></div>
          <div class="muted">Journey Entries: ${m.journey_count} &middot; Verified Causal Chains: ${m.verified_chains} &middot; Unresolved Mysteries: ${m.mysteries}</div>
        </div>
        ${
          m.story
            ? `<div class="parchment-card" style="white-space:pre-wrap; max-height:260px; overflow-y:auto;">${esc(m.story)}</div>`
            : `<div class="parchment-card">
                 <h4>Recent Season Highlights</h4>
                 ${(m.highlights || []).map((h) => `<div>&bull; ${esc(h)}</div>`).join("")}
               </div>`
        }
        <div style="display:flex; justify-content:space-between; gap:8px; margin-top:10px;">
          <button id="btn-chr-ai" class="ink-btn primary">Invoke AI Chronicler Story</button>
          <button id="btn-chr-close" class="ink-btn">Return to Ledger</button>
        </div>
      `;
      document.getElementById("btn-chr-ai").addEventListener("click", () => sendAction("generate_chronicle", { use_ai: true }));
      document.getElementById("btn-chr-close").addEventListener("click", () => sendAction("close_chronicle", {}));
    }
  }

  function renderSceneStrip(state) {
    const wrap = document.getElementById("scene-strip-wrap");
    const dayG = document.getElementById("scene-day-layer");
    const nightG = document.getElementById("scene-night-layer");
    const caption = document.getElementById("scene-caption-pill");
    const nightCart = document.getElementById("scene-night-cart");
    if (!wrap || !dayG || !nightG) return;

    wrap.classList.toggle("hidden", !app.showSceneStrip);
    const isTravel = Boolean(state.meta && state.meta.is_traveling);
    const useNight = isTravel || app.nightOverride;

    dayG.style.display = useNight ? "none" : "inline";
    nightG.style.display = useNight ? "inline" : "none";

    if (useNight) {
      const pct = isTravel && state.map && state.map.travel ? Number(state.map.travel.pct || 0) : 0.35;
      const cx = 135 + pct * 350;
      const cy = 28 + pct * 36;
      if (nightCart) {
        nightCart.setAttribute("transform", `translate(${cx.toFixed(1)}, ${cy.toFixed(1)}) rotate(7)`);
      }
      if (caption) {
        caption.textContent = isTravel && state.map && state.map.travel
          ? `Night March: ${state.map.travel.road_name}`
          : "Starry Indigo Horizon";
      }
    } else if (caption) {
      const cName = state.current_city ? state.current_city.name : "Countryside";
      caption.textContent = `${cName} Market Square`;
    }
  }

  function renderRealmBanner(state) {
    const banner = document.getElementById("realm-banner");
    if (!banner) return;
    const mapData = state.map || {};
    const realms = mapData.realms || [];
    const activeRealm = realms.find((r) => r.realm_id === app.viewedRealmId) || realms[0];
    if (!activeRealm) {
      banner.innerHTML = "";
      return;
    }
    const isAway = mapData.current_realm_id && activeRealm.realm_id !== mapData.current_realm_id;
    const pillsHtml = realms
      .map(
        (r) =>
          `<button class="realm-pill ${r.realm_id === activeRealm.realm_id ? "active" : ""}" data-rid="${esc(r.realm_id)}">${esc(r.realm_name)}${r.is_current_realm ? " ★" : ""}</button>`
      )
      .join("");
    const jumpBtn = isAway
      ? `<button id="btn-jump-caravan-realm" class="ink-btn primary" style="font-size:11px; padding:2px 8px;">Return to Caravan</button>`
      : `<span class="muted">Click past a Border Gate to switch realm maps</span>`;

    banner.innerHTML = `
      <div class="realm-pills">
        <strong>Realm Map:</strong>
        ${pillsHtml}
      </div>
      <div>${jumpBtn}</div>
    `;

    banner.querySelectorAll(".realm-pill").forEach((btn) => {
      btn.addEventListener("click", () => switchViewedRealm(btn.getAttribute("data-rid")));
    });
    const jmp = document.getElementById("btn-jump-caravan-realm");
    if (jmp) {
      jmp.addEventListener("click", () => switchViewedRealm(mapData.current_realm_id));
    }
  }

  function renderAll() {
    if (!app.state) return;
    renderSceneStrip(app.state);
    renderRealmBanner(app.state);
    renderMap(app.state);
    renderInspector(app.state);
    renderTravelBar(app.state);
    renderRightPanel(app.state);
    renderModal(app.state);
  }

  // ------------------------------------------------------------------
  // Event Binding & Initialization
  // ------------------------------------------------------------------
  function bindControls() {
    const svgWrap = document.getElementById("map-canvas-wrap");
    if (svgWrap) {
      svgWrap.addEventListener("wheel", (ev) => {
        ev.preventDefault();
        const factor = ev.deltaY < 0 ? 1.12 : 0.89;
        app.zoom = Math.min(2.6, Math.max(0.55, app.zoom * factor));
        updateViewportTransform();
      });
      svgWrap.addEventListener("mousedown", (ev) => {
        if (ev.button !== 0) return;
        app.dragging = true;
        app.dragStart = { x: ev.clientX - app.panX, y: ev.clientY - app.panY };
      });
      window.addEventListener("mousemove", (ev) => {
        if (!app.dragging) return;
        app.panX = ev.clientX - app.dragStart.x;
        app.panY = ev.clientY - app.dragStart.y;
        updateViewportTransform();
      });
      window.addEventListener("mouseup", () => {
        app.dragging = false;
      });
    }

    document.getElementById("btn-zoom-in").addEventListener("click", () => {
      app.zoom = Math.min(2.6, app.zoom * 1.15);
      updateViewportTransform();
    });
    document.getElementById("btn-zoom-out").addEventListener("click", () => {
      app.zoom = Math.max(0.55, app.zoom * 0.87);
      updateViewportTransform();
    });
    document.getElementById("btn-zoom-reset").addEventListener("click", () => {
      app.zoom = 1.0;
      app.panX = 0;
      app.panY = 0;
      updateViewportTransform();
    });
    document.getElementById("btn-toggle-prices").addEventListener("click", (ev) => {
      app.showStalePrices = !app.showStalePrices;
      ev.currentTarget.classList.toggle("active-toggle", app.showStalePrices);
      if (app.state) renderMap(app.state);
    });
    document.getElementById("btn-toggle-scene").addEventListener("click", (ev) => {
      app.showSceneStrip = !app.showSceneStrip;
      ev.currentTarget.classList.toggle("active-toggle", app.showSceneStrip);
      if (app.state) renderSceneStrip(app.state);
    });
    document.getElementById("btn-toggle-night").addEventListener("click", (ev) => {
      app.nightOverride = document.body.classList.toggle("night-tint");
      ev.currentTarget.classList.toggle("active-toggle", app.nightOverride);
      if (app.state) renderSceneStrip(app.state);
    });
    document.getElementById("btn-end-month").addEventListener("click", () =>
      sendAction("generate_chronicle", { use_ai: false })
    );
    document.getElementById("btn-new-game").addEventListener("click", () => {
      app.selectedNodeId = null;
      sendAction("new_game", {});
    });
    document.getElementById("btn-travel-step").addEventListener("click", () =>
      sendAction("travel_step_day", {})
    );
    document.getElementById("btn-auto-march").addEventListener("click", toggleAutoMarch);
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindControls();
    fetchState().catch((err) => {
      pushToast("error", `Failed to load initial realm state: ${err.message}`);
    });
  });
})();
