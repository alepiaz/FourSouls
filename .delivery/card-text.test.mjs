import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { cardText, fetchCard, parseCardPage } from './card-text.mjs';

// Trimmed from the layout of an official card page (b2-scolex), with an inline
// image to prove that base64 payloads are ignored.
const page = `<html><body><h1>Scolex</h1>
<div id="CardDisplay"><div id="CardLeft"><img src="data:image/png;base64,AAAA" alt="Scolex Card Face"></div>
<div id="CardInfo">
<div id="OriginSet" class="b2"><p>Base Game V2</p>
<div class="originIndicator" title="This card is part of the Base Game V2 set."></div>
<p>Boss Card</p></div>
<table id="StatTable"><tr><td class="statIconContainer"><img class="statIcon" src="data:image/png;base64,BBBB" alt="HP" /></td><td class="value">: 3</td></tr>
<tr><td class="statIconContainer"><img class="statIcon" alt="DC" /></td><td class="value">: 5</td></tr>
<tr><td class="statIconContainer"><img class="statIcon" alt="ATK" /></td><td class="value">: 1</td></tr></table>
<div class="effectOutcome"><img class="effectIcon" src="data:image/png;base64,CCCC" alt="Tap Effect" /><noscript><img alt="Tap Effect" /></noscript>Each time this deals combat damage to a player, they discard a loot card&#039;s worth.</div>
<p class="footnoteTitle">-Eternal-</p><p>This can't be destroyed.</p>
<h2 class="rewardTitle">Potential Rewards</h2>
<table id="RewardTable"><tr><td class="value">1x</td><td class="icon"><img alt="Soul" /></td></tr>
<tr><td class="value">1x</td><td class="icon"><img alt="Treasure" /></td></tr></table>
</div>
<div id="CardRight"></div></div></body></html>`;

const response = (status, body = '') => ({ status, text: async () => body });

test('extracts name, set, type, stats, effects, keywords and rewards', () => {
  assert.deepEqual(parseCardPage(page), {
    name: 'Scolex',
    set: 'Base Game V2',
    type: 'Boss Card',
    stats: { HP: '3', DC: '5', ATK: '1' },
    effects: ["[Tap Effect] Each time this deals combat damage to a player, they discard a loot card's worth."],
    keywords: ['Eternal'],
    potentialRewards: ['1x Soul', '1x Treasure'],
  });
  assert.throws(() => parseCardPage('<html>maintenance</html>'), /layout not recognized/);
});

test('retries transient failures, stops on 404 and on an unknown layout', async () => {
  const replies = [response(503), new Error('socket hang up'), response(200, page)];
  let calls = 0;
  const flaky = async () => { const reply = replies[calls++]; if (reply instanceof Error) throw reply; return reply; };
  const ok = await fetchCard('b2-scolex', { fetchImpl: flaky, backoffMs: 0 });
  assert.equal(calls, 3);
  assert.equal(ok.status, 200);
  assert.match(ok.sha256, /^[a-f0-9]{64}$/);

  calls = 0;
  const missing = await fetchCard('b2-nothing', { fetchImpl: async () => { calls++; return response(404); }, backoffMs: 0 });
  assert.deepEqual([calls, missing.status], [1, 404]);

  calls = 0;
  const changed = await fetchCard('b2-scolex', { fetchImpl: async () => { calls++; return response(200, '<html></html>'); }, backoffMs: 0 });
  assert.deepEqual([calls, changed.status], [1, null]);

  const down = await fetchCard('b2-scolex', { fetchImpl: async () => response(503), attempts: 2, backoffMs: 0 });
  assert.equal(down.error, 'HTTP 503');
  await assert.rejects(fetchCard('../etc', { fetchImpl: flaky }), /Invalid card id/);
});

test('caches successful records with fetch time and serves them without the network', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'four-souls-cards-'));
  let calls = 0;
  const fetchImpl = async () => { calls++; return response(200, page); };
  const now = () => new Date('2026-12-19T00:00:00Z');
  try {
    const [first] = await cardText(['b2-scolex'], { cacheDir: dir, fetchImpl, now, backoffMs: 0 });
    assert.deepEqual([first.cached, first.fetchedAt], [false, '2026-12-19T00:00:00.000Z']);
    const [second] = await cardText(['b2-scolex'], { cacheDir: dir, fetchImpl, now, backoffMs: 0 });
    assert.deepEqual([calls, second.cached, second.sha256], [1, true, first.sha256]);
    await cardText(['b2-scolex'], { cacheDir: dir, fetchImpl, now, refresh: true, backoffMs: 0 });
    assert.equal(calls, 2);
    const [failed] = await cardText(['b2-other'], { cacheDir: dir, fetchImpl: async () => response(404), backoffMs: 0 });
    assert.equal(failed.cached, undefined);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
