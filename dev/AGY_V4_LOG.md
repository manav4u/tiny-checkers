# AGY V4 Checkers Engine Development Log

Mission: Build the v4 Python checkers engine (`dev/engine_v8.py` + data/pack modules) targeting **1700+ Elo** on the live server grade.
Target hardware/limits: 4-core VM (shared ~1.5 CPU, ~505 MB available RAM at start — keep worker processes lean!), Python 3.13 stdlib only, 4,096 B/file, 8,192 B repo total, 360 s trial clock (target <= 245 s local), 10,000 ms/move cap, 100% deterministic (node budgets only, zero wall-clock reads).

---

## Checkpoint 0: Initial Audit & Verified Baselines (2026-12-02 07:55 UTC)

### 1. Environment & Arena Audit
- Read `dev/AGY_BRIEF.md`, `dev/texel/STEP2_FINDINGS.md`, `kitdl2/.../program/env/server.mjs`, `program/scorer/score.mjs`, `competition.yaml`, `RULES.txt`, `dev/engine_s3b.py`, `dev/engine_v6.py`, `dev/engine_v7.py`, `kit/core6_src.py`, `kit/engine6.py`, `kit/tb_src.py`, `dev/gen_data.py`, `dev/texel.py`, `dev/pack3.py`.
- **Important Rules Note for Muse/Manav**: `RULES.txt` line 7 & 136 state *"main.py alone is the engine ... reads, imports, opens or runs no other file of your repository"*, whereas Submission #2 (`kit/`) imported `core6` and `tb` and passed automated intake (server #83). We will design cleanly for the 3-file packed form per `AGY_BRIEF.md`, and also check if single-file packing or minimal module split is feasible during final packaging review.
- **Authorship Gate**: All shipped source modules will be authored directly from scratch via file-writing tools in this session.

### 2. Baseline Measurements & Root-Cause Findings
1. **Elo Ladder Targets** (computed from `score.mjs` BayesElo: `draw_elo=197`, `advantage_elo=16`):
   - `nodes-125k` (1385): 1500 Elo needs `0.621`, 1600 needs `0.720`, 1700 needs **`0.807`**, 1750 needs `0.843`.
   - `nodes-32k+1` (1586): 1700 needs **`0.620`**, 1750 needs `0.671`.
   - `nodes-125k+1` (1691): 1700 needs **`0.510`**, 1750 needs `0.562`.
   - `nodes-32k+2` (1886): 1700 needs **`0.308`**.
2. **`calibration.json` Reference Benchmarks** (19,236 house games, dumb house eval with King=130):
   - `nodes-500k` vs `nodes-125k`: 96W 198D 18L (`0.625`), vs `32k+1`: `0.367`, vs `125k+1`: `0.228`.
   - `nodes-2M` vs `nodes-125k`: 151W 149D 12L (`0.723`), vs `32k+1`: `0.377`, vs `125k+1`: `0.312`.
   - `nodes-8M` vs `nodes-125k`: 175W 136D 1L (`0.779`), vs `32k+1`: 41W 203D 65L (`0.461`), vs `125k+1`: 13W 181D 115L (`0.335`).
