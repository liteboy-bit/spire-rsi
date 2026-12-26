# Live v0.115.0 First Natural-Run Counterfactual Atlas (`live_v0115_run2_full`)

- **Date**: 2026-12-26
- **Source**: `live_capture_v0115` (`LLMAdvisor` non-blocking live recorder during an unmodified Steam STS2 `v0.115.0` + `SpireAdvisor v1.9.0` autoplay run)
- **Run**: `run_e0b5b9f26dab41e993e61d0a9f3562ec` — **Ironclad A10 Standard, 3-Act Floor 49 Victory** (`final pwin = 0.9998`, 818 total decisions; 118 macro decisions)
- **Model**: `IRONCLAD-s49r4-h18-v97070-ema.pt` (SpireNet v2.2 EMA, CPU `float32`, `--threads 2`, SHA-256 pinned)
- **Local Artifacts (gitignored)**: `artifacts/explain/live_v0115_run2_full/` (`bundle/`, `parity-report.json`, `probes/atlas.json`, `probes/atlas.md`, `probes/counterfactuals.json`)

> **Scope note**: All 118 frames come from **one** natural Ironclad A10 run (`n_runs = 1`). Causal findings below are verified within-screen counterfactual attributions of the real `v0.115.0` / `v2.2` checkpoint, NOT multi-run population estimates or ready-to-publish RSI rules. Multi-run replication across independent seeds and characters is required before promoting any rule to `EX-13` release.

---

## 1. Corpus & Parity Verification Summary

| Metric | Value | Notes |
|---|---:|---|
| Captured macro frames (`live_frame/v1`) | **118 / 118** | Zero sanitizer skips (`0` dropped macro screens) |
| `capture.read_bundle(..., verify_frame=...)` | **118 / 118 `replayable`** | 32-table FNV-1a checksum + whitelist + deterministic CPU repeat (`max_abs_err = 0.0`) |
| Live-vs-CPU Top-1 parity | **113 / 118 (95.8%)** | `EVENT` 23/23, `MAP` 41/41, `SHOP` 11/11 (**100%**); `CARD_REWARD` 20/23, `REST` 18/20 |
| Agreeing-frame `max |Δlogit|` | median `0.0406` | max `2.8676` (non-flipping scale shift) |
| Margin buckets (`m = z_Top1 - z_Top2`) | `near_tie`: 7 · `medium`: 14 · `strong`: 97 | 17 agreeing close screens (`m < 1.0`) suitable for blind eval |
| Total single-factor counterfactual variants | **1,176** | 118 probed frames, wall clock `113.7s` on CPU (2 threads) |
| **Verified Top-1 flips (`live_top_agrees == True`)** | **43** | **36 pure preference flips** (all options remained legal) + **7 gold-affordability fallback flips** |
| Quarantined disagreed-screen flips | **22** (across 5 screens) | Strictly isolated; never mixed into verified attribution |

### Root Cause of the 5 Quarantined Disagreements

All 5 disagreements occur exclusively in `CARD_REWARD` (3/23: A1F4 `HAVOC` vs `SKIP`, A2F22 `SHRUG_IT_OFF` vs `POMMEL_STRIKE`, A2F30 `HAVOC+1` vs `TAUNT+1`) and `REST` (2/20: A1F6 & A2F23 `HEAL` vs `SMITH`). Every one of the 5 frames had `has_preview_flag = False`: this run was recorded **before** `LLMAdvisor`'s recorder was upgraded to preserve verified public `Zone.PREVIEW` upgrade preview rows and visited-only `MapNodeCol.RESOLVED_ROOM`. `REST` and `CARD_REWARD` consume `Zone.PREVIEW` (and `CARD_REWARD` can also reflect same-room `PublicHistory`). Subsequent runs captured with the upgraded recorder will directly test whether preview parity closes these remaining 5 cases.

---

## 2. Top Verified Natural-Run Causal Discoveries (`live_top_agrees == True`)

### A. Real Natural-Run Synergy & Archetype Attribution (Card Rewards & Shops)

