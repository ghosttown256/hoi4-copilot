# Known issues

Back to the [README](../README.md). Related: [changelog](../CHANGELOG.md),
[architecture](ARCHITECTURE.md).

Fields and triggers that cannot be proven reliably from a save file or installed
game scripts are reported as `unknown` (or omitted) rather than guessed.

## Numbers that can be slightly off vs. the live game window

- **Civilian factory `Total` / `Owned`:** Can differ by ±1 in edge cases involving non-core/occupied factory share rounding or event-triggered dynamic `local_factories` modifiers.
- **Political power (`daily_estimate`):** Dynamic or event-only modifiers and active diplomatic relation-improvement upkeep are not always represented in static save modifiers, and `political_power_daily` in requirements stays `unknown`.
- **Stability and war support:** Event-only modifiers are omitted, and derived construction/research/factory output speeds are not independently audited against every in-game modifier combination.
- **Peace conferences:** AI winners' saved bids can differ slightly from player take/puppet expectations, and `force_government` / `liberate` bids are unpriced.
- **Unverified edge rules:** `mic_to_overlord_factor` interaction with minimum consumer-goods defines, resource export splitting by trade influence, and whether combat encirclement penalties apply inside a closed `capital_pocket` are flagged with notes rather than asserted as engine certainty.

## Things the save file does not store

- `focus_progress` of an unstarted focus, dynamic faction manifest progress scaling, ship names generated solely from name lists, hidden peace-conference rival contest metadata, whether unspent peace score persists after exiting, exact province-by-province frontline drawings, and the live in-game air superiority percentage.

## Technical notes

- **`hoi4_get_campaign_history` latency:** Parses up to 8 recent saves on demand, which can take ~10–30 seconds depending on save size and disk speed.
- **Large theatre payloads:** `hoi4_get_army_theatres` for major late-game countries has no row limit and can approach ~24,000 characters.
- **State-targeted coring decisions:** `territory.core_decisions` covers coring decisions with explicit state `targets` lists; decisions using `state_target = yes` are evaluated in `hoi4_get_available_actions`.
- **Triggers kept `unknown`:** Requirements depending on live runtime state such as `free_building_slots` (with locked slots) or province-control helper triggers are evaluated as `unknown` rather than guessed.
- **Unread save blocks:** `combat_data_entry`, `weather`, and per-country `intel` / `ai` blocks are not parsed directly (active land battles are read from `combat.land_combat`).
