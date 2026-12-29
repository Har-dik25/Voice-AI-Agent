# Eight assignment cases

Each run starts from a fresh simulated V01 on 5 January 2027. The original position is T1, 10:00–12:00. See [event records](cases.json) for full turns, IDs, sources and extracted fields.

| Case | Input in order | Agent response | Final state and owner | Reason |
|---|---|---|---|---|
| C1 | 7 → 9 | Please press 1, 2 or 3. Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule. / I’ll ask a team member to help. | review · V01, T1 10–12 | Menu choice unresolved after retry |
| C2 | Timeout | No speech | review · V01, T1 10–12 | No answer, original reservation held |
| C3 | 1 → Actually, I will not be home → Timeout | Thanks. What problem are you facing with the appliance? / Would you like to cancel (2) or reschedule (3)? / No speech | review · V01, T1 10–12 | Held because customer withdrew availability |
| C4 | 3 → Come sometime after lunch, maybe → Maybe | What time would work better for you? / Please choose a specific window from 10:00-12:00, 14:00-16:00. / I’ll ask a dispatcher to help. | review · V01, T1 10–12 | Unresolved slot after clarification |
| C5 | 3 → Washer leaking, near Karol Bagh, 8-10 | What time would work better for you? / 08:00-10:00 is full. Would you accept 14:00-16:00? | held · V01, T1 10–12 | Requested window full, awaiting acceptance |
| C6 | 1 → Burning smell from the appliance | Thanks. What problem are you facing with the appliance? / I’m escalating this for urgent human review. | review · V01, T1 10–12 | Urgent appliance safety report |
| C7 | 1 → How much will the repair cost? | Thanks. What problem are you facing with the appliance? / I don’t have the total repair cost. I’ll ask a team member to help. | review · V01, T1 10–12 | No source for total repair cost |
| C8 | Do not call me again | We won’t call you again. | review · V01, T1 10–12 | Customer opted out of calls |
