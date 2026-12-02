# Step 2 findings (2026-12-01 evening)

## 2.1 House engine (kit program/env/server.mjs)
- Eval = material + PST + trade only. MAN=100, KING=130 (!), MATE=100000.
  Man PST: advance [0,0,2,4,7,11,16,0], +3 central (ranks/files 2-5), -1 edge
  files, back-rank +8 on files 2/6, +4 on file 4. King PST: 3*(centrality)-6,
  -6 corners to +12 center. Trade term: trunc(mat*(24-pieces)/96).
- No mobility, no runaway/passed-man term, no tempo, no draw-avoidance eval.
  Biggest structural weakness: king worth 1.3 men (ours: 1.64/1.78 phased).
- Search: plain alpha-beta (no PVS/LMR/null-move/futility/aspiration), TT 2^18,
  2 killers + history, capture-only quiescence, iterative deepening that drops
  an over-budget iteration whole. Draw inside search via quiet>=40 -> 0, and
  the hash key includes the quiet count and plies-to-400-cap.
- Every alpha-beta opponent plays a jittered style: PST entries +-4 uniform and
  shuffled tie ranks, drawn per trial from the house seed. Structure is fixed;
  exact PST values are not exploitable.

## 2.2 Packing: deflate loses
- Raw deflate (zlib wbits=-15) on the shipped source: payload 3,974 B, stub
  total 4,271 B (over cap). LZMA payload 3,821 B, kit-compress total 3,966 B.
  Deflate frees -305 B vs the shipped build. Keep LZMA; v3 headroom must come
  from a smaller source. (Any non-kit packing would also fail the level-85
  transcript gate, which requires `makefun compress` from a session-authored
  source.)

## 2.3 Texel pipeline (built, data accruing)
- dev/house.py: faithful Python port of the house (eval + search, unperturbed).
- dev/gen_data.py: our engine vs house port across all 156 ballots, colours
  swapped, house 25k nodes; harvests quiet positions every 4 plies from ply 8
  with White-perspective outcomes -> dev/texel/positions.jsonl (resumable).
  Running in background since 17:24 IST (312 games).
- dev/texel.py: 18 features mirroring ev()'s terms + mobility, supported men,
  runaway men (promotion-cone), long-diagonal kings, corner trap, tempo, trade;
  Adam sigmoid-MSE (K=100), holdout report vs current weights, writes
  tuned_weights.json. Run when the dataset is big enough (>= ~15k positions).

## 2.4 Book + lazy TT profile
- dev/book_gen.py: per-ballot 1M-node search of White's ply-4 move with the
  calibrated search core -> dev/texel/book.json (best move as index into the
  sorted legal list, 4-bit packable, ~78 B of payload). Running in background
  (~16 s/ballot). Early ballots score ~0 at 1M nodes (ACF deck is balanced).
  Integration note: runtime lookup needs a compact position key; budget the
  ~700-900 B only if the v3 source diet frees it.
- Lazy TT-move cutoff (dev/engine_lazy.py): REJECTED by measurement.
  Alternating-order bench, 18 depth-10 searches on real positions:
  baseline 40.67 s / 1,665,090 nodes vs lazy 41.29 s / 1,713,402 nodes
  (time x1.015, nodes x1.029). The sort it skips is cheap (<= ~10 moves);
  generation dominates, and the pre-pass full-window search costs more than it
  saves. Do not ship.
