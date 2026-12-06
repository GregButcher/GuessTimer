import {
  $, enableLightbox, playersById, renderPlayerChips, setCountdown, showView, store, toast,
} from "/static/shared/common.js";
import { GuessMap } from "/static/shared/map.js";
import { FinalView, ResultsView, ScoreboardView } from "/static/shared/views.js";
import { connectSocket } from "/static/shared/ws.js";

// ?slot=2 keeps a separate seat per tab – handy for testing several players in one browser.
const slot = new URLSearchParams(location.search).get("slot");
const STORE_KEY = `guesstimer.player${slot ? `.${slot}` : ""}`;
const DRAFT_DELAY_MS = 300;

let saved = loadSaved();       // {token, name} from an earlier visit
let welcome = null;            // our identity once joined
let state = null;              // latest state snapshot
let triedToken = false;        // last join attempt used a saved token
let guess = emptyGuess(0);     // what this player has on screen in the current round
let draftTimer = null;

const results = new ResultsView($("#results-root"));
const scoreboard = new ScoreboardView($("#scoreboard-root"));
const finalView = new FinalView($("#final-root"));
let guessMap = null;

const slider = $("#year-slider");
const yearValue = $("#year-value");
const submitBtn = $("#submit-btn");
enableLightbox($("#guess-img"));

const socket = connectSocket("/ws/player", {
  onOpen: () => {
    const token = welcome ? welcome.token : saved.token;
    if (token) {
      triedToken = true;
      socket.send({ type: "join", name: saved.name || "", token });
    } else {
      showJoin();
    }
  },
  onMessage: handleMessage,
  onStatus: (connected) => { $("#conn-banner").hidden = connected; },
  onFatal: (reason) => {
    if (reason === "kicked") {
      forget();
      showMessage("Removed from the game", "The host removed you from the game.", "Join again");
    } else if (reason === "replaced") {
      showMessage("Opened in another window", "This game is now open in another window or tab.", "Play in this window");
    }
  },
});

// --- messages ---------------------------------------------------------------

function handleMessage(message) {
  switch (message.type) {
    case "welcome":
      welcome = message;
      saved = { token: message.token, name: message.name };
      store.set(STORE_KEY, JSON.stringify(saved));
      break;
    case "state":
      state = message;
      render();
      break;
    case "timer":
      setCountdown($("#countdown"), message.remaining_seconds);
      break;
    case "error":
      handleError(message);
      break;
    default:
      break;
  }
}

function handleError({ code, message }) {
  if (code === "kicked" || code === "replaced") return; // handled when the socket closes
  if (!welcome) {
    if (triedToken && code === "game_running") {
      // Our saved seat no longer exists (e.g. server restarted after the game began).
      forget();
      showJoin("The game has already started – wait for the next one.");
      return;
    }
    if (triedToken) forget();
    showJoin(message);
    return;
  }
  if (code === "invalid_guess") {
    guess.submitted = false; // undo the optimistic lock-in
    updateGuessControls();
  } else if (code === "already_submitted") {
    guess.submitted = true;
    updateGuessControls();
  }
  toast(message);
}

// --- views -------------------------------------------------------------------

function showJoin(error = "") {
  triedToken = false;
  showView("join");
  $("#join-error").textContent = error;
  const input = $("#join-name");
  if (!input.value && saved.name) input.value = saved.name;
  input.focus();
}

function showMessage(title, text, actionLabel) {
  showView("message");
  $("#message-title").textContent = title;
  $("#message-text").textContent = text;
  $("#message-action").textContent = actionLabel;
}

$("#message-action").addEventListener("click", () => {
  welcome = null;
  showView("connecting");
  socket.reconnect();
});

$("#join-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const name = $("#join-name").value.trim();
  if (!name) return;
  saved = { token: null, name };
  triedToken = false;
  if (!socket.send({ type: "join", name })) $("#join-error").textContent = "Not connected yet – try again.";
});

function render() {
  if (!welcome || !state) return;
  for (const view of [results, scoreboard, finalView]) view.meId = welcome.player_id;

  switch (state.phase) {
    case "lobby":
      showView("lobby");
      $("#lobby-name").textContent = welcome.name;
      renderPlayerChips($("#lobby-players"), state, { meId: welcome.player_id });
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
      renderFinal();
      break;
    default:
      break;
  }
}

function renderFinal() {
  finalView.update(state);
  if (state.phase === "finished") {
    const winners = finalView.winnerNames(state);
    $("#final-title").textContent = winners.length ? `🎄 ${winners.join(" & ")} wins! 🎄` : "Final results";
  } else {
    $("#final-title").textContent = "And the winner is…";
  }
}

