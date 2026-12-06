// Leaflet helpers. Leaflet itself is loaded as a global (L) by the page.
import { h } from "./common.js";

const ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const WORLD_VIEW = [[20, 0], 2];

export function createMap(el, tileUrl) {
  const map = L.map(el, { worldCopyJump: true, minZoom: 1, zoomSnap: 0.5 });
  map.setView(...WORLD_VIEW);
  L.tileLayer(tileUrl, { maxZoom: 18, attribution: ATTRIBUTION }).addTo(map);
  return map;
}

export function pinIcon(color) {
  // Colours come from the server (hex or hsl()), never from user input.
  return L.divIcon({
    className: "pin",
    html: `<span class="pin-dot" style="background:${color}"></span>`,
    iconSize: [18, 18],
    iconAnchor: [9, 9],
  });
}

export function answerIcon() {
  return L.divIcon({ className: "answer-pin", html: "★", iconSize: [34, 34], iconAnchor: [17, 17] });
}

/** Shift lon by ±360 so it is at most 180° away from refLon (shortest line on the map). */
export function wrapNear(lon, refLon) {
  let value = lon;
  while (value - refLon > 180) value -= 360;
  while (value - refLon < -180) value += 360;
  return value;
}

/** Map where the player clicks to place their guess marker. */
export class GuessMap {
  constructor(el, tileUrl, onPick) {
    this.el = el;
    this.map = createMap(el, tileUrl);
    this.marker = null;
    this.color = "#e8b923";
    this.enabled = true;
    this.map.on("click", (event) => {
      if (!this.enabled) return;
      const wrapped = event.latlng.wrap();
      this.setMarker(event.latlng.lat, event.latlng.lng);
      onPick(wrapped.lat, wrapped.lng);
    });
  }

  setColor(color) {
    this.color = color;
  }

  setMarker(lat, lon) {
    if (this.marker) this.marker.setLatLng([lat, lon]);
    else this.marker = L.marker([lat, lon], { icon: pinIcon(this.color), interactive: false }).addTo(this.map);
  }

  reset() {
    if (this.marker) this.marker.remove();
    this.marker = null;
    this.map.setView(...WORLD_VIEW);
  }

  setEnabled(enabled) {
    this.enabled = enabled;
    this.el.classList.toggle("locked", !enabled);
  }

  invalidate() {
    this.map.invalidateSize();
  }
}

/** Map showing everyone's guesses and, after the reveal, the answer with connecting lines. */
export class ResultMap {
  constructor(el, tileUrl) {
    this.map = createMap(el, tileUrl);
    this.layer = L.layerGroup().addTo(this.map);
    this.fittedFor = null;
  }

  invalidate() {
    this.map.invalidateSize();
  }

  /** guesses: [{lat, lon, color, name}], answer: {lat, lon} or null. key: refit only when it changes. */
  show(key, guesses, answer) {
    this.layer.clearLayers();
    const points = [];

    for (const guess of guesses) {
      const lon = answer ? wrapNear(guess.lon, answer.lon) : guess.lon;
      L.marker([guess.lat, lon], { icon: pinIcon(guess.color) })
        .bindTooltip(h("span", { text: guess.name }), {
          permanent: true, direction: "top", offset: [0, -10], className: "pin-label",
        })
        .addTo(this.layer);
      if (answer) {
        L.polyline([[guess.lat, lon], [answer.lat, answer.lon]], {
          color: guess.color, weight: 2, dashArray: "6 6", interactive: false,
        }).addTo(this.layer);
      }
      points.push([guess.lat, lon]);
    }

    if (answer) {
      L.marker([answer.lat, answer.lon], { icon: answerIcon(), zIndexOffset: 1000 })
        .bindTooltip(h("span", { text: "Here it is!" }), { direction: "top", offset: [0, -14], className: "pin-label" })
        .addTo(this.layer);
      points.push([answer.lat, answer.lon]);
    }

    if (key === this.fittedFor) return;
    this.fittedFor = key;
    if (points.length === 0) this.map.setView(...WORLD_VIEW);
    else if (points.length === 1) this.map.setView(points[0], 4);
    else this.map.fitBounds(points, { padding: [50, 50], maxZoom: 6 });
  }
}
