# Release tracking for the Notion MCP Cockpit

[The relay](../../relay/notion-cockpit.js) runs in a scheduled connector host with
access to GitHub and Notion. The host loads a reviewed revision of this module
pinned by commit and blob ID. This integration adds no GitHub Actions secrets or
GitHub schedules. The host is the sole scheduler for this job. Disabling its
task stops writes without affecting the auditor or the existing audit tools.

## Contract

The unit of coverage is one audit profile linked to one server. The Notion
portfolio is the independent cross-check for the tracker. This scope is
deliberately different from a sweep across every installable package in the
public index. A linked server without a published package is still in scope.
An unlinked owned repository is an error. The relay never creates profiles.
The optional minimum is a coverage floor, not a limit on newly linked servers.

The host injects four async operations. They accept the named arguments below
and return the connector's original MCP response, including errors.

| Operation | Input | Purpose |
| --- | --- | --- |
| `github` | `{url}` | Read the latest GitHub release and confirm empty release lists |
| `fetch` | `{id}` | Read Notion data source schemas |
| `query` | `{data}` | Read paginated Notion rows and evaluate the review filter |
| `update` | `{page_id, command, properties}` | Update release fields on the linked audit profile |

```js
const {sync} = require('./relay/notion-cockpit.js');
const config = {owner, tracker, portfolio, minimum}; // collection:// URLs for both sources
const plan = await sync(readOnlyOperations, config);
if (!plan.ok) throw new Error('Incomplete release check');
// Production runs read the data again and revalidate each target before writing.
const saved = await sync(operations, config, true);
if (!saved.ok) throw new Error('Inspect failures and readback before retrying');
```

Keep workspace identifiers and authentication in the host. Only grant the
write operation access to the three release properties of the selected tracker.
Neither the source nor the test fixtures require a private token.

## What changes

Only the current stable GitHub release is mirrored. Intermediate tags between
runs remain in GitHub. The relay accepts numeric three-part versions with
an optional leading v, checks the publication date (UTC) and the repository of
the link, and refuses downgrades. Drafts, prereleases and uncertain API results
cannot erase existing release data. A confirmed empty release list is reported
separately. A change updates `Released Version`, `Release-Datum` and
`Release-Beleg` in one request. The date format flag belongs to the date field.

Notion calculates `Re-Audit erforderlich` from the new release and the existing
audit evidence. The relay checks the resulting positive flags against the
expected changes. It never rewrites a finding, an audit status, a note or an
audit date. A flag requests review. Only an actual audit can supply new evidence.

## Operation

- Run `node --test relay/notion-cockpit.test.js` offline. The existing Python
  unittest discovery also invokes the suite.
- Start with a dry run. Use one scheduled host per tracker. Do not run two writers
  in parallel. A last-moment re-read reduces concurrent edits but cannot provide
  a transactional lock across GitHub and Notion.
- Treat an exception or `ok: false` as incomplete coverage. Other profiles can
  still have been updated. Re-read before retrying any ambiguous response.
- After changing the relay, review and test the new revision, then explicitly
  update the host pin. A change on the default branch cannot silently replace
  the scheduled code. No credential or workspace configuration belongs in this
  public repository.

## External licence monitoring

[notion-licenses.js](../../relay/notion-licenses.js) is a separate, opt-in relay.
It reads an external-only Notion view. It neither extends the audit roster nor
uses the release sync's write authorization. Keep its allowlist and scheduler
in the private host. Pin both the commit and the blob of the tested relay.

```js
const {monitor} = require('./relay/notion-licenses.js');
const cfg = {view, targets: [{
  id, name, baseline: 'v1.2.3', repo: 'vendor/project', repoId,
  githubLicense: 'MIT', version: '1.2.3', expectRelease: true,
  packages: [['PyPI', 'example-project', 'MIT'], ['npm', 'example-project', 'MIT']]
}]};
const plan = await monitor(readOnlyOperations, cfg);
// Review flags and failures separately. Set apply=true only in a scoped host.
```

- Use an exact external view URL, 32-digit hexadecimal page IDs, exact display
  names, numeric GitHub IDs and the reviewed text of each version field.
  For services supply `{id, name, baseline, manual: true, terms}` instead.
  A snapshot with no published package can use a null version. The default
  tag prefix is v. Set prefix for a project with multiple release families.
- Inject query, github and update as above. The registry adapter receives
  `{kind, name, url}` and returns public JSON from the named package index.
  For example, a Node host can use the following adapter with an unprivileged
  connection. Do not forward repository or workspace credentials.

```js
async function registry({url}) {
  const res = await fetch(url, {redirect: 'error', signal: AbortSignal.timeout(15000)});
  if (!res.ok) throw Error('registry unavailable');
  return res.json();
}
```

A connector host can instead project verified index fields into the same shape
(`{name, version, license}` for npm, `{info: {name, version, license_expression}}`
for PyPI). Omit unavailable results. Do not infer index versions from GitHub.
Only the first 30 GitHub releases and stable numeric triples in the configured
family are compared. GitHub's default branch classification and index metadata
are change indicators, not proof of the terms of a particular package. No
archives are run or downloaded. No claim is made about untagged source changes,
unchanged SPDX labels with different terms, dependencies or hosted services.

The host must report partial coverage (including unavailable registries), new
unmapped rows, changed baselines, and unexpected manual reviews. Independent
confirmed alerts can still be recorded when another source is unavailable.
The only allowed write is to an empty `Lizenzhinweis` on an allowlisted row.
An existing signal stays latched. Recheck the exact package, record its evidence,
refresh the private baseline and clear the signal after review. A concurrent
edit between the last read and write cannot be excluded. Never retry uncertain
writes without checking state. Use one writer per view.

Run `node --test relay/notion-licenses.test.js relay/notion-cockpit.test.js`.
The German property names are defined in the module. The host owns scheduling,
review intervals and any derived Notion formulas.
