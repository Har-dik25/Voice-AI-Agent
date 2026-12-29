# Call and scheduling flow

One event runs through the graph. The database holds the state between turns, so a review survives restarting the application.

```mermaid
flowchart TD
    start([Tomorrow in Asia/Kolkata]) --> perm{Contact allowed?}
    perm -- No --> suppressed[Suppress contact and keep case visible]
    perm -- Yes --> call[Calling agent · record response]
    call --> flags{Urgency or opt-out?}
    flags -- Yes --> urgent[Record both flags and stop normal scheduling]
    urgent --> review[Human review · keep reservation]
    flags -- No --> route{Input}
    route -- Question --> rag[Retrieve bilingual FAQ or price entry]
    rag -- Known source --> resume[Answer and repeat pending prompt]
    rag -- Missing source --> review
    resume --> perm
    route -- Wrong key --> retry{First mistake?}
    retry -- Yes --> resume
    retry -- No --> review
    route -- Silence --> review
    route -- 1 or 3 --> detail[Detail agent · LangChain and Pydantic]
    detail -- Unclear --> clarify{Already asked?}
    clarify -- Yes --> review
    clarify -- No --> resume
    detail -- Complete --> decide[Decision agent]
    route -- 2 --> decide
    decide -- Cancel --> release[Release position once]
    decide -- Agreed original --> commit[Confirmed schedule]
    decide -- Different window --> capacity{Available and accepted?}
    capacity -- No --> offer[Hold old reservation and ask for consent]
    offer --> perm
    capacity -- Yes --> move[Atomic move]
    move --> release
    move --> commit
    release --> queue{Compatible waiter?}
    queue -- Yes --> reserve[Reserve during offer]
    reserve --> perm
    reserve -- Decline or expiry --> queue
    queue -- No --> open[Leave open]
    review --> reviewer{Recorded reviewer decision}
    reviewer -- Resume --> perm
    reviewer -- Cancel --> release
    commit --> print[Reconcile and print confirmed jobs]
```

The simulator uses an explicit review state. A dispatcher records a disposition before the next turn. The original call and visit IDs stay in the audit history. The database transaction handles releases and waitlist allocation after the graph produces a decision.
