# Episode 5 benchmark report: Dory 2.0 4B (looped) vs Qwen4-35B-A3B on one 24 GB L4

25 December 2026. Five curated coding tickets from the frozen coffee-shop POS gauntlet, two attempts each, 40,000 output tokens per attempt.

## 1. Executive summary

| Five main tickets | Qwen4-35B-A3B, 4-bit | Dory Q8_0, 4 loops | Dory Q8_0, 1 loop |
|---|---|---|---|
| **Solved (official rules)** | 4 / 5 | **5 / 5** | 1 / 5 |
| Solved on the first attempt | 2 | **4** | 1 |
| Code passed all hidden tests, token cap ignored | 5 / 5 | 5 / 5 | 1 / 5 |
| Agent time, all attempts | **78.6 min** | 98.5 min | 119.1 min |
| Output tokens, all attempts | 254,825 | **107,391** | 287,278 |
| GPU cost at the spot rate | **Rs 38.23** | Rs 46.35 | Rs 56.16 |
| **Cost per solved ticket** | Rs 9.56 | **Rs 9.27** | Rs 56.16 |
| Peak VRAM | 21,170 MiB | 12,068 MiB | **7,402 MiB** |

**Winners under the official rules**
- **Fastest: Qwen4.** Lowest total time. It was quicker than Dory at 4 loops on T06, T07 and T09, and slower on T05 and T10.
- **Smartest: Dory at 4 loops.** The only config to solve all five.
- **Cheapest per solved ticket: Dory at 4 loops, by Rs 0.29.** That is a tie in practice.

**The result depends on the token cap.** On T09 Qwen4's code passed 15/15 hidden tests in both attempts, but both hit the 40,000-token cap before the agent finished, so the ticket counts as failed
(the original rule, frozen before the run). The same happened on its first T10 attempt (9/9, over the cap). If only the hidden tests counted and runs stopped at the first correct attempt, Qwen4 would **tie at 5/5**, take 55.0 min,
and cost **Rs 5.42** per solved ticket against Rs 9.27. The video should show both views.

**This is five tickets with one run each. It does not establish a general winner.**

## 2. Benchmark manifest
- **Frozen repo:** `omg-marathon` @ `70337c4`, unchanged after every run. Hidden-test fingerprint `af142795eb8f94900eb8b003a9c16d394fd218799ad3313c2066db357460a3ea`.
- **Tickets.** Each starts from the reference solution of the ticket before it:

| Ticket | Category | Hidden tests | Earlier tests checked for regressions |
|---|---|---|---|
| T06 Daily report | Easy to medium baseline | 12 | 82 |
| T05 Off by a cent | Arithmetic / rounding | 11 (2 already pass before any work) | 71 |
| T07 Second café | Difficult multi-file integration | 10 | 94 |
| T09 Refunds | Complex business logic | 15 | 118 |
| T10 Boss ticket | Concurrency / state | 9 (1 already passes) | 133 |