3. **v6 (`ship-test`) Autopsy** (from `~/.makefun/trials/.../01a232af-...`):
   - Think time: `219.9s – 241.4s` across 7 trials (T0: 237.7s over 1,325 moves, max move 635ms; env/house time 67.1s).
   - vs `nodes-125k` across 7 trials: **27W 92D 11L (`0.562`)** — worse than `nodes-500k`!
   - vs `nodes-32k+1` across 7 trials: **0W 10D 8L (`0.278`)**.
   - **Bugs found in `v6` / `v7` / `kit/core6_src.py`**:
     - *Cross-NC TT corruption*: `elif ts <= 0 and tf != 1 and nc >= snc: us = True` accepts old losing/mate scores from low `snc` (e.g. `snc=10`) at `nc=35..39` instead of recognizing the 40-ply draw! Also reuses exact/bound scores across `nc >= 24` where `evaluate` shrinks scores by `(40 - nc) >> 4`.
     - *Lazy TT bugs*: Speculative TT-move search runs BEFORE `n_mv == 1` single-reply extension (`ext=1`), returning `sc2 >= beta` at `depth - 1` instead of `depth`; also skips all captures sharing `(from, to)` `code` when `code == tt_mv`; also lazy TT was previously rejected in `STEP2_FINDINGS.md`.
     - *Budget waste*: Per-game bank discards unspent nodes, spends excessive nodes on low rungs (`depth-1..8`), and `if depth > 1 and _nodes * 2 >= _limit: break` stops deepening with up to half the move budget unused.
4. **Speed Benchmarks on This VM**:
   - `engine_s3b.py`: 111,149 NPS; `engine_v5.py`: 111,908 NPS; `engine_v7.py`: 117,210 NPS.
   - 3-piece TB build (`ship_tb2.py`): 5.28s, 199,520 canonical entries.
   - `dev/house.py` (32k): 104,070 NPS.
   - **Node.js `server.mjs` house engine**: `125k` in 167ms (**748k NPS**), `500k` in 406ms (**1.23M NPS**) — ~10x faster than Python `house.py` and includes exact `perturbationOf(rng, 4)`!
5. **Existing Texel Dataset Audit**:
   - `positions.jsonl`: 6,016 rows, 5,637 unique.
   - `positions_extra25k.jsonl` (background PID 3541/3542): 1,315 rows, 636 unique, **100% overlap with `positions.jsonl`** (deterministic `s3b` vs deterministic `house-25k` replaying identical games). Killed PID 3541/3542 to stop wasting CPU.

---

## Approved V4 Execution Plan
1. **Stage 1 — Fast Diverse Texel Dataset (100k+ Unique Quiet Positions) & Full Rotational Tuner**:
   - Build a Node-backed `server.mjs` persistent worker bridge (`dev/house_bridge.mjs` + `dev/gen_data_v4.py`) supporting `perturbationOf(rng, jitter=4)`, `nodes-125k`, `nodes-500k`, `nodes-2M`, AND `+1` / `+2` odds starts (`a1` missing as Black, `h8` missing as White, etc.) AND fast randomized-opening self-play.
   - Generate 100k+ unique, non-capture quiet positions across:
     - Diverse self-play (randomized opening moves / eval jitter across all 156 ballots + `+1` odds ballots) for wide positional coverage & high throughput (~50-65k positions).
     - Games vs perturbed Node `house` (`nodes-125k`, `nodes-500k`, `nodes-2M`, `+1` odds `nodes-32k+1` / `125k+1`) (~40-50k positions) so the eval learns both house weaknesses and odds defense!
   - Build `dev/texel_v4.py`: Adam + L-BFGS / cosine LR + L2 regularization + auto-tuned sigmoid scale `K`, fitting:
     - Full 32-square **rotational-symmetric** MG & EG PSTs (28 men + 32 kings x 2 phases).
     - Tapered king value & nonlinear piece-count trade scaling (separate ahead vs behind/odds!).
     - Safe bitboard mobility (men & kings), connected/supported men & phalanx, back-rank integrity (bridge, oreo, corner guard), trapped/pinned corner pieces, unstoppable runaway-man race detection, tempo/opposition, king-chasing mop-up & double-corner fortress.
   - Quantize weights cleanly to integers and validate holdout MSE/log-loss vs `s3b`/`v6`.
2. **Stage 2 — Faithful Node-Backed Ladder & A/B Harness**:
   - Build `dev/ab_ladder.py` using the Node `server.mjs` worker (`jitter=4` per game, paired colors across 100-156 ballots!) to measure exact score, BayesElo estimate, and 90% paired CI against `nodes-125k`, `nodes-32k+1`, `nodes-125k+1`, and `nodes-32k+2`, plus engine-vs-engine paired A/B (`>= 100` paired games per change).
