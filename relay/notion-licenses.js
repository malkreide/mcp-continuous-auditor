'use strict';

// External evidence monitor. The host supplies a reviewed, private allowlist.
// No code from observed repositories or package distributions is executed.
const NOTE = 'Lizenzhinweis';
const BASE = 'Geprüfte Lizenzversion';
const SOURCE = 'Lizenzquelle';
const DAY = 'date:Lizenz zuletzt geprüft:start';
const URL_KEY = 'GitHub URL';
const FIELDS = ['Server Name', URL_KEY, 'License', BASE, SOURCE, 'Lizenz zuletzt geprüft', NOTE];
const VER = /^\d{1,8}\.\d{1,8}\.\d{1,8}$/;
const PACKAGE = {
  npm: /^(?:@[a-z0-9][a-z0-9._-]{0,100}\/)?[a-z0-9][a-z0-9._-]{0,100}$/i,
  PyPI: /^[a-z0-9][a-z0-9._-]{0,100}$/i
};
const SPDX = /^[a-z0-9.+-]{1,80}$/i;

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function unpack(raw) {
  check(raw && !raw.isError, 'connector');
  const value = raw.structuredContent ?? raw.content?.[0]?.text;
  const obj = typeof value === 'string' ? JSON.parse(value) : value;
  check(obj && !obj.error_code, 'connector');
  return obj;
}

function key(url) {
  const found = String(url).match(/^https:\/\/(?:app\.notion\.com\/p|www\.notion\.so)\/([a-f0-9]{32})$/i);
  check(found, 'unexpected page');
  return found[1].toLowerCase();
}

async function roster(io, cfg) {
  const result = new Map();
  const seen = new Set();
  let cursor;
  do {
    const data = {mode: 'view', view_url: cfg.view, page_size: 100, filter_properties: FIELDS};
    if (cursor) data.start_cursor = cursor;
    const page = unpack(await io.query({data}));
    check(Array.isArray(page.results) && typeof page.has_more === 'boolean', 'incomplete view');
    for (const row of page.results) {
      const id = key(row.url);
      check(!result.has(id), 'duplicate page');
      result.set(id, row);
    }
    if (!page.has_more) break;
    cursor = page.next_cursor;
    check(cursor && !seen.has(cursor), 'invalid cursor');
    seen.add(cursor);
  } while (true);
  return result;
}

function validate(target, row) {
  check(row && row['Server Name'] === target.name && row[BASE] === target.baseline,
    'review mapping or refreshed baseline');
  check(row.License && row.License !== 'None' && row[DAY] && /^https:\/\//.test(row[SOURCE]),
    'missing evidence');
  if (target.manual) {
    check(!row[URL_KEY] && row[SOURCE] === target.terms, 'service changed');
    return;
  }
  check(/^[a-z0-9-]+\/[a-z0-9][a-z0-9._-]*$/i.test(target.repo) &&
    row[URL_KEY]?.toLowerCase() === 'https://github.com/' + target.repo.toLowerCase(),
    'repository changed');
  check(Number.isSafeInteger(target.repoId) && SPDX.test(target.githubLicense || ''), 'repository config');
  check(target.version === null || (VER.test(target.version) &&
    target.baseline.includes(target.version)), 'version config');
  check(/^[a-z0-9._-]{0,40}$/i.test(target.prefix || ''), 'tag config');
}

function newer(version, baseline) {
  check(VER.test(version), 'unsupported version');
  if (baseline === null) return true;
  const a = version.split('.').map(Number);
  const b = baseline.split('.').map(Number);
  for (let i = 0; i < 3; i++) if (a[i] !== b[i]) return a[i] > b[i];
  return false;
}

