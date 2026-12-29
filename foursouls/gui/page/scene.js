// Draws the scene that the game sends and sends back the number of an offered
// action. It knows no rules: what cannot be chosen is what was not offered.
// It holds no text either: every sentence comes from the scene or from a key.
"use strict";

const key = location.hash.slice(1);
const byId = (id) => document.getElementById(id);
const TEXTS = JSON.parse(byId("texts").textContent);
const BLANK = "blank.svg"; // for a card without an image
const FIXED = { END_TURN: "E", PASS: "P" }; // the key of each button

let decks = []; // what the start offers, each with the characters to choose from
let scene = null; // null until a game is on the screen
let starting = false; // the start is on the screen, before a game or after one
let picked = ""; // the place chosen first, while its target is still open
let busy = false;
let changedAt = 0;
let endStory = null; // while the new lines come one at a time, what ends it
let silent = null; // the card that the page focused itself: its details stay closed

// A second click this soon was aimed at the table before the last action.
const DOUBLE_CLICK_MS = 500;

// How long each kind of line stays alone, before the next one. A long story goes
// faster, so that it never takes more than the last number.
const PACE_MS = { turn: 900, plain: 1100, die: 1700, harm: 1700, death: 2400 };
const LONGEST_STORY_MS = 15000;

// Quick at first, then it settles.
const SETTLE = "cubic-bezier(.16, 1, .3, 1)";

// The deck that a new card of each zone comes from.
// A new card of a player has none: it may be a soul or a curse that was already theirs.
const DECK_OF = { hand: "pile:loot", shop: "pile:treasure", monster: "pile:monster" };

const SVG = "http://www.w3.org/2000/svg";
const ICONS = {
  hp: "M8,14.5L1.8,8.2A3.7,3.7,0,0,1,8,3.6A3.7,3.7,0,0,1,14.2,8.2z",
  dice: "M4,1.5h8a2.5,2.5,0,0,1,2.5,2.5v8a2.5,2.5,0,0,1-2.5,2.5H4a2.5,2.5,0,0,1-2.5-2.5V4a2.5,2.5,0,0,1,2.5-2.5zM5,3.7a1.3,1.3,0,1,0,.01,0zM8,6.7a1.3,1.3,0,1,0,.01,0zM11,9.7a1.3,1.3,0,1,0,.01,0z",
  attack: "M14.5,1.5L13.9,5L7.6,11.3L4.7,8.4L11,2.1zM3.3,8.2L7.8,12.7L6.7,13.8L5.2,12.3L2.9,14.6L1.4,13.1L3.7,10.8L2.2,9.3z",
  loot: "M4.5,1h7a1.5,1.5,0,0,1,1.5,1.5v11a1.5,1.5,0,0,1-1.5,1.5h-7a1.5,1.5,0,0,1-1.5-1.5v-11a1.5,1.5,0,0,1,1.5-1.5zM8,4.5L5.7,8L8,11.5L10.3,8z",
  soul: "M8,.8C9.5,3.4,13.8,5.8,13.8,10A5.8,5.5,0,0,1,2.2,10C2.2,5.8,6.5,3.4,8,.8zM5.6,7.6a1.3,1.8,0,1,0,.01,0zM10.4,7.6a1.3,1.8,0,1,0,.01,0zM8,12a1.6,1,0,1,0,.01,0z",
  turn: "M3,1h1.8v14H3zM5.8,2l8.2,3.5L5.8,9z",
};

// The nine places of a face, by rows, and the ones that have a dot.
const PIPS = { 1: [4], 2: [2, 6], 3: [2, 4, 6], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8] };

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
  let answer;
  try {
    answer = await ask("start", {
      name: byId("name").value,
      seed: byId("seed").value,
      deck: byId("deck").value,
      character: byId("character").value,
    });
    byId("message").textContent = answer.refused ? say("page.refused") : "";
    show(answer.scene);
  } catch (error) {
    if (answer) showBroken(error);
    else byId("message").textContent = say(error.status === 400 ? "page.start_refused" : "page.no_answer");
  } finally {
    busy = false;
  }
}

