# Known limitations — v0.1.0-beta

Mirror of the repository `KNOWN_LIMITATIONS.md`, restated for release
reviewers. Nothing here is a defect being hidden; each item is either a
deliberate product boundary or an operator action required before
production.

1. **Not a certification.** Evidence audit only; human ecologist
   sign-off remains the professional authority.
2. **Rulebook unverified until signed.** No professional sign-off is
   included or fabricated. `FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL`
   can block approval until a real one is recorded; `render.yaml` sets it
   to `0` for the synthetic hackathon demo only.
3. **Scope:** England NBW walkover surveys only.
4. **Live model variance:** Gemini-dependent; degraded runs are flagged,
   never reported as clean successes. Offline runs are labelled offline.
5. **Scheduler is single-instance** (no distributed lock) and requires
   S3 credentials + passphrase to enable.
6. **No raw third-party data redistribution** — reference pack ships
   derived DB + metadata only.
7. **Persistent disk required** in production; free-tier Render is not
   supported for real deployments.
8. **OCR dependency:** image coordinate scanning needs `tesseract-ocr`;
   without it raster evidence fails closed for privileged viewers.
9. **Evaluation measures software invariants**, not ecological accuracy.
