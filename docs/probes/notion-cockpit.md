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