async function send(offer) {
  if (busy) return;
  busy = true;
  let answer;
  try {
    answer = await ask("act", { revision: scene.revision, number: offer.number });
    byId("message").textContent = answer.refused
      ? say("page.refused")
      : "";
    // The table before the choice stays until its story is told.
    if (!answer.refused) await tellStory(answer.scene.happened);
    show(answer.scene);
  } catch (error) {
    if (answer) showBroken(error);
    else byId("message").textContent = say("page.no_answer");
  } finally {
    busy = false;
  }
}

// The game did answer, so the fault is in this script.
function showBroken(error) {
  console.error(error);
  byId("message").textContent = say("page.broken");
}

// Offers that start at a place, or that end there once a card is picked.
function offersAt(place) {
  return scene.offers.filter((o) => (picked ? o.at === picked && o.to === place : o.at === place));
}

function choose(place) {
  const offers = offersAt(place);
  if (busy) return;
  if (picked && offers.length === 1) return send(offers[0]);
  if (!picked && offers.length) pick(place);
}

function pick(place) {
  picked = place;
  paint();
  (byId("choices").querySelector("button") || document.body).focus();
}

// A focus that the page moves itself opens no box: nobody asked to read.
function focusQuietly(node) {
  silent = node;
  node.focus();
}

function goBack() {
  const place = picked;
  picked = "";
  changedAt = performance.now(); // another button moves under the pointer
  paint();
  const card = document.querySelector(`[data-place="${place}"]`);
  if (card) focusQuietly(card);
}

// The scene sends facts as one sentence; one line or chip for each reads faster.
function facts(note) {
  const box = make("span", "", "facts");
  box.append(...note.split(", ").map((fact) => make("span", fact)));
  return box;
}

// With a mouse or a keyboard the details are a box beside the card. On a phone they
// stay in their place below the table.
function readBeside(button) {
  if (!matchMedia("(hover: hover) and (min-width: 801px)").matches) return;
  // A card that still moves is not where it will be: the box waits for it.
  const moving = button.getAnimations();
  if (moving.length) {
    stopReading();
    Promise.allSettled(moving.map((animation) => animation.finished)).then(() => {
      if (!button.matches(":focus-visible, :hover")) return;
      button.read(); // a still mouse may have written the text of another card
      readBeside(button);
    });
    return;
  }
  const box = byId("reading");
  const card = button.getBoundingClientRect();
  const right = card.right + 14;
  // The box of a card of the table stays clear of the choices beside it.
  const side = document.querySelector("aside").getBoundingClientRect().left;
  const fits = right + box.offsetWidth <= (card.right < side ? side : innerWidth - 8);
  box.style.left = `${fits ? right : Math.max(8, card.left - 14 - box.offsetWidth)}px`;
  box.style.top = `${Math.max(8, Math.min(card.top, innerHeight - box.offsetHeight - 8))}px`;
  box.classList.add("shown");
}

function stopReading() {
  byId("reading").classList.remove("shown");
}

function icon(shape, className) {
  const drawing = document.createElementNS(SVG, "svg");
  drawing.setAttribute("viewBox", "0 0 16 16");
  drawing.setAttribute("class", className);
  drawing.setAttribute("aria-hidden", "true"); // what it shows is said in words
  drawing.append(document.createElementNS(SVG, "path"));
  drawing.firstChild.setAttribute("d", shape);
  return drawing;
}

// The current numbers. A drawn card has each with the icon that the cards print.
// On an image each one lies on the printed number, on paper copied from the card.
function numbersOf(list, image) {
  const box = make("span", "", "facts");
  box.classList.add("numbers");
  box.classList.toggle("fight", list.some(({ kind }) => kind === "dice"));
  if (image) box.style.setProperty("--art", artOf(image));
  box.append(...list.map(({ kind, value, low, kept }) => {
    const number = make("span", "", kind);
    number.classList.toggle("low", Boolean(low));
    number.classList.toggle("kept", Boolean(kept));
    const written = make("b", image && kept ? value.slice(0, -1) : value);
    if (image && kept) written.append(make("span", value.slice(-1), "unseen"));
    number.append(icon(ICONS[kind], ""), written);
    return number;
  }));
  return box;
}

