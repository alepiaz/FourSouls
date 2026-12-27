// Draws the scene that the game sends and sends back the number of an offered
// action. It knows no rules: what cannot be chosen is what was not offered.
// It holds no text either: every sentence comes from the scene or from a key.
"use strict";

const key = location.hash.slice(1);
const byId = (id) => document.getElementById(id);
const TEXTS = JSON.parse(byId("texts").textContent);
const FIXED = { PASS: ["P", "page.pass"], END_TURN: ["E", "page.end_turn"] };

let decks = []; // what the start offers, each with the characters to choose from
let scene = null; // null until a game is on the screen
let starting = false; // the start is on the screen, before a game or after one
let picked = ""; // the place chosen first, while its target is still open
let busy = false;
let changedAt = 0;

// A second click this soon was aimed at the table before the last action.
const DOUBLE_CLICK_MS = 500;

function say(name, values = {}) {
  const found = TEXTS[name];
  const sentence = typeof found === "string" ? found : found[values.n === 1 ? "one" : "other"];
  return sentence.replace(/\{(\w+)\}/g, (_, value) => values[value]);
}

function make(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text; // never HTML: names come from the players
  node.className = className;
  return node;
}

async function ask(path, action) {
  const headers = { "X-Seat-Key": key };
  if (action) headers["Content-Type"] = "application/json";
  const body = action && JSON.stringify(action);
  const answer = await fetch(path, { method: action ? "POST" : "GET", headers, body });
  if (answer.status !== 200 && answer.status !== 409) {
    throw Object.assign(new Error(answer.statusText), { status: answer.status });
  }
  return { scene: await answer.json(), refused: answer.status === 409 };
}

function fill(list, options) {
  const before = list.value;
  list.replaceChildren(...options.map((option) => {
    const line = make("option", option.name);
    line.value = option.id;
    return line;
  }));
  if (options.some((option) => option.id === before)) list.value = before;
}

function offerDecks(offered) {
  decks = offered;
  fill(byId("deck"), decks);
  offerCharacters();
}

function offerCharacters() {
  const { characters } = decks.find((deck) => deck.id === byId("deck").value);
  fill(byId("character"), characters); // an empty list sends an empty character
  byId("character-choice").hidden = !characters.length;
}

async function start(event) {
  event.preventDefault();
  if (busy) return;
  busy = true;
  try {
    const answer = await ask("start", {
      name: byId("name").value,
      seed: byId("seed").value,
      deck: byId("deck").value,
      character: byId("character").value,
    });
    byId("message").textContent = answer.refused ? say("page.refused") : "";
    show(answer.scene);
  } catch (error) {
    byId("message").textContent = say(error.status === 400 ? "page.start_refused" : "page.no_answer");
  } finally {
    busy = false;
  }
}

async function send(offer) {
  if (busy) return;
  busy = true;
  try {
    const answer = await ask("act", { revision: scene.revision, number: offer.number });
    byId("message").textContent = answer.refused
      ? say("page.refused")
      : "";
    show(answer.scene);
  } catch {
    byId("message").textContent = say("page.no_answer");
  } finally {
    busy = false;
  }
}

// Offers that start at a place, or that end there once a card is picked.
function offersAt(place) {
  return scene.offers.filter((o) => (picked ? o.at === picked && o.to === place : o.at === place));
}

function choose(place) {
  const offers = offersAt(place);
  if (picked && offers.length === 1) return send(offers[0]);
  if (!picked && offers.length) pick(place);
}

function pick(place) {
  picked = place;
  paint();
  (byId("choices").querySelector("button") || document.body).focus();
}

function goBack() {
  const place = picked;
  picked = "";
  changedAt = performance.now(); // another button moves under the pointer
  paint();
  document.querySelector(`[data-place="${place}"]`)?.focus();
}

