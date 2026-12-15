# Why short inputs keep the original reader

An early [candidate](https://github.com/dheeraj-juvvadi/Cap/commit/df85d20c174a350c8356ba26c54b6c5168d6dd35) attempted reuse on all completed eligible tracks. Two initial pairs on the public two-take recording took 3.679 → 4.163 s. Both decoded outputs matched. The first progress callback on one trial took 546 ms versus 85 ms, although setup itself took about 5 ms on both sides. The source files are only 14–17 s apiece. See [original samples](original.jsonl).

I repeated that older comparison with three arms in all six orders, using the baseline and the same candidate binary with the hint omitted and supplied. See [all 18 samples](samples.jsonl). Every comparison matched after decoding. With the same binary, reuse finished sooner on three of six pairs. The median within-pair change was −9 ms of wall time and +0.68 ms for setup. The magnitude of the initial difference did not reproduce consistently. Host variability was sufficient to affect the numbers.

The patch now skips proof collection at load and both verification passes at export for inputs below 30 seconds, missing durations and non-finite values. Thirty seconds is a conservative cutoff above the short controls, not a claim about a universal crossover point. The change uses only track metadata that GPUI has already loaded. Mixed-length tracks can take different paths.

These exploratory trials used the original headless editor constructor, which did its own metadata loading. The final comparison uses the preloaded constructor that mirrors the GPUI window and times that metadata load on both revisions. Compare within each experiment, without subtracting measurements from different experiments.

To reproduce the diagnostic only, follow the parent build recipe with the early candidate and the two drivers from this folder. Run `python3 isolate.py "$FIXTURES/reference-recording.cap" "$BIN_FOLDER" "$NEW_OUTPUT"` from the Cap checkout. This is separate from the final timing and correctness results.
