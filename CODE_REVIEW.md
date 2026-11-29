# Four Souls code review

Apply this rubric to a specific commit or PR diff. Reviewers must trace changed producers and consumers through the public command path, inspect the relevant tests, and cite concrete evidence for each score. Use the same input revision, diff, test evidence, and rubric for each reviewer when comparing systems.

| Dimension | Weight |
|---|---:|
| Functional and gameplay correctness | 25% |
| Architecture and separation of responsibilities | 20% |
| Maintainability and readability | 15% |
| Test quality and regression coverage | 15% |
| Determinism and execution safety | 10% |
| Type safety and contract enforcement | 5% |
| Performance and resource efficiency | 5% |
| Security and robustness | 5% |

Score each dimension from 0 to 10. Use 0 for a broken or absent contract, 5 for partial evidence with significant gaps, and 10 for a verified contract with relevant positive and negative scenarios. Explain intermediate scores. Multiply each dimension by its percentage weight and divide by 10, then sum for the overall score out of 100. Report any dimension that could not be assessed and leave the overall score pending if evidence is insufficient.

| Score | Advisory interpretation |
|---|---|
| 90–100 | Excellent |
| 80–89 | Good |
| 70–79 | Acceptable with improvements |
| 60–69 | Significant technical debt |
| Below 60 | Requires substantial attention |

For each substantive finding, include the file and line, problem, P0–P3 severity, concrete failure scenario, smallest suitable fix, recommended regression test, and high/medium/low confidence. Separate observed failures from source-based risks. Confirm P0 findings with the relevant rule, a reproducer or independent maintainer review. Human reviewers own disposition and merge decisions. Scores are advisory.

## Four Souls checks

- **Rules fidelity.** Compare supported behavior with the official printed edition and extended rulebook. Walk priority windows, cost commitment (including cancellation), target restrictions and trigger delivery. Verify each trigger is generated once.
- **Physical integrity.** Trace every affected card through one physical destination. Check identity and incarnation retirement, and verify stale targets fail when the same slot is occupied again.
- **Execution safety.** Exercise invalid and repeated commands. Check that instructions, decisions, child results and finalized rolls are consumed once. Verify continuations yield or make bounded progress and reject reentry.
- **Determinism.** Check RNG ownership, stable ordering and deterministic IDs. Verify invalid commands preserve RNG. Compare ordered command/event traces and final-state digests across repetitions or applicable changes.
- **Architecture.** Use existing providers, typed boundaries and public commands. Check for competing transitions, special-case gameplay in generic layers, adapter access to privileged state and unauthorized milestone expansion.
- **Tests and robustness.** Follow each assertion to an externally observable consequence. Look for untested failures, mocked implementations, silent exceptions, insecure handling and resource growth on long runs.

## Calibration

Use the clean control and the seven one-at-a-time diffs in [mutation_review.py](scripts/mutation_review.py). For each candidate, present the same base and patch in shuffled order without names or expected results. Ask reviewers for the rubric output before revealing the targets. Record a hit only when the reviewer identifies the harmful changed behavior and a concrete reproducer. Record every missed target, every unsupported finding on the clean control, and collateral false positives. Resolve differences with the named failing tests and source inspection. Repeat identical inputs if measuring consistency.

Use the regular PR review path for the human fallback. For local AI assistance, apply this same rubric to the working diff and check each finding against the cited code and test evidence.
