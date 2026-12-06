// Horizontal year axis with one dot per guess and an optional answer line.
import { h } from "./common.js";

const LANE_HEIGHT = 36;    // px per stacking lane
const MIN_GAP_PERCENT = 9; // closer points go to another lane so labels don't overlap
const TICK_STEPS = [1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000];

function tickStep(span) {
  return TICK_STEPS.find((step) => span / step <= 8) || TICK_STEPS[TICK_STEPS.length - 1];
}

/** points: [{year, color, label}], answer: year or null. */
export function renderTimeline(el, { yearMin, yearMax, points = [], answer = null }) {
  const span = Math.max(1, yearMax - yearMin);
  const percent = (year) => ((year - yearMin) / span) * 100;

  const lanes = []; // right-most x (percent) used in each lane
  const placed = [...points]
    .sort((a, b) => a.year - b.year)
    .map((point) => {
      const x = percent(point.year);
      let lane = lanes.findIndex((last) => x - last >= MIN_GAP_PERCENT);
      if (lane === -1) {
        lane = lanes.length;
        lanes.push(x);
      } else {
        lanes[lane] = x;
      }
      return { ...point, x, lane };
    });

  const track = h("div", {
    class: "tl-track",
    style: { height: `${Math.max(1, lanes.length) * LANE_HEIGHT + 12}px` },
  });
  track.append(h("div", { class: "tl-axis" }));

  const step = tickStep(span);
  for (let year = Math.ceil(yearMin / step) * step; year <= yearMax; year += step) {
    track.append(h("span", { class: "tl-tick", style: { left: `${percent(year)}%` }, text: String(year) }));
  }

  for (const point of placed) {
    track.append(h("div", {
      class: "tl-point",
      style: { left: `${point.x}%`, bottom: `${point.lane * LANE_HEIGHT + 6}px` },
      title: `${point.label}: ${point.year}`,
    },
    h("span", { text: `${point.label} · ${point.year}` }),
    h("span", { class: "dot", style: { background: point.color } })));
  }

  if (answer !== null && answer !== undefined) {
    track.append(h("div", { class: "tl-answer", style: { left: `${percent(answer)}%` } },
      h("span", { text: `★ ${answer}` })));
  }

  el.replaceChildren(track);
}
