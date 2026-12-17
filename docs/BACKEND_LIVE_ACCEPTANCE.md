# Backend live acceptance

The successful scoped acceptance ran against `b0878997e153f7458e95eace96b5e721a6b3fa0f`. It used a dedicated test mailbox, synthetic inputs, and a previously verified Sheets snapshot with period Q4 and revenue 42. Gmail-only consent was checked against the mailbox profile. The test used the saved Sheet snapshot during execution. It did not perform a fresh Sheet read under the Gmail grant.

| Stage | Observed result |
|---|---|
| Hosted planning | One accepted Groq JSON preview on `openai/gpt-oss-20b`. 2,056 provider-reported tokens and 3.385 seconds at the application boundary |
| Hosted synthesis | One separately authorized content disclosure. The generated Markdown was verified against its local receipt |
| Report | Word file produced and verified. Key figures agreed with the source. The prose added the unspecified word “units” and a workflow sentence |
| Gmail draft | One approved create request. Independent raw MIME GET matched the exact recipient, subject and plain-text body |
| Reconciliation | Three verified tasks, three distinct workflow intents and one Gmail intent. The final draft advance took 5.634 seconds |

The draft remains unsent. The draft phase made no hosted calls and no other Google mutations. Raw evidence remains in the private local acceptance workspace. The public report omits account addresses, OAuth credentials, provider identifiers, witness keys, raw provider responses and draft contents.

| Archived evidence | SHA-256 |
|---|---|
| Synthesized Markdown | `4a345c166f777cf2d471131b456c8f9ee3ea1db20876513902f77d78d3f6bacd` |
| Word report | `3329ea1f70150e3ef5fb1dc37833ec26d9792f0a0ce2312148f23e492a6ba66c` |
| Gmail draft identity | `3eba7c2f6424034b1ff7b40c2449fe260357ef6ac39ae6c68d8f94c383a88441` |

## Release scope

| Feature | Evidence and limits |
|---|---|
| Dynamic planning, document synthesis and artifact generation | Live verified along the scoped acceptance path. Content disclosure and Google changes each require an approved stage |
| Sheets and Calendar | Reserved witnessed Sheets write and reserved Calendar insert live verified in the earlier integrated demonstration. Dynamic selected ranges, selected-row writes and user-timed events have offline integration coverage |
| Gmail | Gmail-only OAuth, account check, unsent plain-text draft creation and exact raw MIME read-back live verified. Search and plain-text message ingestion are implemented. Attachments, multipart ingestion and sending are unavailable |
| Drive | Granted-file search, text reads and create-only text uploads are implemented. The earlier Drive JSON read was live verified. The expanded search and upload paths await live conformance |
| Recovery and API | Durable intents and selective revalidation. An unacknowledged draft remains uncertain. Pausing applies at execution boundaries |
| Unsupported scope | Interactive browser operation, arbitrary Sheets overwrites, Drive binary upload, native Docs export, Gmail attachment processing and multi-user operation |

For startup, API schemas and approval fields, see [the backend API contract](BACKEND_API.md).