async function github(io, t, flags) {
  const url = 'https://api.github.com/repos/' + t.repo;
  const read = async suffix => JSON.parse(unpack(await io.github({url: url + suffix})).content);
  const meta = await read('');
  check(meta.id === t.repoId && meta.full_name?.toLowerCase() === t.repo.toLowerCase(), 'identity');
  const license = meta.license?.spdx_id;
  if (!license || license === 'NOASSERTION') flags.push('GitHub-Lizenz unklar');
  else if (license !== t.githubLicense) flags.push('GitHub-Lizenz abweichend');
  const items = await read('/releases?per_page=30');
  check(Array.isArray(items), 'releases');
  let best = null;
  let newest = null;
  for (const release of items) {
    if (release.draft === true || release.prerelease === true) continue;
    const tag = release.tag_name;
    check(release.draft === false && release.prerelease === false && typeof tag === 'string' &&
      release.html_url?.toLowerCase() === ('https://github.com/' + t.repo + '/releases/tag/' + tag).toLowerCase(),
      'release origin');
    const prefix = t.prefix ?? 'v';
    if (!tag.startsWith(prefix)) continue;
    const version = tag.slice(prefix.length);
    newest ??= version;
    // A historical `v1.8` cannot be compared and must not hide the rest.
    if (!VER.test(version)) continue;
    if (newer(version, best)) best = version;
  }
  if (!best && (t.expectRelease || items.length >= 30)) throw Error('release coverage');
  if (best && newer(best, t.version)) flags.push('GitHub ' + (t.prefix ?? 'v') + best);
  if (best && t.expectRelease && t.version && newer(t.version, best)) throw Error('older release');
  // Releases arrive newest first. If the newest one cannot be compared, say so.
  if (newest !== null && !VER.test(newest)) throw Error('unsupported version');
}

async function registry(io, p, t, flags) {
  const [kind, name, expected] = p;
  check(Object.hasOwn(PACKAGE, kind) && PACKAGE[kind].test(name), 'package config');
  const url = kind === 'npm' ? 'https://registry.npmjs.org/' + name.replace('/', '%2F') + '/latest' :
    'https://pypi.org/pypi/' + name + '/json';
  const raw = await io.registry({kind, name, url});
  const info = kind === 'npm' ? raw : raw?.info;
  check(info?.name === name && typeof info.version === 'string' && VER.test(info.version), 'package');
  if (newer(info.version, t.version)) flags.push(kind + ' ' + info.version);
  else if (t.version && newer(t.version, info.version)) throw Error('stale metadata');
  const license = info.license_expression || info.license;
  if (expected && license && SPDX.test(license) && expected !== license) flags.push(kind + '-Lizenz abweichend');
  if (expected && (!license || !SPDX.test(license))) throw Error('missing SPDX');
}

async function monitor(io, cfg, apply = false) {
  check(cfg.targets?.length && new Set(cfg.targets.map(t => t.id)).size === cfg.targets.length,
    'empty or duplicate targets');
  const rows = await roster(io, cfg);
  const targets = new Set(cfg.targets.map(t => t.id));
  const report = {checked: 0, manual: [], unmapped: [], alerts: [], failures: [], saved: []};
  for (const [id, row] of rows) if (!targets.has(id)) report.unmapped.push(row['Server Name']);
  for (const t of cfg.targets) {
    const row = rows.get(t.id);
    try {
      validate(t, row);
      if (t.manual) { report.manual.push(t.name); continue; }
      const flags = [];
      const probe = async (source, read) => {
        try { await read(); } catch { report.failures.push([t.name, source]); }
      };
      await probe('GitHub', () => github(io, t, flags));
      for (const p of t.packages || []) await probe(p[0], () => registry(io, p, t, flags));
      report.checked++;
      if (!flags.length) continue;
      const note = flags.join(' · ') + ' — Lizenz und Bezugsquelle prüfen.';
      const pending = Boolean(row[NOTE]?.trim());
      report.alerts.push({name: t.name, flags, pending});
      // Latch a signal. Never replace or clear a previous or manually written note.
      if (apply !== true || pending) continue;
      const now = (await roster(io, cfg)).get(t.id);
      validate(t, now);
      check([NOTE, DAY, SOURCE, 'License'].every(k => now[k] === row[k]), 'concurrent edit');
      const res = unpack(await io.update({page_id: t.id, command: 'update_properties', properties: {[NOTE]: note}}));
      check(res.page_id?.replaceAll('-', '') === t.id, 'write uncertain');
      check((await roster(io, cfg)).get(t.id)?.[NOTE] === note, 'readback');
      report.saved.push(t.name);
    } catch (e) {
      report.failures.push([t.name, e.message === 'review mapping or refreshed baseline' ?
        'baseline' : 'identity, evidence or write']);
    }
  }
  report.ok = !report.failures.length && !report.unmapped.length;
  return report;
}

module.exports = {monitor};
