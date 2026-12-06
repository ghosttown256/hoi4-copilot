# Peace conference

Back to the [skill](../SKILL.md).

When a save is taken during a peace conference, `hoi4_get_wars` has a
`peace_conference` section and `hoi4_get_states(query=...)` gives each asked
state's prices under `peace_conference`. A save from before the conference has
neither: ask the player to save (F5) inside the conference window. A save after it
has `peace_conference.finished`: then answer from owner and controller, not from
the conference.

## How the conference works (1.19)

Sources: the game's defines and saved conferences, the HOI4 wiki page "Peace
conference" (written for 1.16) and the developer diary on peace conferences.

- Score is paid once per turn, 20 % of the total each turn for `turns_total`
  (5) turns; `score_turns_left` is how many payments are still to come. After
  that no new score comes, but the conference goes on: it ends when every winner
  has chosen Confirm and Exit.
- Submit Demands submits the player's demands and ends their turn. Before pressing it they
  can add and remove demands freely. Advise setting up everything wanted
  this turn first and pressing Submit once, last.
- A demand that stands uncontested is carried out when the conference ends.
  Another winner can still contest it in a later turn.
- Contested: two winners demanding the same state in one turn get neither. The
  score is refunded (in full the first time, then 8 % less each further turn, at
  least 76 %), and the game asks the player to re-bid (the state costs x1.2 more each
  time) or forfeit (keep the refund). Contests can be fought again in later
  turns, also after the score turns, but only with the score still available.
- A state another winner demanded in an earlier turn costs x1.15 more, +0.15
  a turn (at most x1.6). Waiting makes contested ground more expensive.
- Score has no use outside the conference. Score left when Confirm
  and Exit is pressed buys nothing.
- Every country at war with the losers is a winner, including countries at war
  with the player. Their demands compete with theirs.

## What the data says

- `you.score` is what can be spent now; `share_of_score_pct` matches the
  conference window.
- `demands_by_loser`: per loser, how many states are `yours` (standing
  demands), `contested_yours` (with `contested_states`), `others_demand` and
  `free` (no demand yet). Use it to say what is still left to take.
- `state_prices`: the most valuable states the player has not demanded yet, with
  `take_cost` and `demanded_by` (other winners already on it). `per_loser`:
  the cost of taking every state of a loser and of puppeting it.
- Bid status words: standing (uncontested), contested: re-bid or forfeit, and
  contested earlier, dropped (score refunded).
- A state's price is its `value` (base, buildings, resources, manpower, as in
  the tooltip) times `by_category` and the conference factors
  (`contested_before`, `rival_bid_standing`).

## How to advise

- Ask what the player wants (industry, manpower, buffer states, ports) before you rank
  states, unless already stated.
- Spend while the score is paid: plan each turn so that most of the available
  score is used on priority targets, cheapest first among equal value.
- Prefer states the player controls: occupation makes them 20 % cheaper. A state that is
  a core of a major on their side costs three times as much (`core_of_ally`).
- Do not demand the same state as an ally in the same turn: both fail.
- Name states and countries by `name`, and give costs against the score available
  this turn ("State X costs 200 of your 1,500 score").
- `cost_unsure` or `unknown_modifiers`: give `cost_range`, not one number. The
  number in the game window is the one to trust.
- Never give a step-by-step order with Submit Demands before the demands are set
  up, and never contradict an order agreed earlier in the chat.

## After the conference

The conference gives ownership, not control. A state awarded in the conference can be held
by another country's troops (an enemy, a puppet of the loser): it belongs to the player
(`owner`), the map shows it in the holder's colour, and they must take it in the
war. Before saying the player did or did not get a state, read `owner` and `controller`
with `hoi4_get_states(query=...)`; never infer it from map colours or from who
the state belonged to before.
