# Claim Deliberation and Evidence Lineage

FieldProof records the claim auditor's model proposal, the deterministic guardrail result, adversarial reviewer outcomes, and subsequent human review and remediation activity as separate records. The feature is read-only in the UI; it does not change how verdicts, findings, or human decisions are made.

## Data flow

```text
Original report page/block (DOC-pN)
              |
              v
      Extracted claim record
              |
              v
      Claim auditor proposal
              |
              v
       Deterministic guard()
         |             |
         |             +--> guardrail_intervention execution event
         v
  Append claim_revision record
              |
              v
     Adversarial reviewer
       |             |
   accepted       challenged
                     |
                     v
              Next audit round
                     |
                     v
          New claim_revision

Related finding records link the claim to human review, evidence-request,
and remediation records. These are joined at read time; they are not copied
into a second authoritative store.
```

## Storage model

All records are stored in the existing SQLite document store under the internal run ID.

### `claim_revision`

One append-only record per claim-auditor pass:

- `revision_id`, `run_id`, `claim_id`, `version`, `round`, `timestamp`
- `assessment_status` (`success` or `agent_failed`)
- `proposed_verdict` and `proposed_reasoning`
- `final_verdict` and `final_reasoning` after deterministic checks
- `evidence_for`, `evidence_against`, `missing`, `safer_wording`
- `guardrail_events`, containing the deterministic reason code and before/after verdict values

`version` is assigned from the existing claim's highest persisted revision and is monotonic within the sequential claim workflow. The latest verdict remains in the pre-existing `verdict` record for compatibility with reports and other APIs.

### `claim_deliberation_event`

One append-only record per adversarial-review outcome:

- `event_id`, `run_id`, `claim_id`, `round`, `timestamp`
- `result`: `accepted`, `challenged`, `invalid_evidence`, or `not_run`
- question, controlled challenge reason, valid evidence IDs and invalid evidence IDs

The existing `review`, `challenge`, and `review_status` records remain the operational workflow source of truth. The new event records preserve round history without replacing those records. Legacy audits can display their retained older review/challenge records but are labelled as incomplete history because missing model revisions cannot be reconstructed.

### Evidence lineage

Lineage is assembled from the stored records on each API request. It relates source evidence IDs to:

- Claim support, contradiction/limitation, and missing evidence.
- Adversarial-review citations and invalid citations.
- Human-review citations (including the source run for cross-run evidence).
- Evidence-request submissions and fulfilment events.
- Human remediation-progress evidence.
- The original report page/block (`DOC-pN`).

Each lineage item contains the evidence ID, source run ID, relationships, resolvability, source file, source row/page and SHA-256 when available. Original evidence content is not duplicated in this endpoint; the frontend opens it through the existing permission-checked evidence viewer, which retrieves from the immutable run snapshot.

### Human review and remediation

Human finding decisions remain in `human_review_event`; evidence requests remain in `evidence_request` and `evidence_request_event`; human remediation progress remains in `action_status_event` and `action_status_latest`. The deliberation API joins these records to a claim through explicit `claim_id` / `claim_ids` metadata on findings, with an exact-quote fallback for older finding records.

## API

`GET /runs/{run_id}/claims/{claim_id}/history`

Requires `audits.read`. The API resolves either an API run ID or internal run ID using the existing `_resolve()` helper and returns:

- `claim`, `current_verdict`, `current_review_status`
- `revisions`, `adversarial_events`, `legacy_challenges`
- `timeline`
- `related_findings`, `remediation_actions`
- `human_reviews`, `evidence_requests`, request events and remediation events
- `evidence_lineage`
- per-section access flags: `human_review_access`, `evidence_request_access`, `remediation_access`
- `history_complete`

The endpoint independently applies the existing permissions:

- `findings.review` for human reviewer identities, decisions and rationales.
- `evidence.request` for evidence-request details.
- `remediation.update` for human remediation notes and progress events.

Roles lacking one permission can still see the other sections they are authorised to access. `audits.read` alone exposes AI deliberation and non-sensitive lineage metadata, not restricted human workbench notes.

The endpoint never bypasses the separate `evidence.read` permission. Evidence payloads are fetched lazily by `EvidenceReference`. Users without `evidence.precise_locations` receive coordinate redaction in narrative fields as well as structured records.

## Frontend

`ClaimReview.tsx` adds an expandable **View deliberation and evidence lineage** panel to each claim. `ClaimDeliberation.tsx` displays:

1. Chronological assessment/review/human timeline.
2. Original extracted claim and source locator.
3. Model proposal versus deterministic guarded result, with individual guardrail reason codes.
4. Adversarial review decisions and referenced evidence.
5. Human review, evidence requests and remediation progress according to the current user's permissions.
6. Evidence lineage with source run, source file, row/page and truncated SHA-256.
7. Links to related findings and the existing immutable evidence viewer.

## Invariants

- A new revision never overwrites a prior `claim_revision`.
- The current operational verdict continues to be stored in `verdict`.
- A model proposal and its deterministic post-guard result are displayed separately.
- An adversarial challenge does not itself rewrite or resolve a finding.
- Human review decisions do not overwrite model revisions.
- Evidence IDs are displayed as resolvable or unresolved; unknown citations are not silently treated as valid.
- Cross-run evidence references retain the source run ID.
- Non-precise-location roles receive redaction of coordinate pairs in returned free-text narratives.
- Older runs are explicitly labelled as lacking complete versioned history; absent history is not fabricated.

## Tests

Backend tests: `tests/test_claim_deliberation.py` covers append-only version numbering, guardrail preservation, API joins, per-claim isolation, legacy compatibility, claim/finding relationships, permission separation, legacy verdict lineage and free-text coordinate redaction.

Frontend tests: `frontend/src/components/ClaimDeliberation.test.tsx` covers proposal/guardrail display, adversarial and human records, source lineage, legacy-history disclosure and recoverable API errors.