3. **Stage 3 — Core NPS Optimization + Bug Fixes**:
   - Fix cross-NC TT soundness bug and remove buggy lazy TT.
   - Profile & optimize Python 3.13 hot loops (inline single-jump captures, flatten `evaluate` PST table lookups, reduce tuple unpacking & sort key call overhead, fast bitboard loops) aiming for **180k–220k+ NPS**.
   - Verify 100% movegen & search parity after every refactor.
4. **Stage 4 — Texel Eval + Asymmetric Contempt + Odds Fortress**:
   - Integrate quantized Texel weights and new bitboard features (safe mobility, runaway race, nonlinear trade, opposition/tempo, trapped corners, mop-up).
   - Add asymmetric contempt (`+20..+35 cp` at handicap 0 vs `<= 1450` to break 40-ply draws into wins; fortress mode at handicap >= 1 / down material to punish trades, anchor double corners, and steal 40-ply draws). Tune via >= 100-game paired A/Bs.
5. **Stage 5 — Deterministic Trial Node Pool + Pruning Push**:
   - Implement `trial_nodes_left` pool (strict integer node tracking, zero clock reads), minimal spend on low rungs, max spend on `125k`, `32k+1`, `125k+1`, `32k+2`, calibrated so 7-trial local grade runs `<= 245s` worst-case.
   - A/B test individually (>= 100 paired games each): middlegame NMP (R=2, gated), RFP, IIR, history-modulated LMR, LMP, ProbCut, promotion extensions, and check feasibility of 4-piece kings-only TB.
6. **Stage 6 — Deep Opening Book (`>= 5M` nodes/entry) & Final Verification**:
   - Search all 156 full-start ply-4 positions + legal `+1` odds ply-4 positions (`a1`/`h8` missing) to >= 5M nodes with final V4 engine, pack at 4 bits/entry + compact key.
   - Full parity checks, determinism check (`det_check.py`), `makefun grade-local --instances 7`, byte budget check, and final summary in `dev/AGY_V4_LOG.md`.

---

## Checkpoint 1: Harnesses, Fast Clean Core & Data Scale-Up Launched (2026-12-02 08:22 UTC)

### 1. Node-Backed Ladder Baseline (`dev/house_bridge.mjs` + `dev/ab_ladder.py`)
- `dev/house_bridge.mjs`: Persistent Node.js worker importing `server.mjs` (`alphabetaMove`, `perturbationOf`, `Game`), 20 x 125k IPC moves in 2.17s (~108ms/move).
- **100-Game Baseline (`engine_s3b` vs `nodes-125k`, `jitter=4`, paired colors)**:
  - `12W 70D 18L = 0.470 +/- 0.042 (90% CI) | EstElo = 1360 | 17,306 n/mv, max_mv=1700ms`.
  - Confirms local `s3b` sits right around its server rating (1390) and uses 7.2x fewer nodes/move than `nodes-125k`.

### 2. Clean Fast Search Core (`dev/engine_fast_v4b.py`)
- Added: inline 1-hop captures in `gen_caps` (`_cap_dfs` calls reduced by ~90%), unrolled `gen_quiets`, 16-bit half-board PST+popcount tables, inlined `jump_mask`/`has_quiet` in `_ab`, callback-free move ordering.
- **Parity (`check_equiv.py` vs `engine_s3b.py`)**: `pos=1038 mv_errs=0 ev_errs=0 searches=242 search_errs=0` (100% identical).
- **NPS (`bench_nps.py`)**: `121,738` NPS vs `111,367` (`s3b`, +9.3%).

