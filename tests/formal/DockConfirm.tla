---------------------------- MODULE DockConfirm ----------------------------
EXTENDS Naturals, FiniteSets
CONSTANT Guarded
\* Two successive private pipes. A late callback can arrive after a cancellation.
\* FleetRepair separately checks host identity, target lock and service read-back.
Pipes == 1..2
Pre == {"checking","ready"}
VARIABLES current, phase, ready, closed, submitted, writes, unsafe
Init == /\ current = 1 /\ phase = "checking"
        /\ ready = {} /\ closed = {} /\ submitted = {} /\ writes = 0 /\ unsafe = FALSE

\* A real helper can only generate this message for its own pipe.
Arrive(p) == /\ p <= current /\ p \notin ready
             /\ ready' = ready \cup {p}
             /\ phase' = IF phase = "checking" /\ (~Guarded \/ p = current)
                          THEN "ready" ELSE phase
             /\ UNCHANGED <<current,closed,submitted,writes,unsafe>>

\* Hiding, cancelling or timing out closes the channel, never confirms it.
Cancel == /\ phase \in Pre
          /\ closed' = closed \cup {current} /\ phase' = "closed"
          /\ UNCHANGED <<current,ready,submitted,writes,unsafe>>
Reopen == /\ phase = "closed" /\ current = 1
          /\ phase' = "checking" /\ current' = 2
          /\ UNCHANGED <<ready,closed,submitted,writes,unsafe>>

Confirm == /\ phase = "ready" \/ (~Guarded /\ phase = "sent" /\ writes < 3)
           /\ phase' = "sent" /\ submitted' = submitted \cup {current}
           /\ writes' = writes + 1
           /\ unsafe' = (unsafe \/ current \in closed \/ current \notin ready)
           /\ UNCHANGED <<current,ready,closed>>
Finish(p) == /\ p \in submitted /\ phase = "sent" /\ p = current
             /\ phase' = "closed"
             /\ UNCHANGED <<current,ready,closed,submitted,writes,unsafe>>

Next == Cancel \/ Reopen \/ Confirm \/ (\E p \in Pipes: Arrive(p) \/ Finish(p))
Safe == ~unsafe /\ writes = Cardinality(submitted) /\ closed \cap submitted = {}
============================================================================
