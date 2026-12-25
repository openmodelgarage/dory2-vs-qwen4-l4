# Dory 2.0 4B (looped) vs Qwen4-35B-A3B: five coding tickets on one 24 GB GPU

Data and method behind **Open Model Garage, Episode 5**. Two open models worked on the same small café point-of-sale app, with the same agent, tools and hidden tests, on one NVIDIA L4 (24 GB).

**Five hand-picked tickets, one run per setting, random sampling. This is a test of these runs, not a general ranking.**

## Results

| Model | Solved | First try | Solved, token cap ignored | Total time | Output tokens | Cost per solve | Cost per solve, cap ignored | Peak GPU memory |
|---|---|---|---|---|---|---|---|---|
| Dory Q8_0, 4 loops | 5/5 | 4/5 | 5/5 | 98.5 min | 107,391 | Rs 9.27 | Rs 9.27 | 12,068 MiB |
| Qwen4-35B-A3B, 4-bit | 4/5 | 2/5 | 5/5 | 78.6 min | 254,825 | Rs 9.56 | Rs 5.42 | 21,170 MiB |
| Dory Q8_0, 1 loop | 1/5 | 1/5 | 1/5 | 119.1 min | 287,278 | Rs 56.16 | Rs 56.16 | 7,402 MiB |

**The winner depends on one rule.** An attempt that reaches 40,000 output tokens fails, even if its code is right. On T09 Qwen4's code passed 15/15 hidden tests in both attempts and hit the cap both times. If only the hidden tests count, and a run stops at its first correct attempt, Qwen4 ties at 5/5 and is the cheapest.

| Ticket | Hidden tests | Qwen4 | Dory, 1 loop | Dory, 2 loops (diagnostic) | Dory, 4 loops |
|---|---|---|---|---|---|
| T06 Daily report | 12 | PASS: 12/12 | FAIL: 9/12 (wrong code), then 9/12 (token cap) | not run | PASS: 12/12 |
| T05 Off by a cent | 11 | PASS: 11/11 | PASS: 11/11 | not run | PASS: 11/11 |
| T07 Second café | 10 | PASS: 1/10 (token cap), then 10/10 | FAIL: 0/10 (token cap), then 0/10 (token cap) | PASS: 1/10 (token cap), then 10/10 | PASS: 10/10 |
| T09 Refunds | 15 | FAIL: 15/15 (token cap), then 15/15 (token cap) | FAIL: 0/15 (reply limit), then 0/15 (token cap) | PASS: 14/15 (wrong code), then 15/15 | PASS: 15/15 |
| T10 Last sandwich | 9 | PASS: 9/9 (token cap), then 9/9 | FAIL: 2/9 (wrong code), then 2/9 (token cap) | FAIL: 6/9 (wrong code), then 6/9 (token cap) | PASS: 8/9 (wrong code), then 9/9 |

Cost is GPU time at Rs 27.54 an hour (the spot price), including model loading, tool time and grading. The real bill was higher, because part of the run used on-demand GPUs. The CPU server for the tests is not included.

### Loops

| Loops | Writing speed (200-token test) | Peak GPU memory | T07 + T09 + T10 solved | Cost per solve on those three |
|---|---|---|---|---|
| 1 | 50.7 tok/s | 7,402 MiB | 0 of 3 | none solved, Rs 42.96 spent |
| 2 | 35.5 tok/s | 8,972 MiB | 2 of 3 | Rs 22.85 |
| 4 | 22.6 tok/s | 12,068 MiB | 3 of 3 | Rs 14.09 |

2 loops ran only on the three tickets where 1 and 4 loops differed most. That sample is chosen, not typical.

### Qwen4's lookup table
A 10,987 MiB table stays memory-mapped on the SSD; all 42 model layers are on the GPU. Share of the table in RAM after each ticket (Linux `mincore`, every 2 s):

| Ticket | RAM at the start | In RAM after | Share |
|---|---|---|---|
| T06 | Fresh | 764 MiB | 7% |
| T05 | Carried over | 1,127 MiB | 10% |
| T07 | Carried over | 2,228 MiB | 20% |
| T09 | Fresh | 1,857 MiB | 17% |
| T10 | Fresh | 2,333 MiB | 21% |