### 3. Rotational Texel Tuner & Dataset Scale-Up (`dev/texel_v4.py`, `dev/gen_data_v4.py`)
- `dev/texel_v4.py`: 144 sparse features with verified 0-error 180-deg rotational antisymmetry (`f(flipped) == -f(orig)` across 1,000 random boards):
  - `man=100` (anchored), `king_mg`, `king_eg`, full 32-sq rotational `pm_mg[28]`, `pm_eg[28]`, `pk_mg[32]`, `pk_eg[32]`, nonlinear `trade_lin`/`trade_inv`/`trade_sign`, safe/unsafe bitboard man & king mobility (0 parity errors on 1,000 random boards), `supported`, `phalanx`, `backrank`, `bridge`, `oreo`, `cramped_man`, `doghole`, `trapped_king`, `dc_king_behind`, `runaway` (exact `CONE_MAN` + `CONE_KING` race), `tempo`, `opposition` (`158/158` verified theorem on 1v1 kings in 2-piece TB), and `mop_up`.
- **Pilots**:
  - `v4_self_h0.jsonl` (60g, `BN=2500`, `rand-plies=2`): 2,440 rows, 2,434 unique (99.75%), `0.5`: 1488, `0.0`: 550, `1.0`: 402 in 80.3s (~30 pos/s).
  - `v4_house_h0.jsonl` (30g vs Node `125k`, `BN=6000`, `jitter=4`): 1,136 rows, 1,134 unique (99.8%) in 110.8s.
- **Chunk 1A Complete + 35k Texel Diagnostic Fit**:
  - Chunk 1A added `+23,765` `h=0` rows and `+10,529` `h=1` rows -> `43,886` raw rows / `35,240` unique quiet positions.
  - Caught & fixed two `texel_v4.py` bugs via early fit: (1) `l2_pst=1e-4` overpowered per-square gradients (`1e-5` data grad) crushing PSTs to 0 -> lowered to `1e-6` with `lr=0.4`; (2) `2K vs 1K` draws pulled `king_eg` down -> added `kings_only_draw` discount (`nbm==0 and nwm==0 and |nbk-nwk|==1`) and `prior_wts` anchor `(164, 178)`.
  - Re-fit on 35,240 unique positions (120 epochs): train MSE `0.06339 -> 0.05638`, unseen-ballot test MSE `0.05324 -> 0.04851` (`K=162.8`, `king_mg=162.5`, `king_eg=172.6`, `mob_m_safe=+10.68`, `mob_m_unsafe=-0.42`, `supported=+9.91`, `phalanx=+5.23`, `backrank=+17.87`, `bridge=+9.85`, `oreo=+5.08`, `dc_king_behind=+6.28`, `runaway=+7.09`, `trapped_king=-3.44`, `kings_only_draw=-5.45`).
- **Chunk 1B Complete (`60,590` unique positions so far)**:
  - Added `+23,989` `h=0`, `+14,517` `h=1`, `+5,282` `h=2` self-play rows -> `87,674` raw rows / `60,590` unique quiet positions.
- **Running Now**: Chunk 2A (`312` games vs Node `125k`, `200` vs Node `32k+1`, `156` vs Node `125k+1`, all `jitter=4`) -> ~25k rows, followed by Chunk 2B (`house 500k/2M` + `rand-plies=3` self-play) to exceed 100k+ unique quiet positions.

---

## Checkpoint 2: Dataset Phase 2 Launched, Tuner V4b + Clean V8 Core + Trial Sim Authored (2026-12-02 11:52 UTC)

1. **Audit of Existing Dataset (before Phase 2 completion)**:
   - Combined `positions.jsonl` + `v4_*.jsonl`: `100,813` raw rows / `72,976` unique quiet positions (`hcap=0`: 50,749, `hcap=1`: 17,289, `hcap=2`: 4,938).
   - Analyzed win/draw/loss rates vs material & piece count across the 73k dataset:
     - `1 man` up at `15-24` pieces: `0.703` (`51.1%` draw); at `9-14` (`noBothK`): `0.700`; at `4-8` (`bothK`): **`0.629` (`70.3%` draw)**.
     - `1 king` up at `9-14` (`noBothK`): `0.753`; at `4-8` (`bothK`): `0.649` (`66.3%` draw).
     - Explains why blind linear trading (`(mat*(24-tot))//48`) hurts by trading winning men into drawn `bothK` / `2K vs 1K` endings!
