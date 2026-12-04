# Barefood on Virtualtabletop.io

A version of the Barefood board for [Virtualtabletop.io](https://virtualtabletop.io). Everyone who opens the same room address sees one shared table, live, so the facilitator and participants all see the current state of the game.

## Files

- `barefood.vtt` is the game room, ready to load.
- `make_room.py` rebuilds `barefood.vtt` from the CSV files in `library/`.

Hover over the name of any scale or stakeholder team (they have a dotted underline) to read what the scale means or who that team is playing. The text is in `SCALE_INFO` and `STAKEHOLDER_INFO` near the top of `make_room.py`.

## Negotiation phase

Press **Negotiation phase** (under the stakeholder teams) to bring up the wooden **Negotiating table** over the rounds.

- Drag intervention cards onto the table. Each card shows its cost as outlined slots: yellow circles for financial tokens, green squares for political tokens.
- Teams drop their tokens on a card and they snap into the slots. Extra tokens of a kind that is already full go back to their team. A card gets a green frame when every slot is filled.
- **Fund and add to Round N** moves every fully funded card, with its tokens locked in its slots, into that round's Interventions box. Cards that are not fully funded go back to the Interventions stack and their tokens fly home. Loose tokens left on the table drop into the bin and leave the game. The table then closes.
- The round number follows the scenario button pressed last (Now → 2030 is Round 1, and so on). After the Unrest counts as the round after the one that was being played.
- **Close table (keep cards)** hides the table without funding anything. Cards stay on it for next time.

## Running a session

1. Go to `https://virtualtabletop.io/` followed by any room name, for example `https://virtualtabletop.io/barefood-session-1`.
2. Drag `barefood.vtt` onto the Game Shelf, or use **Add game** and upload it.
3. Click the Barefood tile, then **Play**.
4. Send the same room address to participants.

To restart, load the game again from the Game Shelf.

## What is on the table

- **Crises** (left) and **Interventions** (right): every card, stacked so each title shows. Hover over a card to enlarge it. Drag cards into the round areas.
- **Scenario**: four tabs along the top of the shared scenario panel switch between the time periods. The chosen tab is highlighted. Hovering over another tab previews that scenario until the pointer moves away.
- **Rounds 1 to 3**: a crisis area and an intervention area for each round.
- **Stakeholders** (bottom left): yellow (financial) and green (political) tokens that players drag onto cards when they spend them.
- **Scales** (bottom right), drawn like the mural: a red-to-green bar for each scale with a white marker that players drag along it (13 positions, no numbers shown). The red ring on the civil unrest row (12 to 2) moves by itself when a marker moves, using the same formula as the Streamlit app, `12 - int(average * 10 / 12)`, and the facilitator can drag the ring to override it. **Roll!** rolls two dice and reports whether civil unrest is triggered (roll lower than the ring). When it is, fire sweeps up over the whole board for every player for about four seconds, and the scenario panel switches to After the Unrest, which has flames flickering along its lower edge. **Reset scales** puts every marker back in the middle.

## Updating the cards

1. Edit the Google Sheet, then run `library/load_shock_library.py` to refresh the CSVs.
2. From the repo root, run `python vtt/make_room.py`. This rewrites `vtt/barefood.vtt`.
3. Load the new `barefood.vtt` as above.

Only cards with FSA status **Keep**, **New** or **Revise** are included. Change `INCLUDE_STATUS` near the top of `make_room.py` to include others (for example `"Reserve"`). Stakeholder token numbers are in `STAKEHOLDERS` in the same place.

Needs Python 3.12 or later with pandas.
