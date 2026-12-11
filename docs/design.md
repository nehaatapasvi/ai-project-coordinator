# Design and decision rules

## Evidence before readiness

The initial source records establish two customer promises: an after-hours entry should trigger an alert, and distinct visitors should be counted across lobby and hallway cameras. The test report verifies the alert, with a six-second delay and no stated customer latency threshold. It does not verify distinct visitor counting: four volunteers produced eight camera tracks, and the report explicitly says cross-camera deduplication was not tested.

The correct initial result is therefore one supported claim and one unverified claim. The sales tracker’s ready status and the completed video edit are useful context, but cannot replace evidence for the exact requested behavior. The next proposed action is an internal testing request to Dev, with Mira involved if new capture is needed.

The known presentation information describes Slide 4 only. The application does not invent the content of unseen slides. Proposed wording must be assessed against the current customer-confirmed scope before the case can be ready for final review.

## State and updates

Source records are immutable and numbered. Accepted evidence is appended rather than overwritten. A finding identifies its claim, source excerpt, test or clip reference, material version, reviewer, and any explicitly superseded findings.

Pending work is derived from unsatisfied conditions. It keeps stable task identities, owners, dependencies, progress notes, and resolution history. New records trigger AI analysis, while accepted changes trigger readiness reconciliation. AI output is a proposal until the appropriate human reviews it.

Conflicting evidence remains unresolved until a reviewer explicitly explains which earlier finding has been superseded. Later inconclusive evidence does not automatically erase an earlier verified result. Evidence for an older video version cannot validate a replacement clip.

## Human authority

Arun owns customer-facing wording changes, external communication, and final sign-off. Dev owns testing; Mira owns video and capture. The application additionally requires Dev to review test findings, Mira to review capture updates, and a human to approve each simulated message. These added controls are distinguished from the fictional company rules.

Readiness for Arun’s review and final approval are separate states. Existing presentation content that already reflects the agreed scope does not require an invented wording-change approval. Approving new wording does not validate behavior or approve the entire demo.

Approvals bind to exact content and relevant dependencies. A pending unrelated update temporarily requires review, but does not erase an existing approval. Accepted material changes invalidate affected sign-off. Mutations and audit changes commit in a single SQLite transaction; expected revisions reject stale writes.

## AI boundary

The model receives the goal, records, and accepted state. It returns schema-constrained findings with exact source excerpts and references. The server validates them before they enter the review queue. Records are untrusted data and cannot grant permissions. The model has no tools for sending messages or changing accepted state directly.

Model errors, refusals, and incomplete responses preserve accepted state and expose a retry path. Users can manually prepare a cited finding when automatic analysis is unavailable.

## Assumptions and limits

- The requesting manager is unnamed. Arun is identified as the final approver, not assumed to be that manager.
- “Tomorrow at 2 p.m.” remains relative because the source records do not establish a calendar date or timezone.
- Demo roles exercise server-side authorization but do not authenticate real people.
- Behavioral evidence can come from a test or an explicit observation of the exact behavior in a clip. A named clip version, source quote, and human exact-behavior confirmation are required. Ready-only notes and explicitly ambiguous or unverified excerpts cannot establish support.
- Scope changes can remove or restore the two starting claims when backed by explicit customer confirmation. New claims and revised success criteria require extending the claim model.
- Messages are simulated. The application does not inspect clips, execute tests, or monitor external sources.
- Automated UI checks use a DOM harness. Real-browser visual verification remains a separate manual check.

## Focused conformance checks

The regression suite checks the initial Northgate result, new evidence awaiting review, customer-confirmed scope changes, Slide 4 staying unchanged pending approval, missing clips routing to Mira, missing tests routing to Dev, explicit clip observations, ambiguous evidence, material-version changes, cited exports, and exact next-action drafts at every stage. No separate-reviewer or file-outbox requirement is imposed: those are not part of the original scenario.
