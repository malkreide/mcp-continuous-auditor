'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {monitor} = require('./notion-licenses.js');

function fixture() {
  const id = 'a'.repeat(32);
  const target = {id, name: 'Demo', baseline: 'v1.9.0', repo: 'vendor/project',
    repoId: 123, version: '1.9.0', githubLicense: 'MIT', expectRelease: true,
    packages: [['PyPI','demo','MIT'],['npm','demo','MIT']]};
  const cfg = {view: 'view://demo', targets: [target]};
  const row = {url: 'https://app.notion.com/p/' + id, 'Server Name': 'Demo',
    'GitHub URL': 'https://github.com/vendor/project', License: 'MIT',
    'Geprüfte Lizenzversion': 'v1.9.0', 'Lizenzquelle': 'https://example.org/LICENSE',
    'date:Lizenz zuletzt geprüft:start': '2026-12-01'};
  const meta = {id: 123, full_name: target.repo, license: {spdx_id:'MIT'}};
  const pkg = {name:'demo', license:'MIT', version:'1.9.0'};
  const tag = v => ({tag_name:v, draft:false, prerelease:false,
    html_url:'https://github.com/vendor/project/releases/tag/' + v});
  const releases = [tag('v1.9.0')];
  const writes = [];
  const io = {
    query: async () => ({structuredContent:{results:[{...row}], has_more:false}}),
    github: async ({url}) => ({structuredContent:{content:JSON.stringify(
      url.includes('/releases?') ? releases : meta)}}),
    registry: async ({kind}) => kind === 'PyPI' ? {info:pkg} : pkg,
    update: async p => {
      writes.push(p);
      Object.assign(row, p.properties);
      return {structuredContent:{page_id:id}};
    }
  };
  return {cfg, io, row, target, meta, pkg, tag, releases, writes};
}

test('fresh evidence ignores drafts and prereleases', async () => {
  const {cfg, io, releases, tag} = fixture();
  releases.push({...tag('v3.0.0'),draft:true}, {...tag('v4.0.0'),prerelease:true});
  const r = await monitor(io, cfg);
  assert.equal(r.ok, true);
  assert.deepEqual(r.alerts, []);
});

test('dry run, numeric comparison, one guarded write and no repeated write', async () => {
  const {cfg, io, releases, tag, writes, row} = fixture();
  releases.push(tag('v1.10.0'));
  assert.equal((await monitor(io, cfg)).alerts.length, 1);
  assert.equal(writes.length, 0);
  assert.deepEqual((await monitor(io, cfg, true)).saved, ['Demo']);
  assert.deepEqual(Object.keys(writes[0].properties), ['Lizenzhinweis']);
  assert.match(row.Lizenzhinweis, /1\.10\.0/);
  assert.equal((await monitor(io, cfg, true)).alerts[0].pending, true);
  assert.equal(writes.length, 1);
});

test('custom release family excludes client packages', async () => {
  const {cfg, io, target, releases, tag} = fixture();
  target.prefix = 'server-v';
  releases.push(tag('client-v5.1.0'), tag('server-v1.9.1'));
  assert.deepEqual((await monitor(io, cfg)).alerts[0].flags, ['GitHub server-v1.9.1']);
});

test('a historical tag that is no triple does not hide a newer release', async () => {
  const {cfg, io, releases, tag} = fixture();
  releases.unshift(tag('v1.10.0'), tag('v1.8'));
  const r = await monitor(io, cfg);
  assert.deepEqual(r.alerts[0].flags, ['GitHub v1.10.0']);
  assert.deepEqual(r.failures, []);
});

test('an unsupported tag as the newest release is a failure, not silence', async () => {
  const {cfg, io, releases, tag} = fixture();
  releases.unshift(tag('v2.0'), tag('v1.10.0'));
  const r = await monitor(io, cfg);
  assert.deepEqual(r.alerts[0].flags, ['GitHub v1.10.0']);
  assert.deepEqual(r.failures, [['Demo', 'GitHub']]);
  assert.equal(r.ok, false);
});