| Screen | Act/Floor | Live & CPU Choice (margin) | Single-Factor Intervention | Δgap | Δpwin | Flipped To | Interpretation |
|---|---|---|---|---:|---:|---|---|
| `s0137_shop` | A1F14 | `TREMBLE[24g]` vs `PROCEED` (3.74) | Remove `COLOSSUS` from deck | `-3.45` | `-2.92pp` | `DRAMATIC_ENTRANCE[83g]` | Vulnerable payoff (`COLOSSUS`) causally drives buying cheap Vulnerable enabler (`TREMBLE`). |
| `s0137_shop` | A1F14 | `TREMBLE[24g]` vs `PROCEED` (3.74) | Remove `BULLY` from deck | `-2.87` | `-1.86pp` | `DRAMATIC_ENTRANCE[83g]` | Second Vulnerable payoff (`BULLY`) independently reinforces buying `TREMBLE`. |
| `s0137_shop` | A1F14 | `TREMBLE[24g]` vs `PROCEED` (3.74) | Add `TREMBLE` to deck (`candidate`) | `-11.29` | `+2.49pp` | `PROCEED` | Sharp diminishing returns once 1 copy of `TREMBLE` is already owned. |
| `s0259_shop` / `s0262_shop` | A2F20 | `CARD_REMOVAL` / `PROCEED` | Remove owned `TREMBLE` | `+1.18` / `-0.91` | `-2.73pp` / `-2.42pp` | `TREMBLE[25g]` | Symmetric converse in Act 2: removing the owned `TREMBLE` flips both shop decisions straight back to buying `TREMBLE`. |
| `s0220_card_reward` | A1F17 | `DARK_EMBRACE` vs `MANGLE` (0.93) | Remove `HAVOC` from deck | `-4.88` | `-4.97pp` | `BRAND` | Exhaust enabler (`HAVOC`) causally anchors Boss-reward `DARK_EMBRACE` in a real run (even before `STOKE` is drafted). |
| `s0220_card_reward` | A1F17 | `DARK_EMBRACE` vs `MANGLE` (0.93) | Remove `COLOSSUS` / `TREMBLE` / `BULLY` | `-2.26` / `-1.64` / `-1.48` | `-2.39pp` to `-1.34pp` | `MANGLE` | Losing the Act 1 combat-stability package shifts the policy from scaling (`DARK_EMBRACE`) back to immediate mitigation (`MANGLE`). |
| `s0220_card_reward` | A1F17 | `DARK_EMBRACE` vs `MANGLE` (0.93) | Add `BRAND` to deck (`candidate`) | `+5.29` | `+4.29pp` | holds `DARK_EMBRACE` | Non-flipping reinforcement: adding another exhaust engine massively amplifies `DARK_EMBRACE`. |
| `s0537_card_reward` | A3F36 | `ASHEN_STRIKE` vs `SKIP` (0.43) | Remove `STOKE` from deck | `-0.47` | `-0.21pp` | `SKIP` | `ASHEN_STRIKE` (exhaust-count payoff) causally depends on `STOKE`. |
| `s0615_card_reward` | A3F40 | `STONE_ARMOR` vs `SKIP` (0.44) | Remove `DEMON_FORM` from deck | `-0.84` | `-1.69pp` | `SKIP` | `STONE_ARMOR` (scaling defense) is drafted specifically to buy setup turns for `DEMON_FORM`. |
| `s0627_shop` | A3F42 | `SECOND_WIND[78g]` vs `PROCEED` (0.52) | Remove `DARK_EMBRACE` from deck | `-1.19` | `-0.63pp` | `PROCEED` | Late-game `SECOND_WIND` purchase is causally anchored to `DARK_EMBRACE` draw engine. |
| `s0674_card_reward` | A3F45 | `SKIP` vs `BURNING_PACT` (0.05) | Remove `DEMON_FORM` from deck | `-0.45` | `-1.05pp` | `BURNING_PACT` | Natural near-tie (`m = 0.05`): removing slow scaling flips `SKIP` → `BURNING_PACT`. |

> **Note on `candidate` diminishing-returns flips**: Adding a second copy of `BULLY` (A1F7, `Δgap = -8.49`), `HEADBUTT` (A1F15, `-4.61`), `CONFLAGRATION` (A2F28, `-3.52`), `POMMEL_STRIKE` (A2F31, `-3.13`), or `DARK_EMBRACE` (A1F17, `-2.35`) all flip the reward away from drafting duplicates — quantifying SpireNet's copy-saturation curve on real decks.

### B. Real Natural-Run Macro Risk, Relic & Route Attribution (Maps, Rests, Shops)