function artOf(image) {
  return ["url(", image, ")"].join("");
}

// The symbol of a soul: copied from a card in sight that prints it, or else ours.
function soulSymbol(className) {
  const printed = [...scene.players.flatMap((player) => player.cards), ...scene.monsters]
    .find((spot) => spot.ghost && spot.image && spot.image !== BLANK);
  if (!printed) return icon(ICONS.soul, className);
  const copy = make("span", "", className);
  copy.classList.add("printed");
  copy.style.setProperty("--art", artOf(printed.image));
  return copy;
}

// The name of the card is beside it, for a screen reader too.
function picture(address) {
  const image = make("img");
  image.alt = "";
  image.decoding = "sync"; // or a card drawn again would blink
  image.draggable = false; // or a click that moves a little would be lost
  image.src = address;
  return image;
}

// The back of a deck and a blank card have nothing to read.
function enlarge(spot) {
  const box = byId("large");
  box.hidden = !spot.image || spot.image === BLANK || spot.place.startsWith("pile:");
  if (box.hidden) return;
  byId("enlarged").src = spot.image;
  box.dataset.card = cardOf(spot);
  const numbers = spot.numbers?.length ? [numbersOf(spot.numbers, spot.image)] : [];
  byId("large-numbers").replaceChildren(...numbers);
}

function cardOf(spot) {
  return spot.image?.split("/")[1] ?? "";
}

// The thickness of a deck or a discard grows with its cards.
function deepen(button, size) {
  const layers = Math.min(10, Math.ceil(size / 7)); // not wider than a gap
  button.dataset.depth = layers;
  button.style.setProperty("--depth", layers);
  button.style.setProperty("--edges", Array.from({ length: layers }, (_, n) =>
    [`${n + 1}px`, `${n + 1}px`, 0, `var(--edge-${n % 2})`].join(" ")).join(", ") || "0 0 transparent");
}

function spotButton(spot, where) {
  const open = offersAt(spot.place).length > 0;
  const button = make("button", "", `spot ${spot.look ?? ""}`);
  button.type = "button";
  button.dataset.place = spot.place;
  const pictured = spot.image && spot.image !== BLANK;
  if (spot.image) {
    button.append(picture(spot.image));
    button.classList.add(pictured ? "pictured" : "blank");
    button.dataset.card = cardOf(spot);
  }
  button.append(make("strong", spot.name));
  // An image draws its own words. An entry of the stack shows only a thumbnail.
  if (spot.face?.length && (!pictured || spot.place.startsWith("stack:"))) {
    const words = make("span", "", "facts");
    words.append(...spot.face.map((word) => make("span", word)));
    button.append(words);
  }
  if (spot.worth && !pictured) {
    button.append(soulSymbol("symbol"));
    if (spot.worth > 1) button.append(make("span", say("page.worth", { n: spot.worth }), "worth"));
  }
  if (spot.numbers?.length) button.append(numbersOf(spot.numbers, pictured ? spot.image : ""));
  for (const [name, count] of spot.counters ?? []) {
    const token = make("span", count, "counter");
    token.title = name;
    button.append(token);
  }
  if (spot.size !== undefined && /^(pile|discard):/.test(spot.place)) deepen(button, spot.size);
  // A card is lit or not. Only a screen reader is told in words.
  const isPicked = spot.place === picked;
  let state = "";
  if (isPicked) state = say("page.state_picked");
  else if (open) state = say(picked ? "page.state_target" : "page.state_open");
  if (state) button.classList.add(isPicked ? "picked" : "open");
  button.setAttribute("aria-label", [spot.name, where, spot.note, state, spot.why].filter(Boolean).join(", "));
  const read = () => {
    byId("why").textContent = spot.why ?? "";
    byId("details").textContent = spot.details || `${spot.name}\n${spot.note}`;
    enlarge(spot);
  };
  button.read = read;
  button.addEventListener("focus", () => {
    read();
    if (button !== silent && button.matches(":focus-visible")) readBeside(button);
  });
  button.addEventListener("mouseenter", () => { read(); readBeside(button); });
  button.addEventListener("mouseleave", stopReading);
  button.addEventListener("blur", () => {
    // A window that loses the focus blurs its card too: that card keeps it.
    if (silent === button && document.activeElement !== button) silent = null;
    stopReading();
  });
  button.addEventListener("click", () => choose(spot.place));
  return button;
}