// --- guessing ------------------------------------------------------------------

function emptyGuess(round) {
  return { round, year: null, lat: null, lon: null, submitted: false };
}

function renderGuessing() {
  const { settings, round } = state;
  const me = playersById(state).get(welcome.player_id);

  if (!guessMap) {
    guessMap = new GuessMap($("#guess-map"), settings.map_tile_url, onMapPick);
  }
  guessMap.invalidate();
  if (me) guessMap.setColor(me.color);

  if (guess.round !== round.number) startRound();
  if (state.you && state.you.guess && state.you.guess.submitted) guess.submitted = true;

  $("#round-label").textContent = `Picture ${round.number} of ${round.total}`;
  setCountdown($("#countdown"), state.remaining_seconds);
  const connected = state.players.filter((p) => p.connected);
  const done = connected.filter((p) => p.submitted).length;
  $("#submit-status").textContent = `${done}/${connected.length} submitted`;

  const img = $("#guess-img");
  if (img.getAttribute("src") !== state.picture.image_url) img.src = state.picture.image_url;
  updateGuessControls();
}

function startRound() {
  guess = emptyGuess(state.round.number);
  guessMap.reset();
  const { year_min: min, year_max: max } = state.settings;
  slider.min = min;
  slider.max = max;
  slider.value = Math.round((min + max) / 2);

  // Restore what we had before a page reload / reconnect.
  const restored = state.you && state.you.guess;
  if (restored) {
    guess.year = restored.year;
    guess.lat = restored.lat;
    guess.lon = restored.lon;
    guess.submitted = restored.submitted;
    if (guess.year !== null) slider.value = guess.year;
    if (guess.lat !== null) guessMap.setMarker(guess.lat, guess.lon);
  }
}

function updateGuessControls() {
  const unset = guess.year === null;
  slider.classList.toggle("unset", unset);
  yearValue.classList.toggle("unset", unset);
  yearValue.textContent = unset ? "Move the slider" : String(guess.year);

  const locked = guess.submitted;
  slider.disabled = locked;
  $("#year-minus").disabled = locked;
  $("#year-plus").disabled = locked;
  if (guessMap) guessMap.setEnabled(!locked);

  const complete = guess.year !== null && guess.lat !== null;
  submitBtn.disabled = locked || !complete;
  submitBtn.textContent = locked ? "Locked in ✓" : "Submit guess";

  let hint = "";
  if (locked) hint = "Waiting for the others…";
  else if (guess.lat === null && unset) hint = "Click the map and pick a year.";
  else if (guess.lat === null) hint = "Click the map to place your marker.";
  else if (unset) hint = "Now pick a year.";
  $("#guess-hint").textContent = hint;
}

function onMapPick(lat, lon) {
  if (guess.submitted) return;
  guess.lat = Number(lat.toFixed(5));
  guess.lon = Number(lon.toFixed(5));
  changed();
}

function setYear(year) {
  if (guess.submitted) return;
  const { year_min: min, year_max: max } = state.settings;
  guess.year = Math.min(max, Math.max(min, year));
  slider.value = guess.year;
  changed();
}

slider.addEventListener("input", () => setYear(Number(slider.value)));
$("#year-minus").addEventListener("click", () => setYear((guess.year ?? Number(slider.value)) - 1));
$("#year-plus").addEventListener("click", () => setYear((guess.year ?? Number(slider.value)) + 1));

function changed() {
  updateGuessControls();
  clearTimeout(draftTimer);
  draftTimer = setTimeout(sendDraft, DRAFT_DELAY_MS);
}

function sendDraft() {
  if (!state || state.phase !== "guessing" || guess.submitted) return;
  socket.send({ type: "guess_draft", year: guess.year, lat: guess.lat, lon: guess.lon });
}

submitBtn.addEventListener("click", () => {
  if (guess.year === null || guess.lat === null || guess.submitted) return;
  clearTimeout(draftTimer);
  if (socket.send({ type: "submit", year: guess.year, lat: guess.lat, lon: guess.lon })) {
    guess.submitted = true;
    updateGuessControls();
  } else {
    toast("Not connected – your guess was not sent yet.");
  }
});

// --- storage ---------------------------------------------------------------------

function loadSaved() {
  try {
    const value = JSON.parse(store.get(STORE_KEY) || "{}");
    return { token: value.token || null, name: value.name || "" };
  } catch {
    return { token: null, name: "" };
  }
}

function forget() {
  saved = { token: null, name: saved.name };
  store.set(STORE_KEY, JSON.stringify(saved));
}
