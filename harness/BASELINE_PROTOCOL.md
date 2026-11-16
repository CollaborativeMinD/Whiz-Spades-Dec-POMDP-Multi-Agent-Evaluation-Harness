# Strict Whiz rules

Four players, 52 cards, 13 each, spades trump. Bid nil or exactly the number of spades held. Follow suit; do not lead spades before broken unless only spades remain. Dealer's left starts; trick winner leads next; dealer rotates. Positive team contract +10 per bid trick if made, -10 if set. Overtricks +1 point and bag each. Nil +/-100 independently; nil tricks do not help partner contract and failed-nil tricks are bags even when partner is set. Ten bags -100, retain remainder. Score complete hand; at least 100 with a higher score wins, tied scores continue.

Upstream game-spades 0.1.1, kernel 1.5.0; lockfile integrity. Two explicit patches: add target 100; retain failed-nil bags on a set contract. Whiz actions are independently filtered and rejected at the transition boundary. Preserve third-party BSD-3-Clause notice.

## Standalone execution

A game uses strict bidding and opposite-seat partnerships. Admit exactly one action per active seat epoch. A legal menu of one is forced and incurs no provider request. The 100-point quickstart stops after one bounded hand, with a separate canary. A 300-point series stops at three wins, five games, a 20-hand-per-game ceiling, or the first HOLD.

Full projections, ordered menus, actions, observer frames, and call reservations are private. Persist the reservation before invoking an adapter. HOLD on unknown usage, over-cap usage, invalid action, model or pinned route drift, incomplete output, or deadline expiry. No automatic retries. An existing episode directory cannot be reused, including an episode interrupted after dispatch. Reconcile any RESERVED call against provider records before authorizing further paid work.

Before the next hand, compare engine replay with the committed state hash, atomically publish the redacted hand receipt to the local publication directory, and read it back. Keep the private viewer private while an episode or a matched run sharing a deal is active. Replay privately from recorded actions using `python3 harness/replay.py PATH`.

The historical experiment protocol and results are linked from studies/README.md.
