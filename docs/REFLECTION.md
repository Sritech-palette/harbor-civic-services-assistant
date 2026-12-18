# Development reflection

The assessment asked for an assistant that can answer from a knowledge base, use tools, keep a conversation going, and apply booking rules. I built it in phases so each layer could be checked before the next one started.

Phase 1 was a web chat grounded on a fixed service list. That made the knowledge base and the "I do not have that information" behavior visible before any booking logic existed.

Phase 2 moved catalog and eligibility behind tools. The model no longer received the whole catalog in the prompt. Missing facts such as age come back from the eligibility tool, and a failed check is refused in code if the customer asks to book anyway.

Phase 3 added slots, confirmation, and SQLite. The important rule is that a prepared change is not a saved change. Short yes replies are confirmed in Python so the model cannot announce a booking that was never written. A later bug created a second appointment when the customer asked to move the first one. The fix was to treat a same-service request from the same full name as a reschedule.

The name rule needed a second pass. A single name is enough to book, but two customers named Sara must not share one record. Record lookup now asks for a full name and shows the separate appointments. The customer then identifies the appointment number.

Cursor Cloud Agents was used because that was the available model key. The official Python SDK did not run cleanly on this Windows machine, so the app calls the REST API directly. That works, but each turn is slower than a normal chat completion.

What I would add next is a phone number or ID for customers who share the same full name, saved conversation history across restarts, and a faster chat-completions model for the live demo.
