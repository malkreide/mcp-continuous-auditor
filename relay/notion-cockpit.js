'use strict';

// Connector-driven integration. No tokens, shell, dependencies or workspace IDs here.
// The runner injects four narrowly scoped MCP operations. See docs/probes/notion-cockpit.md.
const TITLE = 'Server Name';
const AUDITS = 'MCP Audit Tracker';
const PORTFOLIO = 'MCP Server Portfolio';
const URL = 'Repo URL';
const TAG = 'Released Version';
const DAY = 'date:Release-Datum:start';
const LINK = 'Release-Beleg';
const REVIEW = 'Re-Audit erforderlich';
const columns = [TITLE, URL, PORTFOLIO, TAG, 'Release-Datum', LINK, 'Last Audit At',
  'Auditierte Version', 'Audit-Status', REVIEW];

function requireThat(condition, message) {
  if (!condition) throw new Error(message);
}

function unwrap(response) {
  requireThat(response && !response.isError, 'Connector request failed');
  let value = response.structuredContent ?? response.content?.[0]?.text;
  if (typeof value === 'string') value = JSON.parse(value);
  requireThat(value && !value.error_code, 'Missing connector result');
  return value;
}

function id(value) {
  const match = String(value).match(/^(?:https:\/\/(?:app\.notion\.com\/p|www\.notion\.so)\/)?([a-f0-9-]{32,36})$/i);
  const hex = match?.[1].replaceAll('-', '').toLowerCase();
  requireThat(hex?.length === 32, 'Invalid Notion page ID');
  return hex;
}

function repo(url, owner) {
  const match = String(url).match(/^https:\/\/github\.com\/([a-z0-9-]+)\/([a-z0-9][a-z0-9._-]*)\/?$/i);
  if (match?.[1].toLowerCase() !== owner) return null;
  return match[2].replace(/\.git$/i, '').toLowerCase();
}

function single(row, key) {
  const refs = typeof row[key] === 'string' ? JSON.parse(row[key]) : row[key];
  requireThat(Array.isArray(refs) && refs.length === 1, 'Missing or ambiguous relation');
  return id(refs[0]);
}

async function schema(io, source, required, relation, target) {
  const text = unwrap(await io.fetch({id: source})).text;
  const config = text.match(/<data-source-state>\s*([\s\S]*?)\s*<\/data-source-state>/);
  requireThat(config && text.includes('url="' + source + '"'), 'Unexpected data source');
  const props = JSON.parse(config[1]).schema;
  for (const [name, type] of Object.entries(required)) {
    requireThat(props[name]?.type === type, 'Incompatible property: ' + name);
  }
  requireThat(props[relation]?.dataSourceUrl === target, 'Wrong relation target');
}

async function rows(io, source, fields, filter) {
  const result = [];
  const seen = new Set();
  let cursor;
  do {
    const data = {mode: 'rows', data_source_url: source, limit: 100, filter_properties: fields};
    if (filter) data.filter = filter;
    if (cursor) data.start_cursor = cursor;
    const page = unwrap(await io.query({data}));
    requireThat(Array.isArray(page.results) && typeof page.has_more === 'boolean', 'Incomplete page');
    result.push(...page.results);
    if (!page.has_more) break;
    cursor = page.next_cursor;
    requireThat(cursor && !seen.has(cursor), 'Broken Notion pagination');
    seen.add(cursor);
  } while (true);
  return result;
}

async function roster(io, cfg) {
  const [profiles, servers] = await Promise.all([
    rows(io, cfg.tracker, columns), rows(io, cfg.portfolio, [TITLE, 'GitHub URL', AUDITS])
  ]);
  const targets = new Map();
  for (const row of profiles) {
    const name = repo(row[URL], cfg.owner);
    requireThat(name && row[TITLE]?.toLowerCase() === name, 'Invalid audit identity');
    requireThat(!targets.has(name), 'Duplicate audit repository: ' + name);
    const matches = servers.filter(s => repo(s['GitHub URL'], cfg.owner) === name);
    requireThat(matches.length === 1 && single(row, PORTFOLIO) === id(matches[0].url) &&
      single(matches[0], AUDITS) === id(row.url), 'Check portfolio relation: ' + name);
    targets.set(name, row);
  }
  requireThat(targets.size > 0 && new Set(profiles.map(r => id(r.url))).size === targets.size,
    'Empty or duplicate audit roster');
  requireThat(targets.size >= (cfg.minimum ?? 1), 'Incomplete coverage: check data source access');
  for (const server of servers) {
    const name = repo(server['GitHub URL'], cfg.owner);
    if (name) requireThat(targets.has(name), 'Missing audit profile: ' + name);
  }
  return targets;
}

function version(tag) {
  const match = /^v?(\d{1,12})\.(\d{1,12})\.(\d{1,12})$/.exec(tag);
  requireThat(match, 'Unrecognized release tag');
  return match.slice(1).map(Number);
}

function releaseFields(release, slug, row) {
  const tag = release.tag_name;
  const next = version(tag);
  // `slug` is lowercase, html_url carries the canonical casing. The tag stays exact.
  const base = 'https://github.com/' + slug + '/releases/tag/';
  const link = String(release.html_url);
  requireThat(release.draft === false && release.prerelease === false &&
    typeof release.published_at === 'string' &&
    /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(release.published_at) &&
    new Date(release.published_at).toISOString().replace('.000Z', 'Z') === release.published_at &&
    link.slice(0, base.length).toLowerCase() === base && link.slice(base.length) === tag,
    'Invalid stable release or mismatched origin');
  const day = release.published_at.slice(0, 10);
  if (row[DAY]) requireThat(row[DAY] <= day, 'Publication date would go backwards');
  if (row[TAG]) {
    const old = version(row[TAG]);
    const diff = next.findIndex((part, i) => part !== old[i]);
    requireThat(diff === -1 || next[diff] > old[diff], 'Version would go backwards');
  }
  return {[TAG]: tag, [DAY]: day, 'date:Release-Datum:is_datetime': 0, [LINK]: release.html_url};
}