function row(title, spots, where = title, empty = say("page.no_cards"), extra = null) {
  const box = make("div");
  const heading = make("h3", title);
  if (extra) heading.append(extra);
  box.append(heading);
  const cards = make("div", "", "row");
  // A deck and its discard are named by themselves: they are in no row of cards.
  cards.append(...spots.map((spot) => spotButton(spot, /^(pile|discard):/.test(spot.place) ? "" : where)));
  if (!spots.length) cards.append(make("span", empty));
  box.append(cards);
  return box;
}

function deckSpot(place) {
  return [...scene.piles, ...scene.discards].filter((spot) => spot.place === place);
}

// The middle of the table, set like the real one: the bonus souls, the loot deck
// above its discard, then a row each for treasure and monsters: discard, deck, cards.
function middle() {
  const bonus = scene.others.filter((spot) => spot.place.startsWith("bonus:"));
  const rest = scene.others.filter((spot) => !bonus.includes(spot));
  const area = (name, ...rows) => {
    const box = make("div", "", name);
    box.append(...rows);
    return box;
  };
  return [
    ...(bonus.length ? [area("bonus-area", row(say("page.row_bonus"), bonus))] : []),
    area("loot-area", row(say("page.row_loot"), [...deckSpot("pile:loot"), ...deckSpot("discard:loot")], "")),
    area(
      "board",
      row(say("page.row_shop"), [...deckSpot("discard:treasure"), ...deckSpot("pile:treasure"), ...scene.shop], say("page.where_shop")),
      row(say("page.row_monsters"), [...deckSpot("discard:monster"), ...deckSpot("pile:monster"), ...scene.monsters], say("page.where_monster")),
    ),
    ...(rest.length ? [area("rest-area", row(say("page.row_other_cards"), rest))] : []),
  ];
}

// A number that the page compares after a choice, to show that it changed.
function tally(key, className) {
  const box = make("span", "", className);
  box.dataset.count = key;
  return box;
}

// The cards that a player holds against the most they keep at the end of a turn.
function held(player) {
  const box = tally(`hand:${player.name}`, "held");
  const over = player.hand > player.hand_limit;
  box.classList.toggle("over", over);
  const count = make("b", say("page.hand_count", { n: player.hand, limit: player.hand_limit }));
  count.setAttribute("aria-hidden", "true");
  const said = say("page.hand_said", { n: player.hand, limit: player.hand_limit });
  box.append(icon(ICONS.loot, ""), count, make("span", over ? said + say("page.hand_over") : said, "unseen"));
  return box;
}

function drawn(tag, className, values) {
  const node = document.createElementNS(SVG, tag);
  if (className) node.setAttribute("class", className);
  for (const [name, value] of Object.entries(values)) node.setAttribute(name, value);
  return node;
}

// How far each coin of a pile lies from its middle: uneven, and always the same.
const SHIFTS = [0, 1.6, -1, .8, -1.7, .3, -.5];