These are cached pages, including kernel read-ahead, not bytes the model used. The server had about 1 TB of RAM, so nothing was evicted. A normal PC may behave differently.

## Exact setup

| Item | Value |
|---|---|
| Frozen benchmark repo | commit `70337c462c53a40415eeb6efd6e6e3c84a099bdc` (not public: its hidden tests and history are kept back) |
| Hidden tests fingerprint | `af142795eb8f94900eb8b003a9c16d394fd218799ad3313c2066db357460a3ea` |
| Final manifest `MANIFEST.json` | SHA-256 `05e7e2fc8bb6f774eff61f6512e1052a166fccf6cfc4886b3bce9cdab8439b6d` |
| Manifest used for Phase 1 (T06, 1 and 4 loops) | SHA-256 `19036457e935240db2efa1c66d6bd5c8dda4a770b8d2ac002b6428dbc7356248` |
| In-between manifests | not kept as files; every change is listed under `amendments` in the final one |
| llama.cpp | [`957aeb2`](https://github.com/shan18/llama.cpp/commit/957aeb2e512bf105175ef5992d61d4e1842c9755), full: `957aeb2e512bf105175ef5992d61d4e1842c9755` |
| Agent | OpenCode 1.19.6, image `sha256:b9a49ce95df2b43437fc44002aefb06824840955500770a394c5a51feb959224` |
| Context | 131,072 tokens, one request at a time, all layers on the GPU |
| Sampling | temperature 1.0, top_p 0.95, min_p 0, repeat penalty 1; top_k 20 (Qwen4) / off (Dory); no fixed seed |
| Loop setting | `--override-kv "dory2.num_loops=int:N,dory2.recurrent_kv_cache_mode=str:per_loop"` |

Dory support was in the author's llama.cpp branch, not in the main project, when this was tested (December 2026).

### Model files

| File | Source | SHA-256 |
|---|---|---|
| Dory 2.0 4B BF16 | [nvidia/NVIDIA-Nemotron-Labs-Dory2.0-4B-GGUF](https://huggingface.co/nvidia/NVIDIA-Nemotron-Labs-Dory2.0-4B-GGUF) @ `a08b6fd` | `9cbc59e3100d768affe4372fb0cc5cbc2ed28c3e19529171aadd254f344ccd17` |
| **Dory 2.0 4B Q8_0 (used for all Dory results)** | **our own conversion of the file above** | `c5f6be4a45e96e4a5758106b64342e18b649c0efa93988195b343b349764572f` |
| Qwen4-35B-A3B UD-IQ4_XS, part 1 | [unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) @ `3260a77` | `9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832` |
| Qwen4-35B-A3B UD-IQ4_XS, part 2 (lookup table) | same | `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` |

**About Q8_0:** NVIDIA's GGUF repo had only BF16, so we made the 8-bit file with the same llama.cpp commit:

```bash
llama-quantize dory-bf16.gguf dory-q8_0.gguf Q8_0
sha256sum dory-q8_0.gguf
```

### Tickets

| Ticket | Starts from the reference solution of | Start files SHA-256 | Ticket text SHA-256 |
|---|---|---|---|
| T06 | T05 | `f7afecc6a4a8d67e7e9e77f0a8c7e3e992046de460c8a404ee5049ceb1dde585` | `58776c020de6db5fb63982e25da2ccc8c18a022960017f7603b5272476d51c89` |
| T05 | T04 | `d081b820d33f35da86a8bcd082667c5cde64b101804111d59d65cf45e9c49cf6` | `ef4329389fc9c31619b75b5a6a8c49537a5d772c264c343fd34c1e9e367d3d65` |
| T07 | T06 | `521b32f0de4aac4c7f03b5a51d03f759b26c2f8047de1b7e2a45c7d15a57c918` | `f013ea2bfaa7cbf66cf17b15d0465289afe1f0d9626a0ece0b17c86efd0c4d08` |
| T09 | T08 | `c672fdb0ed528e42db1b613bd26a416f8de4c785b35dceb6cbc79f724afb8853` | `ef31d7744ab4d8f78f9028f5f671c645d11e2bf3674c03167c746668df867501` |
| T10 | T09 | `419a9ca623797e82b6f89971d539718b8acb91e4930bb6dbd1744d58ad377393` | `1e65d2bd451a43ba48bebd20b40998eb0032598ee82b447f1f45857d2b86e148` |

## Rules
- Two attempts per ticket. The second continues in the same files and sees the failing checks.
- Limits per attempt: 40,000 output tokens, 60 minutes, 10 minutes without progress, 400,000 uncached tokens, and 32,000 tokens in one reply (agent setting).
- An attempt that reaches a limit fails, even if its tests pass. This rule comes from the original benchmark and was fixed before the run.
- Every ticket starts from a clean reference state, so mistakes do not pile up between tickets.

## Disclosures
1. **Small sample.** Five tickets, chosen by hand and leaning hard. One run per setting at temperature 1.0. A rerun can change individual results.
2. **The token cap shaped the result.** 11 of the 29 attempts ended on it. Dory at 4 loops passed T09 with 381 tokens to spare.
3. **Q8_0 is an open question.** Our quality check failed: on T06, 1 loop scored 9/12 with Q8_0 and 11/12 with BF16. Both failed the ticket, with different bugs. 4 loops passed 12/12 with both. One run each cannot tell quantization damage from chance. We continued with Q8_0 and did not repeat the test.
4. **Different precision.** Dory ran at 8 bits and Qwen4 at 4 bits, because both had to fit 24 GB.
5. **Rules changed during the run:** the quality check above was overridden, 2 loops were limited to tickets where 1 and 4 loops differ, on-demand GPUs were allowed, and the GPU budget went from Rs 240 to Rs 350. Prompts, sampling, grading and per-attempt limits did not change.
6. **Lost runs.** Three attempts were lost when the cloud took the GPU back, and two were stopped by us seconds after starting. None is scored. Each was run again from a clean copy.
7. **One label corrected.** Dory's first T09 attempt at 1 loop is `correctness_failure` in the raw data. It really hit the 32,000-token reply limit without writing code.
8. **Missing functions.** On T09, 1 loop called 4 undefined functions on every order. The unfinished file calls 6 in total: `_parse_payments`, `_parse_refunds`, `_parse_refunded`, `_parse_paid`, `money_field`, `_refunded_total`.
9. **NVIDIA's claims are not reproduced here.** We ran none of NVIDIA's benchmarks. Our results point the same way on output tokens, but five tickets cannot confirm the numbers.
10. **Loop count** was checked through the server log, memory use and speed. llama.cpp does not report loops per token.
11. **Rented hardware.** The model ran on a cloud NVIDIA L4, and the agent and tests on a separate 4-core server.

## What is in this repo

| Path | What it is |
|---|---|
| `EPISODE5_BENCHMARK_REPORT.md` | Full report. Account balance and cloud clean-up lines were removed; no result was changed. |
| `analysis.json`, `attempts.jsonl` | Every number per attempt, computed and raw |
| `grading/` | One result file per model setting and ticket, with the failing checks |
| `runs/` | For each attempt: the code change (`.patch`) and the full app after it |
| `MANIFEST.json`, `MANIFEST_phase1.json` | The frozen setup, with hashes |
| `analyze.py` | The script behind `analysis.json`, for reading. It needs the raw logs, so it does not run from this repo. |
| `charts/` | The charts from the video |

**Not here:** the hidden tests, the test harness and the raw server and agent logs. You can check the results and the code the models wrote, but you cannot rerun the grading from this repo alone. The report and the manifests name some of those files.

## Check it yourself
```bash
sha256sum MANIFEST.json MANIFEST_phase1.json   # compare with the table above
sha256sum *.gguf                               # after downloading the model files
```

Repo: https://github.com/openmodelgarage/dory2-vs-qwen4-l4
