# Eight assignment cases

Each case starts with V01 reserved for technician T1, 10:00–12:00 on 5 January 2027. All eight runs preserved that reservation and excluded it from the confirmed schedule. See the [event records](cases.json) and [test results](tests.txt).

| Case | Customer input | Expected output | Actual agent response | Actual outcome |
|---|---|---|---|---|
| C1 | 7 → 9 | Repeat the menu after 7. Send a second invalid key to review. | Please press 1, 2 or 3. Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule.<br>I’ll ask a team member to help. | **Review** · Menu choice unresolved after retry |
| C2 | Timeout | Record no answer without inventing speech. Hold the visit for follow-up. | No speech | **Review** · No answer, original reservation held |
| C3 | 1 → Actually, I will not be home → Timeout | Ask whether to cancel or move. If unanswered, hold for review. | Thanks. What problem are you facing with the appliance?<br>Would you like to cancel (2) or reschedule (3)?<br>No speech | **Review** · Held because customer withdrew availability |
| C4 | 3 → Come sometime after lunch, maybe → Maybe | Ask for a specific time once. Escalate if the time remains unclear. | What time would work better for you?<br>Please choose a specific window from 10:00-12:00, 14:00-16:00.<br>I’ll ask a dispatcher to help. | **Review** · Unresolved slot after clarification |
| C5 | 3 → Washer leaking, near Karol Bagh, 8-10 | Explain that 08:00–10:00 is full. Offer a free window and wait for consent. | What time would work better for you?<br>08:00-10:00 is full. Would you accept 14:00-16:00? | **Held** · Requested window full, awaiting acceptance |
| C6 | 1 → Burning smell from the appliance | Flag the burning smell as urgent and immediately hand off to a person. | Thanks. What problem are you facing with the appliance?<br>I’m escalating this for urgent human review. | **Review** · Urgent appliance safety report |
| C7 | 1 → How much will the repair cost? | Avoid quoting a total repair cost. Refer the question to a person. | Thanks. What problem are you facing with the appliance?<br>I don’t have the total repair cost. I’ll ask a team member to help. | **Review** · No source for total repair cost |
| C8 | Do not call me again | Acknowledge the opt-out, suppress further calls and send the visit to review. | We won’t call you again. | **Review** · Customer opted out of calls. Next batch · Suppressed |
