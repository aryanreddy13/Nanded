# Continuing an interrupted call: what to set up in Sarvam

The citizen calls again from the same phone within 24 hours and says what the complaint was about. The server finds it among the
complaints which that phone left open, and the call goes on where it stopped. No code and no SMS.
Server side: `voice_integration/recovery.py` (`/continue`), `backend/app/core/continue_match.py`, `POST /api/intake/match`.

`<BASE>` is the public https address of the voice service (port 8001). With a quick tunnel it changes whenever the tunnel is
started again; then change it in every tool.

## 1. The new tool

| Setting | Value |
|---|---|
| Name | `continue_complaint` |
| Description | Finds the complaint that this caller could not finish in an earlier call, from what the caller says it was about, and continues it. |
| Method and address | `POST <BASE>/voice/recovery/continue` |
| Auth | API key in the header `X-API-Key`, the same workspace secret as the other tools |
| When should it run | during the conversation, max wait 20 s |

Body:

| Field | Value | Filled in by |
|---|---|---|
| `interaction_id` | `@Interaction ID` | Sarvam |
| `user_identifier` | `@User Identifier` | Sarvam, never the agent |
| `complaint_ref` | a new reference such as `R1`, not used in this call | the agent, as in the draft tool |
| `description` | what the citizen said about the problem, the place and the time, in their own words | the agent |
| `hours_ago` | optional number: about how many hours ago they called | the agent, only if the citizen said it |
| `language` | optional: `@language_code`; may be empty | Sarvam |

Reply (save `draft_id`, `complaint_ref`, `ready_to_confirm`, `missing_details`, `follow_up`, `reply_text`, and `status` into `recovery_status`):
```json
{"status": "resumed", "draft_id": "...", "complaint_ref": "R1", "reply_text": "I found your unfinished complaint. ...", "language": "en",
 "ready_to_confirm": false, "missing_details": ["taluka"], "follow_up": "...", "needs_new_permission": true, "draft": {"...": "as the draft tool"}}
```

| `status` | Meaning |
|---|---|
| `resumed` | found; go on with this `draft_id` and `complaint_ref` |
| `ask_more` | the problem was not said, or two complaints fit equally: ask for the place or the time and call again |
| `none` | nothing that fits; start a new complaint |
| `already_registered` | it was registered already |
| `ask_code` | no phone number is known (website, app) |
| `locked` | five descriptions in this call did not fit |
| `urgent` | the words speak of a danger to life |
| `unavailable` | the search does not work now; start a new complaint |

The **draft tool** must send `"user_identifier": "@User Identifier"`, otherwise nothing can be found later.

## 2. Tools to take off the agent

`check_unfinished`, `send_recovery_code`, `verify_recovery_code`, `resume_complaint`, `discard_unfinished`. Their addresses still work on the
server (the eight-digit code stays as a way for online calls), but with them on the agent it may ask for a code again.

## 3. Prompt: replaces the whole section "CONTINUING AN INTERRUPTED CALL"

```
CONTINUING AN INTERRUPTED CALL
1. When the citizen says that an earlier call was cut off, that they could not finish, or that they want to continue an earlier
   complaint, do not start a new complaint and never ask for a code. Never offer or mention an SMS.
2. If they have not said what it was about, ask one short question: "What was that complaint about, and where is the problem?"
3. Call tool:continue_complaint with description = what the citizen said about the problem, the place and the time, in their own words
   (do not add or guess anything), and complaint_ref = a new reference (R1, R2, ...). Fill hours_ago only if they said when they called.
4. Do what status says:
   - resumed: say reply_text. From now on use this complaint_ref and draft_id. Do not ask again for what is already known; ask only for
     missing_details, with the draft tool.
   - ask_more: say reply_text, wait for the answer, and call the tool again with everything the citizen has said so far. Twice at most,
     then start a new complaint.
   - none, locked, unavailable or an error: say reply_text if there is one, and start a new complaint with what the citizen has told you.
     Never tell them what an earlier complaint was about.
   - ask_code: start a new complaint with what the citizen has told you.
   - already_registered: say reply_text and offer to track it. Never register it again.
   - urgent: say reply_text and follow the emergency rules.
5. A permission given in an earlier call does not count. Read the whole summary, ask for permission to register, and call the submit
   tool only after a clear yes in THIS call.
6. Never read out a resume code. If a citizen has to leave, say: "Call again within 24 hours from this phone and tell me what it was about."
Speak the citizen's present language; it may differ from the earlier call.
```

Save, test, commit and deploy the new version. Then run `backend\.venv\Scripts\python scripts\check_callback.py --save`, so that Call Me Now and
online talking use that version too.

## 4. How it decides

- Only complaints which the calling number left open in the last 24 hours, never registered or protected ones.
- The same kind of problem, or a neighbouring one of the same main category. A problem without a category, or while the AI model is
  away, is compared by its own words; everyday words that count for nothing are in `config/intake_rules.yaml` (`continue_common_words`).
- A place that was named must not be another one than the saved place. Of several, the better place or time decides; if they still fit equally, the agent asks.
- Every find is written in the ledger (`continue_match`) without the citizen's words.

A calling number can be forged. Someone who forges it must also know the problem, and has five tries in a call; before that the
agent tells nothing. This is a weaker proof than a code by SMS.

## 5. What is kept

Redis, 24 hours after the last turn: interaction (HMAC), complaint reference, draft id, language, stage, missing details, phone (HMAC).
Never complaint text, a number, a code or a permission. On registration it is removed, with every pointer to it. Protected (Shield)
complaints are never kept. Set `VOICE_REDIS_URL` (in `voice_integration/.env.voice`), and start Redis with `--appendonly yes`, otherwise a restart of
Redis forgets everything. While Redis is away, calls work as before without continuing.
The log of the voice service shows `voice_draft caller=phone resumable=True` and `voice_recovery continue caller=phone` (never the number).
