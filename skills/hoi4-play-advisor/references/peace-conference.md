# Peace conference

Back to the [skill](../SKILL.md).

Contents: which save, how the conference works, what the data says, how to advise, after the
conference.

## Which save

- A save taken during a peace conference: `hoi4_get_wars` has a `peace_conference` section, and
  `hoi4_get_states(query=...)` gives each asked state's prices under `peace_conference`.
- A save from before the conference has neither: ask the player to save while the conference
  window is open.
- A save after it has `peace_conference.finished`: then answer from owner and controller, not
  from the conference.

## How the conference works (1.19)

Sources: the game's defines and saved conferences, the HOI4 wiki page "Peace conference" (written
for 1.16) and the developer diary on peace conferences. The result's own `rules` text repeats the
factors the server used: when it differs from this page, the result wins.

- Score is paid once per turn for `turns_total` turns (in 1.19: 5 turns, 20 % of the total each);
  `score_turns_left` is how many payments are still to come. After that no new score comes, but
  the conference goes on: it ends when every winner has chosen Confirm and Exit.
- Submit Demands submits the player's demands and ends their turn. Before pressing it they can add
  and remove demands freely. Advise setting up everything wanted this turn first and pressing
  Submit once, last.
- A demand that stands uncontested is carried out when the conference ends. Another winner can
  still contest it in a later turn.
- Contested: two winners demanding the same state in one turn get neither. The score is refunded
  (in full the first time, then 8 % less each further turn, at least 76 %), and the game asks the
  player to re-bid (the state costs x1.2 more each time) or forfeit (keep the refund). Contests can
  be fought again in later turns, also after the score turns, but only with the score still
  available.
- A state another winner demanded in an earlier turn costs x1.15 more, +0.15 a turn (at most
  x1.6). Waiting makes contested ground more expensive.
- Score left over: as far as is known, score has no use outside the conference, so score left
  when Confirm and Exit is pressed buys nothing. The save cannot confirm this: present it as
  experience, not as a fact read from the game.
- Every country at war with the losers is a winner, including countries at war with the player.
  Their demands compete with the player's.

## What the data says

- `you.score` is what can be spent now; `share_of_score_pct` matches the conference window.
- `demands_by_loser`: per loser, how many states are `yours` (standing demands),
  `contested_yours` (with `contested_states`), `others_demand` and `free` (no demand yet). Use it
  to say what is still left to take. `rival_bid_since`, when present, names states the player
  demands on which another winner bid in a later turn.
- `state_prices`: the most valuable states the player has not demanded yet, with `take_cost`,
  `controlled_by_you` and `demanded_by` (other winners already on it). It is a short list:
  `state_prices_total` is the full number. Price any other state with
  `hoi4_get_states(query="...")`.
- `per_loser`: the cost of taking every state of a loser (`take_all_states`) and of puppeting it
  (`puppet`). When present, `already_demanded_by_you` and `remaining_take_cost` split off what the
  player already demands, and `per_loser_total` says that more losers exist than the rows shown.
- Bid status words: standing (uncontested), contested: re-bid or forfeit, and contested earlier,
  dropped (score refunded).
- A state's price is its `value` (base, buildings, resources, manpower, as in the tooltip) times
  the cost modifiers in `by_category` and the conference factors (`contested_before`,
  `rival_bid_standing`). `multiplied_by` is the product.

## How to advise

- Ask what the player wants (industry, manpower, buffer states, ports) before you rank states,
  unless already stated.
- Spend while the score is paid: plan each turn so that most of the available score is used on
  priority targets, cheapest first among equal value.
- Read discounts and surcharges from the result, not from memory: `by_category` names each cost
  modifier of the installed game with its factor (for example a discount for states the taker
  controls, or a surcharge for a state that is a core of an ally), and `controlled_by_you` marks
  the states the player holds.
- Do not demand the same state as an ally in the same turn: both fail.
- Name states and countries by `name`, and give costs against the score available this turn
  ("State X costs 200 of your 1,500 score").
- `cost_unsure` or `unknown_modifiers`: give `cost_range` when the row has one, not one number.
  `value_unsure` means an input of the state's value is missing. The number in the game window is
  the one to trust.
- Never give a step-by-step order with Submit Demands before the demands are set up, and never
  contradict an order agreed earlier in the chat.

## After the conference

The conference gives ownership, not control. A state awarded in the conference can be held by
another country's troops (an enemy, a puppet of the loser): it belongs to the player (`owner`),
the map shows it in the holder's colour, and they must take it in the war. Before saying the
player did or did not get a state, read `owner` and `controller` with
`hoi4_get_states(query=...)`; never infer it from map colours or from who the state belonged to
before.
