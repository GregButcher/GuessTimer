// Result, scoreboard and final-ranking views shared by the player and host pages.
import { enableLightbox, formatDistance, h, playersById } from "./common.js";
import { ResultMap } from "./map.js";
import { renderTimeline } from "./timeline.js";

function playerCell(player, isMe) {
  return h("td", { class: "player" },
    h("span", { class: "dot", style: { background: player ? player.color : "#888" } }),
    " ",
    player ? player.name : "?",
    isMe ? h("span", { class: "muted", text: " (you)" }) : null);
}

const num = (value, extraClass = "") => h("td", { class: `num ${extraClass}`, text: String(value) });

/** Picture + caption, timeline, map and result table (GUESSES_SHOWN / ANSWER_REVEALED). */
export class ResultsView {
  constructor(root) {
    this.meId = null;
    this.img = h("img", { class: "picture", alt: "Picture of this round" });
    this.title = h("h2");
    this.description = h("p");
    this.timeline = h("div", { class: "timeline" });
    this.mapEl = h("div", { class: "map" });
    this.table = h("table", { class: "board" });
    enableLightbox(this.img);
    root.append(h("div", { class: "results" },
      h("div", { class: "results-picture" }, this.img, h("div", { class: "caption" }, this.title, this.description)),
      h("div", { class: "results-main stack" },
        h("div", { class: "panel" }, this.timeline),
        this.mapEl,
        h("div", { class: "panel" }, this.table))));
    this.map = null;
  }

  /** Call after the view is visible (Leaflet needs a sized container). */
  update(state) {
    if (!this.map) this.map = new ResultMap(this.mapEl, state.settings.map_tile_url);
    this.map.invalidate();

    const picture = state.picture;
    if (this.img.getAttribute("src") !== picture.image_url) this.img.src = picture.image_url;
    this.title.textContent = picture.title || "";
    this.title.hidden = !picture.title;
    this.description.textContent = picture.description || "";
    this.description.hidden = !picture.description;

    const players = playersById(state);
    const guesses = state.guesses
      .filter((g) => g.valid)
      .map((g) => {
        const player = players.get(g.player_id);
        return { ...g, color: player ? player.color : "#888", name: player ? player.name : "?" };
      });

    renderTimeline(this.timeline, {
      yearMin: state.settings.year_min,
      yearMax: state.settings.year_max,
      points: guesses.map((g) => ({ year: g.year, color: g.color, label: g.name })),
      answer: state.answer ? state.answer.year : null,
    });
    this.map.show(`${state.round.number}:${state.answer ? "answer" : "guesses"}`, guesses, state.answer || null);
    this.renderTable(state, players);
  }

  renderTable(state, players) {
    const revealed = Boolean(state.answer);
    const results = new Map((state.results || []).map((r) => [r.player_id, r]));
    const rows = state.guesses.map((g) => ({ guess: g, result: results.get(g.player_id), player: players.get(g.player_id) }));
    if (revealed) rows.sort((a, b) => b.result.total - a.result.total);

    const headings = revealed
      ? ["Player", "Year", "Off by", "Distance", "Year pts", "Map pts", "Points"]
      : ["Player", "Year guess"];
    const thead = h("thead", {}, h("tr", {},
      headings.map((text, i) => h("th", { class: i ? "num" : "", text }))));

    const tbody = h("tbody", {}, rows.map(({ guess, result, player }) => {
      const isMe = guess.player_id === this.meId;
      const cls = isMe ? "me" : "";
      if (!guess.valid) {
        return h("tr", { class: cls }, playerCell(player, isMe),
          h("td", { class: "num invalid", colspan: headings.length - 1, text: "No valid guess – 0 points" }));
      }
      const cells = [playerCell(player, isMe), num(guess.year)];
      if (revealed) {
        cells.push(
          num(result.year_diff === 0 ? "exact!" : `${result.year_diff} yr`),
          num(formatDistance(result.distance_km)),
          num(result.year_score),
          num(result.location_score),
          num(result.total, "total"),
        );
      }
      return h("tr", { class: cls }, cells);
    }));

    this.table.replaceChildren(thead, tbody);
  }
}

function movement(previous, position) {
  if (previous === null || previous === undefined) return h("td", {});
  const diff = previous - position;
  if (diff > 0) return h("td", { class: "move-up", text: `▲${diff}` });
  if (diff < 0) return h("td", { class: "move-down", text: `▼${-diff}` });
  return h("td", { class: "muted", text: "–" });
}

/** Ranking after a round. */
export class ScoreboardView {
  constructor(root) {
    this.meId = null;
    this.table = h("table", { class: "board" });
    root.append(this.table);
  }

  update(state) {
    const players = playersById(state);
    const thead = h("thead", {}, h("tr", {},
      h("th", { text: "#" }), h("th", { text: "" }), h("th", { text: "Player" }),
      h("th", { class: "num", text: "This round" }), h("th", { class: "num", text: "Total" })));
    const tbody = h("tbody", {}, state.scoreboard.map((row) => {
      const isMe = row.player_id === this.meId;
      return h("tr", { class: isMe ? "me" : "" },
        h("td", { class: "pos", text: `${row.position}.` }),
        movement(row.previous_position, row.position),
        playerCell(players.get(row.player_id), isMe),
        num(`+${row.round_points}`),
        num(row.total, "total"));
    }));
    this.table.replaceChildren(thead, tbody);
  }
}

/** Final ranking, filled in one row at a time from the bottom (last place first). */
export class FinalView {
  constructor(root) {
    this.meId = null;
    this.table = h("table", { class: "board" });
    root.append(this.table);
    this.lastRevealedCount = 0;
  }

  update(state) {
    const players = playersById(state);
    const { player_count: count, revealed } = state.final;
    const slots = new Array(count).fill(null);
    revealed.forEach((entry, k) => { slots[count - 1 - k] = entry; });
    const newest = revealed.length > this.lastRevealedCount ? revealed[revealed.length - 1] : null;
    this.lastRevealedCount = revealed.length;

    const tbody = h("tbody", {}, slots.map((entry) => {
      if (!entry) {
        return h("tr", { class: "hidden-row" },
          h("td", { class: "pos", text: "?" }), h("td", { text: "🎁 ???" }), h("td", { class: "num", text: "" }));
      }
      const isMe = entry.player_id === this.meId;
      const classes = [isMe ? "me" : "", entry.position === 1 ? "winner" : "", entry === newest ? "just-revealed" : ""];
      return h("tr", { class: classes.join(" ").trim() },
        h("td", { class: "pos", text: entry.position === 1 ? "🏆" : `${entry.position}.` }),
        playerCell(players.get(entry.player_id), isMe),
        num(entry.total, "total"));
    }));
    const thead = h("thead", {}, h("tr", {},
      h("th", { text: "#" }), h("th", { text: "Player" }), h("th", { class: "num", text: "Points" })));
    this.table.replaceChildren(thead, tbody);
  }

  winnerNames(state) {
    const players = playersById(state);
    return state.final.revealed
      .filter((entry) => entry.position === 1)
      .map((entry) => (players.get(entry.player_id) || {}).name)
      .filter(Boolean);
  }
}