// Seen a little from above, each coin lies on the one below it: the later one is
// drawn over the earlier one.
function coinPile(count) {
  const step = 3.4;
  const height = 14 + Math.max(0, count - 1) * step;
  const pile = drawn("svg", "coin-pile", { width: 28, height, viewBox: [0, 0, 28, height].join(" ") });
  pile.setAttribute("aria-hidden", "true");
  if (!count) return pile;
  pile.append(drawn("ellipse", "shade", { cx: 15, cy: height - 4.5, rx: 12.5, ry: 4 }));
  for (let n = 0; n < count; n += 1) {
    const x = 14 + SHIFTS[n % SHIFTS.length];
    const y = height - 8 - n * step;
    const coin = drawn("g", "coin", {});
    coin.append(
      drawn("path", "edge", { d: `M${x - 11},${y}v3.2a11,4.6,0,0,0,22,0v-3.2z` }),
      drawn("path", "gleam", { d: `M${x - 7},${y + 4}v2.6` }),
      drawn("ellipse", "top", { cx: x, cy: y, rx: 11, ry: 4.6 }),
      drawn("ellipse", "rim", { cx: x, cy: y, rx: 7.4, ry: 2.7 }),
    );
    pile.append(coin);
  }
  return pile;
}

// A pile of coins as high as the player is rich, with the number beside it.
function coins(player) {
  const box = tally(`cents:${player.name}`, "coins");
  box.append(coinPile(Math.min(player.cents, 16)), make("b", say("page.cents", { n: player.cents })));
  return box;
}

// The won cards lie behind the character, each a little lower than the one before,
// so that the bottom strip of each shows. Without a soul they take no room.
function soulsOf(souls, where) {
  const fan = make("div", "", "won");
  fan.append(...souls.map((soul, index) => {
    const card = spotButton(soul, where);
    card.style.zIndex = 8 - index;
    return card;
  }));
  return fan;
}

// The total of souls stands beside them. A screen reader hears it also at zero.
function soulTotal(player) {
  const count = tally(`souls:${player.name}`, "total");
  const number = make("b", player.souls);
  number.setAttribute("aria-hidden", "true");
  const said = say("page.souls", { n: player.souls, goal: player.goal });
  const spoken = make("span", said, "unseen");
  if (player.souls) count.append(soulSymbol("symbol"), number, spoken);
  else {
    count.classList.add("unseen");
    count.append(number, spoken);
  }
  return count;
}

// Who sits here: the name, a flag for the owner of the turn, a light on who must act.
function whoIs(player, name) {
  const box = make("div", "", "who");
  const heading = make("h3", name);
  const signs = make("span", "", "signs");
  signs.setAttribute("aria-hidden", "true");
  if (player.acting) signs.append(make("span", "", "lamp"));
  if (player.active) signs.append(icon(ICONS.turn, "turn-token"));
  box.append(heading, signs, make("p", player.roles, "unseen"), coins(player));
  return box;
}

function seatBox(player) {
  const name = player.you ? say("page.you", { name: player.name }) : player.name;
  const character = player.has_character
    ? player.cards[0]
    : { place: player.place, name: player.name, note: player.stats };
  const rest = player.cards.slice(player.has_character ? 1 : 0);
  const gear = rest.filter((card) => !card.worth);
  const box = make("div", "", "seat-box");
  box.dataset.seat = player.place;
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", name);
  const champion = make("div", "", "champion");
  const lead = make("div", "", "lead");
  const souls = rest.filter((card) => card.worth);
  lead.append(spotButton(character, say("page.where_character", { name: player.name })));
  if (souls.length) lead.append(soulsOf(souls, say("page.where_soul", { name: player.name })));
  champion.append(lead, soulTotal(player));
  const title = say(player.you ? "page.row_own_cards" : "page.row_player_cards");
  const items = make("div", "", "row");
  items.classList.add("gear");
  items.append(...gear.map((card) => spotButton(card, title)));
  box.append(whoIs(player, name), champion, items);
  if (!player.you) box.append(held(player));
  return box;
}

function choiceButton(offer) {
  const button = make("button", offer.text);
  button.type = "button";
  button.dataset.offer = offer.number;
  button.addEventListener("click", () => send(offer));
  return button;
}

