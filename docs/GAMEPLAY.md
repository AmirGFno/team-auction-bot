# GAMEPLAY — Formulas & Scoring

> Scoring reference for Phases 6–7. Sections still subject to change are
> marked **TBD** — Phase 6/7 reviews finalise them. Everything else here
> is normative.

## 1. Character stats

Every character carries six stats:

| Stat (EN)     | Persian label |
|---------------|---------------|
| power         | قدرت          |
| intelligence  | هوش           |
| charisma      | جذابیت        |
| popularity    | محبوبیت       |
| creativity    | خلاقیت       |
| leadership    | رهبری         |

- Value range: **0–100** per stat — **TBD** (validated when
  `characters.json` lands in Phase 2; schema assumed integer ≥ 0).

## 2. Economy

- **Initial budget** per player: default **1000** (host-configurable in
  the setup menu).
- **Base price** per character: **TBD** (proposal: 100 — decided in
  Phase 4 together with balance testing).
- **Minimum next bid** (all auction types):
  - first bid: `bid ≥ base_price`
  - later bids: `bid ≥ current + max(10, ceil(0.05 × current))`
- Budgets are integers; a winner pays exactly their winning bid.

## 3. Team composition

- Team size = host setting (≥ 1). A player's team fills as they win
  auctions; they cannot bid once full.
- A bid already placed is **locked**: it stands even if the bidder's
  team fills up before the character resolves.

## 4. Scoring — Mode Classic

```
score(team) = Σ_chars  ( power + intelligence + charisma
                      + popularity + creativity + leadership )
            + synergy_bonus(team)
```

- v1 weights are **equal (1.0)** across the six stats — per design note.
- `synergy_bonus`: **TBD** (Phase 6). Until defined it is **0**; any
  bonus must be documented here before implementation.
- Per-player breakdown is shown at the end: each stat subtotal + bonus.

## 5. Scoring — Mode Scenario

Each scenario provides `weights: {feature → percent}` over the same six
stats (features are stat names; see `scenarios.json`, Phase 7):

```
score(team) = Σ_chars Σ_features  feature_value × (weight_percent / 100)
```

- No synergy bonus in scenario mode (**TBD** confirmation in Phase 7).
- Scenario weights are fixed at selection time (locked with the
  scenario).

## 6. Ranking & tie-breakers

1. Teams **missing** any slot are excluded from the winning ranks and
   shown in a separate, lower block. If **no** team is complete:
   «هیچ تیمی کامل نشد. برنده‌ای اعلام نمی‌شود.»
2. Primary key: `score` (higher wins).
3. Tie-breakers, in order:
   1. **Dominant stat sum** — provisional definition: sum over the team
      of each character's *highest* single stat. **TBD** (confirm in
      Phase 6; alternative: sum of the top-3 stats team-wide).
   2. **Remaining budget** — higher wins (a team that spent less
      dominates).
   3. **Join order** — the player who joined the lobby earlier wins.
      **TBD** confirmation of direction in Phase 6.

## 7. Unsold characters

- An Unsold character is removed from that game's pool permanently (it
  does not re-enter later rounds).
- Unsold affects no budgets; it can leave teams incomplete — which feeds
  the incomplete-team rule in §6.

## 8. Round flow (scoring-relevant)

- Pool is shuffled once at game start; rounds draw sequentially.
- Auction ends early when every player's team is full.
- After a result message: 3 s pause → next round.
