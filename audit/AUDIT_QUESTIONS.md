# Audit decisions and questions

28 December 2026 · Phase 10 · Confirmed baseline `AVITCSE_ExamHub_v2.zip`  
SHA-256 `04682892a6e09da38e84a52b88de2bcdf741409713d959d53b2c186bf4bcd8d0`

| ID | Status | Decision or question | Why it matters |
|---|---|---|---|
| Q01 | Confirmed | Use AVITCSE_ExamHub_v2.zip. | Phase 1 approved and all 57 members verified. |
| Q02 | Open before deployment assessment | Will the first live exam run on the campus LAN only or over the public internet? Where will the web app, PostgreSQL and grading broker run? | Determines operating boundaries, network assumptions and capacity checks. |
| Q03 | Partly resolved | Confirm saved work immediately. Grades follow later. How long may final grading take? | The receipt must be independent of judge latency. The final grading deadline remains open. |
| Q04 | Open before data retention review | How long must original submissions, drafts, proctor events and retest history remain available for appeals? | Determines backup and archive acceptance criteria. |
| Q05 | Confirmed | Target 500–1,000 simultaneous students. | Use separate student identities in realistic capacity tests. |
| Q06 | Confirmed | Warn twice and lock on the third counted event. | Verify both counting and lock behavior. |
| Q07 | Confirmed | Faculty may manage all departments. | Avoid treating intentional cross-department access as a defect. |
| Q08 | Confirmed | Show clearly labelled provisional statistics for completed attempts only while grading continues. | EH-006. Exclude active and pending attempts from these figures. |
| Q09 | Open before result policy tests | Should cancelled and force-terminated attempts count in pass rates or appear only in a separate review list? | A terminal technical state alone does not determine academic eligibility. |
| Q10 | Open before grade policy tests | When there are drafts in several languages, should the latest nonempty draft or an explicitly selected version be graded? | The current lookup chooses the latest nonempty draft per problem before checking starter code. |
| Q11 | Open for practice UX | Should students be able to copy and paste in ordinary practice? | The shared editor disables both in practice and exams. Decide separately from the proctored exam policy. |
| Q12 | Open before deployment | During a live exam, how much saved work can be lost and how quickly must service resume? | Sets the recovery point and recovery time objectives for EH-040. |
| Q13 | Open before staff rollout | Does AVIT already enforce MFA for staff through a campus identity service, or must ExamHub provide it? | Determines the enforcement and recovery path for EH-041. |
| Q14 | Open before load acceptance | What p95 delay is acceptable for draft saves and submission receipts during a synchronized finish? | Keeps response targets separate from the final grade deadline in Q03. |
| Q15 | Open before launch | During a grader outage, should new graded exams pause while existing students can resume, save and submit for later grading? | Recommended by EH-050. Decide how faculty communicate delays or time adjustments. |
| Q16 | Open before ranking changes | Should exam rankings stay faculty-only, or should students see anonymized rankings after all eligible grades are final? | The current switch has no observed effect. Keep practice ranks separate. |

## Phase 3 checkpoint

Q02, the grading deadline in Q03, Q04, Q09, Q10 and Q11 remain open. No new decision is required for Phase 4. Q04 should guide retention and recovery design. Q09 applies to the observed CANCELLED_VIOLATION state. Q10 affects the draft selection used during recovery. Q06 is confirmed for the API lock threshold, with incorrect warning counts tracked under EH-023. No policy was changed.

## Phase 4 checkpoint

Q02, Q03 grading deadline, Q04, Q09, Q10, Q11 and Q12 remain open. Confirm retention and recovery objectives before launch. They do not block the Phase 5 review.

## Phase 5 checkpoint

Q02–Q04 and Q09–Q13 remain open. Q03 concerns final grading time only. No decision blocks isolated Phase 6 regression testing.

## Phase 6 checkpoint

Q02–Q04 and Q09–Q13 remain open. No new policy is assumed for late work. B14 documents an edit made before the deadline that was still pending at cutoff. Q02 hosting details and Q03 grading deadline are especially relevant to Phase 7. No new decision blocks isolated measurements.

## Phase 7 checkpoint

Q02–Q04 and Q09–Q14 remain open. Hosting topology, grading deadline and response objectives directly affect capacity acceptance. Phase 8 can review deployment files without assuming a specific host.

## Phase 8 checkpoint

Q02–Q04 and Q09–Q15 remain open. Q15 is proposed, not implemented. No decision blocks Phase 9.

## Phase 9 checkpoint

Q02–Q04 and Q09–Q16 remain open. Q03 concerns grade timing only. None prevents Phase 10 consolidation. Carry unresolved decisions explicitly into the final report.

## Phase 10 • Open decisions at close

Confirmed Q01 and Q05–Q08. Q03 is partly resolved. Q02–Q04 and Q09–Q16 therefore contain 11 open or partly open decisions. The action plan assigns proposed decision owners. No answer has been inferred from earlier recommendations. These decisions remain open for implementation and release approval.

## Phase 11 · 28 December 2026

The source copy implements immediate queued receipts, provisional statistics and two warnings followed by a lock. Faculty access remains campus-wide. No new policy answers were assumed. Q02–Q04 and Q09–Q16 remain open, including grading deadlines and whether to exclude terminated attempts. The current calculations retain all terminal statuses.