function fixedButton(kind) {
  const offer = scene.offers.find((o) => o.kind === kind);
  const button = make("button");
  button.append(make("kbd", FIXED[kind]), make("span", offer ? offer.text : say("page.end_turn")));
  button.type = "button";
  button.dataset.kind = kind;
  button.disabled = !offer;
  button.title = offer ? "" : say("page.not_offered");
  if (offer) button.addEventListener("click", () => send(offer));
  return button;
}

function dieFace(value, className) {
  const die = make("div", PIPS[value] ? "" : value, `face ${className}`);
  die.dataset.value = value;
  for (let place = 0; PIPS[value] && place < 9; place += 1) {
    die.append(make("span", "", PIPS[value].includes(place) ? "pip" : ""));
  }
  return die;
}

// Shows sentences beside big dice. A die that changed has its old face before.
function stage(lines) {
  byId("now").textContent = lines.map((line) => line.text).join(" ");
  byId("stage").dataset.kind = lines.length ? lines[lines.length - 1].kind : "";
  byId("dice").replaceChildren(...lines.flatMap(({ die }) =>
    die.map((value, index) => dieFace(value, index < die.length - 1 ? "old" : ""))));
}

function calm() {
  return matchMedia("(prefers-reduced-motion: reduce)").matches;
}

// The die tumbles through other faces and stops on its own.
function rollDie(value) {
  const die = byId("dice").querySelector(".face");
  if (calm() || !die || !PIPS[value]) return;
  const faces = [2, 0, 3, 1].map((step) => dieFace(((value + step) % 6) + 1, ""));
  const last = [...die.children];
  faces.forEach((face, index) => {
    setTimeout(() => die.replaceChildren(...face.children), index * 80);
  });
  setTimeout(() => die.replaceChildren(...last), faces.length * 80);
  die.animate(
    [{ transform: "translateX(-1.5rem) rotate(-270deg)" }, { transform: "none" }],
    { duration: 480, easing: SETTLE },
  );
}

// What was on the table, to show after a change how each card got to its place.
function tableNow() {
  const spots = [...document.querySelectorAll(".spot")].map((spot) => ({
    place: spot.dataset.place,
    name: spot.querySelector("strong").textContent,
    box: spot.getBoundingClientRect(),
    tapped: spot.classList.contains("exhausted"),
    facts: [...spot.querySelectorAll(".facts > span")].map((fact) => fact.textContent),
  }));
  const counts = new Map([...document.querySelectorAll("[data-count]")]
    .map((count) => [count.dataset.count, count.textContent]));
  return { spots, counts };
}

// Moves each card from where it was, or from its deck. The scene has no identity for
// a card, but two cards with one name look the same, so the name is enough.
function showChanges(before) {
  for (const count of document.querySelectorAll("[data-count]")) {
    const old = before.counts.get(count.dataset.count);
    if (old !== undefined && old !== count.textContent) count.classList.add("changed");
  }
  const left = [...before.spots];
  const take = (test) => left.splice(left.findIndex(test), left.some(test) ? 1 : 0)[0];
  const spots = [...document.querySelectorAll(".spot")].map((spot) => {
    const name = spot.querySelector("strong").textContent;
    const { place } = spot.dataset;
    return { spot, name, place, from: take((old) => old.place === place && old.name === name) };
  });
  const turned = spots.filter(({ spot, from }) => from && from.tapped !== spot.classList.contains("exhausted"));
  const rows = new Set(turned.map(({ spot }) => spot.parentElement));
  for (const { spot, name, place, from } of spots) {
    const zone = place.split(":")[0];
    const old = from
      ?? take((other) => other.name === name)
      ?? (zone === "stack" ? take((other) => other.place.startsWith("hand:") && name.includes(other.name)) : null);
    if (old) {
      spot.querySelectorAll(".facts > span").forEach((fact, index) => {
        if (zone !== "pile" && old.facts.length && old.facts[index] !== fact.textContent) fact.classList.add("changed");
      });
    }
    const deck = DECK_OF[zone.replace(/\d/, "")];
    const start = old ?? before.spots.find((other) => other.place === deck);
    if (calm() || !start) continue;
    if (old && old.tapped !== spot.classList.contains("exhausted")) {
      spot.animate([{ rotate: old.tapped ? "90deg" : "0deg" }, {}], { duration: 420, easing: SETTLE });
    }
    const to = spot.getBoundingClientRect();
    const x = start.box.x + start.box.width / 2 - to.x - to.width / 2;
    const y = start.box.y + start.box.height / 2 - to.y - to.height / 2;
    // A card that kept its place moves only to make room for one beside it.
    if (from && (Math.abs(x) < 4 || !rows.has(spot.parentElement))) continue;
    const away = [x, y].map((n) => `${n}px`).join(" ");
    spot.animate(
      [{ translate: away, zIndex: 2, opacity: old ? 1 : 0.4 }, { zIndex: 2, opacity: 1 }],
      { duration: 420, easing: SETTLE },
    );
  }
}