function spotButton(spot, where, className = "") {
  const open = offersAt(spot.place).length > 0;
  const button = make("button", "", `spot ${className}`);
  button.type = "button";
  button.dataset.place = spot.place;
  button.append(make("strong", spot.name));
  if (spot.note) button.append(make("span", spot.note));
  const isPicked = spot.place === picked;
  let state = "";
  if (isPicked) state = say("page.state_picked");
  else if (open) state = say(picked ? "page.state_target" : "page.state_open");
  if (state) {
    button.classList.add(isPicked ? "picked" : "open");
    button.append(make("span", state, "tag"));
  }
  button.setAttribute("aria-label", [spot.name, where, spot.note, state].filter(Boolean).join(", "));
  const read = () => { byId("details").textContent = spot.details || `${spot.name}\n${spot.note}`; };
  button.addEventListener("focus", read);
  button.addEventListener("mouseenter", read);
  button.addEventListener("click", () => choose(spot.place));
  return button;
}

function row(title, spots, where = title) {
  const box = make("div");
  box.append(make("h3", title));
  const cards = make("div", "", "row");
  cards.append(...spots.map((spot) => spotButton(spot, where)));
  if (!spots.length) cards.append(make("span", say("page.no_cards")));
  box.append(cards);
  return box;
}

function seatBox(player) {
  const name = player.you ? say("page.you", { name: player.name }) : player.name;
  const note = [player.roles, player.stats].filter(Boolean).join(". ");
  const box = make("div", "", "seat-box");
  box.append(
    spotButton({ place: player.place, name, note }, say("page.where_player"), "seat"),
    row(say(player.you ? "page.row_own_cards" : "page.row_player_cards"), player.cards),
  );
  return box;
}

function choiceButton(offer) {
  const button = make("button", offer.text);
  button.type = "button";
  button.dataset.offer = offer.number;
  button.addEventListener("click", () => send(offer));
  return button;
}

function paintChoices() {
  const free = scene.offers.filter((o) => !FIXED[o.kind]);
  // A decision lists every answer. Otherwise the list has what the table lacks.
  const listed = picked
    ? free.filter((o) => o.at === picked)
    : free.filter((o) => scene.question || !o.at);
  let hint = say("page.hint_waiting", { status: scene.status });
  if (scene.outcome) hint = scene.outcome;
  else if (scene.question) hint = say("page.hint_question", scene);
  else if (picked) hint = say("page.hint_picked");
  else if (scene.your_turn) hint = say("page.hint_choose");
  byId("hint").textContent = hint;
  byId("choices").replaceChildren(...listed.map(choiceButton));
  if (picked) {
    const back = make("button", say("page.go_back"));
    back.type = "button";
    back.addEventListener("click", goBack);
    byId("choices").append(back);
  }
  byId("fixed").replaceChildren(...Object.entries(FIXED).map(([kind, [letter, text]]) => {
    const offer = scene.offers.find((o) => o.kind === kind);
    const button = make("button", `${letter} · ${say(text)}`);
    button.type = "button";
    button.dataset.kind = kind;
    button.disabled = !offer;
    button.title = offer ? "" : say("page.not_offered");
    if (offer) button.addEventListener("click", () => send(offer));
    return button;
  }));
}

// Digits go to the open choice, or to the cards that can be chosen now.
function numbered() {
  const listed = [...byId("choices").querySelectorAll("[data-offer]")];
  if (picked || scene.question) return listed;
  return [...listed, ...byId("table").querySelectorAll(".open")];
}

