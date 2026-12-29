# Data provenance

The Delhi examples use real public reference data and fictional households. There are no phone numbers, addresses, private repair records or live calls.

| File | Data used in the application | Source |
|---|---|---|
| landmarks.json | Fourteen station names and Hindi aliases. The extractor resolves either script to the same landmark on the technician sheet. | [Delhi Metro network map](https://delhimetrorail.com/otherdocuments/route_map.pdf) and [DMRC station map](https://backend.delhimetrorail.com/documents/5357/1_Policy_Document.pdf#page=6) |
| knowledge.json | SAMSUNG-4C and SAMSUNG-5C describe water supply and drainage codes for Samsung washing machines. The answers apply to that manufacturer only. | [Samsung India support](https://www.samsung.com/in/support/home-appliances/how-to-resolve-4e-or-5e-codes-on-your-samsung-washing-machine/) |
| knowledge.json | PRICE-01 is the simulated shop’s fixed ₹250 inspection fee. A historical Samsung India schedule also lists ₹250 under specific inspection conditions. | Fictional shop policy and [published fee schedule, note 5](https://images.samsung.com/is/content/samsung/p5/in/support/warranty/in_out-warranty-repair-charges.pdf) |
| dispatch.json, training.jsonl | Fictional names, scripted replies, availability, customer and technician IDs. All dates use the machine clock in Asia/Kolkata unless a test pins the service day. | Handwritten examples for the simulator |

The public references are a small offline snapshot. No live tariff is implied. A question about a total, parts or a repair estimate always requires a human when the price list lacks the answer.

To change the scenario, edit the JSON arrays. Each visit contains ID, name, appliance, technician ID, zero-based window index and replies. Each waiting entry uses join time and a list of compatible window indices in place of the technician and index. Use null for silence. Restart the application and reset the demo after fixture edits.
