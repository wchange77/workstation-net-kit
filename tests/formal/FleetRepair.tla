--------------------------- MODULE FleetRepair ---------------------------
EXTENDS Naturals
CONSTANT Guarded
\* Two submissions of the same intent, four hosts, one faulty host (2).
\* The negative control admits a replay, a wrong host or a stale diagnosis.
Hosts == 1..4
Clients == 1..2
VARIABLES step, route, fresh, consent, ticket, authorized, written, wrong, falsePass

Init == /\ step = [c \in Clients |-> "ready"]
        /\ route = 2 /\ fresh = TRUE /\ consent = TRUE
        /\ authorized = [c \in Clients |-> FALSE]
        /\ ticket = "live" /\ written = 0 /\ wrong = FALSE /\ falsePass = FALSE

Expire == /\ ticket = "live" /\ ticket' = "expired"
          /\ UNCHANGED <<step,route,fresh,consent,authorized,written,wrong,falsePass>>
Revoke == /\ consent /\ consent' = FALSE
          /\ UNCHANGED <<step,route,fresh,ticket,authorized,written,wrong,falsePass>>
Change == /\ fresh /\ fresh' = FALSE
          /\ UNCHANGED <<step,route,consent,ticket,authorized,written,wrong,falsePass>>
Retarget == /\ route = 2 /\ route' \in Hosts \ {2}
            /\ UNCHANGED <<step,fresh,consent,ticket,authorized,written,wrong,falsePass>>

\* Fleet.repair: the controller atomically consumes the ticket, before any I/O.
Submit(c,h) == /\ step[c] = "ready"
               /\ LET ok == h = 2 /\ ticket = "live" IN
                    /\ step' = [step EXCEPT ![c] = IF Guarded /\ ~ok THEN "refused" ELSE "sent"]
                    /\ authorized' = [authorized EXCEPT ![c] = ok]
               /\ ticket' = "used"
               /\ UNCHANGED <<route,fresh,consent,written,wrong,falsePass>>

\* Device.recover: binding, consent and the observed revision must still match
\* at the local transaction lock, even if the alias changed after submission.
Act(c) == /\ step[c] = "sent"
          /\ LET ok == route = 2 /\ consent /\ fresh IN
               /\ step' = [step EXCEPT ![c] = IF Guarded /\ ~ok THEN "refused" ELSE "applied"]
               /\ written' = IF step'[c] = "applied" THEN written+1 ELSE written
               /\ wrong' = (wrong \/ (written' > written /\ ~(authorized[c] /\ ok)))
          /\ UNCHANGED <<route,fresh,consent,ticket,authorized,falsePass>>
\* A missing receipt and a failing health check are not successes.
ReadBack(c,passed) == /\ step[c] = "applied"
                      /\ LET ok == passed /\ route = 2 /\ consent /\ fresh IN
                           /\ step' = [step EXCEPT ![c] = IF Guarded /\ ~ok THEN "unknown" ELSE "verified"]
                           /\ falsePass' = (falsePass \/ (step'[c] = "verified" /\ ~ok))
                      /\ UNCHANGED <<route,fresh,consent,ticket,authorized,written,wrong>>

Next == Expire \/ Revoke \/ Change \/ Retarget \/
        (\E c \in Clients : (\E h \in Hosts : Submit(c,h)) \/ Act(c) \/
                            (\E passed \in BOOLEAN : ReadBack(c,passed)))
Safe == ~wrong /\ ~falsePass /\ written <= 1
============================================================================
