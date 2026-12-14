---------------- MODULE WardReview ----------------
EXTENDS Naturals
CONSTANT Guarded
Clients == {1,2}
VARIABLES rev, at, seen, lock, stale
vars == <<rev,at,seen,lock,stale>>

Init == /\ rev = 0 /\ lock = 0 /\ stale = FALSE
        /\ at = [c \in Clients |-> "new"]
        /\ seen = [c \in Clients |-> 0]

\* wnk-ui.py:do_GET (metadata preview); one plan per window.
Review(c) == /\ at[c] = "new" /\ lock = 0
             /\ seen' = [seen EXCEPT ![c] = rev]
             /\ at' = [at EXCEPT ![c] = "reviewed"]
             /\ UNCHANGED <<lock,rev,stale>>
Cancel(c) == /\ at[c] = "reviewed"
             /\ at' = [at EXCEPT ![c] = "cancelled"]
             /\ UNCHANGED <<lock,rev,stale,seen>>
\* wnk-ui.py:do_POST and wnk-env.py:save_local_vps_nodes
Begin(c) == /\ at[c] = "reviewed" /\ lock = 0
            /\ IF Guarded /\ seen[c] # rev
                 THEN /\ at' = [at EXCEPT ![c] = "conflict"] /\ UNCHANGED lock
                 ELSE /\ at' = [at EXCEPT ![c] = "saving"] /\ lock' = IF Guarded THEN c ELSE 0
            /\ UNCHANGED <<seen,rev,stale>>
\* wnk-env.py:_publish_setup; the test covers successful commits and rollback-on-error.
End(c,ok) == /\ at[c] = "saving"
             /\ stale' = (stale \/ (ok /\ seen[c] # rev))
             /\ rev' = IF ok THEN rev+1 ELSE rev
             /\ at' = [at EXCEPT ![c] = IF ok THEN "published" ELSE "failed"]
             /\ lock' = 0 /\ UNCHANGED seen
Next == \E c \in Clients: Review(c) \/ Cancel(c) \/ Begin(c) \/ End(c,TRUE) \/ End(c,FALSE)
NoStale == ~stale
========================================================