- **Models:** Qwen4 `unsloth/Qwen4-35B-A3B-GGUF` UD-IQ4_XS, KV cache q8_0. Dory Q8_0, **our own conversion** of NVIDIA's official BF16 GGUF (NVIDIA publishes no Q8_0 GGUF), KV cache f16. SHA-256 values are in `g2/MANIFEST.json`.
- **Backend:** llama.cpp `957aeb2` (the author's branch with Dory support, not merged upstream when checked on 24 December). 131,072 context, all layers on the GPU.
- **Sampling:** temperature 1.0, top_p 0.95; top_k 20 for Qwen4, off for Dory. No fixed seed.
- **Agent:** OpenCode 1.19.6, same image, prompts and tools for every config.
- **Limits per attempt:** 40,000 output tokens, 60 min, 10 min without progress, 400,000 uncached tokens, 32,000 tokens in a single reply (client setting).
- **Attempts:** two. The second continues in the same files and sees the failing checks. An attempt that hits a limit fails even if its tests pass.
- **Hardware:** L4 24 GB for the model, a separate 4-core CPU VM for the agent, tests and grading. All timings below come from this setup.
- **Changes during the run (director's decisions):** quality gate overridden, 2 loops only where 1 and 4 loops differ, on-demand L4 allowed, GPU ceiling raised from Rs 240 to Rs 350. Prompts, sampling, grading and per-attempt limits never changed.

## 3. BF16 vs Q8_0 on T06

| | BF16, 1 loop | Q8_0, 1 loop | BF16, 4 loops | Q8_0, 4 loops |
|---|---|---|---|---|
| Hidden tests | 11/12 | 9/12, then 9/12 | 12/12 | 12/12 |
| Output tokens | 22,113 | 23,897, then 40,000 | 8,215 | 6,402 |
| Time | 930.6 s (15 min cap) | 597.9 s, then 992.7 s | 684.4 s | 338.0 s |
| Peak VRAM | 10,732 MiB | 7,386 MiB | 15,426 MiB | 12,066 MiB |

**Methodology limitation:** the Q8_0 quality gate failed, because 1 loop scored 9/12 against 11/12 for BF16. Both failed the ticket, with different bugs. With one run each at temperature 1.0 this cannot tell quantization damage from chance.
The repeat test was skipped on the director's decision. Every Dory result in this report is for Q8_0, and part of the weak 1-loop score could come from quantization. BF16 ran with the laptop as test machine and one attempt, so its times are not comparable.

Decode speed in the isolated 200-token test: Q8_0 was 1.64x (1 loop) and 1.63x (4 loops) faster than BF16 on commit `957aeb2`.

## 4. Per-ticket scorecard

| Ticket | Config | Attempt 1 | Attempt 2 | Final | Time | Output tokens | Cost (spot rate) |
|---|---|---|---|---|---|---|---|
| T06 | Qwen4 | 12/12 | - | PASS | 2.7 min | 8,224 | Rs 1.68 |
| | Dory 1 loop | 9/12, wrong code | 9/12, token cap | FAIL | 26.5 min | 63,897 | Rs 12.42 |
| | Dory 4 loops | 12/12 | - | PASS | 5.6 min | 6,402 | Rs 2.69 |
| T05 | Qwen4 | 11/11 | - | PASS | 4.4 min | 14,447 | Rs 2.13 |
| | Dory 1 loop | 11/11 | - | PASS | **1.3 min** | 3,120 | **Rs 0.78** |
| | Dory 4 loops | 11/11 | - | PASS | 2.8 min | 3,196 | Rs 1.40 |
| T07 | Qwen4 | 1/10, token cap | 10/10 | PASS | 22.9 min | 76,618 | Rs 10.80 |
| | Dory 1 loop | 0/10, token cap, 94 regressions | 0/10, token cap, 2 regressions | FAIL | 33.3 min | 80,000 | Rs 15.55 |
| | Dory 4 loops | 10/10 | - | PASS | 29.9 min | 32,868 | Rs 13.93 |
| T09 | Qwen4 | 15/15, token cap | 15/15, token cap | FAIL (cap) | 24.5 min | 80,000 | Rs 11.97 |
| | Dory 1 loop | 0/15, single-reply limit | 0/15, token cap, 52 regressions | FAIL | 30.1 min | 73,003 | Rs 14.18 |
| | Dory 4 loops | 15/15 (39,619 tokens) | - | PASS | 37.7 min | 39,619 | Rs 17.61 |
| T10 | Qwen4 | 9/9, token cap | 9/9 | PASS | 24.2 min | 75,536 | Rs 11.65 |
| | Dory 1 loop | 2/9, wrong code | 2/9, token cap | FAIL | 27.8 min | 67,258 | Rs 13.23 |
| | Dory 4 loops | 8/9, wrong code | 9/9 | PASS | 22.5 min | 25,306 | Rs 10.72 |

**2-loop diagnostics** (only tickets where 1 and 4 loops differed most; not part of the main score):

| Ticket | Attempt 1 | Attempt 2 | Final | Time | Output tokens | Cost |
|---|---|---|---|---|---|---|
| T07 | 1/10, token cap, 81 regressions | 10/10 | PASS | 33.3 min | 56,061 | Rs 15.52 |
| T09 | 14/15, wrong code | 15/15 | PASS | 30.1 min | 52,408 | Rs 14.21 |
| T10 | 6/9, wrong code | 6/9, token cap | FAIL | 33.9 min | 59,030 | Rs 15.96 |

T06 also diverged but was the fourth, past the limit of three.

## 5. First-attempt and final accuracy

| | First attempt | Final | Failed attempts by cause |
|---|---|---|---|
| Qwen4 | 2/5 | 4/5 | 4 token cap (3 of them with all hidden tests passing) |
| Dory 1 loop | 1/5 | 1/5 | 5 token cap, 2 wrong code, 1 single-reply limit |
| Dory 4 loops | 4/5 | 5/5 | 1 wrong code |
| Dory 2 loops (3 selected tickets) | 0/3 | 2/3 | 2 token cap, 2 wrong code |

No scored attempt ended on the 60-minute limit, the 10-minute no-progress limit or a context overflow. **Correction to the raw data:** Dory 1 loop's first T09 attempt is logged as `correctness_failure`. It actually ended
inside one reply that reached the client's 32,000-token limit, with no code written. It is shown here as its own category.

## 6. Tokens, speed, VRAM and cost

| | Qwen4 | Dory 1 loop | Dory 2 loops* | Dory 4 loops |
|---|---|---|---|---|
| Decode speed in the runs | 57.5 tok/s | 41.8 | 29.8 | 18.8 |
| Prompt speed (uncached) | 1,590 tok/s | 2,504 | 1,701 | 1,059 |
| Requests | 188 | 256 | 167 | 136 |
| Prompt tokens sent (uncached part) | 6.45M (0.18M) | 8.37M (0.24M) | 5.60M (0.14M) | 4.63M (0.12M) |
| Model load time | 47-49 s cold, 4 s warm | 3-13 s | 3 s | 3-13 s |
| Peak VRAM | 21,170 MiB | 7,402 MiB | 8,972 MiB | 12,068 MiB |
| Cost per solved ticket | Rs 9.56 | Rs 56.16 | Rs 22.85 | Rs 9.27 |
| Cost of the passing attempts only, per solved ticket | Rs 3.61 | Rs 0.78 | Rs 5.21 | Rs 8.29 |
| Real GPU charge for scored attempts | Rs 50.04 | Rs 69.88 | Rs 68.53 | Rs 67.48 |

(\*) Three selected tickets only, so its totals cannot be compared with the other columns.

Comparison costs use GPU seconds at the spot rate (Rs 27.54/h), including model load, agent tool time and grading. Real charges are higher because part of the run used on-demand GPUs at Rs 41.31/h.

## 7. Tool-call reliability

| | Tool calls | Broken JSON | Invalid calls | Calls that returned an error |
|---|---|---|---|---|
| Qwen4 | 265 | 0 | 0 | 9 |
| Dory 1 loop | 340 | 0 | 1 | 16 |
| Dory 2 loops | 217 | 0 | 0 | 0 |
| Dory 4 loops | 203 | 0 | 0 | 1 |

Returned errors include normal events, such as a command the sandbox refuses. One reply cut off by the token cap does not count as broken JSON. The one invalid call had an unterminated string.

## 8. Long-context observations
- Largest real prompts: Qwen4 76,501 tokens, Dory 1 loop 71,595, 2 loops 70,021, 4 loops 67,497. No context failures.
- Dory at 4 loops slowed from about 20 tok/s on small tickets to 18.1 on T09.
- Synthetic long prompts (Gate 1, Dory on BF16): Qwen4 wrote at 56.1 tok/s after 114,270 tokens, Dory 1 loop at 22.3 and 4 loops at 9.7 after 121,962.

## 9. Actual versus configured loops

| Set | Server log | KV cache allocated | Decode, 200-token test |
|---|---|---|---|
| 1 | `num_loops = 1` | 3,072 MiB | 50.7 tok/s |
| 2 | `num_loops = 2` | 4,608 MiB | 35.5 tok/s |
| 4 | `num_loops = 4` | 7,680 MiB | 22.6 tok/s |

The server logged the configured value in every Dory run, and memory and speed change as expected (4 loops cost 2.24x the time per token of 1 loop). llama.cpp does not report loops executed per token, so this is strong indirect evidence, not a direct count.

## 10-12. The three winners
- **10. Fastest: Qwen4**, 78.6 min in total against 98.5 for Dory at 4 loops. The single fastest solve was Dory at 1 loop on T05, 1.3 min.
- **11. Highest accuracy: Dory at 4 loops**, 5/5 and 4/5 on the first attempt. If the token cap is ignored, Qwen4 ties on both.
- **12. Lowest cost per solved ticket: Dory at 4 loops**, Rs 9.27 against Rs 9.56 for Qwen4. Without the cap, Qwen4 wins clearly at Rs 5.42.

## 13. Sharpest divergences and exact bugs

**T10, two orders for the last sandwich.** Dory at 4 loops made the check and the update one step:
```diff
- stock = conn.execute("SELECT stock FROM items WHERE id = ?", (item_id,)).fetchone()["stock"]
- if stock is not None and stock < qty:
+ cur = conn.execute(
+     "UPDATE items SET stock = stock - ? WHERE id = ? AND (stock IS NULL OR stock >= ?)",
+     (qty, item_id, qty))
+ if cur.rowcount == 0:
```
Dory at 1 loop changed only `db.py` and `payments.py` and never touched the stock code. Two simultaneous orders both succeeded: `assert [201, 201] == [201, 409]`. Its second attempt spent 40,000 tokens and changed 0 lines.
At 4 loops the first attempt also had a bug: two identical payments at the same moment gave a 500 error. It fixed that by catching `sqlite3.IntegrityError`.

**T06, the unused date.** At 1 loop the report reads the date and never uses it, so it counts every order ever made:
```python
day = _date.fromisoformat(date)          # never used again
orders = conn.execute("SELECT * FROM orders").fetchall()
```
At 4 loops the same model wrote the missing filter:
```python
dt = parse_dt(o["created_at"]).astimezone(NYT)
if dt.date() != date:
    continue
```
Given the three failing checks, 1 loop then spent 40,000 tokens and changed only a scratch test file.

**T09, thinking without coding.** Dory at 1 loop planned the refund feature in a single reply until it reached the 32,000-token limit, and wrote no code. In the second attempt it called four helper functions it never defined
(`_parse_payments`, `_parse_refunds`, `_parse_refunded`, `_parse_paid`), so every order request returned a 500 error and 52 earlier tests broke. At 4 loops it passed 15/15 first try, with 381 tokens left. At 2 loops it missed one check (the daily report ignored a refund: 19.95 instead of 13.65), then fixed it.

**T07, one missing import.** At 1 loop, `outlets.py` used `Request` without importing it, so the app could not start and all 94 earlier tests failed. The second attempt added the import but ran out of tokens before the feature worked.

## 14. Limitations and selection bias
- **Five tickets, one run per config, random sampling.** A repeat could change individual results.
- **Curated tickets.** They were picked by hand and lean harder than the full ten.
- **The 40,000-token cap shaped the outcome.** 11 of the 29 attempts ended on it. It hurts verbose models, and it counted correct Qwen4 code as failed. Dory at 4 loops passed T09 with only 381 tokens to spare.
- **Fresh start per ticket.** Mistakes do not pile up as in the full gauntlet, and scores are not comparable with the earlier hosted-model run.
- **Different quantization:** Dory at 8-bit, Qwen4 at 4-bit, because both must fit 24 GB. Section 3 covers the open Q8_0 question.
- **The 2-loop tickets were chosen because 1 and 4 loops differed there.** They say nothing about typical tickets.
- **Voided runs:** three attempts were lost to spot GPU reclaims, and two were stopped by the operator seconds after starting (to change GPU type and to raise the ceiling). None is scored, and all files are kept.

## 15. The loop-speed paradox and NVIDIA's claims

**Can more compute per token finish sooner? Sometimes.** Dory, 4 loops against 1 loop:

| Ticket | Time, 1 loop | Time, 4 loops | Verdict |
|---|---|---|---|
| T06 | 26.5 min, failed | 5.6 min, solved | Supports it. On first attempts alone, 10.0 against 5.6 min |
| T10 | 27.8 min, failed | 22.5 min, solved | Supports it. On first attempts alone, 11.5 against 10.2 min |
| T07 | 33.3 min, failed | 29.9 min, solved | Weak support: 1 loop was cut off by the cap twice |
| T09 | 30.1 min, failed | 37.7 min, solved | 4 loops was slower, but it solved the ticket |
| T05 | 1.3 min, solved | 2.8 min, solved | **Contradicts it.** Same tokens, so 4 loops was simply slower |

The pattern: extra loops pay off when 1 loop flounders, and cost time when the task is easy. T05 is the only ticket that both settings solved, so there is no like-for-like win for 4 loops here.

**NVIDIA's model card claims**

| Claim | What we saw | Verdict |
|---|---|---|
| 44% fewer output tokens at 4 loops, about 50% fewer on agentic tasks | 63% fewer over all attempts; 27% fewer on first attempts only | Same direction. Not a reproduction: retries inflate our number and the cap hides how far 1 loop would have gone |
| 34% fewer output tokens at 2 loops | On three selected tickets, 24% fewer over all attempts and 11% fewer on first attempts | Same direction, smaller |
| 2 loops is the best default; most of the accuracy gain comes from the second loop | On T07, T09 and T10: 1 loop solved 0, 2 loops 2, 4 loops 3. 4 loops solved two of the three first try, 2 loops none | Partly consistent. For these hard tickets 4 loops was better |
| 2 loops lowers the cost per solved task against 1 loop | 1 loop spent Rs 42.96 and solved none; 2 loops Rs 22.85 per solve; 4 loops Rs 14.09 | Consistent, but 4 loops was cheaper still |

**NVIDIA's benchmark improvements have not been independently reproduced here.** We ran no NVIDIA benchmark, used our own Q8_0 file, and have at most five samples per setting.

## 16. Qwen4's lookup table ("engram")
The 10,987 MiB table stayed on the CPU side, memory-mapped from SSD. All 42 model layers were on the GPU.

| Ticket | Start state | New table data in RAM, attempt 1 | Attempt 2 | Total cached after the ticket |
|---|---|---|---|---|
| T06 | Cold | 764 MiB | - | 764 MiB (7%) |
| T05 | Warm, after T06 | 363 MiB | - | 1,127 MiB (10%) |
| T07 | Warm, after T05 | 670 MiB | 431 MiB | 2,228 MiB (20%) |
| T09 | Cold | 1,346 MiB | 511 MiB | 1,857 MiB (17%) |
| T10 | Cold | 1,642 MiB | 691 MiB | 2,333 MiB (21%) |

- **Method:** every 2 s a script asked the Linux kernel (`mincore`) which pages of the table file were in RAM, and read the server's disk reads and page faults from `/proc`. These are pages kept in the file cache, not bytes the model used, and the kernel also reads ahead.
- **Finding:** even the longest ticket needed only about a fifth of the table. A 24 GB GPU can run this 35B model with the table on disk.
- **Not shown:** this server had about 1 TB of RAM, so nothing was ever evicted. A PC with little RAM or a slow SSD could behave differently.

## 17. Spend, balance and cleanup

| Gate 2 GPU | Rs |
|---|---|
| Scored attempts | 255.93 |
| Reclaimed or stopped attempts, resumes and overhead | 32.15 |
| **Total GPU (ceiling Rs 350)** | **288.08** |
| of which on-demand / spot | about 215 / 73 |

- GPU time: 7.86 h, by the run's own ledger (time x rate).
- CPU VM: Rs 71.77 at the last reading, 8 minutes before its deletion, plus about Rs 11 for the first session. Not part of the GPU ceiling.
- Gate 1 GPU: about Rs 37.60.
- **Not kept:** the model files and the llama.cpp build. The Q8_0 file can be rebuilt with `remote/quant.sh`; its SHA-256 is in the manifest.

All numbers come from `analyze.py`, run on the local backups (`g2/analysis.json`).