2. **Launched Phase 2 Dataset Scale-Up (`task-66`, `dev/texel/gen_v4_phase2.log`)**:
   - Sequential background run (`workers=3` with `dev/engine_fast_v4b.py`): `200` games vs Node `32k+1` (`BN=8000`), `156` vs Node `125k+1` (`BN=10000`), `600` self `h0` (`rand-plies=3`, `BN=3000`), `400` self `h1` (`rand-plies=3`, `BN=3000`), `156` vs Node `500k` (`BN=10000`), `60` vs Node `2M` (`BN=12000`).
   - Verified `dev/texel_v4.py` `ub` safe-square bitmask parity (`0` errors across `334` random quiet positions) and `1K vs 1K` opposition theorem (`108/108` loss when `s0==0`, `230/230` win when `s0==1`).
3. **Upgraded Texel Tuner (`dev/texel_v4b.py`)**:
   - Fixed uncentered `mop_dist` proxy bias (centered `davg - 5.0`, `eavg - 6.0`), added `both_k_draw`, `kings_only_draw`, `ctr_supported`, split `tempo_mg`/`tempo_eg`, `opp_kings`/`opp_mixed`, and `promo_stm`/`promo_opp` (151 features total).
   - Verified 180-degree rotational antisymmetry: `0` errors across `1,000` random boards x `151` features.
4. **Authored Clean V8 Core & Tools (Fresh From-Scratch Authorship)**:
   - `dev/engine_v8.py`: clean fast Stage 3 parity baseline (inline 1-hop captures, unrolled fast quiets separated from root string formatting, 16-bit packed PSTs, no lazy TT, sound TT with `snc` checks).
   - `dev/tb_v8.py`: fresh 2/3-piece retrograde WDL+DTM builder with `REV8` bit reversal and exact `nc+dtm < 40` + `tply+dtm <= 400` soundness.
   - `dev/trial_sim.py`: parallel 24-game adaptive gauntlet trial simulator matching `server.mjs` schedule & `score.mjs` BayesElo.

---

## Checkpoint 3: 116k Dataset Complete, Texel V4b Fit & Clean-Core A/B Win (2026-12-02 13:02 UTC)

1. **Dataset Milestone (`116,259` Unique Quiet Positions)**:
   - Completed `house 32k+1` (`200g`, `+7,355` rows), `house 125k+1` (`156g`, `+4,882` rows), `self h0 rp=3` (`600g`, `+23,811` rows), `self h1 rp=3` (`400g`, `+14,743` rows).
   - Combined validated dataset (`6` files): **`151,604` raw rows -> `116,259` unique quiet positions** (`hcap=0`: 69,238; `hcap=1`: 42,098; `hcap=2`: 4,923; including `17,978` vs `house-125k` and `8,534` vs `house-32k`).
2. **Texel V4b Fit (`dev/texel_v4b.py`, `160` epochs, `K` frozen after ep 60 at `144.1`)**:
   - Train MSE `0.05759 -> 0.05286` (LL `0.57849 -> 0.56585`), unseen-ballot test MSE `0.05332 -> 0.04985` (LL `0.59440 -> 0.58531`).
   - Key fitted weights (`dev/texel/tuned_v4b_116k.json`, quantized in `dev/texel/quant_v4b_116k.json` with `+0.000045` MSE delta over 15k positions):
     - `man_mg=101`, `man_eg=100`, `king_mg=160`, `king_eg=167`
     - `mob_m_safe=+10`, `mob_m_unsafe=+2`, `mob_k_unsafe=-3`, `supported=+12`, `ctr_supported=-4`, `phalanx=+7`, `backrank=+11`, `bridge=+5`, `oreo=+3`, `cramped_man=+5`, `doghole=-3`, `trapped_king=-3`, `dc_king_behind=+7`, `runaway=+4`, `promo_stm=+5`, `promo_opp=+3`, `tempo_eg=+1`, `opp_kings=+1`, `mop_dist=+14`
     - Trade/draw terms: `trade_lin=-10`, `trade_inv=-11`, `trade_sign=-5`, `both_k_draw=-15`, `kings_only_draw=-7`.