function paint() {
  const others = scene.players.filter((p) => !p.you);
  const own = scene.players.find((p) => p.you);
  byId("status").textContent = say("page.status", scene);
  byId("table").dataset.active = scene.players.findIndex((p) => p.active);
  byId("opponents").replaceChildren(...others.map(seatBox));
  byId("shared").replaceChildren(
    row(say("page.row_monsters"), scene.monsters, say("page.where_monster")),
    row(say("page.row_shop"), scene.shop, say("page.where_shop")),
    row(say("page.row_decks"), scene.piles, ""),
    ...(scene.others.length ? [row(say("page.row_other_cards"), scene.others)] : []),
  );
  byId("own").replaceChildren(row(say("page.row_hand"), scene.hand, say("page.where_hand")), seatBox(own));
  byId("stack").replaceChildren(
    ...(scene.stack.length
      ? scene.stack.map((entry) => spotButton(entry, say("page.where_stack")))
      : [make("p", say("page.stack_empty"))]),
  );
  byId("notes").replaceChildren(...scene.notes.map((line) => make("li", line)));
  byId("happened").replaceChildren(...scene.happened.map((line) => make("li", line)));
  paintChoices();
  numbered().slice(0, 9).forEach((button, index) => {
    button.prepend(make("span", `${index + 1} `, "digit"));
    button.setAttribute("aria-keyshortcuts", String(index + 1));
  });
}

// Shows the start, the table, or the table of a finished game below its result.
function turnTo(start) {
  starting = start;
  changedAt = performance.now();
  byId("start").hidden = !start;
  document.querySelector("main").hidden = document.querySelector("footer").hidden = start;
  byId("ending").hidden = start || !scene.ending;
  if (!start) return;
  byId("status").textContent = say("page.start_title");
  byId("name").focus();
}

function show(next) {
  if (next.start) {
    byId("seed").value = next.start.seed;
    offerDecks(next.start.decks);
    turnTo(true);
    return;
  }
  const focused = document.activeElement?.dataset?.place;
  scene = next;
  turnTo(false);
  picked = "";
  paint();
  if (scene.ending) {
    byId("status").textContent = byId("outcome").textContent = scene.outcome;
    byId("ending-note").textContent = scene.ending.note;
    byId("again").hidden = !scene.ending.decks.length;
    if (scene.ending.decks.length) offerDecks(scene.ending.decks); // for a new game
    byId("outcome").focus(); // not the button: a last Enter must not press it
    return;
  }
  // Keep the place where the person was if it still offers something.
  const again = focused && document.querySelector(`[data-place="${focused}"].open`);
  const answer = byId("choices").querySelector("button");
  const card = byId("table").querySelector(".open");
  const fixed = byId("fixed").querySelector("button:enabled");
  ((scene.question && answer) || again || card || answer || fixed)?.focus();
}

// Only a mouse click has a detail. Keys choose as fast as the person likes.
document.addEventListener("click", (event) => {
  if (event.detail > 0 && performance.now() - changedAt < DOUBLE_CLICK_MS) {
    event.stopPropagation();
    event.preventDefault(); // or the click would still send the start
  }
}, true);

document.addEventListener("keydown", (event) => {
  // A held key acts once. Without this the browser clicks at every repeat.
  if (event.repeat && (event.key === "Enter" || event.key === " ")) event.preventDefault();
  if (!scene || starting || event.ctrlKey || event.altKey || event.metaKey || event.repeat) return;
  const letter = event.key.toUpperCase();
  const fixed = Object.entries(FIXED).find(([, [name]]) => name === letter);
  if (event.key === "Escape" && picked) goBack();
  else if (fixed) document.querySelector(`[data-kind="${fixed[0]}"]:enabled`)?.click();
  else if (/^[1-9]$/.test(event.key)) numbered()[Number(event.key) - 1]?.click();
});

byId("start").addEventListener("submit", start);
byId("deck").addEventListener("change", offerCharacters);
byId("again").addEventListener("click", () => {
  byId("seed").value = ""; // the same seed would give the same cards
  turnTo(true);
});

async function refresh() {
  if (busy || starting || (scene && (scene.your_turn || scene.outcome))) return;
  try {
    const answer = await ask("scene");
    if (!busy && !starting && answer.scene.revision !== scene?.revision) show(answer.scene);
  } catch {
    byId("message").textContent = say("page.no_seat");
  }
}

refresh();
setInterval(refresh, 1000);
