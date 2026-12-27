# Independent Ecologist Rulebook Review and Sign-off

**This form must be completed by a real, appropriately qualified independent ecologist. Do not invent membership IDs, dates, signatures or credentials.**

## Reviewer identity

- Full name:
- Organisation:
- Professional body:
- Membership grade / registration category:
- Registration number (if applicable):
- Evidence of registration checked by:
- Date and method checked:

## Material reviewed

- FieldProof rulebook version / SHA-256:
- Rulebook file: `fieldproof/rules.yaml`
- Jurisdiction: England
- Survey scope: Night-time Bat Walkover (NBW)
- Referenced guidance: Bat Conservation Trust, *Bat Surveys for Professional Ecologists*, fourth edition; amendment dated 25 March 2024 (verify applicability and source independently).
- Application build / commit:
- Test report / evaluation report IDs:

## Review checklist

For each row, mark Approved / Amend / Not applicable and add a source/section reference.

| Review area | Decision | Source / section | Comments / required amendments |
|---|---|---|---|
| Rulebook scope and limitations | | | |
| Source documents and editions | | | |
| Survey metadata requirements | | | |
| Survey timing / sunset interpretation | | | |
| Stationary observation requirements | | | |
| Walk start / end chronology | | | |
| Weather recording and interpretation | | | |
| Equipment and surveyor competence fields | | | |
| Survey effort / seasonal context | | | |
| Evidence references and provenance | | | |
| Coordinate / coverage interpretation | | | |
| Non-detection vs absence semantics | | | |
| Claim verdict wording | | | |
| Severity labels and finding descriptions | | | |
| Adversarial review limitations | | | |
| Remediation and closing-test logic | | | |
| Re-audit comparison interpretation | | | |
| Human approval / certification disclaimer | | | |
| False-positive / false-negative examples | | | |

## Test cases personally reviewed

| Fixture / run ID | Result inspected | Ecological assessment | Amendments |
|---|---|---|---|
| Oakridge Meadow good | | | |
| Oakridge Meadow flawed | | | |
| Absolute absence compound claim | | | |
| Timing / weather edge cases | | | |
| Coverage gap / outside-boundary observation | | | |
| Live Gemini false-positive case (`CLEAN-001`, if reproduced) | | | |

## Decision

Select one:

- [ ] Approved for the stated NBW evidence-audit support scope, subject to the limitations below.
- [ ] Approved with amendments listed below; do not mark rulebook verified until amendments are completed and checked.
- [ ] Not approved; further scientific review and software changes are required.

Limitations / conditions:


Required amendments and owners:


Reviewer declaration:

I confirm that I personally reviewed the materials identified above and that the professional details supplied on this form are accurate. My sign-off applies only to the stated jurisdiction, survey type, rulebook version and scope. It does not certify that FieldProof is a statutory authority, does not certify individual ecological surveys, and does not replace project-specific professional judgement.

- Reviewer signature:
- Date:
- Administrator who checked registration:
- Verification record ID:

**Implementation note:** `verification_status` in `fieldproof/rules.yaml` must remain `pending_ecologist_review` until the reviewer has genuinely signed, any required amendments are completed, and an administrator records the verification. Do not infer sign-off from completion of software tests.