3. **V8 Clean Core Parity & A/B Verification (`dev/engine_v8.py`)**:
   - `check_equiv.py` vs `engine_s3b.py`: `pos=1038 mv_errs=0 ev_errs=0 searches=242 search_errs=0`.
   - `bench_nps.py`: `engine_v8.py` `116,352` NPS (vs `s3b` `111,586`, `fast_v4b` `116,898`).
   - **100-Game Paired Match (`ab_ladder.py`, `engine_v8.py` vs `engine_s3b.py`)**:
     **`12W 81D 7L = 0.525 +/- 0.021 (90% CI, dElo=+17)`** — strictly beats `s3b` just from clean TT handling.
4. **Texel V8 Integration (`dev/engine_v8_texel.py`)**:
   - Parity check (`dev/check_texel_parity.py`): `mv_errs=0, eval_checked=1000, eval_errs(>4cp)=0, max_diff=4cp`.
   - Optimized `evaluate()` (`ub`/`uw` precomputed empty shifts, sparse `ub`/`uw` king unsafe check, `0x0FF00000` MG runaway filter): `65,589 -> 74,131` NPS (`bench_nps.py`, `0` mismatches).
   - **Running Now (`task-222`)**: 100-game paired ladder match `engine_v8_texel.py` vs jittered Node `nodes-125k`.

---
## RESUME NOTE (Muse, 2026-12-02 22:52 IST)
Your previous run ended ~19:18 IST after: hw5 Texel fit saved (dev/texel/tuned_v4b_hw5.json, 116,259 positions), engine_v8_t2.py verified 80,043 NPS with clean parity, and a 100-game baseline match (task-283, engine_v8_t2 vs nodes-125k) launched — its runner has since exited; FIND its result first. Then continue the brief: contempt/fortress, node pool, NPS push, opening book. HARD DEADLINE: Dec 3 submission slot opens 05:30 IST — have a packed, gradeable v4 candidate ready before then and checkpoint every step here.

---

## Checkpoint 4: Resumed Audit, Recovered `task-283` Result & Stage 4–6 Plan (2026-12-02 17:25 UTC)

### 1. Recovered `task-283` (`engine_v8_t2.py` vs `nodes-125k`) & Baseline Verification
- Located `ff96a1bb...` session logs and recovered `task-283` result:
  - `LADDER engine_v8_texel.py vs nodes-125k(1385) [100g, jitter=4]`: `26W 62D 12L = 0.570 +/- 0.054 (EstElo=1446)`
  - `LADDER engine_v8_t2.py vs nodes-125k(1385) [100g, jitter=4]`: **`43W 50D 7L = 0.680 +/- 0.053 (EstElo=1549) | 16,600 n/mv, max_mv=2628ms`** (`+103 Elo` jump from removing negative Texel trade term + `CONTEMPT_H0=28` + lean eval!).
- Verified idle-CPU baselines (`task-70`):
  - `engine_v8.py`: `114,943 NPS`, `0` mismatches.
  - `engine_v8_t2.py`: `79,577 NPS`, `0` mismatches.
  - `tb_v8.py`: `199,520` canonical 2/3-piece states (`100,966 W, 87,707 L, 10,847 D`, `max_dtm=62`), built in **`4.14s`**, peak RSS `256 MB`.
