import {
  $, enableLightbox, isLastRound, renderPlayerChips, setCountdown, showView, store, toast,
} from "/static/shared/common.js";
import { FinalView, ResultsView, ScoreboardView } from "/static/shared/views.js";
import { connectSocket } from "/static/shared/ws.js";

const KEY_STORE = "guesstimer.hostKey";

const PHASE_LABELS = {
  lobby: "Lobby",
  guessing: "Players are guessing",
  guesses_shown: "Guesses are in",
  answer_revealed: "Answer revealed",
  round_scoreboard: "Scoreboard",
  final_reveal: "Final results",
  finished: "Game over",
};

let hostKey = readHostKey();
let state = null;
let authenticated = false;
let pending = false; // a host action was sent and its new state has not arrived yet

const results = new ResultsView($("#results-root"));
const scoreboard = new ScoreboardView($("#scoreboard-root"));
const finalView = new FinalView($("#final-root"));
enableLightbox($("#guess-img"));

const socket = connectSocket("/ws/host", {
  onOpen: () => {
    authenticated = false;
    if (hostKey) socket.send({ type: "auth", host_key: hostKey });
    else showKeyPrompt();
  },
  onMessage: handleMessage,
  onStatus: (connected) => { $("#conn-banner").hidden = connected; },
  onFatal: (reason) => {
    if (reason === "unauthorized") {
      store.remove(KEY_STORE);
      hostKey = null;
      showKeyPrompt("Wrong host key.");
    }
  },
});

/** The host link contains #key=…; remember it and remove it from the address bar. */
function readHostKey() {
  const match = location.hash.match(/key=([^&]+)/);
  if (match) {
    const key = decodeURIComponent(match[1]);
    store.set(KEY_STORE, key);
    history.replaceState(null, "", location.pathname + location.search);
    return key;
  }
  return store.get(KEY_STORE);
}

function showKeyPrompt(error = "") {
  $("#controls").hidden = true;
  showView("key");
  $("#key-error").textContent = error;
  $("#key-input").focus();
}

$("#key-form").addEventListener("submit", (event) => {
  event.preventDefault();
  hostKey = $("#key-input").value.trim();
  if (!hostKey) return;
  store.set(KEY_STORE, hostKey);
  $("#key-input").value = "";
  showView("connecting");
  if (!socket.send({ type: "auth", host_key: hostKey })) socket.reconnect();
});

// --- messages -------------------------------------------------------------------

function handleMessage(message) {
  switch (message.type) {
    case "state":
      authenticated = true;
      pending = false;
      state = message;
      render();
      break;
    case "timer":
      setCountdown($("#countdown"), message.remaining_seconds);
      break;
    case "error":
      if (message.code === "unauthorized") return; // the socket closes next
      pending = false;
      if (state) renderControls();
      toast(message.message);
      break;
    default:
      break;
  }
}

// --- actions ----------------------------------------------------------------------

for (const button of document.querySelectorAll("[data-action]")) {
  button.addEventListener("click", () => sendAction(button.dataset.action));
}

function sendAction(type, extra = {}) {
  if (pending || !authenticated) return;
  if (socket.send({ type, ...extra })) {
    pending = true;
    renderControls();
  } else {
    toast("Not connected to the server.");
  }
}

function kick(player) {
  sendAction("kick_player", { player_id: player.id });
}

// --- rendering -------------------------------------------------------------------------

function render() {
  switch (state.phase) {
    case "lobby":
      showView("lobby");
      $("#join-url").textContent = `${location.origin}/`;
      $("#lobby-count").textContent = state.players.length === 1
        ? "1 player joined" : `${state.players.length} players joined`;
      renderPlayerChips($("#lobby-players"), state, { onKick: kick });
      $("#lobby-disclaimer").textContent = state.settings.scoring_disclaimer;
      break;
    case "guessing":
      showView("guessing");
      renderGuessing();
      break;
    case "guesses_shown":
    case "answer_revealed":
      showView("results");
      results.update(state);
      break;
    case "round_scoreboard":
      showView("scoreboard");
      $("#scoreboard-title").textContent = `Scoreboard after picture ${state.round.number} of ${state.round.total}`;
      scoreboard.update(state);
      break;
    case "final_reveal":
    case "finished":
      showView("final");
      finalView.update(state);
      if (state.phase === "finished") {
        const winners = finalView.winnerNames(state);
        $("#final-title").textContent = winners.length ? `🎄 ${winners.join(" & ")} wins! 🎄` : "Final results";
      } else {
        $("#final-title").textContent = "And the winner is…";
      }
      break;
    default:
      break;
  }
  renderControls();
}

function renderGuessing() {
  $("#round-label").textContent = `Picture ${state.round.number} of ${state.round.total}`;
  setCountdown($("#countdown"), state.remaining_seconds);
  const connected = state.players.filter((p) => p.connected);
  const done = connected.filter((p) => p.submitted).length;
  $("#submit-status").textContent = `${done} of ${connected.length} players submitted`;
  renderPlayerChips($("#guess-players"), state);
  const img = $("#guess-img");
  if (img.getAttribute("src") !== state.picture.image_url) img.src = state.picture.image_url;
}

function renderControls() {
  $("#controls").hidden = false;
  const phase = state.phase;
  const last = isLastRound(state);
  const visible = {
    "btn-start": phase === "lobby",
    "btn-end": phase === "guessing",
    "btn-reveal": phase === "guesses_shown",
    "btn-scoreboard": phase === "answer_revealed",
    // After the reveal the host always goes through the scoreboard first.
    "btn-next": phase === "round_scoreboard" && !last,
    "btn-final": phase === "round_scoreboard" && last,
    "btn-reveal-rank": phase === "final_reveal",
    "btn-new": phase === "finished",
  };
  for (const [id, show] of Object.entries(visible)) {
    const button = $(`#${id}`);
    button.hidden = !show;
    button.disabled = pending;
  }
  if (phase === "lobby") $("#btn-start").disabled = pending || state.players.length === 0;
  if (phase === "final_reveal") {
    const left = state.final.player_count - state.final.revealed.length;
    $("#btn-reveal-rank").textContent = left === 1 ? "Reveal the winner" : `Reveal next (${left} left)`;
  }
  $("#phase-label").textContent = phase === "lobby"
    ? PHASE_LABELS.lobby
    : `${PHASE_LABELS[phase]} · picture ${state.round.number}/${state.round.total}`;
}