function addLine(line, className) {
  const list = byId("happened");
  list.append(make("li", line.text, `${line.kind} ${className}`));
  list.scrollTop = list.scrollHeight;
}

// Tells the new lines one at a time. A click, a key or Skip shows them all.
async function tellStory(lines) {
  for (const line of byId("happened").children) line.classList.remove("new");
  const pace = lines.slice(0, -1).map((line) => PACE_MS[line.kind]); // the table follows the last
  const hurry = Math.min(1, LONGEST_STORY_MS / pace.reduce((sum, ms) => sum + ms, 0));
  let ended = false;
  const skipped = new Promise((resolve) => { endStory = () => { ended = true; resolve(); }; });
  byId("skip").hidden = lines.length < 2;
  document.querySelector("main").setAttribute("aria-busy", "true");
  for (const [index, line] of lines.entries()) {
    addLine(line, "new");
    const shown = byId("dice").querySelector(".face:not(.old)")?.dataset.value;
    stage([line]);
    // A die that is already in sight was rolled before, so it stays still.
    const rolls = !ended && line.die.length === 1 && shown !== String(line.die[0]);
    if (rolls) rollDie(line.die[0]);
    if (index === lines.length - 1) {
      if (rolls && !calm()) await Promise.race([skipped, new Promise((resolve) => { setTimeout(resolve, 600); })]);
      break;
    }
    if (!ended) {
      await Promise.race([skipped, new Promise((resolve) => { setTimeout(resolve, pace[index] * hurry); })]);
    }
  }
  endStory = null;
  byId("skip").hidden = true;
  document.querySelector("main").removeAttribute("aria-busy");
}

function paintStory() {
  byId("happened").replaceChildren();
  scene.earlier.forEach((line) => addLine(line, ""));
  scene.happened.forEach((line) => addLine(line, "new"));
  // At rest it has the dice that wait, or else the last thing that happened.
  stage(scene.dice.length ? scene.dice : [...scene.earlier, ...scene.happened].slice(-1));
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
  // Nothing that was sent can be undone, so say it before.
  let final = "";
  if (picked) final = say("page.final_picked");
  else if (scene.question) final = say("page.final_answer");
  else if (scene.offers.length) final = say("page.final_button");
  byId("final").textContent = final;
  byId("choices").replaceChildren(...listed.map(choiceButton));
  if (picked) {
    const back = make("button", say("page.go_back"));
    back.type = "button";
    back.addEventListener("click", goBack);
    byId("choices").append(back);
  }
  // End turn keeps its place, so that a click meant for a pass never ends a turn.
  const pass = scene.offers.find((o) => o.kind === "PASS");
  byId("fixed").replaceChildren(fixedButton("END_TURN"), ...(pass ? [fixedButton("PASS")] : []));
  byId("pass-note").hidden = !pass;
}

