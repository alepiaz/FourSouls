import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// Official card text without a summarizing fetch tool. A card page is about
// 100 KB, mostly inline base64 images, while the text lives in a few fixed
// elements. Fetch with retries, extract only those elements, and cache the
// result with the page digest as evidence.

const ORIGIN = 'https://foursouls.com/cards/';
const cardId = /^[a-z0-9]+(?:-[a-z0-9_]+)+$/;
const entities = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', '#039': "'" };

function decode(text) {
  return text
    .replace(/&#(\d+);/g, (_, code) => String.fromCodePoint(Number(code)))
    .replace(/&#x([0-9a-f]+);/gi, (_, code) => String.fromCodePoint(parseInt(code, 16)))
    .replace(/&([a-z0-9#]+);/gi, (match, name) => entities[name.toLowerCase()] ?? match);
}

// Icons inside effect text carry meaning (tap, paid, soul): keep their alt text.
function plain(fragment) {
  return decode(fragment
    .replace(/<noscript>[\s\S]*?<\/noscript>/gi, '')
    .replace(/<img\b[^>]*\balt="([^"]*)"[^>]*>/gi, ' [$1] ')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<[^>]+>/g, ''))
    .replace(/[ \t]+/g, ' ')
    .replace(/ *\n */g, '\n')
    .trim();
}

function between(html, start, end) {
  const from = html.indexOf(start);
  if (from < 0) return null;
  const to = html.indexOf(end, from + start.length);
  return to < 0 ? null : html.slice(from + start.length, to);
}

export function parseCardPage(html) {
  const page = html.replace(/data:image\/[^"']+/g, '');
  const name = between(page, '<h1>', '</h1>');
  const info = between(page, '<div id="CardInfo">', '<div id="CardRight"') ?? '';
  const origin = info.match(/<div id="OriginSet"[^>]*>([\s\S]*?<\/p>)\s*<\/div>/)?.[1] ?? '';
  const paragraphs = [...origin.matchAll(/<p>([\s\S]*?)<\/p>/g)].map(match => plain(match[1]));
  const stats = {};
  for (const row of (between(info, '<table id="StatTable">', '</table>') ?? '').split('</tr>')) {
    const label = row.match(/\balt="([^"]+)"/)?.[1];
    const value = row.match(/<td class="value">:\s*([^<]*)</)?.[1];
    if (label && value !== undefined) stats[label] = decode(value.trim());
  }
  const effects = [...info.matchAll(/<div class="effectOutcome">([\s\S]*?)<\/div>/g)]
    .map(match => plain(match[1]))
    .filter(Boolean);
  // The site's "Potential Rewards" table: monster rewards, and for other cards
  // what the card can give. Keywords come from the footnotes (Eternal, Guppy…).
  const potentialRewards = [];
  for (const row of (between(info, '<table id="RewardTable">', '</table>') ?? '').split('</tr>')) {
    const amount = row.match(/<td class="value">([^<]*)</)?.[1];
    const kind = row.match(/\balt="([^"]+)"/)?.[1];
    if (amount && kind) potentialRewards.push(`${decode(amount.trim())} ${kind}`);
  }
  const keywords = [...info.matchAll(/<p class="footnoteTitle">-?([^<]*?)-?<\/p>/g)]
    .map(match => decode(match[1].trim()));
  if (!name || !paragraphs.length) throw new Error('Card page layout not recognized');
  return {
    name: plain(name),
    set: paragraphs[0],
    type: paragraphs[1] ?? null,
    stats,
    effects,
    keywords,
    potentialRewards,
  };
}

const wait = ms => new Promise(done => setTimeout(done, ms));

export async function fetchCard(id, {
  fetchImpl = globalThis.fetch, attempts = 4, backoffMs = 1000, timeoutMs = 20000,
} = {}) {
  if (!cardId.test(id)) throw new Error(`Invalid card id ${id}`);
  const url = `${ORIGIN}${id}/`;
  let last = 'no attempt';
  for (let attempt = 1; attempt <= attempts; attempt++) {
    try {
      const response = await fetchImpl(url, {
        headers: { 'user-agent': 'Mozilla/5.0 (four-souls-delivery card-text)' },
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (response.status === 404) return { id, url, status: 404, error: 'Card page not found' };
      if (response.status === 200) {
        const html = await response.text();
        return {
          id,
          url,
          status: 200,
          sha256: createHash('sha256').update(html).digest('hex'),
          ...parseCardPage(html),
        };
      }
      last = `HTTP ${response.status}`;
      if (response.status < 500 && response.status !== 429) break;
    } catch (error) {
      last = error instanceof Error ? error.message : String(error);
      if (last === 'Card page layout not recognized') break;
    }
    if (attempt < attempts) await wait(backoffMs * 3 ** (attempt - 1));
  }
  return { id, url, status: null, error: last };
}

// Cached records are evidence: keep the fetch time and page digest with them.
export async function cardText(ids, { cacheDir, refresh = false, now = () => new Date(), ...options } = {}) {
  const results = [];
  for (const id of ids) {
    const path = cacheDir ? join(cacheDir, `${id}.json`) : null;
    if (path && !refresh) {
      try { results.push({ ...JSON.parse(readFileSync(path, 'utf8')), cached: true }); continue; }
      catch (error) { if (error.code !== 'ENOENT') throw error; }
    }
    const record = await fetchCard(id, options);
    if (record.status === 200 && path) {
      mkdirSync(cacheDir, { recursive: true });
      const stored = { ...record, fetchedAt: now().toISOString() };
      writeFileSync(`${path}.tmp`, JSON.stringify(stored, null, 2));
      renameSync(`${path}.tmp`, path);
      results.push({ ...stored, cached: false });
    } else {
      results.push(record);
    }
  }
  return results;
}

async function main(args) {
  const refresh = args.includes('--refresh');
  const [cacheArg, ...ids] = args.filter(arg => arg !== '--refresh');
  if (!cacheArg || !ids.length) {
    throw new Error('Usage: card-text.mjs CACHE_DIR [--refresh] CARD_ID...  (for example b2-scolex)');
  }
  const results = await cardText(ids, { cacheDir: resolve(cacheArg), refresh });
  for (const result of results) console.log(JSON.stringify(result));
  if (results.some(result => result.status !== 200)) process.exitCode = 1;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).catch(error => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