- Analyzed `calibration.json` & `tuned_v4b_hw5.json` vs `tuned_v4b_116k.json`:
  - `nodes-8M` (house eval, King=130) scores `0.779` vs `125k`, `0.461` vs `32k+1`, `0.335` vs `125k+1`, `0.131` vs `32k+2` (rating 1583). To reach **1700+**, we target `>= 0.81` vs `125k`, `>= 0.62` vs `32k+1`, `>= 0.51` vs `125k+1`, `>= 0.31` vs `32k+2`.
  - In `tuned_v4b_hw5.json`, upweighting `v4_house_h1` by 5x depressed `backrank` (`10.63 -> 5.24`) and `bridge` (`4.97 -> 0.39`) because `h1` games start without `a1`/`h8` (back-rank/bridge penalty absorbed the starting handicap). Will verify via A/B rather than assuming.
- Audited `engine_v8_t2.py` for immediate bugs & high-leverage wins:
  1. **No 3-piece TB integrated yet** (missed instant exact endgame wins/draws + cursed-draw detection up to 40+ plies deeper). Also testing if 4-piece kings-only (`3K vs 1K` / full `4K`) fits in startup time & `512 MB` RAM limit.
  2. **Per-game budget bugs**: drops iteration at `_nodes * 2 >= _limit` (wasting ~35% of move budget), halves budget at `pieces <= 6 and -80 < mat < 80` (hurting sharp 4-6 piece tactics like `K+M vs 2K`), and gives `43*BN` to `1586..2022` vs `50*BN` to `1385`.
  3. **Search/Eval NPS overhead**: computes `jm` at interior nodes BEFORE checking TT cutoffs; recomputes `ep4/ep3/ep5/em4/em3/em5` twice at leaves; allocates tuple pairs+lists on every node with `n_mv > 2`; orders captures without distinguishing capturing kings vs men.
  4. **Missing pruning**: no RFP, IIR, middlegame NMP (`tot >= 10, my_men >= 3`), LMP, history-modulated LMR, ProbCut, or endgame promotion extensions.
  5. **No opening book integrated** (`book_gen_v4.py` ready to run `>= 5M` nodes/entry on `h0` + `h1` starts).
  6. **Authorship + `makefun compress` budget**: `engine_v8_t2.py` is `34.5 KB` (`7,003 B` LZMA, over `4,096 B`). Final candidate will be cleanly authored from scratch in 3 compact modules (`main.py`, `core`, `data/TB`) each `< 4,096 B` under `makefun compress` and repo total `<= 8,192 B`.

### 2. Active Run & Next Execution Plan
- **Running now (`task-86`)**: `trial_sim.py dev/engine_v8_t2.py --trials 7 --workers 3` to get full 7-trial gauntlet baseline (MeanElo, per-rung W/D/L, think time).
- **Step A**: Profile & build clean fast `engine_v9.py` + `tb_v9.py` (3-piece WDL+DTM+DTZ-safe TB + 4-piece kings-only benchmark + NPS push to >130k NPS), verify 100% parity.
- **Step B**: A/B test (`>= 100` paired games each) on `engine_v9`:
  - Smart asymmetric trade + contempt (`h0`, `h1` behind vs equal/ahead, `h2` fortress).
  - Each pruning technique individually: RFP, IIR, NMP, history-LMR, LMP, ProbCut, promotion ext.
  - Deterministic trial-level node pool (`trial_nodes_left`) calibrated to `<= 235s` worst-case on 7 trials.
- **Step C**: Generate `>= 5M`-node deep opening book (`h0` 156 + `h1` 153 White starts) with final V4 engine, pack at 4 bits/entry + compact perfect hash in data module.
- **Step D**: Author clean 3-module ship candidate (`main.py`, `core4.py`, `tb4.py`), pack with `makefun compress`, run `det_check.py`, `trial_sim.py --trials 7`, and `makefun grade-local --instances 7` + `makefun check`.