// Digits go to the open choice, or to the cards that can be chosen now.
function numbered() {
  const listed = [...byId("choices").querySelectorAll("[data-offer]")];
  if (picked || scene.question) return listed;
  return [...listed, ...openCards()];
}

// The cards that can be chosen, in the order of the page. A deck takes its digit
// after the cards of its row that can be chosen.
function openCards() {
  const open = [...byId("table").querySelectorAll(".open")];
  const rank = open.map((card, index) => (card.dataset.place.startsWith("pile:")
    ? open.findLastIndex((other) => other.parentElement === card.parentElement) + 0.5
    : index));
  return open.map((_, index) => index).sort((a, b) => rank[a] - rank[b]).map((index) => open[index]);
}

function paint() {
  stopReading(); // its card is about to be drawn again
  const others = scene.players.filter((p) => !p.you);
  const own = scene.players.find((p) => p.you);
  byId("status").textContent = say("page.status", scene);
  byId("table").dataset.active = scene.players.findIndex((p) => p.active);
  byId("opponents").replaceChildren(...others.map(seatBox));
  byId("shared").replaceChildren(...middle());
  // The hand is last, at the edge of the table nearest to its player.
  byId("own").replaceChildren(
    seatBox(own),
    row(say("page.row_hand"), scene.hand, say("page.where_hand"), say("page.hand_empty"), held(own)),
  );
  byId("stack").replaceChildren(
    ...(scene.stack.length
      ? scene.stack.map((entry) => spotButton(entry, say("page.where_stack")))
      : [make("p", say("page.stack_empty"))]),
  );
  byId("notes").replaceChildren(...scene.notes.map((line) => make("li", line)));
  paintStory();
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
  const before = scene && !starting && !scene.outcome ? tableNow() : null;
  scene = next;
  turnTo(false);
  picked = "";
  paint();
  if (before) showChanges(before);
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
  const card = openCards()[0];
  const fixed = byId("fixed").querySelector("button:enabled");
  const target = (scene.question && answer) || again || card || answer || fixed;
  if (target) focusQuietly(target);
}

// Only a mouse click has a detail. Keys choose as fast as the person likes.
document.addEventListener("click", (event) => {
  if (endStory) {
    event.stopPropagation();
    event.preventDefault();
    endStory();
  } else if (event.detail > 0 && performance.now() - changedAt < DOUBLE_CLICK_MS) {
    event.stopPropagation();
    event.preventDefault(); // or the click would still send the start
  }
}, true);

document.addEventListener("keydown", (event) => {
  // A held key acts once. Without this the browser clicks at every repeat.
  if (event.repeat && (event.key === "Enter" || event.key === " ")) event.preventDefault();
  if (!scene || starting || event.ctrlKey || event.altKey || event.metaKey || event.repeat) return;
  if (endStory) {
    if (event.key === "Tab" || event.key === "Shift") return;
    event.preventDefault(); // it must not choose on the table that comes after
    endStory();
    return;
  }
  const letter = event.key.toUpperCase();
  const fixed = Object.entries(FIXED).find(([, name]) => name === letter);
  if (event.key === "Escape") stopReading();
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
  let next;
  try {
    next = (await ask("scene")).scene;
  } catch {
    byId("message").textContent = say("page.no_seat");
    return;
  }
  if (busy || starting || next.revision === scene?.revision) return;
  // Someone else has acted: tell only what this page has not shown yet.
  try {
    if (scene && !next.start) {
      busy = true;
      await tellStory(next.happened.slice(scene.happened.length));
    }
    show(next);
  } catch (error) {
    showBroken(error);
  } finally {
    busy = false;
  }
}

// Tab scrolls to a card that is out of sight: its box follows it.
addEventListener("scroll", () => {
  const card = document.activeElement;
  if (card?.matches(".spot:focus-visible") && card !== silent) {
    card.read(); // the mouse may have left the text of another card
    readBeside(card);
  } else stopReading();
}, { passive: true });
refresh();
setInterval(refresh, 1000);
