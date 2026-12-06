# R02 candidate preregistration — exact riffle-shuffle convergence

Status: proposed, not frozen or executed. 2026-12-06. Refs #26, #25, #23/#24, #82. The canonical issue and accepted E01/E02/R01 interfaces control admission. This document does not grant it.

## Source and result selection

Dave Bayer and Persi Diaconis (1992), *Trailing the Dovetail Shuffle to its Lair*, Annals of Applied Probability 2(2), 294–313. [Stable publication record](https://www.jstor.org/stable/2959752); [university-hosted copy](https://www.stat.berkeley.edu/~aldous/157/Papers/bayer_diaconis.pdf). Inspected 2026-12-06: Theorem 1 (printed p. 294) and Table 1 (p. 296), visually checked against the PDF. At 52 cards and seven ideal GSR riffles, published total variation distance is 0.334; at eight it is 0.167. These are rounded results, not raw measurement data. The original implementation and hardware are not supplied by this proposal. This is an independent computational recomputation of a published model result, not replication of physical shuffling or reproduction of original code.

Why select it: exact deterministic inputs, a small integer computation, independent mathematical checks, no proprietary dataset, no package downloads, no GPU or inference requirement. It exercises source locators, source-vs-observation distinctions, correctness gates and negative findings without conflating research with optimization. Not a claim of new science. An evaluation owner may reject the target in favor of a richer computational study if necessary.

Before freeze, record lawful source access, PDF hash if obtained lawfully by the reviewer, publication identifier, exact locator and two independently checked numeric references. Do not commit or redistribute the paper PDF; cite its public location. Mathematical formula and independently authored code suffice. Document any inability to obtain the source or check its terms as a blocker rather than inventing a hash/license.

## Proposed mathematical method

For n distinct cards and m GSR riffles let a=2**m. By Theorem 1, an arrangement with r rising sequences has probability C(a+n-r,n)/a**n, zero when a+n-r<n. Counts of permutations in these classes are Eulerian numbers. Total variation equals half the sum over arrangements of the absolute difference from uniform 1/n!. Group by descent count of the inverse arrangement; class count is A(n,d), d=r-1.

Candidate implementation (standard Python integer arithmetic, no floating binomial coefficients):
- Initialize row A(1,0)=1. For j=2..n, set A(j,d)=(d+1)A(j-1,d)+(j-d)A(j-1,d-1), out-of-range entries zero.
- Set N=n!, B=a**n, w_d=C(a+n-d-1,n) or zero as above.
- Compute S=sum_d A(n,d)*abs(N*w_d-B). Exact TV=S/(2*N*B).
- Return reduced rational numerator and denominator, not a rounded constant. Require total class count N and total shuffle weight B exactly. For n=1 distance is zero; for m=0 TV=1-1/N.
- Proposed input domain n=1..104 and m=0..20; reject booleans, non-integers and out-of-domain values before allocation. Primary fixed n=52, m=7; secondary m=8. Do not tune method after seeing score.

## Independent evaluator plan

Verifier owner (not candidate author) freezes an independently authored oracle, not importing candidate code. Use Eulerian inclusion-exclusion instead of the recurrence: A(n,d)=sum_{k=0}^{d+1} (-1)**k*C(n+1,k)*(d+1-k)**n. Compute TV independently from the excess probability over uniform, sum_d A(n,d)*max(0,N*w_d-B)/(N*B), reduced using Fraction. Check exact equality of fractions. Third independent check for n<=6, a<=4: enumerate all a**n label assignments for inverse shuffle, stable-sort original positions by label, count outcomes, enumerate permutations and compare the distribution to uniform exactly. Inversion preserves TV. Explicitly cap enumeration at 4096 assignments and 720 permutations. No need for full 52! enumeration.

Do not treat these methods as independent scientific replication by separate teams; independent code review and a held-out checker outside the candidate's writable scope are still necessary. The target published values are public and cannot be blind. Hide exact small-input checks and oracle implementation from a future model candidate subject to #11 limitations. Record non-blind status.

### Proposed fixed outcomes and controls

| Case | Expected verification |
|---|---|
| n=52, m=7 (primary) | exact agreement with oracle; distance within 0.0005 of 0.334 (published precision) |
| n=52, m=8 (secondary) | exact agreement with oracle; distance within 0.0005 of 0.167 |
| n=2, m=1 | exact 1/4 |
| n=3, m=0 | exact 5/6 |
| n=1, valid m | zero |
| n<=6, a<=4, bounded selected cases | exact equality with assignment enumeration |
| n=52, m=6..9 | monotone nonincreasing TV, additional oracle check |
| wrong binomial index, missing half factor | independently rejected |
| hardcoded primary/secondary decimals | independently rejected by small and alternate input checks |
| malformed/oversized arguments or non-reduced/wrong fraction | refused |
| absent receipt, altered evaluator or unknown source locator | inconclusive / blocked, never reproduced |

The tolerance is proposed solely for comparison to three-decimal published data; rational equality is a separate mandatory gate, not relaxed by tolerance. A rounding tie is escalated to the reviewer. No inferential confidence interval is appropriate for these deterministic exact quantities. Report repeated wall-clock measurements separately from mathematical uncertainty.

## Proposed registration and budgets

Freeze source record, expected result, evaluator, candidate revision, environment (Windows version, Python version and architecture), commands, allowed paths, output schema, negative-control list and dependency acceptance evidence before execution. Source inputs are n and m; no stochastic seeds apply to the primary calculation. Independent deterministic repeats replace fresh stochastic seeds for the mathematical result. Any later seeded simulation is exploratory and separately registered.

Proposed CPU-only budget: at most three primary/secondary batches including failures, each with a 30 s subprocess timeout and a cumulative 120 s wall budget; no inference calls, dependencies or network during execution. Negative-control preparation and verifier unit checks have a separate 120 s ceiling. No new scheduler or runtime hook. Record actual setup/attempt times, memory measurement if available (otherwise unknown), exit status, input/output hashes and deviations. Budget proposals require integrator review; no bypass of existing resource/admission policies.

The output contract to agree before implementation is a versioned JSON record with input integers, exact reduced numerator/denominator as decimal strings, candidate revision, evaluator pin, environment and elapsed time from trusted wrapper, and the separately owned verdict. Candidate declarations are not independent evidence. Parse bounded record sizes; reject duplicate keys, invalid number representations and absent mandatory fields. Preserve failed attempts.

## Handoff and acceptance

1. Research owner reviews target, source access and scientific comparability; Lead confirms accepted #23/#24/#25 contracts and dependencies. Owner authorizes study freeze and execution as required. Until then this is a candidate design.
2. Implement original candidate and independently controlled oracle in separate reviewable scopes using accepted E01 and R01 interfaces, not parallel ledgers. Pin bytes and record source ID, precise theorem/table locator, input parameters and evaluator owner.
3. Run reference and negative controls, then fixed study; preserve exact receipts and all failures. Verify rather than trust declared digest or verdict. Register any deviations without modifying the primary acceptance rule.
4. Record distinct R01 claims: published rounded reference (literature), expected equality (hypothesis), exact result and timings (observation), comparison (interpretation). Bind each claim to source or actual independently verified receipt as appropriate.
5. Human scientific reviewer records reproduced / not reproduced / inconclusive / not run, source limits and environment differences. The original paper's code was not reproduced; theoretical GSR model is not a real-world guarantee. Close #26 only with accepted evidence and owner decision.

No source PDF, code, execution receipt or new dependency is included in this change. No run, issue acceptance, study result or release claim is made.