test('scoped npm names reach the registry, other odd names do not', async () => {
  const {cfg, io, target, pkg} = fixture();
  const urls = [];
  io.registry = async ({url}) => { urls.push(url); return pkg; };
  pkg.name = '@vendor/server';
  pkg.version = '1.11.0';
  target.packages = [['npm','@vendor/server','MIT']];
  const r = await monitor(io, cfg);
  assert.deepEqual(r.failures, []);
  assert.deepEqual(r.alerts[0].flags, ['npm 1.11.0']);
  assert.deepEqual(urls, ['https://registry.npmjs.org/@vendor%2Fserver/latest']);
  for (const p of [['PyPI','@vendor/server'], ['npm','vendor/server'], ['npm','@vendor/../x'], ['npm','@/x']]) {
    target.packages = [p];
    assert.deepEqual((await monitor(io, cfg)).failures, [['Demo', p[0]]]);
  }
  assert.equal(urls.length, 1);
});

test('license drift and package-only updates are independent signals', async () => {
  const {cfg, io, meta, pkg} = fixture();
  meta.license.spdx_id = 'ISC';
  pkg.version = '1.11.0';
  pkg.license = 'Apache-2.0';
  assert.deepEqual((await monitor(io, cfg)).alerts[0].flags,
    ['GitHub-Lizenz abweichend','PyPI 1.11.0','PyPI-Lizenz abweichend','npm 1.11.0','npm-Lizenz abweichend']);
});

test('stale or unavailable sources cannot certify or clear evidence', async () => {
  const {cfg, io, pkg, writes, row} = fixture();
  row.Lizenzhinweis = 'Keep';
  pkg.version = '1.0.0';
  io.github = async () => ({isError:true});
  const r = await monitor(io, cfg, true);
  assert.equal(r.ok, false);
  assert.equal(r.failures.length, 3);
  assert.equal(writes.length, 0);
  assert.equal(row.Lizenzhinweis, 'Keep');
});

test('new evidence, missing sources and wrong repositories block writes', async () => {
  for (const change of [{'Geprüfte Lizenzversion':'v1.11.0'}, {Lizenzquelle:''}, {'GitHub URL':'https://other.host'}]) {
    const {cfg, io, pkg, writes, row} = fixture();
    Object.assign(row, change);
    pkg.version = '2.0.0';
    assert.equal((await monitor(io, cfg, true)).ok, false);
    assert.deepEqual(writes, []);
  }
});

test('concurrent manual edit survives a re-read', async () => {
  const {cfg, io, pkg, row, writes} = fixture();
  pkg.version = '2.0.0';
  io.registry = async () => { row.Lizenzhinweis = 'Manual'; return pkg; };
  assert.equal((await monitor(io, cfg, true)).ok, false);
  assert.deepEqual(writes, []);
});

test('service has no implied release and unmapped pages are reported', async () => {
  const {cfg, io, target, row} = fixture();
  target.manual = true;
  target.terms = row.Lizenzquelle;
  row['GitHub URL'] = '';
  io.query = async ({data}) => ({structuredContent:data.start_cursor ?
    {results:[{url:'https://app.notion.com/p/' + 'b'.repeat(32),'Server Name':'Other'}],has_more:false} :
    {results:[row],has_more:true,next_cursor:'page2'}});
  const r = await monitor(io, cfg);
  assert.deepEqual(r.manual, ['Demo']);
  assert.deepEqual(r.unmapped, ['Other']);
  assert.equal(r.ok, false);
});

test('duplicates, broken pagination and uncertain writes fail closed', async () => {
  const {cfg, io, row, pkg} = fixture();
  const query = io.query;
  io.query = async () => ({structuredContent:{results:[row, row],has_more:false}});
  await assert.rejects(monitor(io, cfg), /duplicate/);
  io.query = async () => ({structuredContent:{results:[],has_more:true,next_cursor:'repeat'}});
  await assert.rejects(monitor(io, cfg), /cursor/);
  io.query = query;
  io.update = async p => ({structuredContent:{page_id:p.page_id}});
  pkg.version = '1.9.2';
  const r = await monitor(io, cfg, true);
  assert.equal(r.ok, false);
  assert.deepEqual(r.saved, []);
});
