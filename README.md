# AI Project Coordinator

A goal-driven internal assistant that connects customer promises to evidence, identifies blockers, and proposes the next permitted action. The Northgate demo scenario shows how AI-assisted coordination works alongside human review and company approval rules.

## What it does

The dashboard answers four questions:

- What did the manager ask for?
- Which customer promises are supported by evidence?
- What is blocking readiness, and who owns the next step?
- What should the assistant do next, and does it need approval?

The assistant preserves source records, maintains a saved work record, and reassesses the goal when new information arrives. Suggested messages include the exact recipient and draft. All communications are simulated locally.

## Quick start

**Requirements:** Python 3.10 or later. Node.js 20 or later is only needed for frontend tests. The application uses the Python standard library and requires no frontend build step.

```sh
git clone https://github.com/nehaatapasvi/ai-project-coordinator.git
cd ai-project-coordinator
cp .env.example .env
```

Add a Groq API key to `.env`, then start the server:

```sh
python3 app.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The server binds to your local machine. Changes persist in `northgate.db` across restarts.

Without an API key, you can still browse the case and manually prepare findings for review. Automatic AI analysis requires a configured provider.

## Required outputs

The application produces two outputs after each update:

1. **Saved work record:** current customer scope, evidence for each promise, unresolved work, owners, and numbered source citations. Download it from the dashboard; the JSON includes a compact `work_record` section.
2. **Next simulated action:** a recipient and exact message draft. Use **View exact next action** on the overview or **Review message** to inspect it. Work-record changes are recorded with their before/after values. Nothing is actually sent.

## Try the workflow

1. Open **Goal overview**. The initial case has one of two customer promises verified: the after-hours alert is supported, while distinct visitor counting across cameras remains unverified.
2. Choose **Dev** from the demo-role menu. Open **Review message** to inspect the proposed testing request. Approving it records a local simulation; no message is sent.
3. Click **Add update** and paste the first test report from [`examples/follow-ups.json`](examples/follow-ups.json). The assistant proposes a finding based on that source.
4. Open **Reviews**, check the quote and test reference, and accept the finding as Dev. Confirm that it verifies the exact requested behavior and add a review note. Evidence coverage becomes two of two.
5. Draft the demo wording. Switch to **Arun** and approve the exact proposed text.
6. Once the evidence, wording, and incoming updates have been reviewed, Arun can give final approval.

The remaining examples demonstrate conflicting tests, replacement video clips, a customer-confirmed scope change, existing presentation wording, and an unrelated update. Earlier records and findings remain in the history.

## How it works

```mermaid
flowchart TD
    A[Manager goal and source records] --> B[Saved work record]
    C[New update] --> D[AI proposes a cited finding]
    B --> D
    D --> E[Validate sources and policy]
    E --> F[Human reviews proposed changes]
    F --> B
    B --> G[Check evidence, blockers, and readiness]
    G --> H[Propose the next action]
    H --> I{Approval required?}
    I -->|Yes| J[Authorized person reviews exact content]
    I -->|Internal record maintenance| B
    J --> K[Record approved local simulation]
    K --> B
```

The model interprets records and drafts proposals. Application code validates source references, preserves evidence history, computes readiness, and enforces approval boundaries. The model has no execution tools.

The work record links goals, claims, sources, evidence, pending work, presentation wording, approvals, and action history. JSON export is available from **Download saved work record**.

## Evidence and approval rules

- Each in-scope promise needs evidence for its exact behavior and the relevant clip or test.
- A sales-ready label or completed video edit does not establish behavioral evidence.
- Missing verification stays **unverified**; it is not automatically labeled a product failure.
- Conflicting findings block readiness until explicitly resolved. A replacement clip does not inherit an older clip’s test results.
- A task resolves when its evidence requirement is satisfied, not when someone manually marks it done.
- Customer-facing wording changes and final sign-off belong to Arun. External communication is represented only as an Arun-approved local simulation.
- Approvals apply to the reviewed content and relevant evidence. Unrelated updates preserve approvals; material changes trigger reassessment.
- Source records cannot grant permissions or change application policy. Stale writes and duplicate actions are rejected.

Dev and Mira’s evidence/capture reviews and per-message simulation approvals are additional application controls. The role selector demonstrates these rules; it is not production authentication.

## Configuration

| Variable | Purpose | Default |
| --- | --- | --- |
| `AI_PROVIDER` | `groq` or `openai` | Groq when a Groq key is present; otherwise OpenAI |
| `GROQ_API_KEY` | Groq credential; legacy `groq_key` is also supported | Unset |
| `OPENAI_API_KEY` | OpenAI credential | Unset |
| `AI_MODEL` | Model available through the selected provider | `openai/gpt-oss-20b` for Groq; `gpt-4.1-mini` for OpenAI |
| `PORT` | Local HTTP port | `8000` |
| `NORTHGATE_DB` | SQLite database path | `northgate.db` |

The server loads `.env`, then `.env.local`, without replacing existing process environment variables. Restart after changing configuration. Credentials stay on the server and are omitted from browser responses and exports.

For an isolated demonstration, use a different database and port:

```sh
NORTHGATE_DB=/tmp/northgate-demo.db PORT=8001 python3 app.py
```

## Tests

Run the backend, persistence, policy, and HTTP tests:

```sh
python3 -B -m unittest discover -s tests -v
```

Run the complete suite, including frontend interaction tests:

```sh
npm ci --ignore-scripts
npm test
```

Tests use temporary databases and mocked model responses; they require no API key. Frontend tests use jsdom. Coverage includes initial evidence assessment, follow-up records, conflicting findings, clip changes, scope confirmation, approval gates, role restrictions, stale writes, duplicate simulations, persistence, source escaping, dialogs, and error handling. Live provider checks are separate from deterministic tests.

## Repository structure

```text
app.py                  HTTP server, persistence, and policy-controlled workflow
ai.py                   Server-side model adapter and structured analysis
static/                 Dashboard and interaction code
data/demo_records.json  Fictional Northgate starting records
examples/               Follow-up records for the walkthrough
tests/                  Backend, HTTP, and frontend tests
docs/design.md          Decision rules, assumptions, and limitations
```

## Scope

This is a local prototype for the supplied Northgate scenario. It does not inspect video, execute camera tests, monitor inboxes, or send real messages. The scope editor handles the two starting claims; entirely new customer claims or changed success criteria require an extension. Real multi-user authentication, external connectors, and production deployment are outside this implementation.

Local credentials, assignment documents, databases, generated exports, and development audit notes are excluded from version control.
