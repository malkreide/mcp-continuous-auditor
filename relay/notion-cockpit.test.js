'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {sync} = require('./notion-cockpit.js');

const cfg = {tracker: 'collection://a', portfolio: 'collection://b', owner: 'example'};
const audit = '1'.repeat(32);
const portfolio = '2'.repeat(32);
const address = id => 'https://app.notion.com/p/' + id;
const repository = 'https://github.com/example/one';
const response = structuredContent => ({structuredContent});
const file = obj => response({content: JSON.stringify(obj)});
const error = status => ({isError: true, content: [{text: 'GitHub API error ' + status}]});

function fixture() {
  const row = {
    url: address(audit), 'Server Name': 'one', 'Repo URL': repository,
    'MCP Server Portfolio': JSON.stringify([address(portfolio)]),
    'Released Version': 'v1.0.0', 'date:Release-Datum:start': '2026-01-01',
    'Release-Beleg': repository + '/releases/tag/v1.0.0',
    'Last Audit At': '2026-01-02', 'Auditierte Version': '1.0.0',
    'Audit-Status': 'Abgeschlossen', Findings: 4, Notizen: 'historical notes'
  };
  const entry = {url: address(portfolio), 'Server Name': 'Display title',
    'GitHub URL': repository, 'MCP Audit Tracker': [address(audit)]};
  const release = {tag_name: 'v1.1.0', draft: false, prerelease: false,
    published_at: '2026-01-03T00:00:00Z', html_url: repository + '/releases/tag/v1.1.0'};
  const schema = {
    'Server Name': {type: 'title'}, 'Repo URL': {type: 'url'}, 'GitHub URL': {type: 'url'},
    'Released Version': {type: 'text'}, 'Release-Datum': {type: 'date'},
    'Release-Beleg': {type: 'url'}, 'Re-Audit erforderlich': {type: 'formula'},
    'Last Audit At': {type: 'text'}, 'Auditierte Version': {type: 'text'},
    'Audit-Status': {type: 'select'}, 'MCP Audit Tracker': {dataSourceUrl: cfg.tracker},
    'MCP Server Portfolio': {dataSourceUrl: cfg.portfolio}
  };
  const writes = [];
  const io = {
    async fetch({id}) {
      return response({text: '<data-source url="' + id + '"><data-source-state>' +
        JSON.stringify({schema}) + '</data-source-state></data-source>'});
    },
    async query({data}) {
      const auditSource = data.data_source_url === cfg.tracker;
      const visible = !data.filter || (row['Released Version'] && row['Released Version'] !== 'v1.0.0');
      const results = visible ? [structuredClone(auditSource ? row : entry)] : [];
      return response({results, has_more: false});
    },
    async github({url}) {
      assert.equal(url, 'https://api.github.com/repos/example/one/releases/latest');
      return file(release);
    },
    async update(input) {
      writes.push(input);
      Object.assign(row, input.properties);
      return response({page_id: input.page_id});
    }
  };
  return {io, row, entry, release, schema, writes};
}

test('dry-run, minimal verified patch, subsequent no-op', async () => {
  const {io, row, writes} = fixture();
  const plan = await sync(io, cfg);
  assert.equal(plan.changes.length, 1);
  assert.equal(writes.length, 0);
  const saved = await sync(io, cfg, true);
  assert.equal(saved.ok, true);
  assert.equal(saved.changes[0].verified, true);
  assert.equal(saved.changes[0].reaudit, true);
  assert.deepEqual(writes, [{page_id: audit, command: 'update_properties', properties: {
    'Released Version': 'v1.1.0', 'date:Release-Datum:start': '2026-01-03',
    'date:Release-Datum:is_datetime': 0, 'Release-Beleg': repository + '/releases/tag/v1.1.0'
  }}]);
  assert.equal(row.Notizen, 'historical notes');
  assert.equal(row.Findings, 4);
  assert.equal(row['Audit-Status'], 'Abgeschlossen');
  assert.equal((await sync(io, cfg, true)).unchanged, 1);
  assert.equal(writes.length, 1);
});

for (const [label, overrides] of Object.entries({
  draft: {draft: true}, preview: {prerelease: true}, origin: {html_url: 'https://example.org'},
  malformed: {tag_name: 'tag/../other'}, missing: {published_at: null},
  stale: {published_at: '2025-11-02T12:00:00Z'},
  downgrade: {tag_name: 'v0.9.9', html_url: repository + '/releases/tag/v0.9.9'}
})) {
  test('rejects ' + label, async () => {
    const {io, release, writes} = fixture();
    Object.assign(release, overrides);
    assert.equal((await sync(io, cfg, true)).ok, false);
    assert.equal(writes.length, 0);
  });
}