| Screen | Act/Floor | Live & CPU Choice (margin) | Single-Factor Intervention | Δgap | Δpwin | Flipped To | Interpretation |
|---|---|---|---|---:|---:|---|---|
| `s0072_map` | A1F10 | `ELITE` (`[10,2]`) vs `MONSTER` (`[10,1]`) (5.18) | HP `92 → 32` | `-16.10` | `-36.80pp` | `MONSTER` | Direct Act 1 Elite-vs-Hallway HP threshold flip (`-36.8pp` win-rate shock). |
| `s0354_map` | A2F26 | `REST` (`[9,3]`) vs `ELITE` (`[9,2]`) (8.38) | HP `15 → 92` | `-8.59` | `+5.49pp` | `ELITE` | Direct Act 2 critical-HP survival vs Elite-hunting flip. |
| `s0035_map` | A1F4 | `QUESTION` (`[4,1]`) vs `MONSTER` (`[4,3]`) (5.31) | Remove `HAVOC` from deck | `-6.15` | `+0.39pp` | `MONSTER` | Early-Act 1 deck-power check: losing `HAVOC` forces extra combat card rewards over `?` rooms. |
| `s0131_rest` | A1F13 | `HEAL` vs `SMITH` (1.45, 48 HP) | Remove relic `STONE_HUMIDIFIER` | `-1.81` | `-5.37pp` | `SMITH` | **Relic-driven rest flip**: `STONE_HUMIDIFIER` (+max HP on rest) flips a borderline 48 HP campfire from `SMITH` to `HEAL`. |
| `s0131_rest` | A1F13 | `HEAL` vs `SMITH` (1.45, 48 HP) | HP `48 → 58` (+10 HP) | `-2.34` | `+1.23pp` | `SMITH` | Narrow 10-HP margin around the Act 1 campfire threshold. |
| `s0628_shop` | A3F42 | `PROCEED` vs `USE_POTION:BLOOD_POTION` (0.32) | Remove relic `BURNING_BLOOD` | `-0.37` | `+0.36pp` | `USE_POTION:BLOOD_POTION` | Relic sustain substitution: losing post-combat `BURNING_BLOOD` triggers out-of-combat Blood Potion use. |

### C. Gold-Affordability Fallback Priorities (7 Verified Budget Flips)

When shop gold is lowered below the top item's price (`delta_gap_vs_second = None` because the top option leaves the legal action set), the model cleanly reveals its secondary priority ladder:
- A1F14 (`s0136_shop`, 252g): `RED_SKULL[157g]` → at 126g: `CARD_REMOVAL[100g]` (`-8.91pp`) → at 99g: `TREMBLE[24g]` (`-11.06pp`).
- A3F42 (`s0623_shop`, 369g): `MUMMIFIED_HAND[235g]` → at 184g / 149g: `BLOOD_POTION[52g]`.

---

## 3. Immediate Value for Track B (`EX-06` Blind Eval & `EX-08` General Knowledge)

1. **17 natural agreeing close screens (`m < 1.0`, including 4 `near_tie` screens with `m < 0.20`)** and **113 verified agreeing screens** are now available locally in `artifacts/explain/live_v0115_run2_full/bundle/` (with full `public/*.json` and `restricted/*.json` exact raw logits, zero-leak verified) to construct an unseen `v0.115.0` blind prediction & explanation test set separated from the `Q01–Q04` historical dev screens.
2. **Concrete general condition templates (`EX-08`)** grounded in real flips rather than Q01–Q04 hardcoding:
   - *Vulnerable package coupling* (`TREMBLE` ↔ `BULLY`/`COLOSSUS`, single-copy saturation);
   - *Exhaust engine ↔ payoff coupling* (`DARK_EMBRACE` ↔ `HAVOC`/`BRAND`, `SECOND_WIND` ↔ `DARK_EMBRACE`, `ASHEN_STRIKE` ↔ `STOKE`);
   - *Slow scaling ↔ defense coupling* (`STONE_ARMOR` ↔ `DEMON_FORM`);
   - *Campfire & route HP/relic thresholds* (`STONE_HUMIDIFIER` shifting rest threshold; `BURNING_BLOOD` substituting for Blood Potion; `ELITE` vs `MONSTER`/`REST` HP cliff).
3. **Next live capture verification (Run 3+)**: Restart `LLMAdvisor` `Start-Play.ps1` (which now records verified `Zone.PREVIEW` + visited `RESOLVED_ROOM`) and re-run `scripts/import_live_v0115.py --run-probes` to test whether `REST` / `CARD_REWARD` parity rises from `95.8%` toward `~99–100%`, and collect additional independent runs / characters for cross-run replication (`independent_groups >= 3`).
