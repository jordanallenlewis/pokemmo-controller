# 0002: Cursor mode

Status: phase 1 only. Phase 2 and the amendment to docs/FOUNDATION.md 3.1 rule 4 are pending Jordan's answer. Rule 4 is not amended: it still reads "The right stick is reserved for the wheel".

## Problem
Some PokeMMO screens answer only to a mouse. Examples: route details in the Pokédex (#125), a window after focus moves (#126), refocusing a shop window (a request on r/pokemmo), PvP queue, PC box drag, some popups. The Focus Ring cannot reach them. Today the README says to click once with a mouse.

## Decision
Add a cursor driven by Steam Input, in two phases. This record covers phase 1; phase 2 is described below as a proposal and is not decided.

1. **Trackpads and touchpads (no locked layer changes).** On the Steam Deck the right trackpad becomes a mouse, and pressing it sends a left click. On the DualSense and DualShock 4 the touchpad becomes a mouse, and pressing it sends a left click. Every layout leaves these sources unbound today.
2. **Xbox and Switch Pro (proposal, not decided).** The wheel's empty top slice becomes "Cursor". Picking it switches to a cursor layer: right stick = mouse (relative), RT = left click, LT = right click, R3 or B = back to normal. Everything else stays the same in the layer. "Cursor" is a mode switch drawn in the wheel template. It is not a wheel id, so the 10 locked wheel ids and the share code stay as they are.

Phase 2 would need rule 4 to change to "The right stick is reserved for the wheel and the cursor layer". That amendment is not made here. If Jordan approves it, phase 2 and the rule 4 change go in a new PR.

## Macro policy (why it is allowed)
- Movement comes only from the player's hand and is relative: no jumps, no snapping to targets, no automatic movement.
- One press of a click input sends one click on press. Turbo, repeat, long press, double press and chords are all off.
- Switching the layer sends nothing to the game.
- Steam Input moves the pointer, as Steam's own trackpad templates do. Nothing touches the game process, and there is no virtual-gamepad driver of ours.

## Enforced by
- `tests/test_cursor_policy.py` runs over every generated layout. It fails on turbo, repeat, long or double press activators, chords, absolute or jump mouse modes, or more than one click binding per press, and checks that the wheel's top slice still sends no key.
- The existing macro tests stay as they are.
- Every pad stays "unverified" until a person plays with it. Steam's layer and mouse-mode syntax is checked on hardware before the README claims it.

## Migration and old data
Layouts are regenerated on install and update. Remaps in `pmc.profile` are unchanged: the cursor is not a profile field in phase 1.

## Options considered
- **Keep the README advice to click once with a mouse.** Not taken as the whole answer: it works, but a player on a couch or a Steam Deck in Game Mode has no mouse at hand, and two of the three outside issues so far (#125, #126) end at a pointer-only screen. The advice stays in Troubleshooting for pads that phase 1 does not cover.
- **Phase 1 only: trackpads and touchpads.** Taken as the first step. It changes no locked layer, because the Deck trackpad and the DualSense and DualShock 4 touchpads are unbound today. Not enough alone: Xbox and Switch Pro pads have no such surface.
- **Full cursor layer on the right stick.** Proposed as phase 2, as a layer entered from the wheel's empty top slice. It needs an amendment to rule 4, because the right stick is reserved for the wheel today. Pending Jordan's answer.
- **Hold-to-aim (hold a button, the right stick moves the pointer).** Not taken: every button already has an action, so one default bind would have to move, and a held modifier is closer to a chord than a plain press.
- **Gyro aim.** Not taken: only some pads have a gyro, it needs per-player tuning, and it gives Xbox pads nothing.

## Evidence
- #125: Pokédex route details answer only to a mouse.
- #126: a window needs a mouse click after focus moves.
- An r/pokemmo comment (2026-11-22) made the same three requests as #124 to #126, including refocusing a shop window without a mouse. The comment was passed on as text; its thread URL was not recorded, so it is not linked here.
- Weekly project report, 2026-11-22, proposal: "Scope cursor mode (one click per press) as the next program item, since three of four outsider reports need a pointer." On recount, two of the three issues (#125, #126) need a pointer; #124 asks for move descriptions.
- Issue #136 holds the two-phase plan.

## Undo
Revert the change. The next install or update rewrites the previous layout.