async function latest(io, slug, row) {
  const base = 'https://api.github.com/repos/' + slug + '/releases';
  const response = await io.github({url: base + '/latest'});
  if (response.isError && /GitHub API error 404\b/.test(response.content?.[0]?.text)) {
    // A permission failure or missing repository can look like "no release".
    const list = JSON.parse(unwrap(await io.github({url: base + '?per_page=100'})).content);
    requireThat(Array.isArray(list) && list.length < 100 &&
      list.every(r => r.draft === true || r.prerelease === true) &&
      !row[TAG] && !row[DAY] && !row[LINK], 'Stable release cannot be confirmed');
    return null;
  }
  return releaseFields(JSON.parse(unwrap(response).content), slug, row);
}

const same = (a, b) => [TAG, DAY, LINK].every(k => (a[k] || '') === (b[k] || ''));

function unchanged(before, after) {
  requireThat(after && id(before.url) === id(after.url) && same(before, after) &&
    [TITLE, URL, 'Last Audit At', 'Auditierte Version', 'Audit-Status'].every(k => before[k] === after[k]),
    'Concurrent edit; retry with fresh data');
}

async function verifyReview(io, cfg, targets) {
  // Ask Notion to evaluate its own formula. Never PATCH a formula or infer a pass.
  const filter = {type: 'group', operator: 'and', filters: [{
    type: 'property', property: REVIEW, propertyType: 'formula', operator: 'every',
    resultFilter: {type: 'property', property: REVIEW, propertyType: 'text',
      operator: 'string_starts_with', value: {type: 'exact', value: 'Ja ·'}}
  }]};
  const flagged = await rows(io, cfg.tracker, [TITLE], filter);
  const ids = new Set(flagged.map(r => id(r.url)));
  for (const [name, row] of targets) {
    const audited = row['Last Audit At']?.slice(0, 10);
    if (audited && row[DAY] && row[TAG] && (audited < row[DAY] ||
      (row['Auditierte Version'] && row['Auditierte Version'].replace(/^v/, '') !== row[TAG].replace(/^v/, '')))) {
      requireThat(ids.has(id(row.url)), 'Review flag not confirmed: ' + name);
    }
  }
  return ids;
}

async function sync(io, cfg, apply = false) {
  requireThat(/^[a-z0-9-]+$/.test(cfg.owner) && cfg.portfolio !== cfg.tracker, 'Invalid configuration');
  await Promise.all([
    schema(io, cfg.tracker, {[TITLE]: 'title', [URL]: 'url', [TAG]: 'text',
      'Release-Datum': 'date', [LINK]: 'url', [REVIEW]: 'formula', 'Last Audit At': 'text',
      'Auditierte Version': 'text', 'Audit-Status': 'select'}, PORTFOLIO, cfg.portfolio),
    schema(io, cfg.portfolio, {'GitHub URL': 'url'}, AUDITS, cfg.tracker)
  ]);
  const targets = await roster(io, cfg);
  const result = {apply: apply === true, checked: targets.size, unchanged: 0, unavailable: [],
    changes: [], failures: [], reviews: 0};
  const names = [...targets.keys()].sort();
  const plans = [];
  for (let i = 0; i < names.length; i += 3) {
    const batch = names.slice(i, i + 3);
    const values = await Promise.allSettled(batch.map(name =>
      latest(io, cfg.owner + '/' + name, targets.get(name))));
    values.forEach((state, index) => {
      const name = batch[index];
      const before = targets.get(name);
      if (state.status === 'rejected') {
        result.failures.push({name, stage: 'release', reason: state.reason.message});
      } else if (!state.value) {
        result.unavailable.push(name);
      } else if (same(before, state.value)) {
        result.unchanged++;
      } else {
        plans.push({name, before, patch: state.value});
        result.changes.push({name, from: before[TAG] || null, to: state.value[TAG],
          day: state.value[DAY], link: state.value[LINK], verified: false});
      }
    });
  }

  if (apply === true) {
    for (const {name, before, patch} of plans) {
      try {
        const current = (await roster(io, cfg)).get(name);
        unchanged(before, current);
        // No retries on an uncertain write. Reconcile against the saved state below.
        const page_id = id(current.url);
        const reply = unwrap(await io.update({page_id, command: 'update_properties', properties: patch}));
        requireThat(id(reply.page_id) === page_id, 'Unexpected page returned');
      } catch (err) {
        result.failures.push({name, stage: 'update', reason: err.message});
      }
    }
  }

  const final = apply === true ? await roster(io, cfg) : targets;
  requireThat(final.size === targets.size && names.every(name => final.has(name)), 'Roster changed');
  const reviewed = await verifyReview(io, cfg, final);
  result.reviews = reviewed.size;
  if (apply === true) {
    for (const change of result.changes) {
      const row = final.get(change.name);
      const prior = targets.get(change.name);
      change.verified = id(row.url) === id(prior.url) && row[TAG] === change.to &&
        row[DAY] === change.day && row[LINK] === change.link;
      change.reaudit = reviewed.has(id(row.url));
      if (!change.verified) result.failures.push({name: change.name, stage: 'readback'});
    }
  }
  result.ok = result.failures.length === 0;
  return result;
}

module.exports = {sync};