test('canonical casing in the release URL is the same repository', async () => {
  const {io, release} = fixture();
  const link = 'https://github.com/Example/One/releases/tag/v1.1.0';
  release.html_url = link;
  const result = await sync(io, cfg, true);
  assert.equal(result.ok, true);
  assert.equal(result.changes[0].link, link);
});

test('the release tag itself stays case-sensitive', async () => {
  const {io, release, writes} = fixture();
  release.html_url = release.html_url.replace('/v1.1.0', '/V1.1.0');
  assert.equal((await sync(io, cfg, true)).ok, false);
  assert.deepEqual(writes, []);
});

test('404 is not evidence of no release; never clears an existing tag', async () => {
  const {io, row, writes} = fixture();
  io.github = async () => error(404);
  assert.equal((await sync(io, cfg, true)).ok, false);
  io.github = async ({url}) => url.endsWith('/latest') ? error(404) : file([]);
  assert.equal((await sync(io, cfg, true)).ok, false);
  for (const key of ['Released Version', 'Release-Beleg', 'date:Release-Datum:start']) delete row[key];
  const result = await sync(io, cfg, true);
  assert.equal(result.ok, true);
  assert.deepEqual(result.unavailable, ['one']);
  assert.equal(writes.length, 0);
});

test('first stable release', async () => {
  const {io, row} = fixture();
  for (const key of ['Released Version', 'Release-Beleg', 'date:Release-Datum:start']) delete row[key];
  assert.equal((await sync(io, cfg, true)).changes[0].verified, true);
});

test('paginates; detects an ambiguous relation even on the last page', async () => {
  const {io, writes} = fixture();
  const read = io.query;
  io.query = async req => {
    const page = await read(req);
    if (req.data.data_source_url === cfg.portfolio && !req.data.start_cursor) {
      page.structuredContent.has_more = true;
      page.structuredContent.next_cursor = 'next';
    }
    return page;
  };
  await assert.rejects(sync(io, cfg, true), /portfolio relation/);
  assert.equal(writes.length, 0);
});

test('schema drift, broken backlink and a foreign owner block writes', async () => {
  for (const mutate of [
    f => {f.schema['Released Version'].type = 'formula';},
    f => {f.entry['MCP Audit Tracker'] = [];},
    f => {f.row['Repo URL'] = 'https://github.com/other/one';}
  ]) {
    const f = fixture();
    mutate(f);
    await assert.rejects(sync(f.io, cfg, true));
    assert.equal(f.writes.length, 0);
  }
});

test('concurrent changes are preserved', async () => {
  const {io, row, release, writes} = fixture();
  io.github = async () => {
    row['Released Version'] = 'v2.0.0';
    return file(release);
  };
  const result = await sync(io, cfg, true);
  assert.equal(result.ok, false);
  assert.match(result.failures[0].reason, /Concurrent edit/);
  assert.equal(row['Released Version'], 'v2.0.0');
  assert.equal(writes.length, 0);
});

test('unconfirmed write is not blindly retried', async () => {
  const {io} = fixture();
  let calls = 0;
  io.update = async () => { calls++; return error(503); };
  const result = await sync(io, cfg, true);
  assert.equal(result.ok, false);
  assert.equal(result.changes[0].verified, false);
  assert.equal(calls, 1);
});

test('missing Notion flag prevents success even after a valid release write', async () => {
  const {io} = fixture();
  const read = io.query;
  io.query = req => req.data.filter ? response({results: [], has_more: false}) : read(req);
  await assert.rejects(sync(io, cfg, true), /flag not confirmed/);
});

test('partial access cannot produce a successful coverage report', async () => {
  const {io, writes} = fixture();
  await assert.rejects(sync(io, {...cfg, minimum: 2}, true), /Incomplete coverage/);
  assert.equal(writes.length, 0);
});

test('rate limits and invalid responses are not absence', async () => {
  for (const reply of [error(403), error(429), error(500), file({})]) {
    const {io, writes} = fixture();
    io.github = async () => reply;
    const result = await sync(io, cfg, true);
    assert.equal(result.ok, false);
    assert.deepEqual(result.unavailable, []);
    assert.equal(writes.length, 0);
  }
});
